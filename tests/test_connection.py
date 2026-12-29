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

    def test_cancel_read(self):
        w = self.window

        def read(step):
            for _ in range(500):
                step("SD 2 · /roms2\n1/5 · gba")
                time.sleep(0.01)

        results = []
        w.work("Reading", read, results.append, activity=True, cancellable=True)
        dialog = w.findChild(Activity)
        self.wait(lambda: "gba" in dialog.detail.text())
        self.assertTrue(dialog.stop.isEnabled())
        dialog.last -= 10
        dialog.tick()
        self.assertIn("10 s", dialog.clock.text())
        dialog.stop.click()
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
