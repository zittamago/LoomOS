# Real-app Tier 2: heterogeneous toolkits (2026-12-17)

Tier1 (GNOME/GTK4) saturated 14/14 rule/native-only. Tier2
measures other toolkits' AT-SPI quirks on dynabook.

Apps present: LibreOffice (VCL), Firefox (Gecko), Vivaldi
(Chromium). Absent: chromium/google-chrome, KeePassXC, VS Code,
Thunderbird (checked 2026-12-17).

Tasks (`eval/tier2_tasks.py`, runner `eval/run_tier2.py` reusing
run_tier1 machinery): writer write/replace+save, calc CSV
edit+save, Firefox/Vivaldi local form -> download artifact,
Firefox/Vivaldi bookmark -> profile bookmark store. Deterministic
reset (fresh profile/test dir), backend scoring only.

## Setup findings (setup-pack material)

- `toolkit-accessibility` was **false**: LibreOffice did not
  register on the AT-SPI bus at all (GNOME/GTK4 apps still did).
  Setup must set
  `gsettings set org.gnome.desktop.interface toolkit-accessibility true`.
- LibreOffice needs `SAL_USE_VCLPLUGIN=gtk3` + `--norestore`
  (document-recovery dialog otherwise).
- Firefox needs profile `user.js`:
  `accessibility.force_disabled=-1`, aboutwelcome off,
  homepage-override ignore (privacy/welcome tab otherwise adds
  ~1.5k tokens).
- Vivaldi/Chromium needs `ACCESSIBILITY_ENABLED=1` +
  `--enable-accessibility --force-renderer-accessibility
  --ozone-platform=wayland` (X11 ozone fails display auth from
  ssh launch; without the env it never registers AT-SPI).
- Cold start >2s: runner polls probe up to 25s for target label
  in pruned lines (generic labels like "Writer" false-match the
  GNOME app grid, so probe labels must be document-specific).

## Pruning finding

LibreOffice closed menus: hundreds of menu items report VISIBLE
but not SHOWING (~1650 raw nodes, ~2.3k tokens). `aios/atspi.py`
now requires SHOWING for menu-item roles; Writer snapshot
105 kept / ~596 tokens, Firefox 48 / ~337, Vivaldi 95 / ~330,
Calc CSV import dialog 50 / ~369.

## Results

See MORNING-REPORT-20261217.md Tier2 section.

## Activation/download/bookmark round (2026-12-17)

- Screensaver active = no ACTIVE/FOCUSED window, synthetic
  typing inserts nothing. Runner wakes session via
  ScreenSaver.SetActive(false) + toolkit-accessibility.
- AT-SPI synth keyboard and uinput are Wayland no-ops here;
  Mutter RemoteDesktop keysym chords work (ctrl+d/a/c).
  Letter insertion unverified. See MORNING-REPORT.
- Calc Text Import registers at 44.5s cold / 26.1s warm;
  launch wait 90s + kill/relaunch halfway.
- Vivaldi download-confirm dialog （保存） rule added;
  Firefox places.sqlite collect copies db+wal (locked).
- Rerun: 3/7 (firefox form/bookmark, vivaldi bookmark).
