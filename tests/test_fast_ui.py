"""Latency regressions in the Qt catalogue and metadata editor."""

import hashlib
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from pocket import storage
from pocket.catalog import Game, apply_metadata, scan
from pocket.demo import poster
from pocket.gui import Window
from pocket.storage import Store


class FastDesktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        state = patch.object(storage, "STATE", home / "backups")
        state.start()
        self.addCleanup(state.stop)
        self.root = home / "card"
        (self.root / "gba").mkdir(parents=True)
        for name in ("Game", "Other"):
            (self.root / "gba" / (name + ".gba")).write_bytes(b"demo")
        self.xml = self.root / "gba/gamelist.xml"
        self.xml.write_text(
            "<gameList><game><path>./Game.gba</path><image>./cover.png</image></game></gameList>"
        )
        (self.root / "gba/cover.png").write_bytes(poster("Demo"))
        w = self.window = Window()
        self.addCleanup(w.close)
        self.store = w.device = Store(self.root)
        w.show()
        w.refresh()
        self.wait()
        w.timer.stop()

    def wait(self):
        deadline = time.monotonic() + 8
        w = self.window
        while w.busy or (getattr(w, "art_job", None) and w.art_job.isRunning()):
            self.app.processEvents()
            if time.monotonic() > deadline:
                self.fail("UI did not finish")
            time.sleep(0.005)
        self.app.processEvents()

    def test_edit_while_cover_blocked_and_reuse(self):
        w = self.window
        gate = threading.Event()
        started = threading.Event()
        observed = []
        original = self.store.read

        def slow(path, *args):
            started.set()
            gate.wait(4)
            return original(path, *args)

        def inspect():
            observed.append(
                (
                    w.editor.isVisible(),
                    w.editor.name.text(),
                    w.editor.isEnabled(),
                    started.is_set(),
                )
            )
            w.editor.reject()
            gate.set()

        with (
            patch.object(self.store, "optional", wraps=self.store.optional) as xml,
            patch.object(self.store, "read", side_effect=slow) as read,
        ):
            QTimer.singleShot(200, inspect)
            w.edit()
            self.wait()
            self.assertEqual(observed, [(True, "Game", True, True)])
            self.assertEqual(read.call_count, 1)
            self.assertTrue(w.cover_cache)
            QTimer.singleShot(20, lambda: w.editor.reject())
            w.edit()
            self.assertEqual(read.call_count, 1)
            xml.assert_not_called()

    def test_save_updates_only_selected_game_and_keeps_conflict_guard(self):
        w = self.window

        def approve():
            w.editor.name.setText("Zen")
            w.editor.desc.setPlainText("Edited")
            w.editor.accept()

        with patch("pocket.gui.warn") as warning, patch.object(w, "refresh") as rescan:
            QTimer.singleShot(0, approve)
            w.edit()
            self.wait()
            warning.assert_not_called()
            rescan.assert_not_called()
        self.assertEqual(w.selected(), ["gba/Game.gba"])
        self.assertEqual(w.right["gba/Game.gba"].name, "Zen")
        self.assertEqual(
            w.right["gba/Other.gba"].xml_hash,
            hashlib.sha256(self.xml.read_bytes()).hexdigest(),
        )
        self.assertEqual(w.right, scan(self.store)[0])
        last = w.right["gba/Other.gba"].xml_hash
        self.xml.write_text("<gameList><!--other editor--></gameList>")
        with self.assertRaises(ValueError):
            apply_metadata(
                self.store,
                "gba",
                [("gba/Other.gba", {"name": "New"}, {})],
                True,
                expected_sha=last,
            )
        self.assertIn("other editor", self.xml.read_text())

    def test_no_xml_at_scan_then_external_create(self):
        self.xml.unlink()
        item = scan(self.store)[0]["gba/Game.gba"]
        self.xml.write_text("<gameList/>")
        with self.assertRaises(ValueError):
            apply_metadata(self.store, "gba", [], expected_sha=item.xml_hash)

    def test_large_virtual_library(self):
        w = self.window
        w.right = {
            f"gba/Game {i}.gba": Game(f"gba/Game {i}.gba", 1) for i in range(25000)
        }
        w.states = dict.fromkeys(w.right, "device")
        w.render()
        self.assertEqual(w.table.model().rowCount(), 25000)
        self.assertIn("24999", w.table.model().index(24999, 0).data())
        w.query.setText("24999")
        self.assertEqual(w.selected(), ["gba/Game 24999.gba"])
