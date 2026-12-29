"""Regression tests for the modal saves window and cancellable scans."""

import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from pocket import i18n, saves, storage
from pocket.gui import Window
from pocket.panels import Saves
from pocket.storage import Store


class SlotProgress(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        state = patch.object(storage, "STATE", home / "state")
        state.start()
        self.addCleanup(state.stop)
        self.root = home / "card"
        (self.root / "gba").mkdir(parents=True)
        for i in range(120):
            (self.root / f"gba/Test {i}.state2").write_bytes(b"progress")
        (self.root / "gba/Test 0.state2.png").write_bytes(b"preview")
        self.store = Store(self.root)
        self.window = Window()
        self.addCleanup(self.window.close)
        self.dialog = Saves(
            self.window,
            {"SD 1": (self.store, {}), "SD 2": (Store(self.root / "gba"), {})},
        )
        self.addCleanup(self.dialog.close)
        self.dialog.show()

    def wait(self, until=None):
        deadline = time.monotonic() + 10
        while not (until() if until else not self.window.busy):
            self.app.processEvents()
            if time.monotonic() > deadline:
                self.fail("Save dialog did not finish")
            time.sleep(0.005)

    def test_cancel_inside_folder_retry_and_switch(self):
        dlg = self.dialog
        original = self.store.entry_stats

        def slow(*args):
            for entry in original(*args):
                time.sleep(0.005)
                yield entry

        ticks = []
        timer = QTimer(dlg)
        timer.timeout.connect(lambda: ticks.append(True))
        timer.start(10)
        with patch.object(self.store, "entry_stats", slow):
            dlg.load()
            activity = dlg.pages.currentWidget()
            self.wait(lambda: " 32 " in activity.detail.text())
            self.assertTrue(activity.isVisible())
            self.assertIn("gba", activity.detail.text())
            self.assertTrue(ticks)
            activity.stop.click()
            self.wait()
        timer.stop()
        self.assertEqual(dlg.rows.rowCount(), 0)
        self.assertTrue(dlg.reload.isEnabled())
        dlg.reload.click()
        self.wait()
        self.assertEqual(dlg.rows.rowCount(), 120)
        self.assertTrue(dlg.rows.items[0].preview)
        dlg.source.setCurrentIndex(1)
        self.wait()
        self.assertEqual(dlg.rows.items[0].path, "Test 0.state2")

    def test_selection_backup_updates_history_without_rescanning(self):
        dlg = self.dialog
        dlg.load()
        self.wait()
        dlg.grid.selectRow(0)
        self.assertEqual(dlg.selected()[0].path, "gba/Test 0.state2")
        with (
            patch("pocket.panels.ask", return_value=True),
            patch("pocket.panels.warn") as warn,
            patch.object(saves, "discover") as scan,
        ):
            dlg.backup(False)
            self.wait()
            warn.assert_not_called()
            scan.assert_not_called()
        key = dlg.history.currentData()
        self.assertIn(key, dlg.versions)
        self.assertEqual(dlg.versions[key]["path"], "gba/Test 0.state2")
        dlg.search.setText("Test 42.")
        self.assertEqual(dlg.rows.rowCount(), 1)
        self.assertIsNone(dlg.history.currentData())

    def test_scoped_slots_and_shared_override(self):
        (self.root / "psx").mkdir()
        (self.root / "psx/Disc.state1").write_bytes(b"state")
        (self.root / "saves").mkdir()
        (self.root / "saves/Shared.srm").write_bytes(b"shared")
        self.window.systems = ("psx",)
        dlg = Saves(self.window, {"PC": (self.store, {})})
        self.addCleanup(dlg.close)
        dlg.show()
        with patch.object(
            self.store, "entry_stats", wraps=self.store.entry_stats
        ) as calls:
            dlg.load()
            self.wait()
            self.assertEqual([c.args[0] for c in calls.call_args_list], ["", "psx"])
        self.assertEqual([e.path for e in dlg.entries], ["psx/Disc.state1"])
        dlg.limit.click()
        self.wait()
        self.assertEqual(len(dlg.entries), 122)
        self.assertIn("saves/Shared.srm", [e.path for e in dlg.entries])

    def test_same_folder_progress_and_mtimes(self):
        with (
            patch.object(i18n, "LANG", "en"),
            patch.object(self.store, "stat", wraps=self.store.stat) as calls,
        ):
            messages = []
            items = saves.discover(self.store, progress=messages.append)
            self.assertLess(calls.call_count, 10)
            self.assertTrue(any("32 saves" in m for m in messages))
            self.assertIn("120 saves", messages[-1])
            self.assertEqual(
                items[0].modified, int((self.root / items[0].path).stat().st_mtime)
            )

    def test_history_has_separate_progress(self):
        item = saves.discover(self.store)[0]
        key = saves.snapshot(self.store, item)
        messages = []
        with patch.object(i18n, "LANG", "en"):
            history = saves.history(self.store, messages.append)
        self.assertIn(key, history)
        self.assertIn("Reading local history", messages[0])

    def test_large_table_and_search(self):
        dlg = self.dialog
        dlg.current = self.store
        dlg.entries = [
            saves.Save(f"gba/Test {n}.state3", "Slot 3", 1024) for n in range(25000)
        ]
        dlg.render()
        self.assertEqual(dlg.rows.rowCount(), 25000)
        self.assertEqual(dlg.rows.index(24999, 0).data(), "gba/Test 24999.state3")
        dlg.search.setText("24999")
        self.assertEqual(dlg.rows.rowCount(), 1)
