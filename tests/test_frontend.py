import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from pocket import frontend as es
from pocket.demo import poster
from pocket.gui import Window, STYLE
from pocket.personalize import Resources
from pocket.storage import Store
from pocket.toolings import pack_plan


class Frontend(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch("pocket.storage.STATE", self.root / "state"))
        self.one, self.two = self.root / "roms", self.root / "roms2"
        (self.one / "bgmusic").mkdir(parents=True)
        (self.two / "launchimages").mkdir(parents=True)
        for name in ("Old", "New"):
            theme = self.two / "themes" / name / "psx"
            theme.mkdir(parents=True)
            (theme / "theme.xml").write_bytes(b"<theme/>")
        self.settings = self.one / ".emulationstation" / es.SETTINGS
        self.settings.parent.mkdir()
        self.original = (
            b'<config>\r\n<string name="ThemeSet" value="Old"/>\r\n</config>'
        )
        self.settings.write_bytes(self.original)
        self.cards = [Store(self.one), Store(self.two)]
        self.layout = es.discover(self.cards)
        self.themes = es.preferred(self.layout.themes)
        self.config = es.preferred(self.layout.settings)

    def test_per_resource_paths(self):
        self.assertEqual(self.themes.card, 2)
        self.assertEqual(self.config.card, 1)
        self.assertEqual(es.preferred(self.layout.music).card, 1)
        self.assertEqual(es.preferred(self.layout.images).card, 2)
        (self.one / "themes").mkdir()
        (self.two / "music").mkdir()
        layout = es.discover(self.cards)
        self.assertIsNone(es.preferred(layout.themes))
        self.assertIsNone(es.preferred(layout.music))
        self.assertIsNone(es.preferred(layout.music, "/stale"))
        self.assertEqual(es.preferred(layout.themes, self.themes.path).card, 2)
        manual = es.discover(self.cards, Store(self.one / "themes"))
        self.assertEqual(es.preferred(manual.themes).card, 1)
        self.assertIsNone(es.preferred(manual.music))

    def test_explicit_config_no_silent_fallback(self):
        missing = es.discover(self.cards, es_dir=str(self.root / "missing"))
        self.assertFalse(missing.settings)
        self.assertTrue(missing.warnings)
        (self.root / es.SETTINGS).write_bytes(self.original)
        external = es.discover(self.cards, es_dir=str(self.root / es.SETTINGS))
        self.assertEqual(
            es.preferred(external.settings).path, str(self.root / es.SETTINGS)
        )

    def test_legacy_fragments_preserve_every_other_byte(self):
        data = """\ufeff<?xml version="1.0" encoding="UTF-8"?>
<!-- <string name="ThemeSet" value="fake"/> ñ -->
<bool name="Audio" value="true"/>
<string value = 'A &amp; B' name='ThemeSet' />""".encode()
        parsed = es.parse_setting(data)
        self.assertEqual(parsed.name, "A & B")
        changed = parsed.change('Café & "Moon"')
        self.assertEqual(
            changed, data.replace(b"A &amp; B", 'Café &amp; "Moon"'.encode())
        )
        for invalid in [
            data + self.original,
            b'<string name="ThemeSet"/>',
            b"<config/>",
            b"<bad>",
            b"<!DOCTYPE config>" + self.original,
            b"\x00" + data,
        ]:
            with self.assertRaises(ValueError):
                es.parse_setting(invalid)

    def test_guard_invalid_theme_stale_settings_and_restore(self):
        before = es.current(self.config)
        for name in ("../New", ".hidden", "New/psx"):
            with self.assertRaises(ValueError):
                es.activate(self.themes, name, self.config, before)
        descriptor = self.two / "themes/New/psx/theme.xml"
        descriptor.write_bytes(b"<broken>")
        with self.assertRaises(ValueError):
            es.activate(self.themes, "New", self.config, before)
        descriptor.write_bytes(b"<theme/>")
        self.settings.write_bytes(self.original + b"\n")
        with self.assertRaises(ValueError):
            es.activate(self.themes, "New", self.config, before)
        self.assertFalse(self.config.store.history())
        changed = es.activate(self.themes, "New", self.config, es.current(self.config))
        ident = es.previous(self.config, changed)
        self.assertTrue(ident)
        self.settings.write_bytes(self.original + b" ")
        with self.assertRaises(ValueError):
            self.config.store.restore(ident)
        self.assertEqual(self.settings.read_bytes(), self.original + b" ")

    def test_mounted_links_ignored(self):
        (self.one / "themes").symlink_to(self.two / "themes")
        (self.two / ".emulationstation").symlink_to(self.settings.parent)
        layout = es.discover(self.cards)
        self.assertEqual(len(layout.themes), 1)
        self.assertEqual(len(layout.settings), 1)
        (self.two / "themes/Fake").symlink_to(self.two / "themes/New")
        self.assertNotIn("Fake", es.installed(self.themes))
        with self.assertRaises(ValueError):
            es.activate(self.themes, "Fake", self.config, es.current(self.config))

    def test_pack(self):
        pack = self.root / "pack"
        pack.mkdir()
        (pack / "loading.png").write_bytes(poster("Test"))
        (pack / "demo.ogg").write_bytes(b"OggStest")
        with self.assertRaises(ValueError):
            pack_plan(self.cards[1], pack, split=True)
        plan = pack_plan(
            self.cards[1], pack, audio=(self.cards[0], "bgmusic"), split=True
        )
        self.assertEqual(
            [(store, path) for store, path, *_ in plan],
            [
                (self.cards[1], "launchimages/loading.jpg"),
                (self.cards[0], "bgmusic/demo.ogg"),
            ],
        )

    def test_install_activate_and_undo(self):
        app = QApplication.instance() or QApplication([])
        app.setStyleSheet(STYLE)
        window = Window()
        self.addCleanup(window.close)
        window.config_path = self.root / "profiles.json"
        profile = {"root": str(self.one), "root2": str(self.two)}
        window.config = {"last": profile}
        window.set_cards(self.cards, 1)
        window.show()
        dialog = Resources(window, self.layout, profile)
        self.addCleanup(dialog.close)
        dialog.show()
        warn = self.enterContext(patch("pocket.gui.warn"))
        self.enterContext(patch("pocket.personalize.ask", return_value=True))

        def wait():
            stop = time.monotonic() + 8
            while window.busy and time.monotonic() < stop:
                app.processEvents()
                time.sleep(0.005)
            app.processEvents()
            self.assertFalse(window.busy)
            warn.assert_not_called()

        dialog.reload()
        wait()
        self.assertIn("Old", dialog.active.text())
        self.assertFalse(dialog.apply.isEnabled())
        dialog.save_paths()
        saved = json.loads(window.config_path.read_text())["last"]["destinations"]
        self.assertEqual(saved["themes"], str(self.two / "themes"))
        theme = self.root / "Café & Sky"
        theme.mkdir()
        (theme / "theme.xml").write_bytes(b"<theme/>")
        with patch(
            "pocket.personalize.QFileDialog.getExistingDirectory",
            return_value=str(theme),
        ):
            dialog.add.click()
            wait()
        self.assertEqual(self.settings.read_bytes(), self.original)
        self.assertEqual(dialog.themes.currentText(), theme.name)
        self.assertTrue(dialog.apply.isEnabled())
        dialog.apply.click()
        wait()
        self.assertEqual(
            self.settings.read_bytes(),
            self.original.replace(b"Old", "Café &amp; Sky".encode()),
        )
        self.assertTrue(dialog.undo.isEnabled())
        dialog.undo.click()
        wait()
        self.assertEqual(self.settings.read_bytes(), self.original)
        self.assertFalse(list(self.two.rglob(es.SETTINGS)))
        self.assertFalse(list(self.root.rglob("*.part")))
