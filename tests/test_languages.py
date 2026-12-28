"""The presentation locale must never change a decision or dispatch input."""
import re
import unittest
from unittest.mock import patch
from PyQt5 import sip
from PyQt5.QtWidgets import QApplication
import app
from game_text import translate
from i18n import set_language
from reference import demo
from engine import analyze
from ui_text import ui

CJK = re.compile(r'[\u4e00-\u9fff]')


class DemoWindow(app.Window):
    def setWindowTitle(self, _):
        super().setWindowTitle('Offline language fixture')


class Languages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication(['translations'])

    def setUp(self):
        set_language('zh')
        self.addCleanup(set_language, 'zh')
        for p in (patch.object(app.Reader, 'start'), patch.object(app.Writer, 'put'),
                  patch('app.QSettings'), patch('table_link.table_id', return_value=(11, 12, 13)),
                  patch('table_link.parked', return_value=False)):
            p.start()
            self.addCleanup(p.stop)
        self.w = DemoWindow(folder=app.ROOT / 'assets')
        self.w.timer.stop()
        self.w.watch.stop()
        self.w.setAttribute(app.Qt.WA_DontShowOnScreen)
        self.addCleanup(sip.delete, self.w)
        self.addCleanup(self.w.reader.finish)

    def test_active_session_and_winds_survive_round_trip(self):
        w = self.w
        w.room.setCurrentIndex(1)
        w.toggle_auto()
        w.auto.set_finish_after(True)
        task = w.reader.task
        w.language.click()
        self.assertIs(w.reader.task, task)
        self.assertTrue(w.auto.finish_after.is_set())
        self.assertEqual(w.room.currentText(), 'Silver · South')
        self.assertEqual(w.auto.lobby.mode, '四人南')
        self.assertEqual(w.style_name(), '攻守期望')
        self.assertEqual(w.style_box.currentText(), 'Balanced')
        self.assertEqual(w.language.text(), '中文')
        w.language.click()
        self.assertIs(w.reader.task, task)
        self.assertEqual(w.room.currentText(), '银之间 · 四人南')
        self.assertFalse(w.auto.stopped.is_set())

    def test_editor_and_demo_export(self):
        b = demo()
        report = analyze(b)
        w = self.w
        w.src = '示例'
        w.on_result(w.tag, '', b, report, '离线')
        w.language.click()
        self.assertNotRegex(w.writer.last, CJK)
        self.assertNotRegex(w.line.text()+w.footer.text(), CJK)
        self.assertIs(w.rep, report)
        self.assertEqual(w.writer.put.call_args.args[0], 'discards.csv')
        editor = app.Editor(b, w)
        self.assertEqual(editor.hand.text(), app.compact(b.hand))
        for label in editor.findChildren(app.QLabel):
            self.assertNotRegex(label.text(), CJK)
        editor.submit()
        self.assertEqual(editor.out.hand, b.hand)
        w.language.click()
        self.assertIn('立直', w.writer.last)
        self.assertEqual(w.writer.put.call_args.args[0], '牌河记录.csv')

    def test_common_messages_and_labels(self):
        set_language('en')
        for label in ['等待雀魂窗口 · 请让左屏牌桌保持可见','本场后停  ·  等待轮到自己',
                      '自动中 · 复核 · 碰白 → 切7万','已识别终局，等待第二帧确认',
                      '立直 → 切4筒','牌桌已关闭或更换 · 自动已停止','已暂停 · 点击开始读屏或打开示例']:
            self.assertNotRegex(ui(label), CJK)
        self.assertEqual(translate('切西'), 'Discard West')
        self.assertEqual(translate('切赤5筒'), 'Discard Red 5p')
        self.assertEqual(ui('攻守期望'), 'Balanced')
