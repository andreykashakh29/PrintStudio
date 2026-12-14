"""Проверка орфографии в полях ввода: красное подчёркивание и варианты по правому клику."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QSyntaxHighlighter, QTextCharFormat, QColor, QTextCursor
from PySide6.QtWidgets import QPlainTextEdit, QMenu

from . import offline


class SpellHighlighter(QSyntaxHighlighter):
    def __init__(self, doc):
        super().__init__(doc)
        self.enabled = True
        self.fmt = QTextCharFormat()
        self.fmt.setUnderlineColor(QColor("#E5484D"))
        self.fmt.setUnderlineStyle(QTextCharFormat.SpellCheckUnderline)

    def highlightBlock(self, text):
        if not self.enabled or not text:
            return
        try:
            for s, e, w in offline.misspelled_spans(text):
                self.setFormat(s, e - s, self.fmt)
        except Exception:
            self.enabled = False


class SpellEdit(QPlainTextEdit):
    def __init__(self, *a):
        super().__init__(*a)
        self.hl = None
        self._spell_on = False

    def set_spellcheck(self, on):
        self._spell_on = on
        if on and self.hl is None:
            self.hl = SpellHighlighter(self.document())
        if self.hl:
            self.hl.enabled = on
            self.hl.rehighlight()

    def contextMenuEvent(self, e):
        menu = self.createStandardContextMenu()
        if self._spell_on:
            cur = self.cursorForPosition(e.pos())
            cur.select(QTextCursor.WordUnderCursor)
            word = cur.selectedText()
            if word and offline.is_misspelled(word):
                first = menu.actions()[0] if menu.actions() else None
                sugg = offline.suggestions(word)
                if not sugg:
                    a = menu.addAction("Нет вариантов")
                    a.setEnabled(False)
                    menu.insertAction(first, a)
                for s in sugg:
                    a = menu.addAction(s)
                    f = a.font()
                    f.setBold(True)
                    a.setFont(f)
                    a.triggered.connect(lambda _=False, s=s, c=QTextCursor(cur): self._replace(c, s))
                    menu.insertAction(first, a)
                add = menu.addAction(f"Добавить «{word}» в словарь")
                add.triggered.connect(lambda: self._learn(word))
                menu.insertAction(first, add)
                menu.insertSeparator(first)
        menu.exec(e.globalPos())

    def _replace(self, cur, s):
        cur.beginEditBlock()
        cur.insertText(s)
        cur.endEditBlock()

    def _learn(self, word):
        offline._checker(offline.word_lang(word)).word_frequency.load_words([word.lower()])
        from . import core
        d = core.settings().setdefault("user_words", [])
        if word.lower() not in d:
            d.append(word.lower())
            core.settings().save()
        if self.hl:
            self.hl.rehighlight()
