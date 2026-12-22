"""Local gschema + .po parsing: entry / negative map (set AU).

Setup-time only, fully local: an app's installed
``*.gschema.xml`` names every boolean setting with an English
summary, and its ``.po`` (or compiled ``.mo``) translation
gives the localized row label the AT-SPI tree will actually
show.  Parsing both at setup time builds, per schema, an
*entry map* (key -> candidate row labels, en + localized)
and a *negative map* (keys with no summary / lockdown-style
keys that have no preferences row, plus pages an entry is
known not to live on).  The pack carries this as
``dialog_pages`` data; runtime page exploration ranks
unvisited dialog pages by entry overlap and skips pages
whose negative list names the target, instead of walking
pages in tree order (set AT: target rows sat on other
pages and were never reached within the step budget).

No network, no code execution: XML via ElementTree, .po via
a small literal parser, .mo via gettext.GNUTranslations.
"""
from __future__ import annotations

import ast
import gettext
import io
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

_NEGATIVE_KEY = re.compile(
    r"^(disable|no-|hide|lockdown)|lockdown", re.I)
# Set AY: state/internal keys also have no preferences row
# (window state, first-run/setup flags, sync-initial flags,
# migration markers, webapp/state schemas).  Fresh-key pool
# measurement showed the disable/no-summary heuristic alone
# misses exactly these.
# Set BV: bare maximized/fullscreen (Clocks state.window
# maximized was missed in BU: negative_rows 0) and any
# *-maximized/*-fullscreen window-state key; state schemas
# may nest (org.gnome.clocks.state.window), so the state
# segment need not be last.
_NEGATIVE_STATE_KEY = re.compile(
    r"^(maximized|fullscreen|is-fullscreen|.*-maximized|"
    r".*-fullscreen|first-run|did-initial-setup|"
    r"migrated-.*|.*-initial|.*-first-time)$")
_NEGATIVE_SCHEMA = re.compile(
    r"\.(state|window-state|webapp)(\.|$)", re.I)
# Set CG GUI-less classification: CA-CF fresh keys mostly
# had no GUI row, but only disable/no-summary/state keys
# were classified negative, so pack exploration burned
# steps on keys no dialog contains.  Schema families with
# no preferences surface in the owning app: compositor
# (mutter), shell switchers, housekeeping reminders,
# Tracker indexing, login-screen (GDM, not Settings),
# GTK debug/inspector.  Deprecated keys likewise.
_GUI_LESS_SCHEMA = re.compile(
    r"^(org\.gnome\.mutter(\.|$)"
    r"|org\.gnome\.shell\.(app|window)-switcher$"
    r"|org\.gnome\.settings-daemon\.plugins\.housekeeping$"
    r"|org\.freedesktop\.Tracker3\."
    r"|org\.gnome\.login-screen$"
    r"|org\.gtk(\.gtk4)?\.(Settings\.Debug|Inspector(\.|$)))",
    re.I)
_GUI_LESS_KEY = {
    ("org.gnome.desktop.screensaver", "logout-enabled"),
    ("org.gnome.desktop.screensaver", "restart-enabled"),
}
_TOKEN = re.compile(r"[a-z0-9]+")


def tokens(text):
    return set(_TOKEN.findall((text or "").casefold()))


@dataclass(frozen=True)
class SchemaEntry:
    schema: str
    key: str
    type: str = "b"
    summary: str = ""
    description: str = ""
    gettext_domain: str = ""
    # Set BV relocatable schemas: ``path`` is the fixed
    # dconf path from the XML (absent = relocatable, plain
    # ``gsettings set <id>`` fails); ``instance_path`` is
    # the verified instance path for a relocatable schema,
    # supplied/discovered at setup-probe time.  Runtime
    # addressing is ``<id>:<instance_path>``.
    path: str = ""
    instance_path: str = ""

    @property
    def relocatable(self):
        return not self.path

    @property
    def addressed_schema(self):
        if self.instance_path:
            return f"{self.schema}:{self.instance_path}"
        return self.schema

    @property
    def negative(self):
        """No preferences row expected: lockdown/disable-*
        keys and keys without a summary are typically hidden
        or policy-only (negative map)."""
        return (not self.summary.strip()
                or bool(_NEGATIVE_KEY.search(self.key))
                or "lockdown" in self.schema
                or bool(_NEGATIVE_STATE_KEY.match(self.key))
                or bool(_NEGATIVE_SCHEMA.search(self.schema))
                or bool(_GUI_LESS_SCHEMA.search(self.schema))
                or (self.schema, self.key) in _GUI_LESS_KEY
                or "deprecat" in (self.summary + " "
                                  + self.description).casefold())


def parse_gschema_xml(text):
    """gschema XML text -> [SchemaEntry] (all key types)."""
    root = ET.fromstring(text)
    domain = root.get("gettext-domain", "")
    out = []
    for schema in root.iter("schema"):
        sid = schema.get("id", "")
        if not sid:
            continue
        for key in schema.findall("key"):
            name = key.get("name", "")
            if not name:
                continue
            out.append(SchemaEntry(
                schema=sid, key=name,
                type=key.get("type", ""),
                summary=" ".join(
                    (key.findtext("summary") or "").split()),
                description=" ".join(
                    (key.findtext("description") or "").split()),
                gettext_domain=domain,
                path=schema.get("path", "")))
    return out


def relocatable_candidate_path(schema):
    """Conventional instance path guess for a relocatable
    schema id (org.gnome.Epiphany.state ->
    /org/gnome/epiphany/state/).  A guess only: callers
    must verify the path exists (e.g. dconf list) before
    recording it in a pack -- an unverified path would
    silently write a dead dconf subtree (set BV)."""
    parts = [p.lower() for p in str(schema).split(".") if p]
    if len(parts) < 2:
        return ""
    return "/" + "/".join(parts) + "/"


def parse_po(text):
    """Minimal .po parser: msgid -> msgstr (first plural).

    Handles msgctxt (kept as ``ctxt\\x04msgid``), multiline
    string continuations and C escapes via ast.literal_eval
    on each quoted fragment.  Untranslated (empty msgstr)
    entries are dropped.
    """
    out = {}
    ctxt = msgid = msgstr = None
    state = None

    def flush():
        if msgid and msgstr:
            k = f"{ctxt}\x04{msgid}" if ctxt else msgid
            out[k] = msgstr

    def unquote(line):
        m = re.search(r'"(.*)"\s*$', line)
        if not m:
            return ""
        try:
            return ast.literal_eval('"' + m.group(1) + '"')
        except (ValueError, SyntaxError):
            return m.group(1)

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("msgctxt "):
            flush()
            ctxt, msgid, msgstr, state = unquote(line), None, None, "ctxt"
        elif line.startswith("msgid_plural "):
            state = "plural"
        elif line.startswith("msgid "):
            if state != "ctxt":
                flush()
                ctxt = None
            msgid, msgstr, state = unquote(line), None, "id"
        elif line.startswith("msgstr["):
            if msgstr is None:
                msgstr = unquote(line)
            state = "str_plural"
        elif line.startswith("msgstr "):
            msgstr, state = unquote(line), "str"
        elif line.startswith('"'):
            frag = unquote(line)
            if state == "ctxt":
                ctxt = (ctxt or "") + frag
            elif state == "id":
                msgid = (msgid or "") + frag
            elif state == "str":
                msgstr = (msgstr or "") + frag
    flush()
    return out


def parse_mo(data):
    """Compiled .mo bytes -> {msgid: msgstr} (po fallback for
    installed locales, which ship .mo not .po)."""
    try:
        tr = gettext.GNUTranslations(io.BytesIO(data))
    except Exception:
        return {}
    out = {}
    for k, v in getattr(tr, "_catalog", {}).items():
        if isinstance(k, str) and k and isinstance(v, str) and v:
            out[k] = v
    return out


_QUOTED = re.compile(r"[\u201c\"\u300c]([^\u201d\"\u300d]{1,60})[\u201d\"\u300d]")


def entry_labels(entry, translations=()):
    """Candidate AT-SPI row labels for one key: summary,
    localized summary, quoted names inside the summary
    (set AX: proctree col-N summaries read
    'Show process Started column on startup' while the
    dialog row itself is just the quoted column name,
    localized ja label via the .mo), and key words.
    Deduped, bounded.  Set BH multilingual .mo: tables may
    carry several locales (ja/ko/zh_CN/...); localized
    labels come first so the bound cannot cut the language
    the dialog actually shows, en summary forms after."""
    labels = []
    localized = []

    def add(cand):
        if cand and cand not in labels:
            labels.append(cand)

    def add_local(cand):
        if cand and cand not in localized:
            localized.append(cand)

    add(entry.summary)
    add((entry.summary or "").rstrip("."))
    # Row labels often drop the summary's leading verb
    # ("Enable adblock" summary vs a shorter row, "Show
    # Line Numbers" vs "Line Numbers" in some dialogs).
    m = re.match(r"(?i)(?:enable|disable|show|hide|allow|"
                 r"use)\s+(.+)$", (entry.summary or "").rstrip("."))
    if m:
        add(m.group(1))
        add(m.group(1)[:1].upper() + m.group(1)[1:])
    quoted = _QUOTED.findall(entry.summary or "") + \
        _QUOTED.findall(entry.description or "")
    for q in quoted:
        add(q.strip())
    # Set BD ja .mo summary coverage (BC Anthy): the
    # installed .mo msgid for a gschema summary often
    # differs only by trailing period / whitespace /
    # mnemonic underscore from the XML summary, so exact
    # lookup missed and pack rows carried en labels only
    # while the dialog rows are ja.  Normalized lookup
    # (casefold, collapse space, strip trailing .。 and
    # mnemonic _) over summary, verb-stripped summary,
    # description and quoted names.
    def _norm(x):
        x = re.sub(r"\s+", " ", (x or "")).strip().casefold()
        return x.rstrip(".。").replace("(_", "(").replace("_", "")
    verb_stripped = m.group(1) if m else ""
    for table in translations:
        norm_table = {}
        for k, v in table.items():
            norm_table.setdefault(_norm(k), v)
            # msgctxt keys: ctxt\x04msgid
            if "\x04" in k:
                norm_table.setdefault(
                    _norm(k.split("\x04", 1)[1]), v)
        for src in (entry.summary, verb_stripped,
                    entry.description):
            if not src:
                continue
            hit = table.get(src) or norm_table.get(_norm(src))
            # Description translations are paragraphs, not
            # row labels (typing-booster emojipredictions:
            # 200+ chars); as containment candidates they
            # would match any short row label inside them.
            # Set BQ: description translations are tooltip
            # sentences (labelbusy ja description led the
            # row labels); a row label is short and does
            # not end in a sentence period.
            if hit and len(hit) <= 100 and not (
                    src == entry.description and (
                        len(hit) > 60
                        or hit.rstrip().endswith(("。", ".")))):
                add_local(hit)
                add_local(hit.rstrip(".。"))
                mm = re.match(
                    r"(?i)(?:enable|disable|show|hide|allow|"
                    r"use)\s+(.+)$", hit.rstrip(".。"))
                if mm:
                    add_local(mm.group(1))
                for q in _QUOTED.findall(hit):
                    add_local(q.strip())
        for q in quoted:
            hit = table.get(q.strip()) or \
                norm_table.get(_norm(q))
            if hit:
                add_local(hit)
    add(entry.key.replace("-", " "))
    out = []
    for cand in localized + labels:
        if cand not in out:
            out.append(cand)
    return tuple(out[:16])


def infer_domains(entries, schema_files=()):
    """Candidate gettext domains for a schema file (set BH).

    IBus engine gschema files carry no gettext-domain
    attribute at all (anthy/chewing/hangul/libpinyin/
    typing-booster on dynabook), so domain-only .mo
    discovery loaded nothing and pack rows stayed en-only
    while the Anthy dialog rows are ja.  The domain is
    still recoverable from the schema id / file name:
    org.freedesktop.ibus.engine.anthy -> ibus-anthy,
    org.freedesktop.IBus.Chewing -> ibus-chewing,
    com.github.libpinyin.ibus-libpinyin -> ibus-libpinyin.
    Candidates are existence-checked by the caller against
    the locale tree, so over-generation is harmless.
    Declared domains come first.
    """
    out = []

    def add(cand):
        cand = (cand or "").strip().lower()
        if cand and cand not in out:
            out.append(cand)

    for e in entries:
        add(e.gettext_domain)
    names = [e.schema for e in entries]
    for path in schema_files:
        base = str(path).replace("\\", "/").rsplit("/", 1)[-1]
        for suffix in (".gschema.xml", ".xml"):
            if base.endswith(suffix):
                base = base[:-len(suffix)]
        names.append(base)
    for name in names:
        parts = [p.lower() for p in str(name).split(".") if p]
        if not parts:
            continue
        add(parts[-1])
        if len(parts) >= 2:
            add(f"{parts[-2]}-{parts[-1]}")
        if len(parts) >= 3:
            add(f"{parts[-3]}-{parts[-1]}")
        add(f"ibus-{parts[-1]}")
        if len(parts) >= 2:
            # Set BO: org.freedesktop.ibus.general/panel --
            # the IBus core domain is versioned (ibus10.mo
            # on dynabook), so neither "general" nor
            # "ibus-general" exists and rows stayed en-only
            # while the IBus Setup dialog rows are ja.
            # Bare parent + versioned parent are
            # existence-checked by the caller.
            add(parts[-2])
            add(f"{parts[-2]}10")
    return tuple(out)


_SOURCE_LABEL = re.compile(
    r"""_\(\s*["']([^"']{1,80})["']\s*\)""")
_SOURCE_KEY = re.compile(
    r"""["']([A-Za-z0-9][A-Za-z0-9_-]*)["']""")
_SOURCE_LABEL_ARG = re.compile(
    r"(?:label\s*=|(?:CheckButton|RadioButton|Switch|"
    r"ToggleButton)\()\s*$")


def parse_source_labels(text, keys):
    """Installed setup source -> {key: [en UI labels]} (BH).

    Some dialogs bind a gsettings key to a row label only
    in code (Anthy menu-label table: ['show-dict-config',
    prefs.get_value(...), _("Dictionary - Anthy")]) -- the
    gschema summary ("Show Dictionary Configuration")
    never matches the UI msgid in any locale, so summary
    translation cannot recover the row label.  The
    installed source is setup material like gschema/.mo:
    a quoted key near a translatable label literal is the
    binding.  Only keys the caller names (bool keys from
    the schema) are returned, labels bounded and deduped;
    no code is executed.

    Set BQ (Typing Booster): the binding order is the
    other way -- Gtk.CheckButton(label=_('Add a space
    when committing by mouse click')), then
    set_tooltip_text(_('long tooltip...')), then
    set_active(settings_dict['addspaceoncommit']) -- and
    TB keys carry no hyphens, so the old hyphen-key +
    preceding-window scan found nothing and pack rows
    kept en summaries / ja tooltip descriptions while
    the dialog rows are short ja labels.  A label=
    literal therefore binds to the first known key
    *following* it (the preceding key belongs to the
    previous widget), tooltip literals never bind, and
    any quoted exact known key counts, hyphen or not.
    Generic literals keep the preceding-key binding
    (Anthy table shape).
    """
    want = set(keys)
    text = text or ""
    out = {}
    for m in _SOURCE_LABEL.finditer(text):
        before = text[max(0, m.start() - 80):m.start()]
        if "tooltip" in before.casefold():
            continue
        label = " ".join(m.group(1).split()).strip("_")
        if not label:
            continue
        is_label_arg = bool(_SOURCE_LABEL_ARG.search(before))
        key = None
        if is_label_arg:
            window = text[m.end():m.end() + 900]
            for km in _SOURCE_KEY.finditer(window):
                if km.group(1) in want:
                    key = km.group(1)
                    break
        if key is None:
            window = text[max(0, m.start() - 300):m.start()]
            found = [k for k in _SOURCE_KEY.findall(window)
                     if k in want]
            if found:
                key = found[-1]  # nearest preceding key
        if key is None:
            continue
        if label not in out.setdefault(key, []):
            out[key].append(label)
    return {k: tuple(v[:4]) for k, v in out.items()}


def build_row_map(entries, translations=(), bool_only=True):
    """-> {schema: {key_words: labels}} for non-negative
    bool keys (set AX dialog target-row identification:
    the flat entry list loses which label belongs to which
    key, so 'col 16 visible' could not be tied to the
    waiting-channel row).  Key words are the task-facing
    form ('col 16 visible'); labels are candidate row
    labels from entry_labels."""
    out = {}
    for e in entries:
        if bool_only and e.type != "b":
            continue
        if e.negative:
            continue
        out.setdefault(e.schema, {})[
            e.key.replace("-", " ")] = entry_labels(
                e, translations)
    return out


def build_negative_map(entries, bool_only=True,
                       addressed_only=False):
    """-> {schema: {key_words: key}} for negative bool keys
    (set AY: keys the negative map says have no preferences
    row -- lockdown/disable/no-summary.  Runtime consumption
    is the native app-setting driver, labelled native, not
    futile dialog exploration.  Key words are the task-facing
    form; the value is the exact gsettings key name.)"""
    out = {}
    for e in entries:
        if bool_only and e.type != "b":
            continue
        if not e.negative:
            continue
        # Set CG: a relocatable schema with no verified
        # instance path cannot be addressed by gsettings
        # at all (CF tablet/touchscreen); recording it as
        # a closable negative row would fire a native set
        # that silently writes nothing / errors.
        if addressed_only and e.relocatable \
                and not e.instance_path:
            continue
        out.setdefault(e.addressed_schema, {})[
            e.key.replace("-", " ")] = e.key
    return out


def build_entry_map(entries, translations=(), bool_only=True):
    """-> {schema: {"entries": {key: labels}, "negative":
    (keys with no row expected)}}"""
    out = {}
    for e in entries:
        if bool_only and e.type != "b":
            continue
        slot = out.setdefault(
            e.schema, {"entries": {}, "negative": []})
        if e.negative:
            slot["negative"].append(e.key)
        else:
            slot["entries"][e.key] = entry_labels(
                e, translations)
    for slot in out.values():
        slot["negative"] = tuple(sorted(set(slot["negative"])))
    return out


_RANK_STOP = {
    "turn", "on", "off", "the", "in", "preferences",
    "settings", "enable", "disable", "enabled", "use",
    "using", "show", "hide", "terminal", "web"}


def page_rank(task, page_label, entries, negatives):
    """Rank one dialog page for a task.

    Entry labels score by token coverage (all specific
    tokens in the task beats a shared generic token), +2
    if the page label itself matches, and a negative only
    sinks the page when its full specific-token set is in
    the task.  Set BA: any-token negative matching gave
    -100 per other-schema label sharing 'use'/'scroll'/
    'custom', so the profile page ranked -94..-388 for
    its own rows and prefs-explore pressed the search
    toggle instead.  Deterministic, label-only.
    """
    task_tok = tokens(task) - _RANK_STOP
    if not task_tok:
        return 0
    score = 0
    if tokens(page_label) & task_tok:
        score += 2
    for label in entries:
        lt = tokens(label) - _RANK_STOP
        if lt and lt <= task_tok:
            score += 3
        elif lt & task_tok:
            score += 1
    for label in negatives:
        lt = tokens(label) - _RANK_STOP
        if lt and lt <= task_tok:
            score -= 100
    return score
