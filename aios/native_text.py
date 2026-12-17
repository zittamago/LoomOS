"""Native text insertion clients: UNO bridge + CDP insertText.

Tier2 probe 2026-12-17 (dynabook): synthetic typing inserts
nothing into LibreOffice Writer/Vivaldi from an ssh-launched
session (screensaver wake + Mutter RD chords fixed ctrl+d,
plain letters still unverified), while:

- UNO: soffice launched with
  ``--accept=socket,host=localhost,port=2002;urp;`` exposes the
  open document to pyuno (system python).  Writer
  ``doc.Text.String = ...`` + storeAsURL(Text (encoded))
  persisted note.txt; Calc needs
  ``--infilter='Text - txt - csv (StarCalc):44,34,76,1,1'``
  or the Text Import dialog blocks the component entirely
  (Components stays empty), then cell Value + storeAsURL(csv)
  persisted data.csv.
- CDP: Vivaldi ``--remote-debugging-port=9222``; the direct
  per-page WebSocket accepts the handshake but never answers,
  while the browser-level WS + Target.attachToTarget
  (flatten) + sessionId works: Runtime.evaluate focus,
  Input.insertText, value readback "zitta".

These clients are the executor side of the rule-only native
text specs in aios.actions (parse_native_text_spec).  They are
only ever called with a validated spec from the rule layer.
"""
from __future__ import annotations

import json
import os
import socket
import struct
import urllib.request
from urllib.parse import urlparse

from .actions import ActionError, parse_native_text_spec

UNO_PORT = int(os.environ.get("AIOS_UNO_PORT", "2002"))
CDP_PORT = int(os.environ.get("AIOS_CDP_PORT", "9222"))


# ---------------------------------------------------------------- UNO

def _uno_desktop(port=UNO_PORT, timeout=30):
    try:
        import uno  # pyuno, system python on Fedora
    except ImportError as exc:
        raise ActionError(f"live: pyuno unavailable: {exc}")
    import time
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            local = uno.getComponentContext()
            resolver = local.ServiceManager \
                .createInstanceWithContext(
                    "com.sun.star.bridge.UnoUrlResolver", local)
            ctx = resolver.resolve(
                f"uno:socket,host=localhost,port={port};urp;"
                "StarOffice.ComponentContext")
            return ctx.ServiceManager.createInstanceWithContext(
                "com.sun.star.frame.Desktop", ctx)
        except Exception as exc:  # soffice still starting
            last = exc
            time.sleep(1.0)
    raise ActionError(f"live: UNO connect failed: {last}")


def _uno_doc(desktop, filename, service):
    matches = []
    for comp in desktop.Components:
        url = getattr(comp, "URL", "") or ""
        if url.rsplit("/", 1)[-1] != filename:
            continue
        try:
            if comp.supportsService(service):
                matches.append(comp)
        except Exception:
            continue
    if len(matches) != 1:
        raise ActionError(
            f"live: UNO found {len(matches)} {service} docs "
            f"named {filename!r}, want exactly 1")
    return matches[0]


def _uno_store(doc, filename):
    from com.sun.star.beans import PropertyValue

    def prop(name, value):
        return PropertyValue(name, 0, value, 0)

    lower = filename.casefold()
    if lower.endswith(".csv"):
        props = (prop("FilterName",
                      "Text - txt - csv (StarCalc)"),
                 prop("FilterOptions", "44,34,76,1,1"),
                 prop("Overwrite", True))
    elif lower.endswith((".txt", ".md")):
        props = (prop("FilterName", "Text (encoded)"),
                 prop("Overwrite", True))
    else:
        doc.store()
        return
    doc.storeAsURL(doc.URL, props)


def _cell_matches(cell, want):
    text = cell.String or ""
    if text == want:
        return True
    try:
        numeric = float(want)
    except (TypeError, ValueError):
        return False
    return bool(text) and cell.Value == numeric


def _set_cell(cell, value):
    try:
        cell.Value = float(value)
    except (TypeError, ValueError):
        cell.String = value


def uno_text(spec_tuple, desktop=None):
    op, filename, first, second = spec_tuple
    desktop = desktop or _uno_desktop()
    if op in ("uno-writer-set", "uno-writer-append",
              "uno-writer-replace"):
        doc = _uno_doc(
            desktop, filename,
            "com.sun.star.text.TextDocument")
        current = doc.Text.String or ""
        if op == "uno-writer-set":
            doc.Text.String = first
        elif op == "uno-writer-append":
            # Paragraph append, idempotent: a document already
            # ending with the paragraph is left alone (the rule
            # may re-fire on a stale snapshot; appending twice
            # would corrupt the artifact).
            body = current.rstrip("\n")
            para = first.strip("\n")
            if body == para or body.endswith("\n" + para):
                pass
            elif body:
                doc.Text.String = body + "\n" + para
            else:
                doc.Text.String = para
        else:
            if first not in current:
                raise ActionError(
                    f"live: UNO replace source {first!r} not "
                    f"in {filename}")
            doc.Text.String = current.replace(first, second)
        _uno_store(doc, filename)
        return
    if op in ("uno-calc-replace", "uno-calc-cell",
              "uno-calc-row"):
        doc = _uno_doc(
            desktop, filename,
            "com.sun.star.sheet.SpreadsheetDocument")
        sheet = doc.Sheets.getByIndex(0)
        if op == "uno-calc-cell":
            import re as _re
            m = _re.fullmatch(r"([A-Za-z]{1,2})([1-9]\d*)",
                              first or "")
            if not m:
                raise ActionError(
                    f"live: UNO calc bad cell {first!r}")
            col = 0
            for ch in m.group(1).upper():
                col = col * 26 + (ord(ch) - 64)
            cell = sheet.getCellByPosition(
                col - 1, int(m.group(2)) - 1)
            _set_cell(cell, second)
            _uno_store(doc, filename)
            return
        if op == "uno-calc-row":
            old, new = second
            rows = [r for r in range(100)
                    if (sheet.getCellByPosition(0, r).String
                        or "") == first]
            if len(rows) != 1:
                raise ActionError(
                    f"live: UNO calc row found {len(rows)} rows "
                    f"labelled {first!r} in {filename}, "
                    "want exactly 1")
            hits = [sheet.getCellByPosition(c, rows[0])
                    for c in range(1, 26)
                    if _cell_matches(
                        sheet.getCellByPosition(c, rows[0]), old)]
            if len(hits) != 1:
                raise ActionError(
                    f"live: UNO calc row {first!r} has "
                    f"{len(hits)} cells equal to {old!r}, "
                    "want exactly 1")
            _set_cell(hits[0], new)
            _uno_store(doc, filename)
            return
        hits = []
        for row in range(100):
            for col in range(26):
                cell = sheet.getCellByPosition(col, row)
                if _cell_matches(cell, first):
                    hits.append(cell)
        if len(hits) != 1:
            raise ActionError(
                f"live: UNO calc replace found {len(hits)} "
                f"cells equal to {first!r} in {filename}, "
                "want exactly 1")
        _set_cell(hits[0], second)
        _uno_store(doc, filename)
        return
    raise ActionError(f"live: not a UNO spec: {op}")


# ---------------------------------------------------------------- CDP

class _CdpWs:
    """Minimal WebSocket client (stdlib only, masked frames)."""

    def __init__(self, url, timeout=15):
        u = urlparse(url)
        self.sock = socket.create_connection(
            (u.hostname, u.port), timeout=timeout)
        import base64
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((
            f"GET {u.path} HTTP/1.1\r\n"
            f"Host: {u.hostname}:{u.port}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ActionError("live: CDP WS handshake EOF")
            resp += chunk
        if b" 101 " not in resp.split(b"\r\n", 1)[0]:
            raise ActionError(
                "live: CDP WS handshake refused: "
                + resp.split(b"\r\n", 1)[0].decode(
                    errors="replace"))
        self._buf = bytearray(resp.split(b"\r\n\r\n", 1)[1])
        self._id = 0

    def _exact(self, n):
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ActionError("live: CDP WS EOF")
            self._buf.extend(chunk)
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def _send(self, obj):
        data = json.dumps(obj).encode()
        mask = os.urandom(4)
        hdr = bytearray([0x81])
        if len(data) < 126:
            hdr.append(0x80 | len(data))
        elif len(data) < 65536:
            hdr.append(0x80 | 126)
            hdr += struct.pack(">H", len(data))
        else:
            hdr.append(0x80 | 127)
            hdr += struct.pack(">Q", len(data))
        self.sock.sendall(
            bytes(hdr) + mask
            + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _recvmsg(self):
        payload = b""
        while True:
            head = self._exact(2)
            fin, opcode = head[0] & 0x80, head[0] & 0x0F
            length = head[1] & 0x7F
            if length == 126:
                length = struct.unpack(">H", self._exact(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", self._exact(8))[0]
            data = self._exact(length)
            if opcode == 9:      # ping: ignore, CDP rarely sends
                continue
            payload += data
            if fin:
                return payload

    def call(self, method, params=None, session=None):
        self._id += 1
        mine = self._id
        obj = {"id": mine, "method": method,
               "params": params or {}}
        if session:
            obj["sessionId"] = session
        self._send(obj)
        while True:
            msg = json.loads(self._recvmsg())
            if msg.get("id") == mine:
                if "error" in msg:
                    raise ActionError(
                        f"live: CDP {method} error: "
                        f"{msg['error']}")
                return msg.get("result") or {}

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def _cdp_json(port, path):
    with urllib.request.urlopen(
            f"http://127.0.0.1:{port}{path}", timeout=10) as r:
        return json.loads(r.read())


def cdp_insert(field, text, port=CDP_PORT):
    """Focus the named field in the file/http page, insertText.

    Field match: element id, name, aria-label, placeholder, or
    associated <label> text (exact, case-insensitive).  Exactly
    one page target and one field must match; the value is read
    back and must equal the inserted text.
    """
    try:
        version = _cdp_json(port, "/json/version")
        targets = _cdp_json(port, "/json/list")
    except Exception as exc:
        raise ActionError(
            f"live: CDP endpoint :{port} unreachable: {exc}")
    pages = [t for t in targets if t.get("type") == "page"
             and str(t.get("url", "")).startswith(
                 ("file:", "http:", "https:"))]
    if len(pages) != 1:
        raise ActionError(
            f"live: CDP found {len(pages)} page targets, "
            "want exactly 1")
    ws = _CdpWs(version["webSocketDebuggerUrl"])
    try:
        attached = ws.call(
            "Target.attachToTarget",
            {"targetId": pages[0]["id"], "flatten": True})
        session = attached["sessionId"]

        def evaluate(expr):
            out = ws.call(
                "Runtime.evaluate",
                {"expression": expr, "returnByValue": True},
                session=session)
            result = out.get("result") or {}
            if out.get("exceptionDetails"):
                raise ActionError(
                    "live: CDP evaluate failed: "
                    f"{out['exceptionDetails']}")
            return result.get("value")

        find_js = (
            "(()=>{const want=%s.toLowerCase();"
            "const els=[...document.querySelectorAll("
            "'input,textarea,[contenteditable]')];"
            "const labelOf=e=>{const l=e.id&&document"
            ".querySelector(`label[for=\"${e.id}\"]`);"
            "return l?l.textContent.trim():''};"
            "const hits=els.filter(e=>[e.id,e.name,"
            "e.getAttribute('aria-label'),e.placeholder,"
            "labelOf(e)].some(v=>v&&v.toLowerCase()===want));"
            "if(hits.length!==1)return hits.length;"
            "const e=hits[0];e.focus();"
            "if(e.select)e.select();"
            "return document.activeElement===e?-1:-2;})()"
            % json.dumps(field))
        found = evaluate(find_js)
        if found != -1:
            raise ActionError(
                f"live: CDP field {field!r} match/focus "
                f"result {found}, want exactly 1 focused")
        ws.call("Input.insertText", {"text": text},
                session=session)
        value = evaluate(
            "document.activeElement.value ?? "
            "document.activeElement.textContent")
        if value != text:
            raise ActionError(
                f"live: CDP insertText readback {value!r} "
                f"!= {text!r}")
    finally:
        ws.close()


def run_native_text(spec: str):
    """Dispatch a validated UNO/CDP native spec.  Rule-only."""
    parsed = parse_native_text_spec(spec)
    if not parsed:
        raise ActionError(f"live: not a native text spec {spec!r}")
    if parsed[0] == "clipboard-set":
        clipboard_set(parsed[2])
    elif parsed[0] == "cdp-insert":
        cdp_insert(parsed[2], parsed[3])
    else:
        uno_text(parsed)


def clipboard_set(text: str) -> None:
    """wl-copy ``text`` (native clipboard driver, rule-only).

    Copy-visible-label shape (unknown-D): the app exposes the
    name/heading in the AT-SPI tree but offers no operable
    copy control, so the OS clipboard API is the driver --
    labelled native, never GUI success.  wl-copy forks a
    daemon inheriting pipes, so output is discarded.
    """
    import subprocess
    result = subprocess.run(
        ["wl-copy", "--type", "text/plain;charset=utf-8"],
        input=text, text=True, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, timeout=10)
    if result.returncode:
        raise ActionError(
            f"live: wl-copy exited {result.returncode}")
