"""OS environment profiling, whitelisted read-only diagnostics, and confirmed fix catalog.

Designed for LoomOS on Fedora / GNOME / Wayland (local_only, 16GB CPU-only):
- Collects a compact (<200 tokens with rules) immutable startup profile for KV prefix cache reuse.
- Runs strictly whitelisted, read-only diagnostic commands (never ``shell=True``).
- Normalizes GSettings typed values (e.g. ``uint32 2`` -> ``2``) and detects NICOLA/Kana
  key-mapping garbles deterministically (0 LLM tokens).
- Generates GBNF grammars that constrain 9B tool/fix selection to closed enum literals so
  arbitrary or destructive shell commands are structurally undecodable.
- Separates read-only diagnosis (auto OK) from human-desktop mutations (1-step confirmation
  + deterministic post-execution verification, enforcing ``false_success = 0``).
"""
from __future__ import annotations

import os
import re
import shlex
import subprocess
from dataclasses import dataclass
from typing import Callable, Optional

_ANTHY_METHOD_LABELS = {
    "0": "Romaji",
    "1": "Kana",
    "2": "NICOLA",
}

_GSETTINGS_TYPE_PREFIX_RE = re.compile(r"^(?:@?[a-z]+\d*\s+)+", re.I)

# Unshifted NICOLA (thumb-shift) key -> hiragana map for common ASCII romaji letters
_NICOLA_MAP = str.maketrans({
    "a": "う", "s": "し", "d": "て", "f": "け", "g": "せ",
    "h": "は", "j": "と", "k": "き", "l": "い", ";": "ん",
    "q": "。", "w": "か", "e": "た", "r": "こ", "t": "さ",
    "y": "ら", "u": "ち", "i": "く", "o": "つ", "p": "，",
    "z": "．", "x": "ひ", "c": "す", "v": "ふ", "b": "へ",
    "n": "め", "m": "そ", ",": "ね", ".": "ほ", "/": "・",
})

# Standard JIS Kana key -> hiragana map for common ASCII romaji letters
_JIS_KANA_MAP = str.maketrans({
    "a": "ち", "s": "と", "d": "し", "f": "は", "g": "き",
    "h": "く", "j": "ま", "k": "の", "l": "り", ";": "れ",
    "q": "た", "w": "て", "e": "い", "r": "す", "t": "か",
    "y": "ん", "u": "な", "i": "に", "o": "ら", "p": "せ",
    "z": "つ", "x": "さ", "c": "そ", "v": "ひ", "b": "こ",
    "n": "み", "m": "も", ",": "ね", ".": "る", "/": "め",
})

_COMMON_ROMAJI_SAMPLES: tuple[tuple[str, str], ...] = (
    ("konnnitiha", "こんにちは"),
    ("konnichiha", "こんにちは"),
    ("arigatou", "ありがとう"),
    ("ohayou", "おはよう"),
    ("nihongo", "にほんご"),
)

# Command runner signature: (argv, timeout_s) -> (returncode, stdout, stderr)
CommandRunner = Callable[[list[str], float], tuple[int, str, str]]


def normalize_gsettings_val(raw: str) -> str:
    """Strip GSettings type annotations (e.g. ``uint32 2`` -> ``2``) and surrounding quotes."""
    val = (raw or "").strip()
    if not val:
        return ""
    val = _GSETTINGS_TYPE_PREFIX_RE.sub("", val).strip()
    if len(val) >= 2 and val[0] == "'" and val[-1] == "'":
        val = val[1:-1]
    return val


def detect_kana_or_nicola_garble(text: str) -> str:
    """Deterministically detect NICOLA or JIS-Kana garbled Romaji typing (0 LLM tokens)."""
    if not text:
        return ""
    for romaji, jp in _COMMON_ROMAJI_SAMPLES:
        nicola_out = romaji.translate(_NICOLA_MAP)
        if nicola_out in text:
            return (
                f"'{nicola_out}' matches NICOLA (typing-method=2) output when typing "
                f"'{romaji}' ({jp}) in Romaji"
            )
        jis_out = romaji.translate(_JIS_KANA_MAP)
        if jis_out in text:
            return (
                f"'{jis_out}' matches JIS-Kana (typing-method=1) output when typing "
                f"'{romaji}' ({jp}) in Romaji"
            )
    return ""


def default_command_runner(argv: list[str], timeout: float = 2.0) -> tuple[int, str, str]:
    """Execute a fixed argv list safely without a shell."""
    try:
        cp = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return int(cp.returncode), (cp.stdout or "").strip(), (cp.stderr or "").strip()
    except FileNotFoundError:
        return 127, "", f"command not found: {argv[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {timeout}s"
    except Exception as exc:
        return 1, "", str(exc)


@dataclass(frozen=True)
class EnvProfile:
    os_name: str
    de: str
    session: str
    locale: str
    ime_sources: str
    anthy_typing_method: str

    def format_block(self) -> str:
        m = normalize_gsettings_val(self.anthy_typing_method)
        m_label = _ANTHY_METHOD_LABELS.get(m, "unknown")
        return (
            "[ENV]\n"
            f"OS: {self.os_name} | DE: {self.de}/{self.session} | Locale: {self.locale}\n"
            f"IME: IBus-Anthy (sources={self.ime_sources or 'unknown'}, "
            f"typing_method={m or '?'}[{m_label}])\n"
            "Host: 16GB CPU-only (local_only) | "
            "Desktops: human(confirm-write) / ai-isolated(auto)"
        )

    def to_dict(self) -> dict:
        m = normalize_gsettings_val(self.anthy_typing_method)
        return {
            "os_name": self.os_name,
            "de": self.de,
            "session": self.session,
            "locale": self.locale,
            "ime_sources": self.ime_sources,
            "anthy_typing_method": m,
            "anthy_typing_method_label": _ANTHY_METHOD_LABELS.get(m, "unknown"),
        }


def collect_env_profile(runner: Optional[CommandRunner] = None) -> EnvProfile:
    """Collect a lightweight, one-time startup environment profile (local_only)."""
    run = runner or default_command_runner
    os_name = "Linux"
    try:
        with open("/etc/os-release", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("PRETTY_NAME="):
                    os_name = line.split("=", 1)[1].strip().strip('"')
                    break
    except OSError:
        pass
    os_name = os_name.replace("Fedora Linux ", "Fedora ").replace(" Edition", "")
    de = (os.environ.get("XDG_CURRENT_DESKTOP") or "GNOME").split(":")[0]
    session = os.environ.get("XDG_SESSION_TYPE") or "wayland"
    locale = os.environ.get("LANG") or "ja_JP.UTF-8"

    _, sources, _ = run(["gsettings", "get", "org.gnome.desktop.input-sources", "sources"], 1.5)
    _, raw_method, _ = run(
        ["gsettings", "get", "org.freedesktop.ibus.engine.anthy.common", "typing-method"],
        1.5,
    )
    return EnvProfile(
        os_name=os_name,
        de=de,
        session=session,
        locale=locale,
        ime_sources=sources,
        anthy_typing_method=normalize_gsettings_val(raw_method),
    )


def build_system_prompt(env: Optional[EnvProfile] = None) -> str:
    """Build an immutable <200-token OS-native system prompt for KV prefix cache reuse."""
    if env is None:
        env = EnvProfile(
            os_name="Fedora 45 (Workstation)",
            de="GNOME",
            session="wayland",
            locale="ja_JP.UTF-8",
            ime_sources="[('xkb', 'jp'), ('ibus', 'anthy')]",
            anthy_typing_method="0",
        )
    return (
        "あなたはLoomOS内蔵のローカルOSアシスタント。\n"
        f"{env.format_block()}\n"
        "[RULES]\n"
        "- 対象は[ENV]の実環境のみ。Windows/macOS/他OSの一般手順は禁止。\n"
        "- 直前ターンの文脈を引き継ぎ、別タスク(文字列変換等)へすり替えない。\n"
        "- 未実行・未検証の操作を完了と言わない(false_success=0)。\n"
        "- 実環境変更は診断まで自動、変更はコマンド・影響・戻し方を示し1回承認を得る。\n"
        "- 結論先行・日本語で簡潔(通常3〜6行)に答える。"
    )


# ---------------------------------------------- Whitelisted Read-Only Diagnostics

READONLY_DIAG_TOOLS: dict[str, dict] = {
    "ime_status": {
        "topic": "ime",
        "commands": [
            ("sources", ["gsettings", "get", "org.gnome.desktop.input-sources", "sources"]),
            ("mru_sources", ["gsettings", "get", "org.gnome.desktop.input-sources", "mru-sources"]),
            ("ibus_engine", ["ibus", "engine"]),
            (
                "anthy_typing_method",
                ["gsettings", "get", "org.freedesktop.ibus.engine.anthy.common", "typing-method"],
            ),
            (
                "anthy_input_mode",
                ["gsettings", "get", "org.freedesktop.ibus.engine.anthy.common", "input-mode"],
            ),
            (
                "anthy_thumb_layout_mode",
                ["gsettings", "get", "org.freedesktop.ibus.engine.anthy.thumb", "keyboard-layout-mode"],
            ),
        ],
    },
    "locale_keyboard": {
        "topic": "ime",
        "commands": [
            ("localectl", ["localectl", "status"]),
        ],
        "env_keys": ("LANG", "LC_ALL", "GTK_IM_MODULE", "QT_IM_MODULE", "XMODIFIERS"),
    },
    "gnome_a11y_display": {
        "topic": "display",
        "commands": [
            ("a11y_keyboard", ["gsettings", "list-recursively", "org.gnome.desktop.a11y.keyboard"]),
            ("color_scheme", ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"]),
            ("text_scaling", ["gsettings", "get", "org.gnome.desktop.interface", "text-scaling-factor"]),
        ],
    },
    "audio_status": {
        "topic": "audio",
        "commands": [
            ("wpctl_status", ["wpctl", "status"]),
            ("default_sink_vol", ["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"]),
        ],
    },
    "network_status": {
        "topic": "network",
        "commands": [
            ("nmcli_dev", ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "dev", "status"]),
            ("wifi_radio", ["nmcli", "radio", "wifi"]),
        ],
    },
    "bluetooth_status": {
        "topic": "bluetooth",
        "commands": [
            ("bt_show", ["bluetoothctl", "show"]),
            ("bt_connected", ["bluetoothctl", "devices", "Connected"]),
        ],
    },
    "power_battery": {
        "topic": "power",
        "commands": [
            ("power_profile", ["powerprofilesctl", "get"]),
            ("upower_list", ["upower", "-e"]),
        ],
    },
    "desktop_windows": {
        "topic": "desktop",
        "commands": [
            ("user_procs", ["ps", "-u", str(os.getuid()) if hasattr(os, "getuid") else "1000", "-o", "comm="]),
        ],
    },
    "systemd_user_failed": {
        "topic": "system",
        "commands": [
            ("failed_units", ["systemctl", "--user", "--failed", "--no-pager"]),
        ],
    },
}

READONLY_DIAG_TOOL_IDS: tuple[str, ...] = tuple(READONLY_DIAG_TOOLS.keys())

_PREFETCH_RULES: tuple[tuple[re.Pattern, list[str], str], ...] = (
    (
        re.compile(
            r"(?i)\b(ibus|anthy|fcitx|mozc|ime|romaji|kana|nicola|input\s*method)\b|"
            r"(日本語入力|入力方法|入力メソッド|ローマ字|かな入力|親指シフト|変換|配列|打てない)"
        ),
        ["ime_status"],
        "ime",
    ),
    (
        re.compile(r"(?i)\b(audio|sound|mic|speaker|pipewire|wpctl)\b|(音が出ない|音量|ミュート|マイク|スピーカー)"),
        ["audio_status"],
        "audio",
    ),
    (
        re.compile(r"(?i)\b(wifi|wi-fi|network|nmcli)\b|(ネットに繋が|ネットワーク|Wi-?Fi)"),
        ["network_status"],
        "network",
    ),
    (
        re.compile(r"(?i)\b(bluetooth|bluetoothctl)\b|(ブルートゥース|Bluetooth)"),
        ["bluetooth_status"],
        "bluetooth",
    ),
    (
        re.compile(r"(?i)\b(battery|power\s*profile|upower)\b|(バッテリー|省電力|電源)"),
        ["power_battery"],
        "power",
    ),
)


def prefetch_diag_tools(prompt: str, *, active_topic: str = "") -> tuple[list[str], str]:
    """Deterministically pick 1-2 read-only tools at 0 LLM decode cost when intent is clear."""
    text = (prompt or "").strip()
    if detect_kana_or_nicola_garble(text):
        return ["ime_status"], "ime"
    for pat, tools, topic in _PREFETCH_RULES:
        if pat.search(text):
            return list(tools), topic
    if active_topic == "ime":
        return ["ime_status"], "ime"
    if active_topic == "audio":
        return ["audio_status"], "audio"
    if active_topic == "network":
        return ["network_status"], "network"
    return [], active_topic


def run_readonly_diag(
    tool_id: str,
    *,
    runner: Optional[CommandRunner] = None,
    max_chars_per_field: int = 360,
    user_prompt: str = "",
) -> dict:
    """Execute one whitelisted read-only diagnostic tool and return structured data."""
    if tool_id not in READONLY_DIAG_TOOLS:
        raise ValueError(f"Unknown or non-whitelisted diagnostic tool: {tool_id!r}")
    spec = READONLY_DIAG_TOOLS[tool_id]
    run = runner or default_command_runner
    fields: dict[str, str] = {}
    errors: list[str] = []

    for key, argv in spec.get("commands", ()):
        rc, out, err = run(list(argv), 2.0)
        if rc == 0:
            fields[key] = out[:max_chars_per_field]
        else:
            fields[key] = out[:max_chars_per_field] if out else ""
            errors.append(f"{key}: rc={rc} {err[:120]}".strip())

    for env_k in spec.get("env_keys", ()):
        val = os.environ.get(env_k, "")
        if val:
            fields[f"env_{env_k}"] = val[:120]

    # Normalize & annotate Anthy typing-method so 9B never misreads GSettings types/enums
    if tool_id == "ime_status":
        tm_norm = normalize_gsettings_val(fields.get("anthy_typing_method", ""))
        if tm_norm:
            fields["anthy_typing_method"] = tm_norm
            if tm_norm in _ANTHY_METHOD_LABELS:
                fields["anthy_typing_method_label"] = _ANTHY_METHOD_LABELS[tm_norm]
        if not fields.get("ibus_engine") and any("IBUS_IS_BUS" in e for e in errors):
            fields["ibus_engine"] = "unavailable_from_current_tty"
            errors = [e for e in errors if "IBUS_IS_BUS" not in e]
        garble = detect_kana_or_nicola_garble(user_prompt)
        if garble:
            fields["garble_hint"] = garble

    return {
        "tool_id": tool_id,
        "topic": spec.get("topic", "system"),
        "fields": fields,
        "errors": errors,
    }


def format_diag_for_prompt(diag_results: list[dict], max_chars: int = 900) -> str:
    """Compact diagnostic results into a short, deterministic block for 9B Phase 2."""
    lines: list[str] = []
    for d in diag_results:
        lines.append(f"[{d['tool_id']}]")
        for k, v in d.get("fields", {}).items():
            val = (v or "(empty)").replace("\n", " | ")
            lines.append(f"  {k}: {val[:220]}")
        if d.get("errors"):
            lines.append(f"  errors: {'; '.join(d['errors'][:2])}")
    return "\n".join(lines)[:max_chars]


def summarize_diag_one_line(diag_results: list[dict]) -> str:
    """One-line summary stored in ConversationMemory (keeps history compact)."""
    parts: list[str] = []
    for d in diag_results:
        tid = d.get("tool_id", "")
        fields = d.get("fields", {})
        if tid == "ime_status":
            tm = fields.get("anthy_typing_method", "?")
            lbl = fields.get("anthy_typing_method_label", "")
            eng = fields.get("ibus_engine", "?")
            parts.append(f"ime:engine={eng},typing_method={tm}({lbl})")
        elif tid == "audio_status":
            vol = fields.get("default_sink_vol", "?")
            parts.append(f"audio:{vol[:60]}")
        else:
            first_kv = next(iter(fields.items()), ("status", "ok"))
            parts.append(f"{tid}:{first_kv[0]}={str(first_kv[1])[:40]}")
    return "; ".join(parts)


# ------------------------------------ Pre-Audited Confirmed Fix Catalog (Human Desktop)

FIX_CATALOG: dict[str, dict] = {
    "anthy_romaji": {
        "title": "IBus-Anthy の入力方式をローマ字入力 (0) に変更",
        "argv": ["gsettings", "set", "org.freedesktop.ibus.engine.anthy.common", "typing-method", "0"],
        "impact": "Anthy の打鍵方式がローマ字(0)になり即座に反映されます（作業中アプリは閉じません）。",
        "rollback_tpl": "gsettings set org.freedesktop.ibus.engine.anthy.common typing-method {prev}",
        "prev_diag_field": ("ime_status", "anthy_typing_method", "2"),
        "verify_argv": ["gsettings", "get", "org.freedesktop.ibus.engine.anthy.common", "typing-method"],
        "expected": "0",
        "normalize_verify": True,
    },
    "anthy_kana": {
        "title": "IBus-Anthy の入力方式をかな入力 (1) に変更",
        "argv": ["gsettings", "set", "org.freedesktop.ibus.engine.anthy.common", "typing-method", "1"],
        "impact": "Anthy の打鍵方式がJISかな入力(1)に切り替わります。",
        "rollback_tpl": "gsettings set org.freedesktop.ibus.engine.anthy.common typing-method {prev}",
        "prev_diag_field": ("ime_status", "anthy_typing_method", "0"),
        "verify_argv": ["gsettings", "get", "org.freedesktop.ibus.engine.anthy.common", "typing-method"],
        "expected": "1",
        "normalize_verify": True,
    },
    "anthy_nicola": {
        "title": "IBus-Anthy の入力方式を親指シフト/NICOLA (2) に変更",
        "argv": ["gsettings", "set", "org.freedesktop.ibus.engine.anthy.common", "typing-method", "2"],
        "impact": "Anthy の打鍵方式が親指シフト/NICOLA(2)に切り替わります。",
        "rollback_tpl": "gsettings set org.freedesktop.ibus.engine.anthy.common typing-method {prev}",
        "prev_diag_field": ("ime_status", "anthy_typing_method", "0"),
        "verify_argv": ["gsettings", "get", "org.freedesktop.ibus.engine.anthy.common", "typing-method"],
        "expected": "2",
        "normalize_verify": True,
    },
    "gnome_input_sources_jp_anthy": {
        "title": "GNOME 入力ソースを標準の日本語(JP) + IBus-Anthy に復元",
        "argv": [
            "gsettings", "set", "org.gnome.desktop.input-sources", "sources",
            "[('xkb', 'jp'), ('ibus', 'anthy')]",
        ],
        "impact": "GNOME の入力ソース一覧が [('xkb', 'jp'), ('ibus', 'anthy')] に設定されます。",
        "rollback_tpl": "gsettings set org.gnome.desktop.input-sources sources \"{prev}\"",
        "prev_diag_field": ("ime_status", "sources", "[('xkb', 'jp'), ('ibus', 'anthy')]"),
        "verify_argv": ["gsettings", "get", "org.gnome.desktop.input-sources", "sources"],
        "expected": "[('xkb', 'jp'), ('ibus', 'anthy')]",
    },
    "ibus_engine_anthy": {
        "title": "現在の IBus 入力エンジンを anthy に切り替え",
        "argv": ["ibus", "engine", "anthy"],
        "impact": "現在のアクティブ入力エンジンが anthy に切り替わります。",
        "rollback_tpl": "ibus engine {prev}",
        "prev_diag_field": ("ime_status", "ibus_engine", "xkb:jp::jpn"),
        "verify_argv": ["ibus", "engine"],
        "expected": "anthy",
    },
    "ibus_restart": {
        "title": "IBus デーモンを再起動して入力設定を再読込",
        "argv": ["ibus", "restart"],
        "impact": "日本語入力が一瞬（1秒未満）途切れたあと再初期化されます。",
        "rollback_tpl": "再起動のみで設定値自体は変更されません。",
        "prev_diag_field": None,
        "verify_argv": ["ibus", "engine"],
        "expected_nonempty": True,
    },
    "audio_unmute_default": {
        "title": "既定オーディオ出力のミュートを解除",
        "argv": ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"],
        "impact": "既定スピーカー/ヘッドホンのミュートが解除されます。",
        "rollback_tpl": "wpctl set-mute @DEFAULT_AUDIO_SINK@ 1",
        "prev_diag_field": None,
        "verify_argv": ["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"],
        "expected_not_contains": "MUTED",
    },
    "audio_volume_50": {
        "title": "既定オーディオ出力の音量を 50% に設定",
        "argv": ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "0.50"],
        "impact": "既定出力の音量が 50% に変更されます。",
        "rollback_tpl": "wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.30",
        "prev_diag_field": None,
        "verify_argv": ["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"],
        "expected_contains": "0.50",
    },
    "wifi_on": {
        "title": "Wi-Fi 無線を有効化",
        "argv": ["nmcli", "radio", "wifi", "on"],
        "impact": "Wi-Fi 無線が有効になり、保存済み SSID へ自動再接続を試みます。",
        "rollback_tpl": "nmcli radio wifi off",
        "prev_diag_field": None,
        "verify_argv": ["nmcli", "radio", "wifi"],
        "expected": "enabled",
    },
}

FIX_GRAMMAR_IDS: tuple[str, ...] = tuple(FIX_CATALOG.keys()) + ("none",)


def build_pending_fix(fix_id: str, diag_results: list[dict]) -> Optional[dict]:
    """Resolve a whitelisted fix_id into a human-confirmable PendingFix payload."""
    if not fix_id or fix_id == "none" or fix_id not in FIX_CATALOG:
        return None
    spec = FIX_CATALOG[fix_id]
    prev_val = ""
    prev_ref = spec.get("prev_diag_field")
    if prev_ref:
        tid, field_k, default_prev = prev_ref
        prev_val = default_prev
        for d in diag_results:
            if d.get("tool_id") == tid and d.get("fields", {}).get(field_k):
                prev_val = str(d["fields"][field_k]).strip()
                break
    rollback = (
        spec["rollback_tpl"].format(prev=prev_val)
        if "{prev}" in spec["rollback_tpl"]
        else spec["rollback_tpl"]
    )
    return {
        "fix_id": fix_id,
        "title": spec["title"],
        "argv": list(spec["argv"]),
        "command_str": " ".join(shlex.quote(a) for a in spec["argv"]),
        "impact": spec["impact"],
        "rollback": rollback,
        "executed": False,
        "verified": False,
    }


def apply_and_verify_fix(
    pending_fix: dict,
    *,
    runner: Optional[CommandRunner] = None,
) -> dict:
    """Execute a human-approved whitelisted fix and deterministically verify the result."""
    fix_id = str((pending_fix or {}).get("fix_id") or "")
    if fix_id not in FIX_CATALOG:
        return {
            "ok": False,
            "verified": False,
            "fix_id": fix_id,
            "error": f"untrusted_fix_id:{fix_id}",
        }
    spec = FIX_CATALOG[fix_id]
    run = runner or default_command_runner

    rc, out, err = run(list(spec["argv"]), 5.0)
    if rc != 0:
        return {
            "ok": False,
            "verified": False,
            "fix_id": fix_id,
            "returncode": rc,
            "stdout": out,
            "stderr": err,
            "error": f"apply_failed:rc={rc}",
        }

    v_rc, v_out, v_err = run(list(spec["verify_argv"]), 3.0)
    v_cmp = normalize_gsettings_val(v_out) if spec.get("normalize_verify") else v_out.strip()
    verified = False
    if v_rc == 0:
        if "expected" in spec:
            verified = v_cmp == str(spec["expected"])
        elif spec.get("expected_nonempty"):
            verified = bool(v_cmp)
        elif "expected_not_contains" in spec:
            verified = spec["expected_not_contains"] not in v_out
        elif "expected_contains" in spec:
            verified = spec["expected_contains"] in v_out

    return {
        "ok": verified,
        "verified": verified,
        "fix_id": fix_id,
        "verify_output": v_cmp,
        "error": "" if verified else f"verify_mismatch:rc={v_rc},out={v_out!r},err={v_err!r}",
    }


# -------------------------------------------- GBNF Grammars (Closed Enum JSON)

_STRING_RULE = (
    r'string ::= "\"" ([^"\\\n] | "\\" (["\\/bfnrt] | '
    r'"u" [0-9a-fA-F] [0-9a-fA-F] [0-9a-fA-F] [0-9a-fA-F]))* "\""'
)


def _gbnf_json_str_lit(text: str) -> str:
    """Return a GBNF rule literal matching the JSON-quoted string ``"text"``."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"\\"{escaped}\\""'


def os_diag_grammar(tool_ids: tuple[str, ...] = READONLY_DIAG_TOOL_IDS) -> str:
    """GBNF constraining 9B to choose 1-2 whitelisted read-only diagnostic tools."""
    tool_alts = " | ".join(_gbnf_json_str_lit(t) for t in tool_ids)
    return "\n".join([
        r'root ::= "{" ws "\"tools\"" ws ":" ws tool-list ws "," ws "\"reason\"" ws ":" ws string ws "}"',
        r'tool-list ::= "[" ws tool-id (ws "," ws tool-id)? ws "]"',
        f"tool-id ::= {tool_alts}",
        r'ws ::= [ \t\n]*',
        _STRING_RULE,
    ]) + "\n"


def os_fix_grammar(fix_ids: tuple[str, ...] = FIX_GRAMMAR_IDS) -> str:
    """GBNF constraining 9B to emit diagnosis + closed-enum fix_id + concise summary."""
    fix_alts = " | ".join(_gbnf_json_str_lit(f) for f in fix_ids)
    return "\n".join([
        r'root ::= "{" ws "\"diagnosis\"" ws ":" ws string ws "," ws '
        r'"\"fix_id\"" ws ":" ws fix-id ws "," ws '
        r'"\"summary\"" ws ":" ws string ws "}"',
        f"fix-id ::= {fix_alts}",
        r'ws ::= [ \t\n]*',
        _STRING_RULE,
    ]) + "\n"
