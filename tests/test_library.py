"""Cross-session behaviour, independent systems, and stale-data safeguards."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from pocket.catalog import scan
from pocket.demo import poster
from pocket.gui import Window
from pocket.library import Library
from pocket.storage import Store
from pocket.ui import Cancelled, Connection


def ignore(_):
    pass


class PersistentLibrary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = patch.dict(os.environ, HOME=tmp.name, XDG_CONFIG_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.lib = Library(self.home / "state" / "library.sqlite3")
        for root in ("pc", "one", "two"):
            base = self.home / root
            (base / "psx/Disc").mkdir(parents=True)
            (base / "psx/Disc/Game.chd").write_bytes(b"game")
            (base / "psx/gamelist.xml").write_text(
                f"<gameList><game><path>./Disc/Game.chd</path><name>{root}</name><image>./images/game.png</image></game></gameList>"
            )
            (base / "psx/images").mkdir()
            (base / "psx/images/game.png").write_bytes(poster(root))
        (self.home / "two/gba").mkdir()
        (self.home / "two/gba/Other.gba").write_bytes(b"more")
        self.pc = Store(self.home / "pc")
        self.cards = [Store(self.home / n) for n in ("one", "two")]

    def read(self, scope=None, verify=False, step=ignore):
        return self.lib.refresh(self.pc, self.cards, verify, step, scope)

    def test_scoped_updates_deletes_and_nested_art(self):
        left, views = self.read()
        self.assertEqual(self.lib.updated, 4)
        self.assertEqual(views[0].states["psx/Disc/Game.chd"], "blocked")
        with patch("pocket.library.scan", side_effect=AssertionError):
            self.assertEqual(self.read(), (left, views))
        self.assertEqual(self.lib.reused, 4)
        (self.home / "one/psx/Disc/New.chd").write_bytes(b"new")
        (self.home / "two/psx/images/game.png").unlink()
        (self.home / "two/gba/Other.gba").unlink()
        (self.home / "two/gba").rmdir()
        _, focused = self.read(["psx"])
        self.assertEqual((self.lib.updated, self.lib.reused), (2, 1))
        self.assertIn("psx/Disc/New.chd", focused[1].rows)
        self.assertNotIn("image", focused[2].rows["psx/Disc/Game.chd"].art)
        self.assertIn("gba/Other.gba", self.lib.restore([], ignore)[3][0].rows)
        self.read()
        self.assertNotIn("gba/Other.gba", self.lib.restore([], ignore)[3][0].rows)

    def test_cancellation_rolls_back_all_cards(self):
        self.read()
        before = self.lib.restore([], ignore)
        for root in ("pc", "one", "two"):
            (self.home / root / "psx/New.chd").write_bytes(b"new")

        def stop(text):
            if text.endswith(" · SQLite"):
                raise Cancelled

        with self.assertRaises(Cancelled):
            self.read(step=stop)
        self.assertEqual(self.lib.restore([], ignore), before)
        with patch.object(self.cards[1], "entry_stats", side_effect=OSError("gone")):
            with self.assertRaises(OSError):
                self.read()
        self.assertEqual(self.lib.restore([], ignore), before)
        self.read()

    def test_offline_never_touches_stores_or_preserves_verified_status(self):
        left, views = self.read(verify=True)
        path = "psx/Disc/Game.chd"
        self.assertEqual(views[1].states[path], "equal")
        self.assertEqual(self.lib.path.stat().st_mode & 0o777, 0o600)
        for folder in ("pc", "one", "two"):
            (self.home / folder).rename(self.home / (folder + "-gone"))
        with patch.object(Store, "__init__", side_effect=AssertionError):
            _, cards, saved, offline, names, _ = Library(self.lib.path).restore(
                [], ignore
            )
        self.assertEqual(saved, left)
        self.assertEqual(names, {"psx", "gba"})
        self.assertEqual([v.rows[path].name for v in offline[1:]], ["one", "two"])
        self.assertEqual(offline[1].states[path], "unchecked")
        self.assertEqual(len(cards), 2)

    def test_fresh_comparison_and_edited_metadata(self):
        left, views = self.read()
        path = "psx/Disc/Game.chd"
        xml = self.home / "pc/psx/gamelist.xml"
        xml.write_text(xml.read_text().replace("<name>pc", "<name>new"))
        with self.assertRaises(ValueError):
            self.lib.plan(self.pc, self.cards[0], left, views[1].rows, [path], ignore)
        self.lib.edited(self.pc, left[path], {"name": "new"}, "updated")
        self.assertEqual(self.lib.restore([], ignore)[2][path].name, "new")
        self.read()
        self.assertEqual(self.lib.updated, 1)
        (self.home / "one/psx/Disc/Game.chd").write_bytes(b"diff")
        _, views = self.read(verify=True)
        self.assertEqual(views[1].states[path], "conflict")
        self.assertEqual(self.lib.reused, 0)

    def test_unavailable_database_falls_back_to_live_scan(self):
        self.lib.path.parent.mkdir()
        self.lib.path.write_bytes(b"broken database")
        left, _ = self.read()
        self.assertEqual(left, scan(self.pc)[0])
        self.assertTrue(self.lib.warning)
        self.assertEqual(self.lib.path.read_bytes(), b"broken database")

    def test_gui_offline_reconnect_and_disconnect(self):
        self.read()
        w = Window()
        self.addCleanup(w.close)
        w.config_path = self.home / "profiles.json"
        w.config = {"pc": str(self.home / "pc")}
        w.library = self.lib
        w.systems = ("psx",)
        w.show()

        def wait():
            until = time.monotonic() + 10
            while w.busy or (getattr(w, "art_job", None) and w.art_job.isRunning()):
                self.app.processEvents()
                if time.monotonic() > until:
                    self.fail("Desktop remained busy")
                time.sleep(0.005)
            self.app.processEvents()

        with patch("pocket.gui.warn") as warning:
            w.restore_library()
            wait()
            self.assertTrue(w.offline)
            self.assertTrue(w.cache_note.isVisible())
            w.card.setCurrentIndex(1)
            self.assertFalse(w.edit_button.isEnabled())
            self.assertFalse(w.syncbtn.isEnabled())
            self.assertFalse(w.verify_button.isEnabled())
            self.assertTrue(w.conn.isEnabled())
            w.edit()
            w.sync()
            w.query.setText("pc")
            self.assertEqual(w.visible, ["psx/Disc/Game.chd"])
            w.query.clear()
            dlg = Connection(
                w,
                {
                    "kind": 1,
                    "root": str(self.home / "one"),
                    "root2": str(self.home / "two"),
                },
            )
            w.open_connection(dlg)
            wait()
            self.assertFalse(w.offline)
            self.assertTrue(w.edit_button.isEnabled())
            w.card.setCurrentIndex(1)
            self.assertTrue(w.syncbtn.isEnabled())
            w.timer.stop()
            w.preview()
            wait()
            with patch("pocket.gui.ask", return_value=True):
                w.connect_dialog()
            wait()
            self.assertTrue(w.offline)
            self.assertTrue(w.combined)
            self.assertTrue(self.lib.preview(w.pc, "psx/images/game.png"))
            w.reload.click()
            wait()
            self.assertFalse(w.offline)
            self.assertFalse(w.cards)
            self.assertTrue(w.left)
            warning.assert_not_called()
