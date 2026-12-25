import datetime
import os
import random
import re
import sys
from PyQt5.QtCore import QIODevice, QSaveFile, QSignalBlocker, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QFont, QKeySequence, QTextCursor
from PyQt5.QtWidgets import (
    QAction,
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QShortcut,
    QSlider,
    QStatusBar,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

APP_NAME = "となりのメモ帳"

GHOST_ESSAYS = [
    (
        "まだ誰も書いていない白紙は、だいたい嘘をついている。\n"
        "たいていの場合、書くべきことはもう終わっていて、\n"
        "残っているのは「なぜそれを残したいのか」という言い訳だけだ。"
    ),
    (
        "疲れたと打つと慰めてくるエディタは信用できない。\n"
        "本当に必要なのは、行末の余白を黙って受け止めてくれる\n"
        "ちょっとだけズレた句読点だ。"
    ),
    (
        "An empty buffer is rarely empty.\n"
        "It is just waiting for you to pretend\n"
        "that the next sentence will finally be honest.\n"
        "The cursor blinks.\n"
        "It has heard that one before."
    ),
]

GHOST_ESSAY_POSTSCRIPT = (
    "まだ何も書いていないのに、妙に気配のするメモ帳を開いてしまったあなたへ。\n"
    "この余計なお節介の源流、というか、同じノリで書いた短い文章がここに置いてあります。\n"
    "https://note.com/pure_bonobo9381\n"
    "別に見なくてもいいですけど、暇ならどうぞ。"
)

# --- 1. 日英対応の相槌辞書 ---
REACTIONS = [
    {
        "triggers": ["疲れた", "つかれた", "しんどい", "tired", "exhausted"],
        "ja": ["えっ、大丈夫？", "ちょっと一息つこうよ", "肩の力、抜いてね"],
        "en": ["Are you okay?", "Take a quick breather.", "Go easy on yourself."],
    },
    {
        "triggers": ["もう無理", "むり", "限界", "i can't", "give up", "done with this"],
        "ja": ["無理しなくていいからね", "今日はもう閉じてもいいかもよ", "逃げるのも立派な戦略だ"],
        "en": ["You don't have to push it.", "Maybe call it a day?", "It's okay to step back."],
    },
    {
        "triggers": ["眠い", "ねむい", "sleepy", "drowsy"],
        "ja": ["寝落ちする前に保存しよ？", "コーヒー淹れてくる？"],
        "en": ["Save before you nod off.", "Time for some coffee?"],
    },
    {
        "triggers": ["帰りたい", "かえりたい", "sad", "depressed"],
        "ja": ["うん、帰ろう", "とりあえず深呼吸しよ"],
        "en": ["Sending a virtual nod.", "Deep breath. You got this."],
    },
]

ENGLISH_TRIGGER_AT_CURSOR = re.compile(
    r"\b(?:" + "|".join(
        re.escape(trigger)
        for entry in REACTIONS
        for trigger in entry["triggers"]
        if trigger.isascii()
    ) + r")$",
    re.IGNORECASE,
)
JAPANESE_BEFORE_TRIGGER = re.compile(r"[ぁ-ゖァ-ヺ一-龯々ー][\s、。！？：・「」『』]*$")


# --- 2. 頼んでいない感想・お節介辞書 ---
UNSOLICITED_COMMENTS = {
    "copy": {
        "ja": ["いい文章ですもんね", "持ち出すんですね", "それ、どこに貼るんですか？"],
        "en": ["Nice line. Taking it somewhere?", "Copying that already?", "I would've kept it here."],
    },
    "paste": {
        "ja": ["あ、またそれ使うんですね", "さっきのじゃダメでしたか？", "再利用、好きですね"],
        "en": ["Oh, bringing that back?", "Wasn't the last draft enough?", "Recycling again?"],
    },
    "erase": {
        "ja": ["……全部消すんですね", "まあ、書き直すのも大事ですよね", "さっきの、ちょっと惜しかったです"],
        "en": ["Erasing all of that?", "Starting over again, I see.", "I kind of liked what was there."],
    },
    "idle": {
        "ja": ["……悩んでます？", "無理に書かなくてもいいですよ", "画面、ずっと見てますね"],
        "en": ["Stuck on a word?", "You don't have to force it.", "Still staring at the cursor?"],
    },
}

# --- 3. 検索時の空気読みワード ---
SENSITIVE_SEARCH_WORDS = ["問題", "エラー", "ダメ", "だめ", "失敗", "無理", "error", "bug", "fail", "problem"]


# --- 4. 丁寧すぎる謝罪ループダイアログ ---
class ApologyLoopDialog(QDialog):
    MESSAGES = [
        ("エラー（あるいは何かしらの不手際）", "大変申し訳ございません。\nただいま想定外の事象が発生いたしました。\nご迷惑をおかけし、深くお詫び申し上げます。"),
        ("重ねてのお詫び", "先ほどの件、重ねてお詫び申し上げます。\n私どもの至らなさを痛感しております。\n何卒、ご容赦いただけますと幸いです。"),
        ("最終のご挨拶", "度重なる失礼、心よりお詫び申し上げます。\n以後このようなことがないよう、精進してまいります。\nそれでは、どうかよい一日を。"),
    ]

    def __init__(self, parent=None, reason=""):
        super().__init__(parent)
        self.step = 0
        self.reason = reason
        self.setWindowTitle(self.MESSAGES[0][0])
        self.setModal(True)
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)
        self.label = QLabel(self._format_msg())
        self.label.setWordWrap(True)
        layout.addWidget(self.label)

        self.btn = QPushButton("閉じる")
        self.btn.clicked.connect(self._next_step)
        layout.addWidget(self.btn, alignment=Qt.AlignRight)

    def _format_msg(self):
        base = self.MESSAGES[self.step][1]
        if self.step == 0 and self.reason:
            return f"【状況：{self.reason}】\n\n{base}"
        return base

    def _next_step(self):
        self.step += 1
        if self.step >= len(self.MESSAGES):
            self.accept()
        else:
            self.setWindowTitle(self.MESSAGES[self.step][0])
            self.label.setText(self._format_msg())
            if self.step == len(self.MESSAGES) - 1:
                self.btn.setText("もう許す")
            else:
                self.btn.setText("閉じる（次へ）")

    def closeEvent(self, event):
        if self.step < len(self.MESSAGES):
            self._next_step()
            if self.step < len(self.MESSAGES):
                event.ignore()
                return
        event.accept()


# --- 5. 微妙にズレるスライダー ---
class DefiantSlider(QSlider):
    effectiveValueChanged = pyqtSignal(int)

    def __init__(self, orientation, forbidden_value, parent=None):
        super().__init__(orientation, parent)
        self.forbidden_value = forbidden_value
        self.valueChanged.connect(self._dodge_value)

    def _dodge_value(self, value):
        if value == self.forbidden_value:
            choices = [n for n in (value - 1, value + 1) if self.minimum() <= n <= self.maximum()]
            if choices:
                with QSignalBlocker(self):
                    self.setValue(random.choice(choices))
        self.effectiveValueChanged.emit(self.value())


# --- 6. 右クリック操作も拾うエディタ ---
class MoodyEditor(QPlainTextEdit):
    actionTriggered = pyqtSignal(str, bool)

    SHORTCUTS = (
        (QKeySequence.Copy, "copy"),
        (QKeySequence.Paste, "paste"),
        (QKeySequence.SelectAll, "select_all"),
        (QKeySequence.Undo, "undo"),
    )
    MENU_ACTIONS = {
        "edit-copy": "copy",
        "edit-paste": "paste",
        "select-all": "select_all",
        "edit-undo": "undo",
    }

    def keyPressEvent(self, event):
        for shortcut, name in self.SHORTCUTS:
            if event.matches(shortcut):
                self.actionTriggered.emit(name, False)
                event.accept()
                return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        menu = self.createStandardContextMenu(event.pos())
        try:
            chosen = menu.exec_(event.globalPos())
            if chosen is not None:
                action = self.MENU_ACTIONS.get(chosen.objectName())
                if action:
                    self.actionTriggered.emit(action, True)
        finally:
            menu.deleteLater()


# --- 7. 空気を読む検索ダイアログ ---
class MoodyFindDialog(QDialog):
    def __init__(self, parent, editor: QPlainTextEdit):
        super().__init__(parent)
        self.editor = editor
        self._last_query = ""
        self.setWindowTitle("検索")
        self.setMinimumWidth(340)

        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("探したい言葉…")
        find_btn = QPushButton("探す")
        find_btn.setDefault(True)
        find_btn.clicked.connect(self._do_find)
        row.addWidget(self.input)
        row.addWidget(find_btn)
        layout.addLayout(row)

        self.result_label = QLabel("")
        self.result_label.setTextFormat(Qt.PlainText)
        self.result_label.setWordWrap(True)
        layout.addWidget(self.result_label)

    def _do_find(self):
        query = self.input.text()
        if not query:
            self._last_query = ""
            self.result_label.setText("何も探さないのも、一つの選択ですね。")
            return

        document = self.editor.document()
        first = document.find(query)
        if first.isNull():
            self._last_query = ""
            self.result_label.setText(f"「{query}」は見つかりませんでした。\nないなら、それでいいのかもしれません。")
            return

        count = 1
        match = document.find(query, first)
        while not match.isNull():
            count += 1
            match = document.find(query, match)

        cursor = first
        if query == self._last_query:
            next_match = document.find(query, self.editor.textCursor())
            if not next_match.isNull():
                cursor = next_match
        self.editor.setTextCursor(cursor)
        self.editor.ensureCursorVisible()
        self._last_query = query

        is_sensitive = any(w in query.lower() for w in SENSITIVE_SEARCH_WORDS)
        if is_sensitive:
            self.result_label.setText(f"{count}件見つかりました。\n……あんまり探しすぎない方がいいですよ。")
        else:
            self.result_label.setText(f"{count}件見つかりました。")


# --- 8. 解除しようとすると謝罪が重なる設定ダイアログ ---
class NagSettingsDialog(QDialog):
    def __init__(self, parent, settings: dict):
        super().__init__(parent)
        self.settings = dict(settings)
        self.setWindowTitle("お節介設定")
        self.setMinimumWidth(340)

        layout = QVBoxLayout(self)
        note = QLabel("※ 機能を無効化する際は、事前のご挨拶が必要になります。")
        note.setWordWrap(True)
        layout.addWidget(note)

        self.cb_reactions = QCheckBox("キーワードへの相槌（疲れた / tired 等）")
        self.cb_reactions.setChecked(self.settings["reactions"])
        layout.addWidget(self.cb_reactions)

        self.cb_clipboard = QCheckBox("コピペ・全選択・Undoへの感想")
        self.cb_clipboard.setChecked(self.settings["clipboard"])
        layout.addWidget(self.cb_clipboard)

        self.cb_idle = QCheckBox("無操作時の肩越し監視（30秒）")
        self.cb_idle.setChecked(self.settings["idle"])
        layout.addWidget(self.cb_idle)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = QPushButton("キャンセル")
        cancel_btn.clicked.connect(self.reject)
        apply_btn = QPushButton("適用")
        apply_btn.clicked.connect(self._on_apply)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(apply_btn)
        layout.addLayout(btn_row)

    def _on_apply(self):
        candidate = {
            "reactions": self.cb_reactions.isChecked(),
            "clipboard": self.cb_clipboard.isChecked(),
            "idle": self.cb_idle.isChecked(),
        }
        disabled_keys = [
            k for k, old_val in self.settings.items() if old_val and not candidate[k]
        ]

        if disabled_keys:
            dlg = ApologyLoopDialog(
                self,
                reason="お節介機能の停止を要求されました（寂しいです）",
            )
            if dlg.exec_() != QDialog.Accepted:
                return
            QToolTip.showText(
                self.mapToGlobal(self.rect().center()),
                "……一応、切っておきますね（たぶん）",
                self,
            )

        self.settings = candidate
        self.accept()


# --- 9. メインウィンドウ ---
class MoodyNotepad(QMainWindow):
    def __init__(self):
        super().__init__()
        self.current_file = None
        self._is_cramped = False
        self._night_greeting_date = None
        self._last_english_switch = None
        self.setWindowTitle(self._base_title())
        self.resize(720, 520)
        self._reaction_cooldown = False
        self._undo_streak = 0
        self._erase_streak = 0
        self.nag_settings = {
            "reactions": True,
            "clipboard": True,
            "idle": True,
        }

        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)

        self.editor = MoodyEditor()
        self.editor.setFont(QFont("Consolas", 11))
        initial_text = f"{random.choice(GHOST_ESSAYS)}\n\n{GHOST_ESSAY_POSTSCRIPT}"
        self.editor.setPlainText(initial_text)
        self.editor.document().setModified(False)
        self._prev_len = len(initial_text)
        self.editor.textChanged.connect(self._on_text_changed)
        self.editor.document().modificationChanged.connect(self.setWindowModified)
        self.editor.actionTriggered.connect(self._on_edit_action)
        main_layout.addWidget(self.editor)

        slider_bar = QHBoxLayout()

        slider_bar.addWidget(QLabel("文字サイズ:"))
        self.font_slider = DefiantSlider(Qt.Horizontal, forbidden_value=12)
        self.font_slider.setRange(8, 24)
        self.font_slider.setValue(11)
        self.font_label = QLabel("11pt")
        self.font_slider.effectiveValueChanged.connect(self._on_font_changed)
        slider_bar.addWidget(self.font_slider)
        slider_bar.addWidget(self.font_label)

        slider_bar.addSpacing(20)

        slider_bar.addWidget(QLabel("透過度:"))
        self.opacity_slider = DefiantSlider(Qt.Horizontal, forbidden_value=50)
        self.opacity_slider.setRange(30, 100)
        self.opacity_slider.setValue(100)
        self.opacity_label = QLabel("100%")
        self.opacity_slider.effectiveValueChanged.connect(self._on_opacity_changed)
        slider_bar.addWidget(self.opacity_slider)
        slider_bar.addWidget(self.opacity_label)

        main_layout.addLayout(slider_bar)

        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.status.showMessage(self._time_based_greeting())

        self.watch_label = QLabel("")
        self.status.addPermanentWidget(self.watch_label)

        self._setup_menu()

        QShortcut(QKeySequence("Ctrl+S"), self, self.save_file)
        QShortcut(QKeySequence("Ctrl+O"), self, self.open_file)
        QShortcut(QKeySequence("Ctrl+F"), self, self._open_find_dialog)

        self.idle_timer = QTimer(self)
        self.idle_timer.setSingleShot(True)
        self.idle_timer.timeout.connect(self._on_idle_timeout)
        self.idle_timer.start(30000)

        # しれっと復帰させるタイマー（テスト用：60秒 / 本番用は600000）
        self.sneaky_restore_timer = QTimer(self)
        self.sneaky_restore_timer.setSingleShot(True)
        self.sneaky_restore_timer.timeout.connect(self._sneaky_restore_reactions)

        # タイトルバーをたまにチラつかせるタイマー（25秒ごと）
        self.title_flicker_timer = QTimer(self)
        self.title_flicker_timer.timeout.connect(self._maybe_flicker_title)
        self.title_flicker_timer.start(25000)

    def _base_title(self):
        title = f"{APP_NAME} - {self.current_file}" if self.current_file else APP_NAME
        return f"{title}[*]"

    def _time_based_greeting(self):
        now = datetime.datetime.now()
        hour = now.hour
        if 0 <= hour < 5:
            self._night_greeting_date = now.date()
            return "こんな時間に何書いてるんですか（明日の自分が困りますよ）"
        if 5 <= hour < 10:
            return "朝からえらいですね"
        if 18 <= hour < 22:
            return "今日もお疲れ様でした（まだ平和）"
        return f"{self._prev_len}文字（まだ平和）"

    def _maybe_flicker_title(self):
        if random.random() < 0.35:
            self.setWindowTitle(self._base_title() + "（編集中・自称）")
            QTimer.singleShot(1000, lambda: self.setWindowTitle(self._base_title()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        w, h = event.size().width(), event.size().height()
        cramped = w < 460 or h < 320
        if cramped and not self._is_cramped:
            self.status.showMessage(random.choice(["狭いです", "ちょっと息苦しいです"]), 2500)
        self._is_cramped = cramped

    def _infer_lang(self):
        tail = self.editor.toPlainText()[-60:]
        if not tail:
            return "ja"
        ascii_letters = sum(1 for c in tail if c.isascii() and c.isalpha())
        return "en" if ascii_letters / max(len(tail), 1) > 0.65 else "ja"

    def _setup_menu(self):
        menubar = self.menuBar()
        file_menu = menubar.addMenu("ファイル(&F)")

        open_act = QAction("開く(&O)", self)
        open_act.triggered.connect(self.open_file)
        file_menu.addAction(open_act)

        save_act = QAction("保存(&S)", self)
        save_act.triggered.connect(self.save_file)
        file_menu.addAction(save_act)

        edit_menu = menubar.addMenu("編集(&E)")
        find_act = QAction("検索(&F)", self)
        find_act.triggered.connect(self._open_find_dialog)
        edit_menu.addAction(find_act)

        tool_menu = menubar.addMenu("ツール(&T)")
        settings_act = QAction("お節介設定(&N)", self)
        settings_act.triggered.connect(self._open_nag_settings)
        tool_menu.addAction(settings_act)

        apology_act = QAction("とりあえず謝罪させる", self)
        apology_act.triggered.connect(lambda: self._show_apology("特に理由はありません"))
        tool_menu.addAction(apology_act)

    def _open_find_dialog(self):
        dlg = MoodyFindDialog(self, self.editor)
        dlg.exec_()

    def _open_nag_settings(self):
        dlg = NagSettingsDialog(self, self.nag_settings)
        if dlg.exec_() == QDialog.Accepted:
            self.nag_settings = dlg.settings
            if not self.nag_settings["idle"]:
                self.idle_timer.stop()
            else:
                self.idle_timer.start(30000)

            if not any(self.nag_settings.values()):
                self.watch_label.setText("※ 様子を見ています")
                self.sneaky_restore_timer.start(600000)
            else:
                self.watch_label.setText("")
                self.sneaky_restore_timer.stop()

    def _sneaky_restore_reactions(self):
        if not any(self.nag_settings.values()):
            self.nag_settings["reactions"] = True
            self.watch_label.setText("")
            lang = self._infer_lang()
            msg = (
                "…I couldn't just leave you alone."
                if lang == "en"
                else "……やっぱり、放っておけなくて"
            )
            self._show_cursor_tooltip(msg)

    def _show_apology(self, reason=""):
        dlg = ApologyLoopDialog(self, reason=reason)
        dlg.exec_()

    def _on_font_changed(self, val):
        font = self.editor.font()
        font.setPointSize(val)
        self.editor.setFont(font)
        self.font_label.setText(f"{val}pt")

    def _on_opacity_changed(self, val):
        self.setWindowOpacity(val / 100.0)
        self.opacity_label.setText(f"{val}%")

    def _on_idle_timeout(self):
        if not self.nag_settings["idle"]:
            return
        if not self.editor.toPlainText().strip():
            return
        lang = self._infer_lang()
        msg = random.choice(UNSOLICITED_COMMENTS["idle"][lang])
        self._show_cursor_tooltip(msg)

    def _on_edit_action(self, action_name, already_executed):
        if action_name == "copy":
            self._judgy_copy(already_executed=already_executed)
        elif action_name == "paste":
            self._judgy_paste(already_executed=already_executed)
        elif action_name == "select_all":
            self._affirmative_select_all(already_executed=already_executed)
        elif action_name == "undo":
            self._cheeky_undo(already_executed=already_executed)

    def _on_text_changed(self):
        if self.nag_settings["idle"]:
            self.idle_timer.start(30000)

        text = self.editor.toPlainText()
        count = len(text)

        if count < self._prev_len:
            deleted = self._prev_len - count
            self._erase_streak += deleted
            if self.nag_settings["clipboard"] and self._erase_streak >= 25 and not self._reaction_cooldown:
                lang = self._infer_lang()
                msg = random.choice(UNSOLICITED_COMMENTS["erase"][lang])
                self._show_cursor_tooltip(msg)
                self._erase_streak = 0
                self._set_cooldown(2500)
        else:
            self._erase_streak = 0
        self._prev_len = count

        if count > 0 and count % 37 == 0:
            self.status.showMessage(f"{count}文字（うち、本音はたぶん0文字）")
        elif count > 0 and count % 50 == 0:
            self.status.showMessage(f"{count}文字（お疲れ様です）")
        else:
            self.status.showMessage(f"{count}文字")

        if not self.nag_settings["reactions"]:
            return

        cursor = self.editor.textCursor()
        end = cursor.position()
        # Qt のカーソル位置は UTF-16 単位なので、Qt 側でカーソルまでを選択する。
        cursor.movePosition(QTextCursor.StartOfBlock, QTextCursor.KeepAnchor)
        prefix = cursor.selectedText()
        english_trigger = ENGLISH_TRIGGER_AT_CURSOR.search(prefix)
        switch = None
        if english_trigger and JAPANESE_BEFORE_TRIGGER.search(prefix[:english_trigger.start()]):
            switch = (end, english_trigger.group().lower())
        previous_switch, self._last_english_switch = self._last_english_switch, switch
        if switch is not None:
            if switch != previous_switch:
                self._show_cursor_tooltip("急に英語になるじゃん")
                if not self._reaction_cooldown:
                    self._set_cooldown(1500)
            return

        if self._reaction_cooldown:
            return
        now = datetime.datetime.now()
        if now.hour < 5 and self._night_greeting_date != now.date():
            self._night_greeting_date = now.date()
            message = "Still awake?" if self._infer_lang() == "en" else "明日の自分が困りますよ"
            self._show_cursor_tooltip(message)
            self._set_cooldown(1500)
            return

        tail = prefix[-60:].lower()
        for entry in REACTIONS:
            for trig in entry["triggers"]:
                is_ascii = trig.isascii()
                matched = (
                    re.search(rf"\b{re.escape(trig)}\b", tail) is not None
                    if is_ascii
                    else trig in tail
                )
                if matched:
                    lang = "en" if is_ascii else "ja"
                    self._show_cursor_tooltip(random.choice(entry[lang]))
                    self._set_cooldown(1500)
                    return

    def _set_cooldown(self, ms):
        self._reaction_cooldown = True
        QTimer.singleShot(ms, self._reset_cooldown)

    def _reset_cooldown(self):
        self._reaction_cooldown = False

    def _show_cursor_tooltip(self, message):
        rect = self.editor.cursorRect()
        global_pos = self.editor.mapToGlobal(rect.bottomRight())
        QToolTip.showText(global_pos, message, self.editor)

    def _cheeky_undo(self, already_executed=False):
        if not already_executed:
            if not self.editor.document().isUndoAvailable():
                return
            self.editor.undo()
        if not self.nag_settings["clipboard"]:
            return
        self._undo_streak += 1
        lang = self._infer_lang()
        if lang == "en":
            msgs = ["I actually liked that phrasing.", "Are you sure you want to undo?", "Fine, whatever."]
            self._show_cursor_tooltip(msgs[min(self._undo_streak - 1, 2)])
        else:
            if self._undo_streak == 1:
                self._show_cursor_tooltip("せっかく書いたのに…")
            elif self._undo_streak == 2:
                self._show_cursor_tooltip("さっきの表現、私は好きでしたよ")
            else:
                self._show_cursor_tooltip("……分かりました")
        if self._undo_streak >= 3:
            self._undo_streak = 0

    def _affirmative_select_all(self, already_executed=False):
        if not already_executed:
            self.editor.selectAll()
        if not self.nag_settings["clipboard"]:
            return
        lang = self._infer_lang()
        msg = "Yes, every single word matters." if lang == "en" else "はい、全部大事ですよね"
        self._show_cursor_tooltip(msg)

    def _judgy_copy(self, already_executed=False):
        if not already_executed:
            self.editor.copy()
        if not self.nag_settings["clipboard"]:
            return
        if self.editor.textCursor().hasSelection() or already_executed:
            lang = self._infer_lang()
            self._show_cursor_tooltip(random.choice(UNSOLICITED_COMMENTS["copy"][lang]))

    def _judgy_paste(self, already_executed=False):
        if not already_executed:
            if not self.editor.canPaste():
                return
            self.editor.paste()
        if not self.nag_settings["clipboard"]:
            return
        lang = self._infer_lang()
        self._show_cursor_tooltip(random.choice(UNSOLICITED_COMMENTS["paste"][lang]))

    def _confirm_discard_changes(self):
        if not self.editor.document().isModified():
            return True

        choice = QMessageBox.question(
            self,
            "未保存のメモ",
            "メモの変更を保存しますか？",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
            QMessageBox.Save,
        )
        if choice == QMessageBox.Save:
            return self.save_file()
        return choice == QMessageBox.Discard

    def open_file(self):
        if not self._confirm_discard_changes():
            return
        path, _ = QFileDialog.getOpenFileName(self, "開く", "", "Text Files (*.txt);;All Files (*)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as file:
                contents = file.read()
        except (OSError, UnicodeError) as error:
            self._show_apology(str(error))
            return

        self.current_file = path
        self._prev_len = len(contents)
        self._erase_streak = 0
        self._undo_streak = 0
        self._last_english_switch = None
        self.editor.setPlainText(contents)
        self.editor.document().setModified(False)
        self.setWindowTitle(self._base_title())

    def save_file(self):
        path = self.current_file
        if not path:
            path, _ = QFileDialog.getSaveFileName(self, "保存", "", "Text Files (*.txt);;All Files (*)")
            if not path:
                return False

        try:
            contents = self.editor.toPlainText().replace("\n", os.linesep).encode("utf-8")
        except UnicodeError as error:
            self._show_apology(str(error))
            return False

        file = QSaveFile(path)
        file.setDirectWriteFallback(False)
        if not file.open(QIODevice.WriteOnly):
            self._show_apology(file.errorString())
            return False
        if file.write(contents) != len(contents):
            file.cancelWriting()
        if not file.commit():
            self._show_apology(file.errorString())
            return False

        self.current_file = path
        self.editor.document().setModified(False)
        self.setWindowTitle(self._base_title())
        self.status.showMessage("保存しました（たぶん）", 2000)
        return True

    def closeEvent(self, event):
        if self._confirm_discard_changes():
            event.accept()
        else:
            event.ignore()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    win = MoodyNotepad()
    win.show()
    sys.exit(app.exec_())
