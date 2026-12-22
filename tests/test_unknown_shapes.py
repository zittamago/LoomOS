"""Unknown-app shape generalisation (post set A, 0/8)."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from aios.atspi import convert
from aios.live import Candidate, _do_action, _mark_terminal_surfaces, _set_text
from aios.model import Node, Snapshot
from aios.rules import match_rule

def snap(*nodes):
    return Snapshot(rev=1, windows=(Node("w1","win","App",focused=True,children=nodes),))
def btn(i,label,**kw): return Node(i,"btn",label,**kw)
def chk(i,label,checked=False,**kw): return Node(i,"chk",label,checked=checked,**kw)

class MenuShape(unittest.TestCase):
    def test_generic_menu_open_noact_chk(self):
        s=snap(btn("b1","拡大"),btn("b2","メインメニュー",n_actions=0,children=(chk("c1","メインメニュー"),)))
        hit=match_rule("Turn on night mode for reading this document.",s)
        assert hit and hit.rule=="generic-menu-open",hit
        assert hit.actions[0].to_line().startswith("chk c1 on")
    def test_document_menu_toggle(self):
        s=snap(btn("b1","ドキュメントメニュー",n_actions=0,children=(chk("c1","ドキュメントメニュー"),)))
        hit=match_rule("Set this image as the desktop wallpaper.",s)
        assert hit and hit.rule=="generic-menu-open",hit
    def test_no_menu_when_target_visible(self):
        s=snap(chk("c1","メインメニュー"),chk("c2","夜間モード"))
        hit=match_rule("Turn on night mode.",s)
        assert not hit or hit.rule!="generic-menu-open",hit
    def test_menu_item_after_open(self):
        s=snap(chk("c1","メインメニュー",checked=True),btn("b1","夜間モード"),btn("b2","設定"))
        hit=match_rule("Turn on night mode for reading this document.",s)
        assert hit and hit.rule=="menu-item" and hit.actions[0].target=="b1",hit
    def test_menu_item_preferences(self):
        s=snap(chk("c1","メインメニュー",checked=True),btn("b1","設定"),btn("b2","ヘルプ"))
        hit=match_rule("Turn off automatic download of updates in the Software preferences.",s)
        assert hit and hit.actions[0].target=="b1",hit
    def test_no_reopen_after_history(self):
        s=snap(chk("c1","メインメニュー"),btn("b1","拡大"))
        hit=match_rule("Turn on night mode.",s,history=["chk c1 on"])
        assert not hit or hit.rule!="generic-menu-open",hit

class SearchShape(unittest.TestCase):
    def test_search_toggle(self):
        s=snap(btn("b1","都市や国を検索",n_actions=0,children=(chk("c1","都市や国を検索"),)))
        hit=match_rule("Add Osaka as a weather location.",s)
        assert hit and hit.rule=="search-select",hit
        assert hit.actions[0].target=="c1"
    def test_query_only_focused_field(self):
        s=snap(Node("w2","win","追加",children=()),btn("b1","追加(A)"),
               Node("t1","txt","",value=""),Node("t2","txt","",value="",focused=True))
        # w2 nested as node is odd; use flat snapshot instead
        s=snap(btn("b1","追加(A)"),Node("t1","txt","",value=""),
               Node("t2","txt","",value="",focused=True))
        hit=match_rule("Add Tokyo as a world clock.",s,history=["act b1"])
        assert hit and len(hit.actions)==1 and hit.actions[0].target=="t2",hit
        assert hit.actions[0].arg=="東京"
    def test_candidate_press(self):
        s=snap(Node("t1","txt","検索",value="東京"),btn("b1","東京, 日本"),btn("b2","追加(A)"))
        hit=match_rule("Add Tokyo as a world clock.",s,history=['set t1 "東京"'])
        assert hit and hit.actions[0].target=="b1",hit
    def test_symbol_query(self):
        s=snap(chk("c1","検索"))
        hit=match_rule("Copy the character ★ to the clipboard.",s)
        assert hit and hit.actions[0].target=="c1",hit

class TerminalShape(unittest.TestCase):
    def test_terminal_rule(self):
        s=snap(Node("t1","txt","akua@fedora:~",value="",role="terminal"))
        hit=match_rule("In this terminal, run the command: echo ok > ~/x.txt",s)
        assert hit and hit.rule=="terminal-command",hit
        assert [a.verb for a in hit.actions]==["set","key"]
    def test_terminal_observation_convert(self):
        raw=[{"role":"application","name":"x","children":[
          {"role":"frame","name":"akua@fedora:~","states":["showing","visible","active"],
           "children":[{"role":"panel","name":"akua@fedora:~","states":["showing","visible"],"children":[]},
                       {"role":"toggle button","name":"メインメニュー","states":["showing","visible"],"children":[]}]}]}]
        _mark_terminal_surfaces(raw[0])
        snapshot,_=convert(raw,rev=1)
        terms=[n for n in snapshot.walk() if n.role=="terminal"]
        assert len(terms)==1 and terms[0].kind=="txt",list(snapshot.walk())
    def test_no_terminal_when_entry_exists(self):
        raw={"role":"frame","name":"Doc","children":[
            {"role":"panel","name":"Doc","children":[]},
            {"role":"entry","name":"","children":[]}]}
        _mark_terminal_surfaces(raw)
        assert raw["children"][0]["role"]=="panel"
    def test_terminal_set_paste(self):
        keys=[]; pasted=[]
        cand=Candidate(obj=object(),role="terminal",kind="txt",name="t")
        _set_text(cand,"echo ok",key_sender=keys.append,
                  clipboard_paste=lambda t,k: pasted.append(t))
        assert keys==["ctrl+u"] and pasted==["echo ok"]

class FocusableKeys(unittest.TestCase):
    def test_keyboard_walk(self):
        class Obj:
            def grab_focus(self): return False
        cand=Candidate(obj=Obj(),role="button",kind="btn",name="シンボル",
                       states=frozenset({"focusable"}))
        keys=[]; state={"n":0}
        def probe():
            state["n"]+=1
            return ("シンボル",) if state["n"]>3 else ()
        _do_action(cand,key_sender=keys.append,focus_probe=probe)
        assert keys[-1]=="Enter" and "Tab" in keys,keys
    def test_walk_never_blind_enter(self):
        class Obj:
            def grab_focus(self): return False
        cand=Candidate(obj=Obj(),role="button",kind="btn",name="X",
                       states=frozenset({"focusable"}))
        keys=[]
        try:
            _do_action(cand,key_sender=keys.append,focus_probe=lambda:())
            assert False
        except Exception:
            assert "Enter" not in keys
if __name__=="__main__": unittest.main()

class PostBShape(unittest.TestCase):
    def test_menu_item_exact_preferences_beats_account(self):
        s=snap(chk("c3","メインメニュー",checked=True),
               btn("b8","OpenStreetMap アカウントの設定…(S)"),
               btn("b10","Preferences"))
        hit=match_rule("Show the map scale in the preferences.",s,
                       history=["chk c3 on"])
        assert hit and hit.actions[0].target=="b10",hit
    def test_generic_menu_despite_app_noun_tab(self):
        s=snap(btn("b1","スキャン(S)"),
               btn("b4","メインメニュー",n_actions=0,
                   children=(chk("c2","メインメニュー"),)))
        hit=match_rule("Turn on post-processing in the scan preferences.",s)
        assert hit and hit.rule in ("generic-menu-open","preferences-arrival"),hit  # post-AB arrival
    def test_preferences_shortcut_after_menu_explored(self):
        s=snap(chk("c3","メインメニュー",checked=True),
               btn("b4","新しいウィンドウ(N)"),btn("b6","ヘルプ(H)"))
        # post-AB: arrival closes the item-less menu first,
        # then Ctrl+, (Calculator f(x) menu lesson).
        hit=match_rule("Turn on ignore warnings in the Logs preferences.",s,
                       history=["chk c3 on"])
        assert hit and hit.rule=="preferences-arrival",hit
        assert hit.actions[0].arg=="Escape"
        hit=match_rule("Turn on ignore warnings in the Logs preferences.",s,
                       history=["chk c3 on","key Escape"])
        assert hit and hit.actions[0].arg=="ctrl+,"
    def test_preferences_shortcut_no_menu(self):
        s=snap(btn("b1","閉じる"))
        # post-AB: sparse snapshot waits once (loading guard),
        # then Ctrl+, via arrival/shortcut.
        hit=match_rule("Turn on composition guidelines in the camera preferences.",s)
        assert hit and hit.rule=="preferences-arrival",hit
        hit=match_rule("Turn on composition guidelines in the camera preferences.",s,
                       history=["wait 1500"])
        assert hit and hit.actions[0].arg=="ctrl+,"
    def test_welcome_local_then_done(self):
        s=snap(Node("l1","lbl","ようこそ"),
               btn("b1","ローカルのアドレス帳"),btn("b3","完了(D)"))
        hit=match_rule("Sort contacts by surname.",s)
        assert hit and hit.rule=="welcome-setup" and hit.actions[0].target=="b1",hit
        hit=match_rule("Sort contacts by surname.",s,history=["act b1"])
        assert hit and hit.actions[0].target=="b3",hit
    def test_search_focused_candidate(self):
        s=snap(Node("t1","txt","",value="京都"),
               btn("b5","Kyōto",focused=True),btn("b10","京都"))
        hit=match_rule("Search for Kyoto on the map and select it.",s,
                       history=['set t1 "京都"'])
        assert hit and hit.actions[0].target=="b5",hit
    def test_identical_duplicates_resolve_first(self):
        from aios.live import resolve as resolve_candidate
        node=btn("b10","京都")
        cands=[Candidate(obj=i,role="push button",kind="btn",
                         name="京都",n_actions=1,window="地図",
                         order=i) for i in (5,6,7)]
        got=resolve_candidate(node,"地図",cands)
        assert got.order==5,got
    def test_ctrl_comma_canonical(self):
        from aios.actions import canonical_key
        assert canonical_key("ctrl+,")=="ctrl+,"
        assert canonical_key("Control+,")=="ctrl+,"

class PostCShape(unittest.TestCase):
    def test_prefs_shortcut_history_rev_formats(self):
        s=snap(btn("b1","拡大"),btn("b2","縮小"),btn("b3","閉じる"))
        for hist in (["key ctrl+, @3"],["key ctrl+, @rev 3"]):
            hit=match_rule("Turn on looping in the preferences.",s,history=hist)
            assert not hit or hit.rule!="preferences-shortcut",hit
    def test_zerosize_clipboard_is_empty(self):
        from aios.live import WlClipboardPaste
        import subprocess
        def runner(argv,input=None):
            if argv[:2]==["wl-paste","--list-types"]:
                return subprocess.CompletedProcess(argv,0,stdout="application/x-zerosize\n")
            return subprocess.CompletedProcess(argv,0,stdout="")
        assert WlClipboardPaste(runner=runner)._read_prior() is None
    def test_search_copy_ctrl_c(self):
        s=snap(Node("t1","txt","検索",value="DejaVu"),btn("b1","DejaVu Sans"))
        hit=match_rule("Search for the DejaVu font and copy its name to the clipboard.",s,
                       history=['set t1 "DejaVu"',"act b1"])
        assert hit and hit.rule=="search-copy" and hit.actions[0].arg=="ctrl+c",hit
    def test_empty_snapshot_waits_once(self):
        s=snap()
        hit=match_rule("Turn on the screen reader in the preferences.",s,history=["key ctrl+, @1"])
        assert hit and hit.rule in ("empty-snapshot-wait","preferences-arrival"),hit  # post-AB
        hit=match_rule("Turn on the screen reader in the preferences.",s,history=["key ctrl+, @1","wait 1500 @2"])
        assert not hit or hit.rule!="empty-snapshot-wait",hit
    def test_save_as_dialog(self):
        s=Snapshot(rev=1,windows=(Node("w1","win","名前を付けて保存",focused=True,
            children=(Node("t1","txt","名前",value="無題"),btn("b1","保存"))),))
        hit=match_rule("Create a presentation with the title 'x' and save it as ~/aios/deck.odp",s,
                       history=['set t9 "x"'])
        assert hit and hit.rule=="save-as" and hit.actions[0].arg=="deck.odp",hit

class PostHShapes(unittest.TestCase):
    def test_dialog_list_select_then_ok(self):
        s=snap(btn("b1","alpha"),btn("b2","beta"),btn("b3","gamma"),btn("b4","OK"))
        hit=match_rule("Choose beta in the list and press OK.",s)
        assert hit and hit.rule=="dialog-list-select" and hit.actions[0].target=="b2",hit
        hit=match_rule("Choose beta in the list and press OK.",s,history=["act b2"])
        assert hit and hit.actions[0].target=="b4",hit
    def test_question_yes_no_ja(self):
        s=snap(btn("b1","はい"),btn("b2","いいえ"))
        hit=match_rule("Press Yes in the question dialog.",s)
        assert hit and hit.rule=="question-confirm" and hit.actions[0].target=="b1",hit
        hit=match_rule("Press No in the question dialog.",s)
        assert hit and hit.actions[0].target=="b2",hit
    def test_info_ok(self):
        s=snap(btn("b1","OK"))
        hit=match_rule("Press OK in the info dialog.",s)
        assert hit and hit.rule=="question-confirm",hit

class DialogChecklistScaleShape(unittest.TestCase):
    def test_checklist_chk_plus_ok(self):
        s=snap(chk("c1","alpha"),chk("c2","beta"),chk("c3","gamma"),
               btn("b1","キャンセル"),btn("b2","OK"))
        hit=match_rule("Check beta in the list and press OK.",s)
        assert hit and hit.rule=="dialog-checklist",hit
        assert [a.to_line() for a in hit.actions]==[
            "chk c2 on @1","act b2 @1"],hit
    def test_checklist_already_checked_confirms_only(self):
        s=snap(chk("c2","beta",checked=True),btn("b2","OK"))
        hit=match_rule("Check beta in the list and press OK.",s)
        assert hit and [a.verb for a in hit.actions]==["act"],hit
    def test_checklist_ambiguous_declines(self):
        s=snap(chk("c1","beta"),chk("c2","beta"),btn("b2","OK"))
        hit=match_rule("Check beta in the list and press OK.",s)
        assert not hit or hit.rule!="dialog-checklist",hit
    def test_scale_scr_plus_ok(self):
        s=snap(Node("v1","scr","",scroll=20,scroll_max=100),
               btn("b1","キャンセル"),btn("b2","OK"))
        hit=match_rule("Set the scale to 70 and press OK.",s)
        assert hit and hit.rule=="dialog-scale",hit
        assert [a.to_line() for a in hit.actions]==[
            "scr v1 =70 @1","act b2 @1"],hit
    def test_scale_out_of_range_declines(self):
        s=snap(Node("v1","scr","",scroll=20,scroll_max=50),
               btn("b2","OK"))
        hit=match_rule("Set the scale to 70 and press OK.",s)
        assert not hit or hit.rule!="dialog-scale",hit

class PostKShapes(unittest.TestCase):
    def _raw(self, row_children):
        return [{"role":"application","name":"zenity","children":[
            {"role":"dialog","name":"選択","states":["showing","visible","active","enabled","sensitive"],
             "children":[
              {"role":"table","name":"","states":["showing","visible","enabled","sensitive"],
               "children":[{"role":"table row","name":"",
                            "states":["showing","visible","enabled","sensitive"],
                            "children":row_children}]},
              {"role":"push button","name":"OK","n_actions":1,
               "states":["showing","visible","enabled","sensitive"]}]}]}]
    def test_checklist_checkable_cell_row_merges(self):
        raw=self._raw([
            {"role":"table cell","name":"","n_actions":1,
             "states":["showing","visible","enabled","checkable"]},
            {"role":"table cell","name":"delta","n_actions":1,
             "states":["showing","visible","enabled"]}])
        snap_,stats=convert(raw,rev=1)
        chks=[n for w in snap_.windows for n in w.walk() if n.kind=="chk"]
        assert len(chks)==1 and chks[0].label=="delta" and chks[0].checked is False,chks
        hit=match_rule("Check delta in the list and press OK.",snap_)
        assert hit and hit.rule=="dialog-checklist",hit
    def test_checklist_bool_cell_row_merges(self):
        raw=self._raw([
            {"role":"table cell","name":"FALSE","n_actions":1,
             "states":["showing","visible","enabled"]},
            {"role":"table cell","name":"omega","n_actions":1,
             "states":["showing","visible","enabled"]}])
        snap_,_=convert(raw,rev=1)
        chks=[n for w in snap_.windows for n in w.walk() if n.kind=="chk"]
        assert len(chks)==1 and chks[0].label=="omega",chks
    def test_portal_file_dialog_kept(self):
        raw=[{"role":"application","name":"zenity","children":[]},
             {"role":"application","name":"xdg-desktop-portal-gtk","children":[
              {"role":"dialog","name":"ファイルを開く",
               "states":["showing","visible","active"],"children":[
                {"role":"push button","name":"開く","n_actions":1,
                 "states":["showing","visible","enabled","sensitive"]}]}]}]
        snap_,stats=convert(raw,rev=1,app=("zenity",),window_title=("zenity",))
        labels=[n.label for w in snap_.windows for n in w.walk()]
        assert "開く" in labels,labels
    def test_screensaver_idle_intent_native(self):
        s=Snapshot(rev=1,windows=(Node("w1","win","設定",focused=True,
                   children=(btn("b1","プライバシー"),)),))
        hit=match_rule("Turn off idle activation for screensaver in the privacy settings.",s)
        assert hit and hit.rule=="settings-native",hit
        assert "idle-activation-enabled=false" in hit.actions[0].arg,hit
    def test_checklist_btn_item_two_steps(self):
        s=snap(btn("b2","epsilon",n_actions=1),btn("b4","キャンセル(C)",n_actions=1),btn("b5","OK(O)",n_actions=1))
        hit=match_rule("Check epsilon in the list and press OK.",s)
        assert hit and [a.to_line() for a in hit.actions]==["act b2 @1"],hit
        hit=match_rule("Check epsilon in the list and press OK.",s,history=["act b2"])
        assert hit and [a.to_line() for a in hit.actions]==["key Space @1"],hit
        hit=match_rule("Check epsilon in the list and press OK.",s,history=["act b2","key Space"])
        assert hit and [a.to_line() for a in hit.actions]==["act b5 @1"],hit

class PasswordEntryShape(unittest.TestCase):
    def test_password_sole_secret_plus_ok(self):
        s=snap(Node("t1","txt","パスワード",value="",secret=True),
               btn("b1","キャンセル"),btn("b2","OK"))
        hit=match_rule("Type 'unknown-m' in the password field and press OK.",s)
        assert hit and hit.rule=="password-entry",hit
        assert [a.verb for a in hit.actions]==["set","act"],hit
        assert "unknown-m" not in hit.reason,hit.reason
    def test_password_declines_without_password_word(self):
        s=snap(Node("t1","txt","",value="",secret=True),btn("b2","OK"))
        hit=match_rule("Type 'x' in the entry field and press OK.",s)
        assert not hit or hit.rule!="password-entry",hit
    def test_password_ambiguous_secret_declines(self):
        s=snap(Node("t1","txt","",value="",secret=True),
               Node("t2","txt","",value="",secret=True),btn("b2","OK"))
        hit=match_rule("Type 'x' in the password field and press OK.",s)
        assert not hit or hit.rule!="password-entry",hit
