//! 16GB shared-RAM safe single-slot local model supervisor (`SwapSlot`).
//!
//! Enforces:
//! - Strictly ONE active llama-server (`3b-gui` XOR `9b-fast/think`) at any time.
//! - Zero-reload (`0.00s`) per-request `enable_thinking` toggle on `Qwen3.5-9B`.
//! - Automatic `enable_thinking=False` whenever `grammar` or `tools` is present.
//! - Strict `127.0.0.1`-only local HTTP (zero external network traffic).

use crate::os_root::{build_system_prompt, sanitize_text, EnvProfile};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::path::Path;
use std::process::Stdio;
use std::time::{Duration, Instant};
use tokio::process::{Child, Command};
use tokio::sync::Mutex;

#[derive(Debug, Clone)]
pub struct SwapConfig {
    pub llama_bin: String,
    pub model_9b: String,
    pub model_3b: String,
    pub lora_3b: String,
    pub port_9b: u16,
    pub port_3b: u16,
    pub ctx_size: u32,
    pub threads: u32,
    pub reasoning_budget_9b: u32,
}

impl Default for SwapConfig {
    fn default() -> Self {
        Self {
            llama_bin: "/home/akua/aios-work/llama.cpp/build/bin/llama-server".into(),
            model_9b: "/home/akua/aios-work/models/Qwen3.5-9B-Q4_K_M.gguf".into(),
            model_3b: "/home/akua/aios-work/models/qwen2.5-3b-instruct-q4_k_m.gguf".into(),
            lora_3b: "/home/akua/aios-work/models/qwen25-3b-gui-prior-step30-f16.gguf".into(),
            port_9b: 8081,
            port_3b: 8080,
            ctx_size: 8192,
            threads: 8,
            reasoning_budget_9b: 512,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum ModelSlot {
    None,
    Model9b,
    Model3b,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SlotStatus {
    pub active_slot: ModelSlot,
    pub attached_external: bool,
    pub swap_count: u64,
    pub swap_wall_s: f64,
    pub calls_9b_fast: u64,
    pub calls_9b_think: u64,
    pub calls_3b_gui: u64,
}

struct InnerState {
    active: ModelSlot,
    child: Option<Child>,
    attached_external: bool,
    swap_count: u64,
    swap_wall_s: f64,
    calls_9b_fast: u64,
    calls_9b_think: u64,
    calls_3b_gui: u64,
}

pub struct SwapSupervisor {
    pub cfg: SwapConfig,
    pub env_profile: EnvProfile,
    pub system_prompt: String,
    http: reqwest::Client,
    inner: Mutex<InnerState>,
}

impl SwapSupervisor {
    pub fn new(cfg: SwapConfig, env_profile: EnvProfile) -> Self {
        let system_prompt = build_system_prompt(&env_profile);
        let http = reqwest::Client::builder()
            .timeout(Duration::from_secs(600))
            .build()
            .expect("reqwest local HTTP client");
        Self {
            cfg,
            env_profile,
            system_prompt,
            http,
            inner: Mutex::new(InnerState {
                active: ModelSlot::None,
                child: None,
                attached_external: false,
                swap_count: 0,
                swap_wall_s: 0.0,
                calls_9b_fast: 0,
                calls_9b_think: 0,
                calls_3b_gui: 0,
            }),
        }
    }

    pub async fn status(&self) -> SlotStatus {
        let g = self.inner.lock().await;
        SlotStatus {
            active_slot: g.active,
            attached_external: g.attached_external,
            swap_count: g.swap_count,
            swap_wall_s: (g.swap_wall_s * 1000.0).round() / 1000.0,
            calls_9b_fast: g.calls_9b_fast,
            calls_9b_think: g.calls_9b_think,
            calls_3b_gui: g.calls_3b_gui,
        }
    }

    async fn is_port_healthy(&self, port: u16) -> bool {
        let url = format!("http://127.0.0.1:{port}/health");
        match self.http.get(url).timeout(Duration::from_millis(800)).send().await {
            Ok(r) => r.status().is_success(),
            Err(_) => false,
        }
    }

    async fn stop_child(state: &mut InnerState) {
        if let Some(mut ch) = state.child.take() {
            let _ = ch.start_kill();
            let _ = tokio::time::timeout(Duration::from_secs(5), ch.wait()).await;
        }
        state.attached_external = false;
        state.active = ModelSlot::None;
    }

    pub async fn release(&self) {
        let mut g = self.inner.lock().await;
        Self::stop_child(&mut g).await;
    }

    /// Ensure the requested slot is active, releasing the other slot first (16GB SwapSlot!).
    pub async fn ensure_slot(&self, want: ModelSlot) -> Result<u16, String> {
        let mut g = self.inner.lock().await;
        let port = match want {
            ModelSlot::Model9b => self.cfg.port_9b,
            ModelSlot::Model3b => self.cfg.port_3b,
            ModelSlot::None => {
                Self::stop_child(&mut g).await;
                return Ok(0);
            }
        };

        if g.active == want && self.is_port_healthy(port).await {
            return Ok(port);
        }

        let t0 = Instant::now();
        let was_other = g.active != ModelSlot::None && g.active != want;
        if was_other || g.child.is_some() {
            Self::stop_child(&mut g).await;
        }

        // Reuse an already-healthy external llama-server on the exact port if present
        if self.is_port_healthy(port).await {
            g.active = want;
            g.attached_external = true;
            return Ok(port);
        }

        let mut cmd = Command::new(&self.cfg.llama_bin);
        cmd.arg("--host")
            .arg("127.0.0.1")
            .arg("--port")
            .arg(port.to_string())
            .arg("--no-webui")
            .arg("-ngl")
            .arg("0")
            .arg("-c")
            .arg(self.cfg.ctx_size.to_string())
            .arg("-np")
            .arg("1")
            .arg("-t")
            .arg(self.cfg.threads.to_string())
            .stdout(Stdio::null())
            .stderr(Stdio::null());

        match want {
            ModelSlot::Model9b => {
                cmd.arg("-m")
                    .arg(&self.cfg.model_9b)
                    .arg("--reasoning")
                    .arg("auto")
                    .arg("--reasoning-budget")
                    .arg(self.cfg.reasoning_budget_9b.to_string());
            }
            ModelSlot::Model3b => {
                cmd.arg("-m").arg(&self.cfg.model_3b);
                if !self.cfg.lora_3b.is_empty() && Path::new(&self.cfg.lora_3b).exists() {
                    cmd.arg("--lora").arg(&self.cfg.lora_3b);
                }
            }
            ModelSlot::None => unreachable!(),
        }

        let mut child = cmd
            .spawn()
            .map_err(|e| format!("Failed to spawn llama-server ({want:?}): {e}"))?;

        let deadline = Instant::now() + Duration::from_secs(90);
        while Instant::now() < deadline {
            if let Ok(Some(code)) = child.try_wait() {
                return Err(format!("llama-server ({want:?}) exited early with {code}"));
            }
            if self.is_port_healthy(port).await {
                g.child = Some(child);
                g.active = want;
                g.attached_external = false;
                if was_other {
                    g.swap_count += 1;
                    g.swap_wall_s += t0.elapsed().as_secs_f64();
                }
                return Ok(port);
            }
            tokio::time::sleep(Duration::from_millis(300)).await;
        }
        let _ = child.start_kill();
        Err(format!("llama-server ({want:?}) health timeout"))
    }

    /// Detect whether a user message warrants bounded `enable_thinking=True` on `loomos-auto`.
    pub fn should_auto_think(messages: &[Value]) -> bool {
        let last_user = messages
            .iter()
            .rev()
            .find(|m| m.get("role").and_then(|r| r.as_str()) == Some("user"))
            .and_then(|m| m.get("content").and_then(|c| c.as_str()))
            .unwrap_or("");
        let low = last_user.to_lowercase();
        const DEEP_HINTS: &[&str] = &[
            "architect", "trade-off", "tradeoff", "root cause", "prove", "optimize",
            "アーキテクチャ", "設計して", "設計案", "根本原因", "比較検討", "トレードオフ",
            "深く考えて", "詳しく考えて",
        ];
        DEEP_HINTS.iter().any(|h| low.contains(h))
    }

    /// Prepare an OpenAI-compatible `/v1/chat/completions` payload for Qwen3.5-9B with
    /// automatic thinking switching, GBNF/tool safety, UTF-8 sanitization, and KV cache reuse.
    /// Returns `(upstream_response, want_stream, model_alias, use_think, forced_non_think)`.
    pub async fn dispatch_chat_9b(
        &self,
        mut req_body: Value,
    ) -> Result<(reqwest::Response, bool, String, bool, bool), String> {
        let port = self.ensure_slot(ModelSlot::Model9b).await?;
        let model_alias = req_body
            .get("model")
            .and_then(|v| v.as_str())
            .unwrap_or("loomos-auto")
            .to_string();
        let want_stream = req_body
            .get("stream")
            .and_then(|v| v.as_bool())
            .unwrap_or(false);

        // Sanitize every message string & inject OS-native system prompt if absent
        let mut msgs = req_body
            .get("messages")
            .and_then(|v| v.as_array())
            .cloned()
            .unwrap_or_default();
        let has_sys = msgs
            .first()
            .and_then(|m| m.get("role").and_then(|r| r.as_str()))
            == Some("system");
        if !has_sys {
            msgs.insert(0, json!({"role": "system", "content": self.system_prompt}));
        }
        for m in &mut msgs {
            if let Some(c) = m.get("content").and_then(|x| x.as_str()) {
                m["content"] = Value::String(sanitize_text(c));
            }
        }

        // GBNF grammar OR structured tool-calling forces enable_thinking=False for reliability & speed!
        let has_grammar = req_body
            .get("grammar")
            .and_then(|v| v.as_str())
            .map(|s| !s.is_empty())
            .unwrap_or(false);
        let has_tools = req_body
            .get("tools")
            .and_then(|v| v.as_array())
            .map(|a| !a.is_empty())
            .unwrap_or(false);

        let use_think = if has_grammar || has_tools {
            false
        } else {
            match model_alias.as_str() {
                "loomos-9b-think" => true,
                "loomos-9b-fast" => false,
                _ => Self::should_auto_think(&msgs),
            }
        };

        {
            let mut g = self.inner.lock().await;
            if use_think {
                g.calls_9b_think += 1;
            } else {
                g.calls_9b_fast += 1;
            }
        }

        req_body["messages"] = Value::Array(msgs);
        req_body["stream"] = Value::Bool(want_stream);
        req_body["cache_prompt"] = Value::Bool(true);
        if req_body.get("max_tokens").is_none() && req_body.get("max_completion_tokens").is_none() {
            req_body["max_tokens"] = json!(if use_think { 1024 } else { 384 });
        }
        req_body["chat_template_kwargs"] = json!({"enable_thinking": use_think});

        let url = format!("http://127.0.0.1:{port}/v1/chat/completions");
        let resp = self
            .http
            .post(url)
            .json(&req_body)
            .send()
            .await
            .map_err(|e| format!("9b upstream error: {e}"))?;
        Ok((resp, want_stream, model_alias, use_think, has_grammar || has_tools))
    }
}
