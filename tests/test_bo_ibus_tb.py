"""Set BO seams: IBus Setup / Typing Booster.

BN re-reading: (1) IBus Setup snapshot was scoped to a
leftover IBus-Anthy setup dialog (different app) over the
IBus main window; (2) Typing Booster launch without
``-n typing-booster`` prints help and exits (empty
snapshot), and its schema is relocatable so plain-schema
gsettings reset/scoring failed; (3) IBus core gettext
domain is versioned (ibus10), so pack rows stayed en-only
against ja dialog rows.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aios.atspi import convert
from aios.gschema_map import infer_domains, parse_gschema_xml

SHOW = ["showing", "visible", "enabled", "sensitive"]


def raw(role, name="", children=(), app=""):
    return {"role": role, "name": name, "states": list(SHOW),
            "value": None, "options": [],
            "children": list(children), "n_actions": 1,
            "app": app}


MAIN = raw("frame", "IBus の設定", [
    raw("check box", "システムトレイにアイコンを表示する"),
], app="ibus-setup")
ANTHY = raw("dialog", "IBus-Anthy の設定", [
    raw("check box", "空白を半角で変換する(V)"),
    raw("push button", "閉じる"),
], app="ibus-setup-anthy")
SAME_APP_DIALOG = raw("dialog", "確認", [
    raw("push button", "はい"),
], app="ibus-setup")


class ModalContamination(unittest.TestCase):
    def test_other_app_dialog_does_not_scope_out_main(self):
        snap, stats = convert([MAIN, ANTHY], rev=1,
                              focus_only=False)
        labels = [n.label for n in snap.walk()]
        self.assertIn("システムトレイにアイコンを表示する",
                      labels)
        self.assertEqual(len(snap.windows), 2)
        self.assertEqual(
            stats.modal_scoped_windows_dropped, 0)

    def test_same_app_dialog_still_scopes(self):
        snap, stats = convert([MAIN, SAME_APP_DIALOG],
                              rev=1, focus_only=False)
        self.assertEqual(snap.scope, "dialog")
        self.assertEqual(len(snap.windows), 1)
        self.assertEqual(
            stats.modal_scoped_windows_dropped, 1)


IBUS_XML = """<schemalist>
<schema id="org.freedesktop.ibus.general"
        path="/desktop/ibus/general/">
<key name="use-global-engine" type="b">
<default>false</default>
<summary>Use global input method</summary>
</key></schema>
<schema id="org.freedesktop.ibus.panel"
        path="/desktop/ibus/panel/">
<key name="show-im-name" type="b">
<default>false</default>
<summary>Show input method name</summary>
</key></schema></schemalist>"""


class IbusDomain(unittest.TestCase):
    def test_versioned_core_domain_inferred(self):
        entries = parse_gschema_xml(IBUS_XML)
        domains = infer_domains(
            entries,
            ["/usr/share/glib-2.0/schemas/"
             "org.freedesktop.ibus.gschema.xml"])
        self.assertIn("ibus10", domains)


if __name__ == "__main__":
    unittest.main()
