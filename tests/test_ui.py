import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from pocket import storage
from pocket.gui import STYLE, Window, setup_demo
from pocket.ui import Connection, Editor


class Desktop(unittest.TestCase):
    def test_library(self):
        app = QApplication.instance() or QApplication([])
        app.setStyleSheet(STYLE)
        w = Window()
        old = storage.STATE
        self.addCleanup(setattr, storage, "STATE", old)
        self.addCleanup(w.close)
        w.show()
        setup_demo(w)
        # Let the worker acquire the GIL while Qt handles queued signals.
        loop = QEventLoop()
        timer = QTimer()

        def ready():
            if not w.busy and w.cover.pixmap() and not w.cover.pixmap().isNull():
                loop.quit()

        timer.timeout.connect(ready)
        timer.start(25)
        QTimer.singleShot(15000, loop.quit)
        loop.exec()
        timer.stop()
        self.assertFalse(w.busy)
        self.assertEqual(w.table.model().rowCount(), 14)
        self.assertEqual(w.name.text(), "Alpine Shift")
        self.assertFalse(w.cover.pixmap().isNull())
        w.choose_system("gba")
        self.assertEqual(w.table.model().rowCount(), 5)
        w.query.setText("Drift")
        self.assertEqual(len(w.visible), 1)
        dlg = Editor(w, w.left[w.visible[0]], None)
        dlg.rating.setText("8,5")
        self.assertEqual(dlg.values()["rating"], "0.85")
        con = Connection(w, {})
        con.fields["password"].setText("fiction")
        self.assertNotIn("password", con.config())
        self.assertFalse(w.open_button.isEnabled())
