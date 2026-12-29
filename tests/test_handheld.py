import json
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

from pocket import i18n, saves, storage, toolings
from pocket.catalog import scan
from pocket.demo import poster
from pocket.storage import Store


class Handheld(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.card = self.root / "card"
        self.card.mkdir()
        state = patch.object(storage, "STATE", self.root / "vault")
        state.start()
        self.addCleanup(state.stop)
        self.store = Store(self.card)
        self.item = "gba/My Game.state2"
        self.file = self.card / self.item
        self.file.parent.mkdir()
        self.file.write_bytes(b"progress")
        self.preview = Path(str(self.file) + ".png")
        self.preview.write_bytes(poster("Test"))
        (self.card / "gba/My Game.gba").write_bytes(b"demo")

    def test_filter(self):
        for suffix in [
            ".state",
            ".state.auto",
            ".sav",
            ".srm",
            ".state2.bak",
            ".rtc",
            ".mcr",
            ".mcd",
            ".SRM",
        ]:
            (self.file.parent / ("My Game" + suffix)).write_bytes(b"demo")
        self.file.with_name("Other.sav").symlink_to(self.file)
        items = saves.discover(self.store, scan(self.store)[0])
        self.assertEqual(len(items), 9)
        self.assertTrue(all(i.game == "gba/My Game.gba" for i in items))
        self.assertEqual(
            {i.kind for i in items},
            {"Slot 2", "Auto", "Slot 0", "SAV", "SRM", "MCR", "MCD", "RTC"},
        )
        self.assertEqual([i.preview for i in items if i.preview], [self.item + ".png"])

    def test_ambiguity(self):
        (self.card / "gb").mkdir()
        (self.card / "gb/My Game.gb").write_bytes(b"demo")
        (self.card / "My Game.srm").write_bytes(b"unknown")
        items = saves.discover(self.store, scan(self.store)[0])
        self.assertFalse(next(i for i in items if i.kind == "SRM").game)

    def test_restore_and_undo(self):
        item = saves.discover(self.store)[0]
        key = saves.snapshot(self.store, item)
        self.file.write_bytes(b"new")
        self.preview.write_bytes(b"changed")
        undo = saves.restore(self.store, key)
        self.assertEqual(self.file.read_bytes(), b"progress")
        self.assertEqual(self.preview.read_bytes(), poster("Test"))
        saves.restore(self.store, undo)
        self.assertEqual(self.file.read_bytes(), b"new")
        self.assertEqual(self.preview.read_bytes(), b"changed")

    def test_missing_destination(self):
        key = saves.snapshot(self.store, saves.discover(self.store)[0])
        self.file.unlink()
        self.preview.unlink()
        saves.restore(self.store, key)
        self.assertEqual(self.file.read_bytes(), b"progress")

    def test_corruption(self):
        key = saves.snapshot(self.store, saves.discover(self.store)[0])
        (saves.vault(self.store) / key / (self.item + ".png")).write_bytes(b"x")
        self.file.write_bytes(b"new")
        with self.assertRaises(ValueError):
            saves.restore(self.store, key)
        self.assertEqual(self.file.read_bytes(), b"new")

    def test_tampering(self):
        key = saves.snapshot(self.store, saves.discover(self.store)[0])
        manifest = saves.vault(self.store) / key / "snapshot.json"
        info = json.loads(manifest.read_text())
        info["path"] = "../escape.srm"
        manifest.write_text(json.dumps(info))
        with self.assertRaises(ValueError):
            saves.restore(self.store, key)

    def test_demo_cli(self):
        def run(*args):
            return subprocess.check_output(
                [sys.executable, "-m", "pocket", *args],
                text=True,
                env={**os.environ, "XDG_STATE_HOME": str(self.root / "state")},
            )

        self.assertIn("Slot 2", run("saves", self.card))
        run("save-backup", self.card)
        self.assertEqual(json.loads(run("save-history", self.card)), {})
        run("save-backup", self.card, "--apply")
        key = next(iter(json.loads(run("save-history", self.card))))
        self.file.write_bytes(b"after")
        run("save-restore", self.card, "--id", key)
        self.assertEqual(self.file.read_bytes(), b"after")
        run("save-restore", self.card, "--id", key, "--apply")
        self.assertEqual(self.file.read_bytes(), b"progress")

    def test_pack(self):
        for folder in ("bgmusic", "splash", "launchimages"):
            (self.card / folder).mkdir()
        files = self.root / "pack"
        files.mkdir()
        original = poster("Original")
        (self.card / "splash/splash.png").write_bytes(original)
        (files / "splash.png").write_bytes(poster("New"))
        (files / "loading.png").write_bytes(poster("New"))
        (files / "Demo.ogg").write_bytes(b"OggS" + "test".encode())
        plan = toolings.pack_plan(self.store, files)
        self.assertFalse((self.card / "bgmusic/Demo.ogg").exists())
        toolings.apply_pack(self.store, plan)
        self.assertTrue(
            (self.card / "launchimages/loading.jpg")
            .read_bytes()
            .startswith(b"\xff\xd8")
        )
        self.assertIn("Demo.ogg", toolings.audio_locations(self.store)["bgmusic"])
        self.store.restore(next(iter(self.store.history())))
        self.assertEqual((self.card / "splash/splash.png").read_bytes(), original)
        with self.assertRaises(FileExistsError):
            toolings.pack_plan(self.store, files)

    def test_scripts(self):
        (self.card / "ports").mkdir()
        for file in toolings.BUNDLED.glob("*.sh"):
            data = toolings.script_data(file)
            rel = toolings.install_script(self.store, "ports", file.name, data)
            self.assertTrue(os.access(self.card / rel, os.X_OK))
            self.assertEqual((self.card / rel).read_bytes(), data)
            with self.assertRaises(FileExistsError):
                toolings.install_script(self.store, "ports", file.name, data)
        self.assertEqual(len(list((self.card / "ports").glob("*.sh"))), 3)
        with self.assertRaises(ValueError):
            toolings.install_script(self.store, "ports", "../bad.sh", b"")

    def test_fragment(self):
        xml = ET.fromstring(toolings.menu_fragment("/roms2"))
        self.assertEqual(xml.findtext("path"), "/roms2/toolings")
        self.assertEqual(xml.findtext("command"), "/bin/sh %ROM%")
        with self.assertRaises(ValueError):
            toolings.menu_fragment("/../bad")

    def test_language(self):
        self.addCleanup(i18n.configure, "es")
        i18n.configure("en")
        self.assertEqual(i18n.tr("Partidas y slots"), "Saves and slots")
        i18n.configure("es")
        self.assertEqual(i18n.tr("Partidas y slots"), "Partidas y slots")
