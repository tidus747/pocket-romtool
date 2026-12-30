"""Portable identity, isolation, GUI registration and firmware reporting."""

import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from pocket import devices, saves
from pocket.catalog import plan
from pocket.device_panel import Compatibility, DevicePanel, check
from pocket.gui import Window, STYLE
from pocket.library import Library, key
from pocket.storage import Store
from pocket.ui import Connection


def ignore(_):
    pass


class Devices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch("pocket.storage.STATE", self.root / "state"))
        self.mount = self.root / "mounted"
        self.other = self.root / "other"
        for root in (self.mount, self.other):
            (root / "psx").mkdir(parents=True)
            (root / "psx/game.state3").write_bytes(root.name.encode())
            (root / "psx" / (root.name + ".chd")).write_bytes(b"rom")
        self.a, self.b = Store(self.mount), Store(self.other)
        self.lib = Library(self.root / "state/index.db")

    def test_registration_is_opt_in_portable_and_repeatable(self):
        cards = [self.a, self.b]
        self.assertEqual(devices.inspect(cards), [None, None])
        self.assertFalse(devices.attach(cards))
        self.assertFalse(list(self.root.rglob(devices.MARKER)))
        old = saves.snapshot(self.a, saves.Save("psx/game.state3", "Slot 3", 7, ""))
        original = saves.vault(self.a)
        device = devices.register(cards, [None, None])
        self.assertEqual(device, self.b.device_id)
        self.assertNotEqual(key(self.a), key(self.b))
        self.assertTrue((original / old / "snapshot.json").is_file())
        self.assertFalse(saves.history(self.a))
        new = saves.snapshot(self.a, saves.Save("psx/game.state3", "Slot 3", 7, ""))
        self.a.edit("psx/game.state3", b"mounted", b"later")
        before = self.a.history()
        marker = self.mount / devices.MARKER
        data = marker.read_bytes()
        self.assertEqual(set(json.loads(data)), {"version", "device", "card"})
        devices.register(cards, devices.inspect(cards))
        self.assertEqual(marker.read_bytes(), data)
        moved = self.mount.rename(self.root / "different")
        swapped = [Store(self.other), Store(moved)]
        self.assertEqual(devices.attach(swapped), device)
        self.assertEqual(key(swapped[1]), key(self.a))
        self.assertNotIn(new, saves.history(swapped[0]))
        self.assertIn(new, saves.history(swapped[1]))
        self.assertEqual(swapped[1].history(), before)
        saves.restore(swapped[1], new)
        self.assertEqual((moved / "psx/game.state3").read_bytes(), b"mounted")

    def test_independent_libraries_at_same_path(self):
        first = devices.register([self.a], [None])
        self.lib.refresh(None, [self.a], False, ignore)
        oldkey = key(self.a)
        self.mount.rename(self.root / "away")
        self.other.rename(self.mount)
        replacement = Store(self.mount)
        second = devices.register([replacement], [None])
        self.assertNotEqual(oldkey, key(replacement))
        self.lib.refresh(None, [replacement], False, ignore)
        with patch.object(Store, "read", side_effect=AssertionError):
            for device, game in (
                (first, "mounted"),
                (second, "other"),
                (None, "other"),
            ):
                _, cards, _, views, _, _ = self.lib.restore([], ignore, device)
                self.assertEqual(cards[0].device_id, device or second)
                self.assertEqual(list(views[0].rows), [f"psx/{game}.chd"])

    def test_mismatch_and_clone(self):
        one = devices.register([self.a], [None])
        devices.register([self.b], [None])
        with self.assertRaises(ValueError):
            devices.inspect([self.a, self.b])
        with self.assertRaises(ValueError):
            devices.check_profile({"device_id": one}, devices.inspect([self.b]))
        with self.assertRaises(ValueError):
            devices.check_profile({"device_id": one}, [None])
        (self.other / devices.MARKER).write_bytes(
            (self.mount / devices.MARKER).read_bytes()
        )
        with self.assertRaises(ValueError):
            devices.inspect([self.a, self.b])
        clone = Store(self.other)
        devices.attach([clone])
        with self.assertRaises(ValueError):
            plan(self.a, clone, {}, {}, [])

    def test_partial_registration_and_no_overwrite(self):
        cards = [self.a, self.b]
        with patch.object(self.b, "put", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                devices.register(cards, [None, None])
        partial = devices.inspect(cards)
        self.assertIsNotNone(partial[0])
        self.assertIsNone(partial[1])
        with self.assertRaises(ValueError):
            devices.attach(cards)
        with self.assertRaises(ValueError):
            devices.register(cards, [None, None])
        self.assertEqual(devices.register(cards, partial), partial[0][0])
        self.assertEqual(self.a.card_id, partial[0][1])

    def test_corrupt_linked_or_replaced_marker(self):
        marker = self.mount / devices.MARKER
        marker.symlink_to(self.other / "psx/game.state3")
        with self.assertRaises(ValueError):
            devices.inspect([self.a])
        marker.unlink()
        for bad in [b"{}", b"a" * 513, b'{"version":1,"device":"../","card":"wrong"}']:
            marker.write_bytes(bad)
            with self.assertRaises(ValueError):
                devices.register([self.a], [None])
            self.assertEqual(marker.read_bytes(), bad)
        marker.unlink()
        devices.register([self.a], [None])

        def replace_marker(msg):
            if "temporal" in msg.lower() or "temp" in msg.lower():
                marker.write_bytes(b"corrupt")

        with self.assertRaises(ValueError):
            self.a.put("psx/new.chd", io.BytesIO(b"new"), progress=replace_marker)
        self.assertFalse((self.mount / "psx/new.chd").exists())
        self.assertFalse(list(self.mount.rglob("*.part")))
        with self.assertRaises(ValueError):
            devices.scope(Store(self.mount / "psx"), [self.a]).put(
                "test", io.BytesIO(b"other")
            )

    def test_route_profiles_and_compatibility(self):
        cards = [self.a, self.b]
        dev = devices.register(cards, [None, None])
        config = {}

        def profile(kind):
            return dict(profile="Home", root=self.a.root, root2=self.b.root, kind=kind)

        devices.remember(config, profile(0), cards, "Console A")
        devices.remember(config, profile(1), cards)
        self.assertEqual(len(config["profiles"]), 2)
        usb_key = config["last"]["profile_key"]
        devices.remember(config, dict(profile(0), profile_key=usb_key), cards)
        self.assertEqual(len(config["profiles"]), 2)
        self.assertEqual(config["last"]["profile_key"], "Home")
        self.assertIn("Console A", devices.label_for(config, dev))
        (self.other / "themes").mkdir()
        (self.mount / "bgmusic").mkdir()
        (self.mount / "ports").mkdir()
        xml = self.mount / ".emulationstation/es_settings.cfg"
        xml.parent.mkdir()
        xml.write_text('<string name="ThemeSet" value="Personal"/>')
        with patch.object(Store, "put", side_effect=AssertionError):
            result = check(cards, None, config["last"], ignore)
        self.assertTrue(result["theme_set_readable"])
        self.assertEqual((result["music"], result["themes"]), (1, 1))
        self.assertEqual(result["menus"], ["ports"])
        dlg = Compatibility(None, result)
        self.addCleanup(dlg.close)
        self.assertEqual(set(dlg.data()["tested"].values()), {"untested"})
        dlg.fields["music"].setCurrentIndex(1)
        self.assertEqual(dlg.data()["tested"]["music"], "pass")
        for private in [
            self.a.root,
            dev,
            self.b.card_id,
            "Personal",
            "Console A",
            "game.state3",
        ]:
            self.assertNotIn(private, json.dumps(dlg.data()))

    def test_registration_from_gui(self):
        w = Window()
        self.addCleanup(w.close)
        w.config_path = self.root / "profiles.json"
        w.config = {}
        w.library = self.lib
        w.show()

        def wait():
            stop = time.monotonic() + 10
            while w.busy and time.monotonic() < stop:
                self.app.processEvents()
                time.sleep(0.005)
            self.assertFalse(w.busy)

        profile = dict(kind=1, root=self.a.root, root2=self.b.root, profile="Test")
        w.open_connection(Connection(w, profile))
        wait()
        self.assertFalse(w.cards[0].device_id)
        panel = DevicePanel(w)
        panel.show()
        self.addCleanup(panel.close)
        with (
            patch(
                "pocket.device_panel.QInputDialog.getText", return_value=("Kirby", True)
            ),
            patch("pocket.device_panel.ask", return_value=True),
        ):
            panel.register.click()
            wait()
        code = w.cards[0].device_id
        self.assertTrue(code)
        self.assertIn("Kirby", w.manager.text())
        saved = json.loads(w.config_path.read_text())
        self.assertEqual(saved["profiles"]["Test"]["device_id"], code)
        with patch("pocket.gui.ask", return_value=True):
            w.connect_dialog()
            wait()
        self.assertTrue(w.offline)
        self.assertIn("Kirby", w.manager.text())
        self.assertFalse(w.syncbtn.isEnabled())
        dlg = Connection(w, saved["last"])
        dlg.profiles.setCurrentIndex(dlg.profiles.count() - 1)
        self.assertNotIn("profile_key", dlg.config())
        self.assertNotEqual(dlg.config()["profile"], "Test")
        dlg.close()

    def test_cli_inspect_apply_and_legacy(self):
        import subprocess
        import sys

        def cli(action, *args):
            result = subprocess.check_output(
                [sys.executable, "-m", "pocket", action, self.mount, *args],
                env=dict(os.environ, XDG_STATE_HOME=str(self.root / "cli")),
            )
            return json.loads(result)

        self.assertIsNone(cli("identify")[0]["device_id"])
        self.assertFalse((self.mount / devices.MARKER).exists())
        subprocess.run(
            [sys.executable, "-m", "pocket", "save-backup", self.mount, "--apply"],
            check=True,
            env=dict(os.environ, XDG_STATE_HOME=str(self.root / "cli")),
            stdout=subprocess.PIPE,
        )
        ids = cli("identify", "--root2", self.other, "--apply")
        self.assertTrue(ids[0]["device_id"])
        self.assertEqual(ids[0]["device_id"], ids[1]["device_id"])
        self.assertNotEqual(ids[0]["card_id"], ids[1]["card_id"])
        self.assertEqual(cli("save-history"), {})
        self.assertEqual(len(cli("save-history", "--legacy-history")), 1)

    def test_cumulative_copy_progress(self):
        from pocket.catalog import execute
        from pocket.storage import CHUNK

        progress = []
        files = {"psx/D1.chd": 2 * CHUNK, "psx/D2.chd": CHUNK}
        for path, size in files.items():
            (self.mount / path).write_bytes(b"a" * size)
        execute(self.a, self.b, (files, {}), progress.append)
        self.assertEqual(
            [x.split(" · ")[0] for x in progress if " / " in x],
            [f"{i}.0 / 3.0 MiB" for i in [1, 2, 3]],
        )
