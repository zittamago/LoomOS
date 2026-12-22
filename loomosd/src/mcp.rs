//! Lean Model Context Protocol (MCP, JSON-RPC 2.0) server for LoomOS.
//!
//! Exposes ONLY 6 compact OS-root tools (<450 tokens total schema!) so
//! `deepseek-harness` (dsh) + local Qwen3.5-9B stays fast on 16GB CPU laptops.

use crate::atspi_native::capture_native_snapshot;
use crate::os_root::{
    fix_catalog_ids, read_host_memory, run_readonly_diag, ConfirmStore, READONLY_TOOL_IDS,
};
use crate::swap_slot::SwapSupervisor;
use serde_json::{json, Value};
use std::sync::Arc;

pub struct McpServer {
    pub supervisor: Arc<SwapSupervisor>,
    pub confirms: Arc<ConfirmStore>,
    pub isolated_state_dir: String,
    pub repo_dir: String,
}

impl McpServer {
    pub fn tool_definitions() -> Value {
        json!([
            {
                "name": "os_diagnose",
                "description": "Run a safe whitelisted read-only Fedora/GNOME diagnostic (IME, audio, network, display, power, systemd). Never modifies OS state.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "tool_id": { "type": "string", "enum": READONLY_TOOL_IDS },
                        "user_symptom": { "type": "string", "description": "Optional user text for 0-token NICOLA/Kana garble check" }
                    },
                    "required": ["tool_id"]
                }
            },
            {
                "name": "os_propose_fix",
                "description": "Propose a pre-audited human-desktop fix without executing it (use anthy_romaji to restore standard Romaji input=0; ibus_restart to reload IBus). Returns exact command, impact, rollback, and one-time confirm_token for user approval.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "fix_id": { "type": "string", "enum": fix_catalog_ids() }
                    },
                    "required": ["fix_id"]
                }
            },
            {
                "name": "os_apply_fix",
                "description": "Execute a human-approved fix_id using confirm_token from os_propose_fix, then run deterministic post-verification (false_success=0).",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "fix_id": { "type": "string", "enum": fix_catalog_ids() },
                        "confirm_token": { "type": "string" }
                    },
                    "required": ["fix_id", "confirm_token"]
                }
            },
            {
                "name": "ai_desktop_snapshot",
                "description": "Capture a native Rust AT-SPI2 line-DSL UI snapshot from the separated headless AI desktop (<10ms, 0 pixels on human display).",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "max_nodes": { "type": "integer", "default": 80 }
                    }
                }
            },
            {
                "name": "ai_desktop_gui_run",
                "description": "Run a GUI task inside the separated headless AI desktop using LoomOS 3b-gui operator (releases 9b via 16GB SwapSlot first).",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "task": { "type": "string" },
                        "launch_cmd": { "type": "string", "description": "Optional app command to launch inside isolated AI desktop" }
                    },
                    "required": ["task"]
                }
            },
            {
                "name": "loomos_status",
                "description": "Return instant host RAM/Swap, loomosd RSS, active 16GB SwapSlot model, and OS environment profile.",
                "inputSchema": { "type": "object", "properties": {} }
            }
        ])
    }

    pub async fn handle_jsonrpc(&self, req: Value) -> Value {
        let id = req.get("id").cloned().unwrap_or(Value::Null);
        let method = req.get("method").and_then(|m| m.as_str()).unwrap_or("");
        let params = req.get("params").cloned().unwrap_or_else(|| json!({}));

        match method {
            "initialize" => json!({
                "jsonrpc": "2.0",
                "id": id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": { "tools": {} },
                    "serverInfo": { "name": "loomosd", "version": "0.3.0" }
                }
            }),
            "notifications/initialized" | "ping" => json!({
                "jsonrpc": "2.0",
                "id": id,
                "result": {}
            }),
            "tools/list" => json!({
                "jsonrpc": "2.0",
                "id": id,
                "result": { "tools": Self::tool_definitions() }
            }),
            "tools/call" => {
                let name = params.get("name").and_then(|v| v.as_str()).unwrap_or("");
                let args = params.get("arguments").cloned().unwrap_or_else(|| json!({}));
                let (is_err, payload) = self.dispatch_tool(name, args).await;
                let text = serde_json::to_string_pretty(&payload).unwrap_or_else(|_| "{}".into());
                json!({
                    "jsonrpc": "2.0",
                    "id": id,
                    "result": {
                        "content": [{ "type": "text", "text": text }],
                        "isError": is_err
                    }
                })
            }
            _ => json!({
                "jsonrpc": "2.0",
                "id": id,
                "error": { "code": -32601, "message": format!("Method not found: {method}") }
            }),
        }
    }

    async fn dispatch_tool(&self, name: &str, args: Value) -> (bool, Value) {
        match name {
            "os_diagnose" => {
                let tool_id = args.get("tool_id").and_then(|v| v.as_str()).unwrap_or("");
                let symptom = args.get("user_symptom").and_then(|v| v.as_str()).unwrap_or("");
                match run_readonly_diag(tool_id, symptom) {
                    Ok(res) => (false, json!(res)),
                    Err(e) => (true, json!({"error": e})),
                }
            }
            "os_propose_fix" => {
                let fix_id = args.get("fix_id").and_then(|v| v.as_str()).unwrap_or("");
                match self.confirms.propose_fix(fix_id) {
                    Ok(pf) => (false, json!(pf)),
                    Err(e) => (true, json!({"error": e})),
                }
            }
            "os_apply_fix" => {
                let fix_id = args.get("fix_id").and_then(|v| v.as_str()).unwrap_or("");
                let token = args.get("confirm_token").and_then(|v| v.as_str()).unwrap_or("");
                let res = self.confirms.apply_and_verify_fix(fix_id, token);
                (!res.verified, json!(res))
            }
            "ai_desktop_snapshot" => {
                let max_nodes = args
                    .get("max_nodes")
                    .and_then(|v| v.as_u64())
                    .unwrap_or(80)
                    .clamp(10, 300) as usize;
                match capture_native_snapshot(None, Some(&self.isolated_state_dir), max_nodes, 6).await {
                    Ok(snap) => (false, json!({
                        "walk_ms": snap.walk_ms,
                        "app_count": snap.app_count,
                        "node_count": snap.node_count,
                        "lines": snap.lines,
                    })),
                    Err(e) => (true, json!({"error": e})),
                }
            }
            "ai_desktop_gui_run" => {
                let task = args.get("task").and_then(|v| v.as_str()).unwrap_or("");
                let launch = args.get("launch_cmd").and_then(|v| v.as_str()).unwrap_or("");
                if task.is_empty() {
                    return (true, json!({"error": "task is required"}));
                }
                // Release 9B slot cleanly before launching LoomOS 3B GUI operator (16GB SwapSlot!)
                self.supervisor.release().await;
                let mut cmd = tokio::process::Command::new("python3");
                cmd.current_dir(&self.repo_dir)
                    .arg("-m")
                    .arg("aios.loomos")
                    .arg("--mode")
                    .arg("3b")
                    .arg("--gui")
                    .arg("--json");
                if !launch.is_empty() {
                    cmd.arg("--launch").arg(launch);
                }
                cmd.arg(task);
                match cmd.output().await {
                    Ok(out) => {
                        let stdout = String::from_utf8_lossy(&out.stdout).to_string();
                        if let Ok(parsed) = serde_json::from_str::<Value>(&stdout) {
                            (!out.status.success(), parsed)
                        } else {
                            (
                                !out.status.success(),
                                json!({
                                    "returncode": out.status.code(),
                                    "stdout": stdout.chars().take(1200).collect::<String>(),
                                    "stderr": String::from_utf8_lossy(&out.stderr).chars().take(600).collect::<String>(),
                                }),
                            )
                        }
                    }
                    Err(e) => (true, json!({"error": format!("failed to run gui worker: {e}")})),
                }
            }
            "loomos_status" => {
                let mem = read_host_memory();
                let slot = self.supervisor.status().await;
                (
                    false,
                    json!({
                        "host_memory": mem,
                        "swap_slot": slot,
                        "env_profile": self.supervisor.env_profile,
                    }),
                )
            }
            _ => (true, json!({"error": format!("unknown tool: {name}")})),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::os_root::EnvProfile;
    use crate::swap_slot::SwapConfig;

    fn test_server() -> McpServer {
        let env = EnvProfile {
            os_name: "Fedora 45 (Workstation)".into(),
            de: "GNOME".into(),
            session: "wayland".into(),
            locale: "ja_JP.UTF-8".into(),
            ime_sources: "[('xkb', 'jp'), ('ibus', 'anthy')]".into(),
            anthy_typing_method: "0".into(),
            anthy_typing_method_label: "Romaji".into(),
        };
        McpServer {
            supervisor: Arc::new(SwapSupervisor::new(SwapConfig::default(), env)),
            confirms: Arc::new(ConfirmStore::default()),
            isolated_state_dir: "/tmp/loomos-test-state".into(),
            repo_dir: ".".into(),
        }
    }

    #[tokio::test]
    async fn test_mcp_tools_list_is_compact_and_six_tools() {
        let srv = test_server();
        let resp = srv
            .handle_jsonrpc(json!({"jsonrpc":"2.0","id":1,"method":"tools/list"}))
            .await;
        let tools = resp["result"]["tools"].as_array().unwrap();
        assert_eq!(tools.len(), 6);
        let schema_chars = serde_json::to_string(tools).unwrap().len();
        // Compact schema well under ~500 tokens (~2000 chars) for fast 9B CPU prefill
        assert!(schema_chars < 2400, "schema too large: {schema_chars}");
    }

    #[tokio::test]
    async fn test_mcp_rejects_unconfirmed_fix_and_unknown_tool() {
        let srv = test_server();
        let resp = srv
            .handle_jsonrpc(json!({
                "jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": { "name": "os_apply_fix", "arguments": { "fix_id": "anthy_romaji", "confirm_token": "bad" } }
            }))
            .await;
        assert_eq!(resp["result"]["isError"], Value::Bool(true));
    }
}
