import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import paramiko
from PySide6.QtWidgets import QApplication

from pocket import trust
from pocket.cards import open_cards, read_libraries
from pocket.catalog import execute, plan
from pocket.gui import Window
from pocket.storage import Store
from pocket.ui import Activity, Connection


class ConnectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.key = paramiko.RSAKey.generate(2048)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = self.home = Path(tmp.name)
        env = patch.dict(os.environ, HOME=tmp.name, XDG_CONFIG_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.config = {
            "root": str(home / "card1"),
            "root2": str(home / "card2"),
            "kind": 1,
        }
        for folder in ("card1", "card2", "pc"):
            (home / folder / "gba").mkdir(parents=True)
            (home / folder / "gba/Twin.gba").write_text(folder)
        (home / "card2/gba/Second.gba").write_text("only on two")
        (home / "pc/gba/New.gba").write_text("new")
        self.cards = open_cards(self.config)
        self.pc = Store(home / "pc")
        self.window = Window()
        self.window.config = {}
        self.window.config_path = home / "profiles.json"
        self.addCleanup(self.window.close)
        self.window.show()

    def wait(self, until=None):
        deadline = time.monotonic() + 10
        while not (until() if until else not self.window.busy):
            self.app.processEvents()
            if time.monotonic() > deadline:
                self.fail("GUI did not finish")
            time.sleep(0.005)

    def test_connections_and_selectors(self):
        w = self.window
        w.pc = self.pc
        dlg = Connection(w, self.config)
        dlg.fields["password"].setText("do not save")
        dlg.on_connect = lambda: w.open_connection(dlg)
        dlg.show()
        dlg.accept()
        self.wait()
        self.assertNotIn("do not save", w.config_path.read_text())
        self.assertEqual(w.config["last"]["root2"], self.config["root2"])
        self.assertTrue(w.combined)
        self.assertEqual(w.table.model().columnCount(), 6)
        self.assertEqual(w.card_info("gba/Twin.gba"), "SD 1 + SD 2")
        self.assertEqual(w.states["gba/Twin.gba"], "blocked")
        self.assertEqual(w.preferred("gba/Second.gba")[0].root, self.config["root2"])
        self.assertFalse(w.syncbtn.isEnabled())
        w.card.setCurrentIndex(1)
        self.assertNotIn("gba/Second.gba", w.right)
        self.assertTrue(w.syncbtn.isEnabled())
        w.card.setCurrentIndex(2)
        self.assertEqual(w.visual.root, self.config["root2"])
        self.assertEqual(w.device.root, self.config["root2"])
        self.assertEqual(w.states["gba/Twin.gba"], "conflict")
        ops = plan(w.pc, w.device, w.left, w.right, ["gba/New.gba"])
        execute(w.pc, w.device, ops)
        self.assertFalse((self.home / "card1/gba/New.gba").exists())
        self.assertEqual((self.home / "card2/gba/New.gba").read_text(), "new")
        self.assertFalse(w.busy)

    def test_old_profile_and_overlap(self):
        old = {"root": self.config["root"], "kind": 1}
        dlg = Connection(self.window, old)
        self.assertEqual(dlg.config()["root2"], "")
        self.assertEqual(len(open_cards(old)), 1)
        for suffix in ("", "/gba", "/gba/.."):
            with self.assertRaises(ValueError):
                open_cards(dict(old, root2=old["root"] + suffix))

    def test_both_report_progress(self):
        messages = []
        left, views = read_libraries(self.pc, self.cards, True, messages.append)
        self.assertEqual(len(views), 3)
        for sd in ("SD 1", "SD 2"):
            self.assertTrue(
                any(m.startswith(sd) and "1/1 · gba" in m for m in messages)
            )
        self.assertEqual(len(left), 2)

    def test_select_before_connect_refresh_verify_and_switch(self):
        from pocket.ui import SystemPicker

        w = self.window
        w.pc = self.pc
        for base in ("card2", "pc"):
            path = self.home / base / "psx"
            path.mkdir()
            (path / "Game.chd").write_bytes(b"disc")
        dlg = Connection(w, self.config)
        dlg.fields["profile"].setText("Handheld")
        dlg.show()

        def only_psx(picker):
            from PySide6.QtCore import Qt

            picker.items["psx"].setCheckState(Qt.Checked)
            picker.apply.click()
            return picker.result()

        with (
            patch.object(SystemPicker, "exec", only_psx),
            patch.object(Store, "read", side_effect=AssertionError),
        ):
            dlg.pick_systems()
            self.wait()
        self.assertEqual(dlg.scope.text(), "psx")
        w.open_connection(dlg)
        self.wait()
        self.assertEqual(w.systems, ("psx",))
        self.assertEqual(w.states, {"psx/Game.chd": "unchecked"})
        self.assertEqual(w.views[1].states, {"psx/Game.chd": "pc"})
        self.assertEqual(w.config["profiles"]["Handheld"]["systems"], ["psx"])
        self.assertIn("psx", w.scope_button.text())
        w.card.setCurrentIndex(2)
        w.refresh(True)
        self.wait()
        self.assertEqual(w.states, {"psx/Game.chd": "equal"})
        self.assertEqual(w.selected(), ["psx/Game.chd"])
        self.assertEqual(list(w.left), ["psx/Game.chd"])
        self.assertEqual(list(w.right), ["psx/Game.chd"])
        w.query.setText("no match")

        def all_systems(picker):
            picker.all.click()
            return picker.result()

        with patch.object(SystemPicker, "exec", all_systems):
            w.scope_button.click()
            self.wait()
        self.assertIn("gba/Second.gba", w.visible)
        self.assertEqual(w.config["profiles"]["Handheld"]["systems"], [])
        self.assertIn("psx/Game.chd", w.visible)

    def test_multiple_systems_and_invalid_scope(self):
        from PySide6.QtCore import Qt
        from pocket.ui import SystemPicker, scope_names

        picker = SystemPicker(self.window, ["gba", "psx", "custom console"], ["psx"])
        picker.search.setText("custom")
        self.assertTrue(picker.items["psx"].isHidden())
        picker.items["custom console"].setCheckState(Qt.Checked)
        picker.apply.click()
        self.assertEqual(set(picker.systems), {"psx", "custom console"})
        self.assertEqual(scope_names("psx, gba, psx"), ["psx", "gba"])
        self.assertEqual(scope_names(""), [])
        for invalid in ("../gba", "/psx", "psx,,gba", ",", "bios", "hidden/game"):
            with self.assertRaises(ValueError):
                scope_names(invalid)

    def test_excluded_systems_never_visited(self):
        from pocket.cards import available_systems

        (self.home / "pc/psx").mkdir()
        (self.home / "pc/psx/Disc.chd").write_bytes(b"disc")
        (self.home / "card1/snes").mkdir()
        (self.home / "card2/bios").mkdir()
        (self.home / "card2/.hidden").mkdir()
        calls = []
        original = Store.entry_stats

        def checked(store, folder="", reader=None):
            calls.append(folder)
            return original(store, folder, reader)

        with patch.object(Store, "entry_stats", checked):
            self.assertEqual(
                available_systems(self.pc, self.cards, lambda _: None),
                {"psx", "gba", "snes"},
            )
            self.assertEqual(calls, ["", "", ""])
            left, views = read_libraries(
                self.pc, self.cards, True, lambda _: None, ["psx", "snes"]
            )
            self.assertNotIn("gba", calls)
            self.assertEqual(views[0].states, {"psx/Disc.chd": "pc"})
            files, changes = plan(
                self.pc, self.cards[0], left, views[1].rows, list(left)
            )
            self.assertEqual(list(files), ["psx/Disc.chd"])
            self.assertNotIn("gba", changes)
            calls.clear()
            left, views = read_libraries(
                self.pc, self.cards, False, lambda _: None, ["missing"]
            )
            self.assertEqual(views[0].states, {})
            self.assertEqual(calls, ["", "", ""])

    def test_cancel_during_disc_descriptors(self):
        from pocket.ui import Cancelled
        from pocket.catalog import scan

        for i in range(10):
            (self.home / f"pc/gba/{i}.cue").write_text(f'FILE "{i}.bin" BINARY')
            (self.home / f"pc/gba/{i}.bin").write_bytes(b"track")
        seen = []

        def update(message):
            if message.endswith(".cue"):
                seen.append(message)
                if len(seen) == 2:
                    raise Cancelled

        with self.assertRaises(Cancelled):
            scan(self.pc, ["gba"], update)
        self.assertEqual(len(seen), 2)
        self.assertEqual(len(scan(self.pc, ["gba"])[0]), 12)

    def test_change_scope_while_scanning(self):
        from pocket.ui import SystemPicker

        w = self.window
        w.pc = self.pc
        (self.home / "pc/psx").mkdir()
        (self.home / "pc/psx/Disc.chd").write_bytes(b"disc")
        scopes = []

        def slow(pc, cards, verify, step, systems):
            scopes.append(systems)
            if not systems:
                for _ in range(300):
                    step("PC\ngba")
                    time.sleep(0.005)
            return read_libraries(pc, cards, verify, step, systems)

        def only_psx(picker):
            from PySide6.QtCore import Qt

            picker.items["psx"].setCheckState(Qt.Checked)
            picker.apply.click()
            return picker.result()

        with (
            patch("pocket.gui.read_libraries", slow),
            patch.object(SystemPicker, "exec", only_psx),
        ):
            w.refresh()
            activity = w.findChild(Activity)
            self.wait(lambda: "gba" in activity.detail.text())
            activity.choose.click()
            self.wait()
        self.assertEqual(scopes, [(), ("psx",)])
        self.assertEqual(w.visible, ["psx/Disc.chd"])

    def test_cancel_read(self):
        w = self.window

        from threading import Event

        resume = Event()

        def read(step):
            step("SD 2 · /roms2\n1/5 · gba")
            resume.wait(4)
            step("SD 2 · /roms2\n2/5 · psx")

        results = []
        w.work("Reading", read, results.append, activity=True, cancellable=True)
        dialog = w.findChild(Activity)
        try:
            self.wait(lambda: "gba" in dialog.detail.text())
            self.assertTrue(dialog.stop.isEnabled())
            # Test inside the displayed second, away from float truncation at its boundary.
            with patch("pocket.ui.monotonic", return_value=dialog.last + 10.25):
                dialog.tick()
            self.assertIn("10 s", dialog.clock.text())
            dialog.stop.click()
        finally:
            resume.set()
            self.wait()
        self.assertEqual(results, [])
        self.assertTrue(w.centralWidget().isEnabled())

    def test_unknown_host_reject_accept_reconnect(self):
        calls = []

        def start(step):
            client = paramiko.SSHClient()
            trust.configure(client, "localhost", 2222, True)
            address = "[localhost]:2222"
            if address not in client.get_host_keys():
                trust.FirstContact().missing_host_key(client, address, self.key)
            self.assertTrue(client.get_host_keys().check(address, self.key))
            return address

        with patch("pocket.gui.ask", side_effect=[False, True]) as ask:
            for n in range(3):
                self.window.work("SSH", start, calls.append, activity=True)
                self.wait()
                self.assertEqual(trust.pins().exists(), n > 0)
            self.assertEqual(ask.call_count, 2)
            self.assertIn("SHA256:", ask.call_args[0][2])
        self.assertEqual(calls, ["[localhost]:2222"] * 2)
        self.assertEqual(trust.pins().stat().st_mode & 0o777, 0o600)
        self.assertFalse((self.home / ".ssh/known_hosts").exists())

    def test_changed_pin_and_invalid_host(self):
        trust.UnknownHost("test", self.key).remember()
        other = paramiko.RSAKey.generate(2048)
        with self.assertRaises(ValueError):
            trust.UnknownHost("test", other).remember()
        path = self.home / ".ssh/known_hosts"
        path.parent.mkdir()
        known = paramiko.HostKeys()
        known.add("test", other.get_name(), other)
        known.save(str(path))
        original = path.read_bytes()
        for host in ("test", "host,alias", "host\nother"):
            with self.assertRaises(ValueError):
                trust.configure(paramiko.SSHClient(), host, 22, True)
        self.assertEqual(path.read_bytes(), original)
