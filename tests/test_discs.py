"""Small synthetic playlists, including the loose-PC / grouped-SD case."""

import csv
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QTreeWidget

from pocket.cards import read_libraries
from pocket.catalog import scan, compare, plan, execute, export, export_discs
from pocket.gui import Window
from pocket.library import Library
from pocket.storage import Store


def ignore(_):
    pass


class MultiDisc(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pc, self.sd, self.empty = [
            self.root / name for name in ("pc", "card", "blank")
        ]
        for base in [self.pc, self.sd, self.empty]:
            (base / "psx").mkdir(parents=True)
        self.a, self.b, self.c = map(Store, (self.pc, self.sd, self.empty))
        self.path = "psx/Example.m3u"
        self.names = [f"Example (Spain) (Disc {n}).chd" for n in range(1, 5)]
        for base in [self.pc, self.sd]:
            for n in self.names:
                (base / "psx" / n).write_bytes(n.encode())
        (self.sd / self.path).write_text(
            "#EXTM3U\r\n" + "\r\n".join("./" + n for n in self.names),
            encoding="utf-8-sig",
        )

    def test_loose_against_grouped(self):
        left, right = scan(self.a)[0], scan(self.b)[0]
        self.assertEqual(list(right), [self.path])
        game = right[self.path]
        self.assertEqual(game.disc_count, 4)
        self.assertEqual(
            game.size, sum((self.sd / p).stat().st_size for p in game.parts)
        )
        self.assertEqual(
            [d["path"] for d in game.discs], ["psx/" + n for n in self.names]
        )
        self.assertIn("Disc 3", left["psx/" + self.names[2]].display_name)
        for verify, state in [(False, "unchecked"), (True, "equal")]:
            result = compare(left, right, self.a, self.b, verify)
            self.assertEqual({result[p] for p in left}, {state})
            self.assertEqual(result[self.path], "device")
        self.assertEqual(plan(self.a, self.b, left, right, left), ({}, {}))
        reverse = plan(self.b, self.a, right, left, [self.path])
        self.assertEqual(list(reverse[0]), [self.path])
        execute(self.b, self.a, reverse)
        self.assertEqual(scan(self.a), scan(self.b))

    def test_only_absent_files_and_playlist_last(self):
        (self.pc / "psx" / self.names[2]).unlink()
        left, right = scan(self.a)[0], scan(self.b)[0]
        ops = plan(self.b, self.a, right, left, [self.path])
        self.assertEqual(list(ops[0]), ["psx/" + self.names[2], self.path])
        collision = self.pc / "psx" / self.names[1]
        collision.write_bytes(b"x" * collision.stat().st_size)
        self.assertEqual(
            compare(left, right, self.a, self.b, True)["psx/" + self.names[1]],
            "conflict",
        )
        for a, b, x, y in [
            (self.a, self.b, left, right),
            (self.b, self.a, right, left),
        ]:
            with self.assertRaises(ValueError):
                plan(a, b, x, y, x)
        self.assertFalse((self.pc / self.path).exists())

    def test_missing_and_exports(self):
        missing = "psx/" + self.names[2]
        (self.sd / missing).unlink()
        rows, errors = scan(self.b)
        game = rows[self.path]
        self.assertIn(missing, str(errors))
        self.assertTrue(game.issue)
        self.assertEqual((len(game.discs), game.disc_count), (4, 3))
        self.assertEqual(len(game.parts), 4)
        self.assertTrue(game.matches("disc 3"))
        self.assertEqual(
            json.loads(export([game], "json"))[0]["missing_files"], [missing]
        )
        exported = list(csv.DictReader(io.StringIO(export_discs([game], "csv"))))
        self.assertEqual(
            [d["status"] for d in exported],
            ["present", "present", "missing", "present"],
        )
        self.assertEqual(exported[2]["path"], missing)
        with self.assertRaises(ValueError):
            plan(self.b, self.c, rows, {}, [self.path])
        self.assertFalse(list((self.empty / "psx").iterdir()))

    def test_tracks_are_not_discs(self):
        folder = self.empty / "psx"
        (folder / ".hidden").mkdir()
        (folder / "lists").mkdir()
        (folder / "lists" / "Game.M3U8").write_text(
            '#EXTM3U\n#EXTINF:1,Disc 2\n"../.hidden/Disc 2.cue"\n..\\.hidden\\Disc 1.chd\n'
        )
        (folder / ".hidden/Disc 1.chd").write_bytes(b"one")
        (folder / ".hidden/Disc 2.cue").write_text(
            'FILE "Pista uno.bin" BINARY\nFILE\t"Dos.bin" BINARY'
        )
        (folder / ".hidden/Pista uno.bin").write_bytes(b"two")
        (folder / ".hidden/unrelated.chd").write_bytes(b"unused")
        path = "psx/lists/Game.M3U8"
        rows, errors = scan(self.c)
        self.assertEqual(list(rows), [path])
        self.assertEqual(rows[path].discs[0]["missing"], ["psx/.hidden/Dos.bin"])
        self.assertEqual(rows[path].disc_count, 1)
        (folder / ".hidden/Dos.bin").write_bytes(b"more")
        rows, errors = scan(self.c)
        self.assertFalse(errors)
        game = rows[path]
        self.assertEqual(game.disc_count, 2)
        self.assertEqual(len(game.parts), 5)
        self.assertEqual(len(game.discs[0]["files"]), 3)
        self.assertEqual(len(json.loads(export_discs([game], "json"))), 2)
        operations = plan(self.c, self.a, rows, scan(self.a)[0], [path])
        self.assertEqual(list(operations[0])[-1], path)
        execute(self.c, self.a, operations)
        self.assertEqual(scan(self.a)[0][path], game)

    def test_bad_references_do_not_escape_or_cross_cards(self):
        (self.empty / "psx/link.chd").symlink_to(self.sd / "psx" / self.names[0])
        for ref in [
            "link.chd",
            "../other/a.chd",
            "../psx/a.chd",
            "https://example.invalid/a.chd",
            str(self.sd / "psx" / self.names[0]),
            "Example.m3u",
        ]:
            (self.empty / self.path).write_text(ref)
            with patch.object(self.c, "read", wraps=self.c.read) as reads:
                rows, issues = scan(self.c)
            self.assertTrue(issues, ref)
            self.assertEqual(rows[self.path].disc_count, 0)
            self.assertEqual(set(rows[self.path].parts), {self.path})
            self.assertNotIn(ref, [c.args[0] for c in reads.call_args_list])

    def test_same_root_absolute_read_only(self):
        (self.sd / self.path).write_text(str(self.sd / "psx" / self.names[0]))
        rows, _ = scan(self.b)
        self.assertEqual(rows[self.path].disc_count, 1)
        self.assertTrue(rows[self.path].issue)
        with self.assertRaises(ValueError):
            plan(self.b, self.c, rows, {}, [self.path])

    def test_two_sd_and_cache(self):
        lib = Library(self.root / "index.db")

        def load():
            return lib.refresh(self.a, [self.c, self.b], False, ignore, ["psx"])

        left, views = load()
        self.assertEqual({views[0].states[p] for p in left}, {"unchecked"})
        self.assertEqual(load(), (left, views))
        self.assertEqual(lib.reused, 3)
        missing = "psx/" + self.names[2]
        (self.sd / missing).unlink()
        left, views = load()
        self.assertEqual(lib.updated, 1)
        self.assertEqual(views[0].states[missing], "pc")
        self.assertEqual(views[0].states[self.path], "blocked")
        restored = lib.restore(["psx"], ignore)[3][0].rows[self.path]
        self.assertEqual(restored.discs[2]["missing"], [missing])
        self.assertEqual(restored.disc_count, 3)

    def test_disc_browser(self):
        app = QApplication.instance() or QApplication([])
        window = Window()
        self.addCleanup(window.close)
        (self.sd / "psx" / self.names[2]).unlink()
        window.pc = self.a
        window.set_cards([self.c, self.b])
        window.left, window.views = read_libraries(self.a, window.cards, False, ignore)
        window.choose_card()
        window.show()
        window.pending.setCurrentIndex(window.pending.count() - 1)
        window.query.setText("Disc 3")
        self.assertEqual(window.selected(), [self.path])
        self.assertIn("3/4", window.disc_button.text())
        captured = []

        def collect():
            dialog = app.activeModalWidget()
            tree = dialog.findChild(QTreeWidget)
            for i in range(tree.topLevelItemCount()):
                item = tree.topLevelItem(i)
                captured.append((item.text(0), item.text(1), item.text(2)))
            dialog.accept()

        QTimer.singleShot(20, collect)
        window.disc_button.click()
        self.assertEqual(len(captured), 8)
        self.assertIn("Disc 3", captured[6][0])
        self.assertEqual(captured[6][1], "SD 2")
        self.assertNotEqual(captured[6][2], captured[7][2])
