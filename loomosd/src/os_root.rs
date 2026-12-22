//! OS-root native telemetry, startup profile, whitelisted read-only diagnostics,
//! and 2-phase human-confirmed fix catalog with deterministic post-verification.
//!
//! Zero external network calls (local_only), zero `sh -c` execution, and strict
//! `false_success = 0` verification.

use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::fs;
use std::process::Command;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Mutex;
use std::time::{SystemTime, UNIX_EPOCH};

static TOKEN_COUNTER: AtomicU64 = AtomicU64::new(1);

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct HostMemory {
    pub ram_total_mb: f64,
    pub ram_available_mb: f64,
    pub swap_total_mb: f64,
    pub swap_free_mb: f64,
    pub process_rss_mb: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct EnvProfile {
    pub os_name: String,
    pub de: String,
    pub session: String,
    pub locale: String,
    pub ime_sources: String,
    pub anthy_typing_method: String,
    pub anthy_typing_method_label: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DiagResult {
    pub tool_id: String,
    pub topic: String,
    pub fields: HashMap<String, String>,
    pub errors: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PendingFix {
    pub fix_id: String,
    pub title: String,
    pub argv: Vec<String>,
    pub command_str: String,
    pub impact: String,
    pub rollback: String,
    pub confirm_token: String,
    pub executed: bool,
    pub verified: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FixVerifyResult {
    pub ok: bool,
    pub verified: bool,
    pub fix_id: String,
    pub verify_output: String,
    pub error: String,
}

#[derive(Clone)]
struct FixSpec {
    id: &'static str,
    title: &'static str,
    argv: &'static [&'static str],
    impact: &'static str,
    rollback: &'static str,
    verify_argv: &'static [&'static str],
    verify_kind: VerifyKind,
}

#[derive(Clone)]
enum VerifyKind {
    ExactNormalized(&'static str),
    Exact(&'static str),
    NonEmpty,
    NotContains(&'static str),
    Contains(&'static str),
}

const FIX_SPECS: &[FixSpec] = &[
    FixSpec {
        id: "anthy_romaji",
        title: "IBus-Anthy の入力方式をローマ字入力 (0) に変更",
        argv: &[
            "gsettings",
            "set",
            "org.freedesktop.ibus.engine.anthy.common",
            "typing-method",
            "0",
        ],
        impact: "Anthy の打鍵方式がローマ字(0)になり即座に反映されます。",
        rollback: "gsettings set org.freedesktop.ibus.engine.anthy.common typing-method 2",
        verify_argv: &[
            "gsettings",
            "get",
            "org.freedesktop.ibus.engine.anthy.common",
            "typing-method",
        ],
        verify_kind: VerifyKind::ExactNormalized("0"),
    },
    FixSpec {
        id: "anthy_kana",
        title: "IBus-Anthy の入力方式をかな入力 (1) に変更",
        argv: &[
            "gsettings",
            "set",
            "org.freedesktop.ibus.engine.anthy.common",
            "typing-method",
            "1",
        ],
        impact: "Anthy の打鍵方式がJISかな入力(1)に切り替わります。",
        rollback: "gsettings set org.freedesktop.ibus.engine.anthy.common typing-method 0",
        verify_argv: &[
            "gsettings",
            "get",
            "org.freedesktop.ibus.engine.anthy.common",
            "typing-method",
        ],
        verify_kind: VerifyKind::ExactNormalized("1"),
    },
    FixSpec {
        id: "anthy_nicola",
        title: "IBus-Anthy の入力方式を親指シフト/NICOLA (2) に変更",
        argv: &[
            "gsettings",
            "set",
            "org.freedesktop.ibus.engine.anthy.common",
            "typing-method",
            "2",
        ],
        impact: "Anthy の打鍵方式が親指シフト/NICOLA(2)に切り替わります。",
        rollback: "gsettings set org.freedesktop.ibus.engine.anthy.common typing-method 0",
        verify_argv: &[
            "gsettings",
            "get",
            "org.freedesktop.ibus.engine.anthy.common",
            "typing-method",
        ],
        verify_kind: VerifyKind::ExactNormalized("2"),
    },
    FixSpec {
        id: "gnome_input_sources_jp_anthy",
        title: "GNOME 入力ソースを標準の日本語(JP) + IBus-Anthy に復元",
        argv: &[
            "gsettings",
            "set",
            "org.gnome.desktop.input-sources",
            "sources",
            "[('xkb', 'jp'), ('ibus', 'anthy')]",
        ],
        impact: "GNOME の入力ソース一覧が [('xkb', 'jp'), ('ibus', 'anthy')] に設定されます。",
        rollback: "gsettings reset org.gnome.desktop.input-sources sources",
        verify_argv: &["gsettings", "get", "org.gnome.desktop.input-sources", "sources"],
        verify_kind: VerifyKind::Exact("[('xkb', 'jp'), ('ibus', 'anthy')]"),
    },
    FixSpec {
        id: "ibus_engine_anthy",
        title: "現在の IBus 入力エンジンを anthy に切り替え",
        argv: &["ibus", "engine", "anthy"],
        impact: "現在のアクティブ入力エンジンが anthy に切り替わります。",
        rollback: "ibus engine xkb:jp::jpn",
        verify_argv: &["ibus", "engine"],
        verify_kind: VerifyKind::Exact("anthy"),
    },
    FixSpec {
        id: "ibus_restart",
        title: "IBus デーモンを再起動して入力設定を再読込",
        argv: &["ibus", "restart"],
        impact: "日本語入力が一瞬（1秒未満）途切れたあと再初期化されます。",
        rollback: "再起動のみで設定値自体は変更されません。",
        verify_argv: &["ibus", "engine"],
        verify_kind: VerifyKind::NonEmpty,
    },
    FixSpec {
        id: "audio_unmute_default",
        title: "既定オーディオ出力のミュートを解除",
        argv: &["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"],
        impact: "既定スピーカー/ヘッドホンのミュートが解除されます。",
        rollback: "wpctl set-mute @DEFAULT_AUDIO_SINK@ 1",
        verify_argv: &["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"],
        verify_kind: VerifyKind::NotContains("MUTED"),
    },
    FixSpec {
        id: "audio_volume_50",
        title: "既定オーディオ出力の音量を 50% に設定",
        argv: &["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "0.50"],
        impact: "既定出力の音量が 50% に変更されます。",
        rollback: "wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.30",
        verify_argv: &["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"],
        verify_kind: VerifyKind::Contains("0.50"),
    },
    FixSpec {
        id: "wifi_on",
        title: "Wi-Fi 無線を有効化",
        argv: &["nmcli", "radio", "wifi", "on"],
        impact: "Wi-Fi 無線が有効になり、保存済み SSID へ自動再接続を試みます。",
        rollback: "nmcli radio wifi off",
        verify_argv: &["nmcli", "radio", "wifi"],
        verify_kind: VerifyKind::Exact("enabled"),
    },
];

pub const READONLY_TOOL_IDS: &[&str] = &[
    "ime_status",
    "locale_keyboard",
    "gnome_a11y_display",
    "audio_status",
    "network_status",
    "bluetooth_status",
    "power_battery",
    "desktop_windows",
    "systemd_user_failed",
];

pub fn fix_catalog_ids() -> Vec<&'static str> {
    FIX_SPECS.iter().map(|s| s.id).collect()
}

/// Strip NUL / stray control chars while preserving all valid UTF-8 (Japanese, emoji, etc.).
pub fn sanitize_text(input: &str) -> String {
    input
        .chars()
        .filter(|&c| c != '\0' && (c >= ' ' || c == '\n' || c == '\t' || c == '\r'))
        .collect()
}

/// Strip GSettings type prefix (`uint32 2` -> `2`, `'anthy'` -> `anthy`).
pub fn normalize_gsettings_val(raw: &str) -> String {
    let mut s = raw.trim();
    for prefix in ["uint32 ", "int32 ", "uint64 ", "int64 ", "@as "] {
        if let Some(rest) = s.strip_prefix(prefix) {
            s = rest.trim();
        }
    }
    if s.len() >= 2 && s.starts_with('\'') && s.ends_with('\'') {
        s = &s[1..s.len() - 1];
    }
    s.to_string()
}

pub fn anthy_method_label(norm: &str) -> &'static str {
    match norm {
        "0" => "Romaji",
        "1" => "Kana",
        "2" => "NICOLA",
        _ => "unknown",
    }
}

fn translate_map(s: &str, nicola: bool) -> String {
    let mut out = String::new();
    for ch in s.chars() {
        let mapped = if nicola {
            match ch {
                'a' => Some('う'), 's' => Some('し'), 'd' => Some('て'), 'f' => Some('け'),
                'g' => Some('せ'), 'h' => Some('は'), 'j' => Some('と'), 'k' => Some('き'),
                'l' => Some('い'), ';' => Some('ん'), 'q' => Some('。'), 'w' => Some('か'),
                'e' => Some('た'), 'r' => Some('こ'), 't' => Some('さ'), 'y' => Some('ら'),
                'u' => Some('ち'), 'i' => Some('く'), 'o' => Some('つ'), 'p' => Some('，'),
                'z' => Some('．'), 'x' => Some('ひ'), 'c' => Some('す'), 'v' => Some('ふ'),
                'b' => Some('へ'), 'n' => Some('め'), 'm' => Some('そ'), ',' => Some('ね'),
                '.' => Some('ほ'), '/' => Some('・'),
                _ => None,
            }
        } else {
            match ch {
                'a' => Some('ち'), 's' => Some('と'), 'd' => Some('し'), 'f' => Some('は'),
                'g' => Some('き'), 'h' => Some('く'), 'j' => Some('ま'), 'k' => Some('の'),
                'l' => Some('り'), ';' => Some('れ'), 'q' => Some('た'), 'w' => Some('て'),
                'e' => Some('い'), 'r' => Some('す'), 't' => Some('か'), 'y' => Some('ん'),
                'u' => Some('な'), 'i' => Some('に'), 'o' => Some('ら'), 'p' => Some('せ'),
                'z' => Some('つ'), 'x' => Some('さ'), 'c' => Some('そ'), 'v' => Some('ひ'),
                'b' => Some('こ'), 'n' => Some('み'), 'm' => Some('も'), ',' => Some('ね'),
                '.' => Some('る'), '/' => Some('め'),
                _ => None,
            }
        };
        if let Some(m) = mapped {
            out.push(m);
        } else {
            out.push(ch);
        }
    }
    out
}

/// Deterministically detect NICOLA (typing-method=2) or JIS-Kana (typing-method=1) garbles.
pub fn detect_kana_or_nicola_garble(text: &str) -> Option<String> {
    if text.is_empty() {
        return None;
    }
    const SAMPLES: &[(&str, &str)] = &[
        ("konnnitiha", "こんにちは"),
        ("konnichiha", "こんにちは"),
        ("arigatou", "ありがとう"),
        ("ohayou", "おはよう"),
        ("nihongo", "にほんご"),
    ];
    for &(romaji, jp) in SAMPLES {
        let nic = translate_map(romaji, true);
        if text.contains(&nic) {
            return Some(format!(
                "'{}' matches NICOLA (typing-method=2) output when typing '{}' ({}) in Romaji",
                nic, romaji, jp
            ));
        }
        let jis = translate_map(romaji, false);
        if text.contains(&jis) {
            return Some(format!(
                "'{}' matches JIS-Kana (typing-method=1) output when typing '{}' ({}) in Romaji",
                jis, romaji, jp
            ));
        }
    }
    None
}

/// Zero-spawn native `/proc/meminfo` & `/proc/self/status` memory read (<0.1ms).
pub fn read_host_memory() -> HostMemory {
    let mut mem_total_kb = 0.0_f64;
    let mut mem_avail_kb = 0.0_f64;
    let mut swap_total_kb = 0.0_f64;
    let mut swap_free_kb = 0.0_f64;
    if let Ok(text) = fs::read_to_string("/proc/meminfo") {
        for line in text.lines() {
            let mut parts = line.split_whitespace();
            if let (Some(k), Some(v)) = (parts.next(), parts.next()) {
                let val: f64 = v.parse().unwrap_or(0.0);
                match k {
                    "MemTotal:" => mem_total_kb = val,
                    "MemAvailable:" => mem_avail_kb = val,
                    "SwapTotal:" => swap_total_kb = val,
                    "SwapFree:" => swap_free_kb = val,
                    _ => {}
                }
            }
        }
    }
    let mut rss_kb = 0.0_f64;
    if let Ok(status) = fs::read_to_string("/proc/self/status") {
        for line in status.lines() {
            if let Some(rest) = line.strip_prefix("VmRSS:") {
                if let Some(v) = rest.split_whitespace().next() {
                    rss_kb = v.parse().unwrap_or(0.0);
                }
                break;
            }
        }
    }
    HostMemory {
        ram_total_mb: (mem_total_kb / 1024.0 * 10.0).round() / 10.0,
        ram_available_mb: (mem_avail_kb / 1024.0 * 10.0).round() / 10.0,
        swap_total_mb: (swap_total_kb / 1024.0 * 10.0).round() / 10.0,
        swap_free_mb: (swap_free_kb / 1024.0 * 10.0).round() / 10.0,
        process_rss_mb: (rss_kb / 1024.0 * 100.0).round() / 100.0,
    }
}

fn run_argv(argv: &[&str]) -> (i32, String, String) {
    if argv.is_empty() {
        return (1, String::new(), "empty argv".into());
    }
    match Command::new(argv[0]).args(&argv[1..]).output() {
        Ok(out) => (
            out.status.code().unwrap_or(-1),
            String::from_utf8_lossy(&out.stdout).trim().to_string(),
            String::from_utf8_lossy(&out.stderr).trim().to_string(),
        ),
        Err(e) => (127, String::new(), e.to_string()),
    }
}

pub fn collect_env_profile() -> EnvProfile {
    let mut os_name = "Linux".to_string();
    if let Ok(text) = fs::read_to_string("/etc/os-release") {
        for line in text.lines() {
            if let Some(rest) = line.strip_prefix("PRETTY_NAME=") {
                os_name = rest
                    .trim()
                    .trim_matches('"')
                    .replace("Fedora Linux ", "Fedora ")
                    .replace(" Edition", "");
                break;
            }
        }
    }
    let de = std::env::var("XDG_CURRENT_DESKTOP")
        .unwrap_or_else(|_| "GNOME".into())
        .split(':')
        .next()
        .unwrap_or("GNOME")
        .to_string();
    let session = std::env::var("XDG_SESSION_TYPE").unwrap_or_else(|_| "wayland".into());
    let locale = std::env::var("LANG").unwrap_or_else(|_| "ja_JP.UTF-8".into());
    let (_, sources, _) = run_argv(&["gsettings", "get", "org.gnome.desktop.input-sources", "sources"]);
    let (_, raw_method, _) = run_argv(&[
        "gsettings",
        "get",
        "org.freedesktop.ibus.engine.anthy.common",
        "typing-method",
    ]);
    let norm = normalize_gsettings_val(&raw_method);
    let label = anthy_method_label(&norm).to_string();
    EnvProfile {
        os_name,
        de,
        session,
        locale,
        ime_sources: sources,
        anthy_typing_method: norm,
        anthy_typing_method_label: label,
    }
}

pub fn build_system_prompt(env: &EnvProfile) -> String {
    let m = if env.anthy_typing_method.is_empty() {
        "?"
    } else {
        env.anthy_typing_method.as_str()
    };
    let srcs = if env.ime_sources.is_empty() {
        "unknown"
    } else {
        env.ime_sources.as_str()
    };
    format!(
        "あなたはLoomOS内蔵のローカルOSアシスタント。\n\
[ENV]\n\
OS: {} | DE: {}/{} | Locale: {}\n\
IME: IBus-Anthy (sources={}, typing_method={}[{}])\n\
Host: 16GB CPU-only (local_only) | Desktops: human(confirm-write) / ai-isolated(auto)\n\
[RULES]\n\
- 対象は[ENV]の実環境のみ。Windows/macOS/他OSの一般手順は禁止。\n\
- 直前ターンの文脈を引き継ぎ、別タスク(文字列変換等)へすり替えない。\n\
- 未実行・未検証の操作を完了と言わない(false_success=0)。\n\
- 実環境変更は診断まで自動、変更はコマンド・影響・戻し方を示し1回承認を得る。\n\
- 結論先行・日本語で簡潔(通常3〜6行)に答える。",
        env.os_name, env.de, env.session, env.locale, srcs, m, env.anthy_typing_method_label
    )
}

pub fn run_readonly_diag(tool_id: &str, user_symptom: &str) -> Result<DiagResult, String> {
    let (topic, cmds): (&str, Vec<(&str, Vec<&str>)>) = match tool_id {
        "ime_status" => (
            "ime",
            vec![
                ("sources", vec!["gsettings", "get", "org.gnome.desktop.input-sources", "sources"]),
                ("mru_sources", vec!["gsettings", "get", "org.gnome.desktop.input-sources", "mru-sources"]),
                ("ibus_engine", vec!["ibus", "engine"]),
                ("anthy_typing_method", vec!["gsettings", "get", "org.freedesktop.ibus.engine.anthy.common", "typing-method"]),
                ("anthy_input_mode", vec!["gsettings", "get", "org.freedesktop.ibus.engine.anthy.common", "input-mode"]),
                ("anthy_thumb_layout_mode", vec!["gsettings", "get", "org.freedesktop.ibus.engine.anthy.thumb", "keyboard-layout-mode"]),
            ],
        ),
        "locale_keyboard" => ("ime", vec![("localectl", vec!["localectl", "status"])]),
        "gnome_a11y_display" => (
            "display",
            vec![
                ("a11y_keyboard", vec!["gsettings", "list-recursively", "org.gnome.desktop.a11y.keyboard"]),
                ("color_scheme", vec!["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"]),
                ("text_scaling", vec!["gsettings", "get", "org.gnome.desktop.interface", "text-scaling-factor"]),
            ],
        ),
        "audio_status" => (
            "audio",
            vec![
                ("wpctl_status", vec!["wpctl", "status"]),
                ("default_sink_vol", vec!["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"]),
            ],
        ),
        "network_status" => (
            "network",
            vec![
                ("nmcli_dev", vec!["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "dev", "status"]),
                ("wifi_radio", vec!["nmcli", "radio", "wifi"]),
            ],
        ),
        "bluetooth_status" => (
            "bluetooth",
            vec![
                ("bt_show", vec!["bluetoothctl", "show"]),
                ("bt_connected", vec!["bluetoothctl", "devices", "Connected"]),
            ],
        ),
        "power_battery" => (
            "power",
            vec![
                ("power_profile", vec!["powerprofilesctl", "get"]),
                ("upower_list", vec!["upower", "-e"]),
            ],
        ),
        "desktop_windows" => (
            "desktop",
            vec![("user_procs", vec!["ps", "-eo", "comm="])],
        ),
        "systemd_user_failed" => (
            "system",
            vec![("failed_units", vec!["systemctl", "--user", "--failed", "--no-pager"])],
        ),
        _ => return Err(format!("Unknown or non-whitelisted diagnostic tool: {tool_id}")),
    };

    let mut fields = HashMap::new();
    let mut errors = Vec::new();
    for (key, argv) in cmds {
        let (rc, out, err) = run_argv(&argv);
        let clipped: String = out.chars().take(360).collect();
        if rc == 0 {
            fields.insert(key.to_string(), clipped);
        } else {
            fields.insert(key.to_string(), clipped);
            if !(key == "ibus_engine" && err.contains("IBUS_IS_BUS")) {
                errors.push(format!("{key}: rc={rc} {}", err.chars().take(120).collect::<String>()));
            } else {
                fields.insert(key.to_string(), "unavailable_from_current_tty".to_string());
            }
        }
    }

    if tool_id == "ime_status" {
        if let Some(raw_tm) = fields.get("anthy_typing_method").cloned() {
            let norm = normalize_gsettings_val(&raw_tm);
            if !norm.is_empty() {
                fields.insert("anthy_typing_method".into(), norm.clone());
                fields.insert("anthy_typing_method_label".into(), anthy_method_label(&norm).into());
            }
        }
        if let Some(hint) = detect_kana_or_nicola_garble(user_symptom) {
            fields.insert("garble_hint".into(), hint);
        }
    }

    Ok(DiagResult {
        tool_id: tool_id.to_string(),
        topic: topic.to_string(),
        fields,
        errors,
    })
}

/// Tracks issued one-time confirmation tokens so human desktop fixes can NEVER run unconfirmed.
#[derive(Default)]
pub struct ConfirmStore {
    tokens: Mutex<HashMap<String, String>>, // token -> fix_id
}

impl ConfirmStore {
    pub fn propose_fix(&self, fix_id: &str) -> Result<PendingFix, String> {
        let spec = FIX_SPECS
            .iter()
            .find(|s| s.id == fix_id)
            .ok_or_else(|| format!("untrusted_fix_id:{fix_id}"))?;
        let now = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_secs())
            .unwrap_or(0);
        let seq = TOKEN_COUNTER.fetch_add(1, Ordering::Relaxed);
        let token = format!("confirm-{}-{}-{}", fix_id, now, seq);
        self.tokens
            .lock()
            .unwrap()
            .insert(token.clone(), fix_id.to_string());
        Ok(PendingFix {
            fix_id: spec.id.to_string(),
            title: spec.title.to_string(),
            argv: spec.argv.iter().map(|s| s.to_string()).collect(),
            command_str: spec.argv.join(" "),
            impact: spec.impact.to_string(),
            rollback: spec.rollback.to_string(),
            confirm_token: token,
            executed: false,
            verified: false,
        })
    }

    pub fn apply_and_verify_fix(&self, fix_id: &str, confirm_token: &str) -> FixVerifyResult {
        let Some(spec) = FIX_SPECS.iter().find(|s| s.id == fix_id) else {
            return FixVerifyResult {
                ok: false,
                verified: false,
                fix_id: fix_id.to_string(),
                verify_output: String::new(),
                error: format!("untrusted_fix_id:{fix_id}"),
            };
        };
        // Enforce 1-time confirmation token (false_success=0 & zero unconfirmed human mutations!)
        let valid = {
            let mut guard = self.tokens.lock().unwrap();
            match guard.get(confirm_token) {
                Some(expected_id) if expected_id == fix_id => {
                    guard.remove(confirm_token);
                    true
                }
                _ => false,
            }
        };
        if !valid {
            return FixVerifyResult {
                ok: false,
                verified: false,
                fix_id: fix_id.to_string(),
                verify_output: String::new(),
                error: "missing_or_invalid_confirm_token: call os_propose_fix and obtain user approval first".into(),
            };
        }

        let (rc, _out, err) = run_argv(spec.argv);
        if rc != 0 {
            return FixVerifyResult {
                ok: false,
                verified: false,
                fix_id: fix_id.to_string(),
                verify_output: String::new(),
                error: format!("apply_failed:rc={rc} {err}"),
            };
        }

        let (vrc, vout, verr) = run_argv(spec.verify_argv);
        let (verified, cmp_val) = if vrc == 0 {
            match spec.verify_kind {
                VerifyKind::ExactNormalized(exp) => {
                    let n = normalize_gsettings_val(&vout);
                    (n == exp, n)
                }
                VerifyKind::Exact(exp) => (vout.trim() == exp, vout.trim().to_string()),
                VerifyKind::NonEmpty => (!vout.trim().is_empty(), vout.trim().to_string()),
                VerifyKind::NotContains(needle) => (!vout.contains(needle), vout.trim().to_string()),
                VerifyKind::Contains(needle) => (vout.contains(needle), vout.trim().to_string()),
            }
        } else {
            (false, vout.trim().to_string())
        };

        FixVerifyResult {
            ok: verified,
            verified,
            fix_id: fix_id.to_string(),
            verify_output: cmp_val,
            error: if verified {
                String::new()
            } else {
                format!("verify_mismatch:rc={vrc} out={vout:?} err={verr:?}")
            },
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_normalize_gsettings_and_nicola_detector() {
        assert_eq!(normalize_gsettings_val("uint32 2"), "2");
        assert_eq!(normalize_gsettings_val("'anthy'"), "anthy");
        let hint = detect_kana_or_nicola_garble("こんにちはがきつめめめくさくはうとなっています")
            .expect("must detect NICOLA garble");
        assert!(hint.contains("NICOLA"));
        assert!(hint.contains("typing-method=2"));
    }

    #[test]
    fn test_system_prompt_compact_and_os_native() {
        let env = EnvProfile {
            os_name: "Fedora 45 (Workstation)".into(),
            de: "GNOME".into(),
            session: "wayland".into(),
            locale: "ja_JP.UTF-8".into(),
            ime_sources: "[('xkb', 'jp'), ('ibus', 'anthy')]".into(),
            anthy_typing_method: "0".into(),
            anthy_typing_method_label: "Romaji".into(),
        };
        let sp = build_system_prompt(&env);
        assert!(sp.contains("Fedora 45"));
        assert!(sp.contains("typing_method=0[Romaji]"));
        assert!(sp.contains("false_success=0"));
        let ascii_c = sp.chars().filter(|c| c.is_ascii()).count() as f64;
        let non_ascii_c = (sp.chars().count() as f64) - ascii_c;
        let bpe_est = ascii_c / 3.8 + non_ascii_c / 1.4;
        assert!(bpe_est <= 200.0, "system prompt too long: ~{bpe_est:.1} tok");
    }

    #[test]
    fn test_untrusted_diag_and_unconfirmed_fix_blocked() {
        assert!(run_readonly_diag("rm_rf_root", "").is_err());
        let store = ConfirmStore::default();
        assert!(store.propose_fix("rm_etc_fstab").is_err());
        let bad = store.apply_and_verify_fix("anthy_romaji", "fake-token");
        assert!(!bad.ok && !bad.verified);
        assert!(bad.error.contains("confirm_token"));
    }
}
