"""Web backend prototype: HTML -> the same semantic Snapshot.

User question (2026-12-16): "webもブラウザを作れば行ける?"  Answer
implemented, not just asserted: a web page is another *supplier* of the
semantic tree, next to AT-SPI (desktop).  The operator, GBNF grammar,
commit gate, checklist and subgoal verification are unchanged; only
the tree source and the action executor differ.

This module is the dependency-free stand-in: stdlib ``html.parser``
over static HTML.  Production would read Chromium's accessibility
tree via CDP (roles/labels/states already computed, shadow DOM and
iframes traversed by the browser) and execute through CDP Input/DOM;
``WebPage.refs`` + ``action_to_command`` are that seam -- each node id
maps back to a backend descriptor, and a typed Action becomes a
deterministic backend command dict.

Pruning is the real design problem on the web (pages are far bigger
than desktop windows), so it is explicit here:
- script/style/template/noscript/svg, ``hidden``, ``aria-hidden``,
  inline ``display:none``/``visibility:hidden``, ``type=hidden``: out.
- Only actionable nodes, headings, and labelled groups survive;
  generic div/span/p text does not (it is token cost with no verb).
- ``max_nodes`` caps the snapshot; truncation is reported, never
  silent (``WebPage.truncated``), so the runtime can re-snapshot a
  region instead of letting the model guess about unseen controls.
- ``<canvas>`` becomes a labelled blind spot, not an omission: the
  model must ``fail``/escalate rather than hallucinate controls.
- password inputs are ``secret`` (masked in serialization, hashed in
  fingerprints) exactly like desktop secret fields.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Optional

from .actions import Action
from .model import ID_RE, Node, Snapshot

_SKIP_TAGS = {"script", "style", "template", "noscript", "svg", "head",
              "meta", "link", "br", "hr", "img"}
_GROUP_TAGS = {"form", "nav", "main", "section", "aside", "fieldset",
               "dialog", "table"}
_TEXT_INPUTS = {"text", "search", "email", "url", "tel", "number",
                "date", "time", "password", ""}
_DESTRUCTIVE = re.compile(
    r"(delete|remove|destroy|erase|discard|move\s+to\s+trash|send\s+to\s+trash|"
    r"move\s+to\s+rubbish|empty\s+trash|\btrash\b|削除|消去|破棄|ゴミ箱)", re.IGNORECASE)
_VOID = {"input", "br", "hr", "img", "meta", "link", "source", "wbr"}
_MAX_LABEL = 80


@dataclass
class _El:
    tag: str
    attrs: dict
    children: list = field(default_factory=list)  # _El | str


class _Parser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _El("document", {})
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        el = _El(tag, dict(attrs))
        self.stack[-1].children.append(el)
        if tag not in _VOID:
            self.stack.append(el)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(_El(tag, dict(attrs)))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if data.strip():
            self.stack[-1].children.append(data)


def _text(el: _El) -> str:
    parts = []
    for child in el.children:
        if isinstance(child, str):
            parts.append(child)
        elif child.tag not in _SKIP_TAGS:
            parts.append(_text(child))
    return " ".join(" ".join(parts).split())


def _hidden(el: _El) -> bool:
    a = el.attrs
    if "hidden" in a or a.get("aria-hidden") == "true":
        return True
    style = (a.get("style") or "").replace(" ", "").lower()
    return "display:none" in style or "visibility:hidden" in style


@dataclass(frozen=True)
class WebPage:
    snapshot: Snapshot
    refs: dict          # node id -> backend descriptor (tag/id/name/href)
    truncated: bool = False
    url: str = ""


class _Builder:
    def __init__(self, max_nodes: int) -> None:
        self.max_nodes = max_nodes
        self.count = 0
        self.truncated = False
        self.used_ids: set[str] = set()
        self.refs: dict[str, dict] = {}
        self.labels: dict[str, str] = {}   # html id -> <label for> text
        self.counters: dict[str, int] = {}

    def _node_id(self, el: _El, kind: str) -> str:
        raw = (el.attrs.get("id") or "").strip()
        if raw and ID_RE.match(raw) and raw not in self.used_ids:
            nid = raw
        else:
            prefix = {"btn": "b", "lnk": "l", "txt": "t", "sel": "s",
                      "chk": "c", "lbl": "h", "grp": "g"}[kind]
            while True:
                self.counters[prefix] = self.counters.get(prefix, 0) + 1
                nid = f"{prefix}{self.counters[prefix]}"
                if nid not in self.used_ids:
                    break
        self.used_ids.add(nid)
        self.refs[nid] = {"tag": el.tag,
                          "html_id": el.attrs.get("id"),
                          "name": el.attrs.get("name"),
                          "href": el.attrs.get("href"),
                          "type": el.attrs.get("type")}
        return nid

    def _label(self, el: _El, fallback: str = "") -> str:
        a = el.attrs
        label = (a.get("aria-label") or "").strip()
        if not label and a.get("id") in self.labels:
            label = self.labels[a["id"]]
        if not label:
            label = (a.get("placeholder") or a.get("title")
                     or a.get("value") if el.tag == "input" else "") or ""
        if not label:
            label = _text(el) or fallback
        return label.strip()[:_MAX_LABEL]

    def _make(self, el: _El, kind: str, **kw) -> Optional[Node]:
        if self.count >= self.max_nodes:
            self.truncated = True
            return None
        self.count += 1
        label = kw.pop("label", None)
        if label is None:
            label = self._label(el)
        return Node(self._node_id(el, kind), kind, label,
                    enabled="disabled" not in el.attrs, **kw)

    def convert(self, el: _El) -> list[Node]:
        if el.tag in _SKIP_TAGS or _hidden(el):
            return []
        a = el.attrs
        role = (a.get("role") or "").lower()

        if el.tag == "canvas":
            node = self._make(el, "lbl",
                              label="[canvas: no semantic tree]")
            return [node] if node else []
        if el.tag == "iframe":
            node = self._make(el, "grp",
                              label=self._label(el, "[iframe]"))
            return [node] if node else []
        if el.tag in ("h1", "h2", "h3") or role == "heading":
            node = self._make(el, "lbl")
            return [node] if node and node.label else []
        if el.tag == "a" and a.get("href") is not None or role == "link":
            node = self._make(el, "lnk",
                              destructive=bool(_DESTRUCTIVE.search(
                                  self._label(el))))
            return [node] if node else []
        if el.tag == "button" or role == "button" or (
                el.tag == "input"
                and (a.get("type") or "").lower() in
                ("submit", "button", "reset", "image")):
            label = self._label(el)
            node = self._make(el, "btn", label=label,
                              destructive=bool(_DESTRUCTIVE.search(label)))
            return [node] if node else []
        if el.tag == "input":
            itype = (a.get("type") or "").lower()
            if itype == "hidden":
                return []
            if itype in ("checkbox", "radio"):
                node = self._make(el, "chk", checked="checked" in a)
                return [node] if node else []
            if itype in _TEXT_INPUTS:
                node = self._make(
                    el, "txt", value=a.get("value") or "",
                    secret=itype == "password",
                    readonly="readonly" in a)
                return [node] if node else []
            return []
        if el.tag == "textarea":
            node = self._make(el, "txt", value=_text(el),
                              readonly="readonly" in a)
            return [node] if node else []
        if el.tag == "select":
            options, value = [], None
            for child in el.children:
                if isinstance(child, _El) and child.tag == "option":
                    opt = child.attrs.get("value", _text(child))
                    options.append(opt)
                    if "selected" in child.attrs:
                        value = opt
            if value is None and options:
                value = options[0]
            node = self._make(el, "sel", value=value,
                              options=tuple(options))
            return [node] if node else []

        children: list[Node] = []
        for child in el.children:
            if isinstance(child, _El):
                children.extend(self.convert(child))
        if not children:
            return []
        if el.tag in _GROUP_TAGS or role in ("dialog", "navigation",
                                             "main", "form"):
            label = (a.get("aria-label") or "").strip()
            if not label and el.tag == "fieldset":
                for child in el.children:
                    if isinstance(child, _El) and child.tag == "legend":
                        label = _text(child)
            if label or el.tag == "form":
                node = self._make(el, "grp", label=label[:_MAX_LABEL],
                                  children=tuple(children))
                return [node] if node else children
        return children


def _collect_labels(el: _El, out: dict) -> None:
    if el.tag == "label" and el.attrs.get("for"):
        out[el.attrs["for"]] = _text(el)
    for child in el.children:
        if isinstance(child, _El):
            _collect_labels(child, out)


def _find_title(el: _El) -> str:
    if el.tag == "title":
        return _text(el)
    for child in el.children:
        if isinstance(child, _El):
            found = _find_title(child)
            if found:
                return found
    return ""


def page_snapshot(html: str, *, rev: int = 1, url: str = "",
                  max_nodes: int = 200) -> WebPage:
    """HTML -> Snapshot with one win node (the page) + pruned tree."""
    parser = _Parser()
    parser.feed(html)
    builder = _Builder(max_nodes)
    _collect_labels(parser.root, builder.labels)
    children: list[Node] = []
    for child in parser.root.children:
        if isinstance(child, _El):
            children.extend(builder.convert(child))
    title = _find_title(parser.root) or url or "Web page"
    win = Node("w-page", "win", title[:_MAX_LABEL], focused=True,
               children=tuple(children))
    return WebPage(Snapshot(rev=rev, windows=(win,)), builder.refs,
                   truncated=builder.truncated, url=url)


def action_to_command(page: WebPage, action: Action) -> dict:
    """Typed Action -> deterministic backend command (CDP seam).

    The model never emits selectors or coordinates; the runtime owns
    the id -> element mapping, exactly as the compositor owns node
    ids on the desktop.
    """
    ref = page.refs.get(action.target or "", {})
    base = {"target": action.target, **{k: v for k, v in ref.items()
                                        if v is not None}}
    if action.verb == "act":
        return {"op": "click", **base}
    if action.verb == "set":
        return {"op": "fill", "value": action.arg, **base}
    if action.verb == "sel":
        return {"op": "select", "value": action.arg, **base}
    if action.verb == "chk":
        return {"op": "set_checked", "checked": action.arg == "on",
                **base}
    if action.verb == "key":
        return {"op": "key", "key": action.arg}
    if action.verb == "wait":
        return {"op": "wait", "ms": action.amount}
    if action.verb in ("done", "fail"):
        return {"op": action.verb, "summary": action.arg}
    raise ValueError(f"no web command for verb {action.verb!r}")
