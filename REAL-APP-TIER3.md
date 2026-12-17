# Real-app Tier 3: holdout (frozen 2026-12-17, first run 0/12)

Gemini review 2026-12-17, priority 1: mock-32 32/32,
practical 11/12, Tier1 14/14, Tier2 3/7 were all measured on
tasks seen while improving the system.  They prove the
machinery works on known tasks; they do not prove
generalisation.  Tier3 is the unseen set that can.

## Freeze rules

- Definitions: `eval/tier3_holdout.py`, 12 tasks.
- SHA-256 freeze: `eval/tier3_holdout.sha256`
  (`da398cf29a8f7a42696157326f496b3832f95081377fe41a4618e24ec70fe4ba`).
  `tests/test_tier3_holdout.py` and `eval/preflight.py` verify
  the hash, so an accidental edit fails loudly.
- **Do not run these tasks, and do not tune against them,**
  until a deliberate first scored run is scheduled.  In
  particular: no rule/prompt/pruning/driver change motivated
  by inspecting a Tier3 task or failure before that run is
  recorded.  Wiring a runner to collect the named state keys
  (`GSETTINGS_KEYS` / `FILES` / display) is allowed -- it does
  not change what is measured.
- After the first scored run, failures may be analysed, but
  any fix they motivate must be reported as post-holdout and
  re-measured on a *new* frozen set (Tier3b), not by
  re-running Tier3 until it passes.

## Tasks (12)

GNOME Settings x3 (keys/panels Tier1 never used):
battery-percentage, clock-weekday, natural-scroll.
GNOME apps: editor delete-marker-line, files duplicate-file,
calculator 36x7.
LibreOffice: writer append-paragraph, calc stock-count-edit.
Firefox: select-country download, search-field download.
Vivaldi: checkbox download, textarea download.

Same contract as Tier1/Tier2: deterministic reset, backend
scoring only (gsettings / file contents / download artifact /
calculator display), L1-L4 attribution via target labels.
Prompts, values, and file names are new; no Tier1/Tier2 task
name is reused (test-enforced).

## Status

First scored run 2026-12-17 10:50-10:58 JST on dynabook
(3B CPU -ngl 0 -t 8, rules + native bypass + clipboard
fallback, zip 5aec747c..., definitions hash unchanged):
**0/12** (L2x1, L4x4, L3x7; rule steps only on
editor/calc/writer/calc-stock, no native successes).
Next to Tier1 14/14 and Tier2 6/7 on seen tasks, this
shows generalisation is not established.  Full table in
MORNING-REPORT-20261217.md.  Fixes motivated by these
failures are post-holdout and must be re-measured on a
new frozen Tier3b set.

## Tier3b (post-holdout re-measure)

Frozen 2026-12-17 before first run: `eval/tier3b_holdout.py`
(12 tasks, SHA-256
`232086b46d6e5f2e68262055e0b5066689aef313f029d73b52602121dfe450ac`,
`eval/tier3b_holdout.sha256`, runner `eval/run_tier3b.py`).
Same families as Tier3, new prompts/values/files/panels.
First scored run 2026-12-17 11:18-11:21 JST on dynabook
(3B CPU -ngl 0 -t 8, zip 20191932..., definitions hash
unchanged): **11/12**. Only firefox-select-language failed
(L3, form rule never fired, kept=242). Full table in
MORNING-REPORT-20261217.md. Fixes motivated by that failure
are post-Tier3b and need a Tier3c set.

## Tier3c (post-Tier3b re-measure)

Frozen 2026-12-17: `eval/tier3c_holdout.py` (12 tasks,
runner `eval/run_tier3c.py`). First run 8/12 was a
benchmark defect: literal newline inside the Blob JS string
made the browser tasks' onclick a syntax error. Definitions
corrected (`\\n` escaping + HTML-validity test) and re-frozen
SHA-256
`56cb613e3cfe831190f36f043a509106303d1f1cfa0e1350382ae94aee7389dc`.
Corrected run 2026-12-17 11:54-11:58 JST on dynabook:
**12/12**, firefox select included (decode 0). Same-code
regression: Tier1 14/14, Tier2 6/7 (vivaldi bookmark flake).
Full table/history in MORNING-REPORT-20261217.md.
