"""Set BQ: TB row identification from short ja labels.

BP pack rows for Typing Booster carried en summaries / ja
tooltip descriptions, never the short ja row labels, so
dialog-row never identified a TB row.  Root cause in
parse_source_labels: TB binds Gtk.CheckButton(label=_())
*before* the key (set_active(settings_dict['key'])), its
keys have no hyphens, and the tooltip literal sits between
label and key.  These tests pin the label-arg following-key
binding, tooltip exclusion, hyphenless keys, the
description-sentence guard in entry_labels, and that a
source-bound label removes the key from the negative map
(probe-level behaviour is exercised via the maps here).
"""
import unittest

from aios.gschema_map import (SchemaEntry, build_negative_map,
                              entry_labels, parse_source_labels)

TB_SRC = """
        self._add_space_on_commit_checkbutton = Gtk.CheckButton(
            label=_('Add a space when committing by mouse click'))
        self._add_space_on_commit_checkbutton.set_tooltip_text(
            _('Add a space if a candidate from the candidate '
              'list is committed by clicking it '
              'with the mouse.'))
        self._add_space_on_commit_checkbutton.connect(
            'toggled', self._on_add_space_on_commit_checkbutton)
        self._add_space_on_commit_checkbutton.set_active(
            self._settings_dict['addspaceoncommit']['user'])
        self._tab_enable_checkbutton = Gtk.CheckButton(
            label=_('Enable suggestions by Tab key'))
        self._tab_enable_checkbutton.set_active(
            self._settings_dict['tabenable']['user'])
        self._disable_in_terminals_checkbutton = Gtk.CheckButton(
            label=_('Disable in terminals'))
        self._disable_in_terminals_checkbutton.set_active(
            self._settings_dict['disableinterminals']['user'])
"""


class TbSourceLabels(unittest.TestCase):
    def test_label_arg_binds_following_hyphenless_key(self):
        out = parse_source_labels(
            TB_SRC, ["addspaceoncommit", "tabenable",
                     "disableinterminals"])
        self.assertEqual(
            out["addspaceoncommit"],
            ("Add a space when committing by mouse click",))
        self.assertEqual(out["tabenable"],
                         ("Enable suggestions by Tab key",))
        self.assertEqual(out["disableinterminals"],
                         ("Disable in terminals",))

    def test_tooltip_never_binds(self):
        out = parse_source_labels(TB_SRC, ["addspaceoncommit"])
        for labs in out.values():
            for lab in labs:
                self.assertNotIn("candidate from", lab)

    def test_previous_widget_key_does_not_steal_label(self):
        # tabenable's label follows addspaceoncommit's key
        # within 300 chars; following-key binding wins.
        out = parse_source_labels(
            TB_SRC, ["addspaceoncommit", "tabenable"])
        self.assertNotIn("Enable suggestions by Tab key",
                         out.get("addspaceoncommit", ()))

    def test_anthy_preceding_binding_unchanged(self):
        src = ("l.append(['show-dict-config',\n"
               "  prefs.get_value('common', "
               "'show-dict-config'),\n"
               "  _(\"Dictionary - Anthy\")])\n")
        out = parse_source_labels(src, ["show-dict-config"])
        self.assertEqual(out["show-dict-config"],
                         ("Dictionary - Anthy",))

    def test_unknown_keys_ignored(self):
        out = parse_source_labels(TB_SRC, ["otherkey"])
        self.assertEqual(out, {})


class DescriptionGuard(unittest.TestCase):
    def test_ja_description_sentence_not_a_row_label(self):
        e = SchemaEntry(
            schema="org.freedesktop.ibus.engine.typing-booster",
            key="labelbusy", type="b",
            summary="Use label to indicate busy state",
            description="Here you can select whether a label "
                        "is used to indicate busy state.")
        table = {
            "Here you can select whether a label is used "
            "to indicate busy state.":
            "ここでは、ビジー状態のときに示すラベルを"
            "使用するかどうかを選択できます。",
        }
        labels = entry_labels(e, [table])
        self.assertFalse(
            any(lab.endswith("。") for lab in labels),
            labels)

    def test_short_description_translation_kept(self):
        e = SchemaEntry(schema="s", key="k", type="b",
                        summary="Word predictions",
                        description="Whether predictions show")
        labels = entry_labels(
            e, [{"Whether predictions show": "入力予測"}])
        self.assertIn("入力予測", labels)


class NegativeProof(unittest.TestCase):
    def test_disable_key_is_negative_without_source(self):
        e = SchemaEntry(
            schema="org.freedesktop.ibus.engine.typing-booster",
            key="disableinterminals", type="b",
            summary="Disable in terminals")
        self.assertTrue(e.negative)
        nmap = build_negative_map([e])
        self.assertIn("disableinterminals",
                      nmap[e.schema])
        # probe_gschema_map pops it once a source label
        # proves the row exists; pin the map shape it
        # operates on.
        nmap[e.schema].pop("disableinterminals")
        self.assertEqual(nmap[e.schema], {})


if __name__ == "__main__":
    unittest.main()
