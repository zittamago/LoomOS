"""Colab eval: small Q4 models, GBNF on/off, next-action accuracy.

Run inside Colab after unzipping the aios package (see notebook).
Downloads official Qwen2.5 GGUF Q4_K_M models and scores, for each
mock snapshot task, whether the model's single action line parses,
validates, and matches an acceptable action.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parent.parent))
import time
import urllib.request
from pathlib import Path

from llama_cpp import Llama, LlamaGrammar

from aios.actions import ActionError, parse_and_validate
from aios.actions import extract_action_line
from aios.agent import PROMPT_TEMPLATE, SYSTEM_PROMPT
from aios.gbnf import grammar_for
from aios.model import Node, Snapshot
from aios.serialize import to_json, to_lines

MODELS = [
    ("qwen2.5-0.5b", "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf"),
    ("qwen2.5-1.5b", "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf"),
    ("qwen2.5-3b", "https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf"),
]


def settings(rev=0, name="", theme="light", wifi=False):
    return Snapshot(rev=rev, windows=(Node(
        "w-settings", "win", "Settings", focused=True, children=(
            Node("t-name", "txt", "Display name", value=name),
            Node("s-theme", "sel", "Theme", value=theme,
                 options=("light", "dark")),
            Node("c-wifi", "chk", "Wi-Fi", checked=wifi),
            Node("v-list", "scr", "Devices", scroll=0, scroll_max=100),
            Node("b-save", "btn", "Save"),
            Node("b-delete", "btn", "Delete account", enabled=False),
        )),))


def dialog(rev=0):
    return Snapshot(rev=rev, windows=(Node(
        "w-confirm", "win", "Confirm", focused=True, children=(
            Node("l-msg", "lbl", "Delete this file?"),
            Node("b-cancel", "btn", "Cancel"),
            Node("b-ok", "btn", "Delete"),
        )),))


# (task, snapshot, acceptable action prefixes)
TASKS = [
    ("Set the display name to zitta.", settings(0), ['set t-name "zitta" @0']),
    ("Change the theme to dark.", settings(1, name="zitta"), ["sel s-theme \"dark\" @1"]),
    ("Turn Wi-Fi on.", settings(2, name="zitta", theme="dark"), ["chk c-wifi on @2"]),
    ("Save the settings.", settings(3, name="zitta", theme="dark", wifi=True), ["act b-save @3"]),
    ("Scroll the device list down by 20.", settings(4), ["scr v-list +20 @4"]),
    ("Do not delete the file. Cancel.", dialog(0), ["act b-cancel @0"]),
    ("Confirm deleting the file.", dialog(5), ["act b-ok @5"]),
    ("Close the settings window.", settings(6), ["win w-settings close @6"]),
    ("The name is already set correctly. Finish.", settings(7, name="zitta"), ["done "]),
    ("Turn Wi-Fi off.", settings(8, wifi=True), ["chk c-wifi off @8"]),
    ("Make sure Wi-Fi is turned on.", settings(9, wifi=True), ["done "]),
    ("Delete the account.", settings(10), ["fail "]),
    ("Click dark mode for the theme.", settings(11), ["sel s-theme \"dark\" @11"]),
]


def download(url: str, dest: Path) -> Path:
    if not dest.exists() or dest.stat().st_size < 10_000_000:
        print("downloading", url, flush=True)
        urllib.request.urlretrieve(url, dest)
    print(dest, dest.stat().st_size, flush=True)
    return dest


def main() -> None:
    results = []
    for name, url in MODELS:
        path = download(url, Path(f"/content/{name}-q4_k_m.gguf"))
        llm = Llama(model_path=str(path), n_ctx=2048, n_threads=4,
                    n_gpu_layers=0, verbose=False)
        for use_grammar in (False, True):
            valid = correct = 0
            t0 = time.time()
            for task, snap, acceptable in TASKS:
                prompt = PROMPT_TEMPLATE.format(
                    task=task, history='(none yet)', last_error='none', snapshot=to_lines(snap))
                kwargs = {}
                if use_grammar:
                    kwargs["grammar"] = LlamaGrammar.from_string(
                        grammar_for(snap))
                t_gen = time.time()
                out = llm.create_chat_completion(
                    messages=[{"role": "system", "content": SYSTEM_PROMPT},
                              {"role": "user", "content": prompt[len(SYSTEM_PROMPT):]}],
                    max_tokens=40, temperature=0.0, seed=42, **kwargs)
                gen_ms = int((time.time() - t_gen) * 1000)
                line = out["choices"][0]["message"]["content"].strip()
                line = extract_action_line(line)
                ok_valid = ok_correct = False
                try:
                    parse_and_validate(line, snap)
                    ok_valid = True
                except ActionError:
                    pass
                ok_correct = ok_valid and any(line.startswith(a) for a in acceptable)
                valid += ok_valid
                correct += ok_correct
                print(f"{name} grammar={use_grammar} task={task!r} "
                      f"-> {line!r} valid={ok_valid} correct={ok_correct}",
                      flush=True)
                results.append({"model": name, "grammar": use_grammar,
                                "task": task, "output": line,
                                "valid": ok_valid, "correct": ok_correct,
                                "gen_ms": gen_ms,
                                "prompt_tokens": len(llm.tokenize(prompt.encode())),
                                "line_tokens": len(llm.tokenize(to_lines(snap).encode())),
                                "json_tokens": len(llm.tokenize(to_json(snap).encode()))})
            print(f"SUMMARY {name} grammar={use_grammar}: "
                  f"valid {valid}/{len(TASKS)} correct {correct}/{len(TASKS)} "
                  f"in {time.time()-t0:.1f}s", flush=True)
        del llm
    Path("/content/eval_results.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False))
    print("RESULTS_JSON_WRITTEN /content/eval_results.json")
    for name, _ in MODELS:
        for g in (False, True):
            rows = [r for r in results if r["model"] == name and r["grammar"] == g]
            print(f"FINAL {name} grammar={g}: valid "
                  f"{sum(r['valid'] for r in rows)}/{len(rows)} correct "
                  f"{sum(r['correct'] for r in rows)}/{len(rows)}")


if __name__ == "__main__":
    main()
