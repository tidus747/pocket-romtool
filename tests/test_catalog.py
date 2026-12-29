import io
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pocket import storage
from pocket.catalog import Game, apply_metadata, compare, execute, export, plan, scan
from pocket.custom import assets, install, prepare, theme_files
from pocket.demo import poster
from pocket.providers import lookup
from pocket.storage import Store


class Library(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        state = patch.object(storage, "STATE", self.root / "state")
        state.start()
        self.addCleanup(state.stop)
        self.a = self.root / "pc"
        self.b = self.root / "sd"
        for root in (self.a, self.b):
            (root / "psx").mkdir(parents=True)
        self.x = Store(self.a)
        self.y = Store(self.b)
        self.p = "psx/Único.chd"
        (self.a / self.p).write_bytes(b"test")
        self.xml = self.a / "psx/gamelist.xml"

    def operations(self):
        a, b = scan(self.x)[0], scan(self.y)[0]
        return plan(self.x, self.y, a, b, list(a))

    def test_compare(self):
        (self.b / self.p).write_bytes(b"dest")
        a, b = scan(self.x)[0], scan(self.y)[0]
        self.assertEqual(compare(a, b, self.x, self.y)[self.p], "unchecked")
        self.assertEqual(compare(a, b, self.x, self.y, True)[self.p], "conflict")
        with self.assertRaises(ValueError):
            self.operations()

    def test_stale(self):
        ops = self.operations()
        (self.b / self.p).write_bytes(b"user")
        with self.assertRaises(FileExistsError):
            execute(self.x, self.y, ops)
        self.assertEqual((self.b / self.p).read_bytes(), b"user")

    def test_bundles(self):
        for name, value in [
            ("Game.m3u", "Disc.cue"),
            ("Disc.cue", 'FILE "Track 01.bin" BINARY'),
            ("Track 01.bin", "data"),
        ]:
            (self.a / "psx" / name).write_text(value)
        rows, errs = scan(self.x)
        self.assertFalse(errs)
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(rows["psx/Game.m3u"].parts), 3)
        execute(self.x, self.y, self.operations())
        self.assertEqual(scan(self.y), scan(self.x))

    def test_incomplete(self):
        (self.a / "psx/bad.m3u").write_text("../x.chd")
        self.assertTrue(scan(self.x)[1])
        with self.assertRaises(ValueError):
            self.operations()

    def test_xml(self):
        raw = '<gameList><!--note--><game id="a"><path>./Único.chd</path><rating>0</rating><other>ok</other></game></gameList>'.encode()
        self.xml.write_bytes(raw)
        apply_metadata(
            self.x,
            "psx",
            [(self.p, {"rating": "0.8", "desc": "a & b"}, {"image": poster("Demo")})],
        )
        rows, errors = scan(self.x)
        self.assertFalse(errors)
        self.assertEqual(rows[self.p].missing, ["thumbnail"])
        self.assertEqual(rows[self.p].data["rating"], "0")
        self.assertIn("<!--note-->", self.xml.read_text())
        self.assertIn("<other>ok</other>", self.xml.read_text())
        ops = self.operations()
        self.assertFalse((self.b / self.p).exists())
        execute(self.x, self.y, ops)
        self.assertEqual(scan(self.y)[0][self.p].data["desc"], "a & b")
        self.assertEqual(self.operations(), ({}, {}))
        self.x.restore(next(iter(self.x.history())))
        self.assertEqual(self.xml.read_bytes(), raw)

    def test_bad_text_rejected_before_upload(self):
        original = b"<gameList/>"
        self.xml.write_bytes(original)
        for text in ["bad\x01", "bad\x00", "bad\uffff"]:
            with self.assertRaisesRegex(ValueError, "U\\+"):
                apply_metadata(
                    self.x, "psx", [(self.p, {"desc": text}, {"image": poster("Demo")})]
                )
        self.assertEqual(self.xml.read_bytes(), original)
        self.assertFalse((self.a / "psx/media").exists())
        self.assertFalse(self.x.history())

    def test_concurrent_xml_change_at_publication(self):
        self.xml.write_bytes(b"<gameList/>")
        external = b"<gameList><!--external--></gameList>"
        events = []

        def progress(stage):
            events.append(stage)
            if "Comprobando original" in stage:
                self.xml.write_bytes(external)

        with self.assertRaises(ValueError):
            apply_metadata(
                self.x,
                "psx",
                [(self.p, {"name": "Texto & más <OK>"}, {})],
                progress=progress,
            )
        self.assertTrue(any("Verificando temporal" in msg for msg in events))
        self.assertEqual(self.xml.read_bytes(), external)
        self.assertFalse(list(self.a.rglob("*.part")))

    def test_backup_guard(self):
        id = self.x.edit("psx/gamelist.xml", None, b"<gameList/>")
        self.xml.write_text("<gameList />")
        with self.assertRaises(ValueError):
            self.x.restore(id)
        with self.assertRaises(ValueError):
            apply_metadata(self.x, "psx", [], expected=None)

    def test_new_restore(self):
        id = self.x.edit("psx/gamelist.xml", None, b"<gameList/>")
        self.x.restore(id)
        self.assertFalse(self.xml.exists())

    def test_malformed(self):
        self.xml.write_text("<gameList>")
        rows, errors = scan(self.x)
        self.assertTrue(errors and rows[self.p].issue)
        with self.assertRaises(ValueError):
            self.operations()

    def test_symlink(self):
        (self.b / "outside").symlink_to(self.a)
        for rel in ("../escape", "/absolute", "outside/path", "psx/../t", "a\\b"):
            with self.assertRaises(ValueError):
                self.y.put(rel, io.BytesIO(b"x"))

    def test_bad_image(self):
        self.xml.write_text(
            "<gameList><game><path>Único.chd</path><image>./x.jpg</image></game></gameList>"
        )
        rows, errors = scan(self.x)
        self.assertTrue(errors)
        self.assertIn("image", rows[self.p].missing)

    def test_csv(self):
        g = Game("psx/1.chd", 1, dict(name="=1+1"))
        self.assertIn("'=1+1", export([g], "csv"))
        self.assertNotIn("'=1+1", export([g], "json"))

    def test_visual(self):
        (self.a / "launchimages").mkdir()
        path = "launchimages/loading.png"
        (self.a / path).write_bytes(poster("One"))
        self.assertEqual(list(assets(self.x)), [path])
        old, new = prepare(self.x, path, poster("Two"))
        key = self.x.edit(path, old, new)
        self.x.restore(key)
        self.assertEqual(self.x.read(path), old)

    def test_theme(self):
        folder = self.root / "my-theme"
        folder.mkdir()
        (folder / "theme.xml").write_text("<theme/>")
        files = theme_files(folder)
        install(self.x, files)
        with self.assertRaises(ValueError):
            install(self.x, files)

    def test_provider(self):
        g = Game("psx/Example (Spain) (Disc 1).chd", 1)
        self.assertIn("Named_Boxarts/Example%20", lookup(g, "libretro")[0][2])
        with (
            patch.dict(os.environ, IGDB_CLIENT_ID="demo", IGDB_TOKEN="demo"),
            patch(
                "pocket.providers.request",
                return_value=b'[{"id":1,"name":"Example","rating":86,"summary":"Review"}]',
            ) as req,
        ):
            _, values, _ = lookup(g, "igdb")[0]
            self.assertEqual(values["rating"], "0.86")
            self.assertIn(b"platforms = (7)", req.call_args.args[1])

    def test_failure_cleanup(self):
        with patch.object(self.x, "digest", return_value="bad"):
            with self.assertRaises(OSError):
                self.x.put("psx/test.chd", io.BytesIO(b"test"))
        self.assertFalse(list(self.a.rglob("*.part")))

    def test_comparison_export(self):
        (self.b / "psx/Zeta.chd").write_bytes(b"test")
        left, right = scan(self.x)[0], scan(self.y)[0]
        states = compare(left, right, self.x, self.y)
        rows = [left.get(p) or right[p] for p in states]
        data = json.loads(export(rows, "json", (states, left, right)))
        self.assertEqual([r["sync_state"] for r in data], ["pc", "device"])
        self.assertEqual(data[0]["title"], "Único")
        self.assertIsNone(data[0]["device_missing"])
        self.assertIn("image", data[1]["device_missing"])
