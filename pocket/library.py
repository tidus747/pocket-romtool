"""Desktop catalogue. No cached row authorizes a transfer or a write."""

import hashlib
import json
import os
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass

from . import remote
from .cards import read_libraries
from .catalog import SKIP, Game, scan, system_folders
from .i18n import tr
from .remote_worker import signature

SCHEMA = """
CREATE TABLE IF NOT EXISTS systems (
    source TEXT, system TEXT, stamp TEXT, checked INTEGER, errors TEXT,
    PRIMARY KEY (source, system)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS games (
    source TEXT, system TEXT, path TEXT, details TEXT,
    PRIMARY KEY (source, system, path),
    FOREIGN KEY(source,system) REFERENCES systems ON DELETE CASCADE
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS session (
    id INTEGER PRIMARY KEY, sources TEXT, checked INTEGER
);
CREATE TABLE IF NOT EXISTS covers (
    source TEXT, system TEXT, path TEXT, preview BLOB, used INTEGER,
    PRIMARY KEY(source,system,path)
);
PRAGMA user_version=1;
"""


@dataclass(frozen=True)
class Snapshot:
    key: str
    root: str
    device_id: str = ""
    card_id: str = ""


def key(store):
    if isinstance(store, Snapshot):
        return store.key
    return hashlib.sha256(store.identity.encode()).hexdigest()


def encode(game):
    return json.dumps(
        [
            game.size,
            game.data,
            game.art,
            game.parts,
            game.issue,
            game.xml_hash,
            game.discs,
        ],
        separators=(",", ":"),
    )


def probe(store, systems, progress):
    """Reuse the directory listings on local and SFTP cache misses."""

    def report(folder, count):
        progress(tr("Comprobando cambios · {} entradas · {}").format(count, folder))

    if store.fast:
        try:
            stamps = {}
            request = dict(op="stamps", systems=list(systems or ()), skip=sorted(SKIP))
            with closing(remote.records(store, request)) as stream:
                for kind, name, value in stream:
                    if not isinstance(name, str):
                        raise remote.Unavailable
                    if kind == "progress" and isinstance(value, int):
                        report(name, value)
                    elif (
                        kind == "stamp"
                        and name not in stamps
                        and "/" not in name
                        and not name.startswith(".")
                        and (not systems or name in systems)
                        and isinstance(value, str)
                        and re.fullmatch("[0-9a-f]{64}", value)
                    ):
                        stamps[name] = "ssh:" + value
                    else:
                        raise remote.Unavailable
            store.backend = "SSH + Python"
            return stamps, store
        except remote.Unavailable:
            store.fast = False
            store.backend = "SFTP"
            progress(tr("Continuando por SFTP…"))

    view = remote.Inventory(store)
    with store.scan_reader() as reader:

        def entries(folder):
            listing = view.folders[folder] = []
            for name, mode, size, mtime in store.entry_stats(folder, reader):
                listing.append((name, mode, size))
                yield name, mode, size, mtime

        root = [(n, m, s) for n, m, s, _ in entries("")]
        names = system_folders(root, systems)
        stamps = {
            name: "fs:" + signature(name, entries, SKIP, report) for name in names
        }
    return stamps, view


class Library:
    def __init__(self, path):
        self.path = path
        self.warning = ""
        self.reused = self.updated = 0

    @contextmanager
    def connect(self):
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if not self.path.exists():
                os.close(
                    os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                )
        except OSError as exc:
            raise sqlite3.OperationalError(str(exc)) from exc
        with closing(sqlite3.connect(self.path, timeout=2)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                db.executescript(SCHEMA)
            elif version != 1:
                raise sqlite3.DatabaseError("Unsupported library version")
            db.execute(
                "CREATE TABLE IF NOT EXISTS devices (id TEXT PRIMARY KEY, sources TEXT, checked INTEGER)"
            )
            yield db

    @staticmethod
    def systems(db, source, scope):
        return {
            name: stamp
            for name, stamp in db.execute(
                "SELECT system, stamp FROM systems WHERE source=?", (source,)
            )
            if not scope or name in scope
        }

    @staticmethod
    def read(db, source, names, progress):
        rows, errors = {}, []
        for name in sorted(names):
            progress(tr("Leyendo índice local · {}").format(name))
            params = (source, name)
            data = db.execute(
                "SELECT errors FROM systems WHERE source=? AND system=?", params
            ).fetchone()
            if data is None:
                raise sqlite3.DatabaseError("Missing system")
            try:
                errors.extend(json.loads(data[0]))
                for path, fields in db.execute(
                    "SELECT path,details FROM games WHERE source=? AND system=?", params
                ):
                    game = Game(path, *json.loads(fields))
                    if (
                        game.system != name
                        or not isinstance(game.data, dict)
                        or not isinstance(game.parts, dict)
                    ):
                        raise sqlite3.DatabaseError("Invalid catalogue row")
                    rows[path] = game
                    if len(rows) % 1000 == 0:
                        progress(f"SQLite · {len(rows)} ROMs")
            except (TypeError, ValueError, AttributeError) as exc:
                raise sqlite3.DatabaseError("Invalid catalogue data") from exc
        return rows, errors

    def refresh(self, pc, cards, verify, step, systems=None):
        """Stage in memory, then commit all sources together after comparison."""
        self.reused = self.updated = 0
        self.warning = ""
        pending = []

        def load(store, systems, progress):
            source = key(store)
            stamps, view = probe(store, systems, progress)
            with self.connect() as db:
                db.execute("BEGIN")
                old = self.systems(db, source, systems)
                same = {s for s in stamps if not verify and stamps[s] == old.get(s)}
                rows, issues = self.read(db, source, same, progress)
            changed = stamps.keys() - same
            self.reused += len(same)
            self.updated += len(changed)
            fresh = {s: [] for s in changed}
            warnings = {s: [] for s in changed}
            if changed:
                found, errors = scan(view, changed, progress, strict=True)
                for game in found.values():
                    fresh[game.system].append(game)
                for issue in errors:
                    system = issue.split("/", 1)[0]
                    if system in warnings:
                        warnings[system].append(issue)
                rows.update(found)
                issues.extend(errors)
            pending.append(
                (source, stamps, fresh, warnings, old.keys() - stamps.keys())
            )
            return rows, issues

        try:
            result = read_libraries(pc, cards, verify, step, systems, loader=load)
        except sqlite3.Error as exc:
            self.warning = str(exc)
            return read_libraries(pc, cards, verify, step, systems)
        sources = [[key(s), s.root] if s else None for s in [pc, *cards]]
        # Keep the original session readable by older releases on downgrade.
        portable = [
            [key(s), s.root, s.device_id, s.card_id] if s else None
            for s in [pc, *cards]
        ]
        date = int(time.time())
        try:
            with self.connect() as db, db:
                db.execute("BEGIN IMMEDIATE")
                for source, stamps, fresh, warnings, removed in pending:
                    for name in removed | fresh.keys():
                        params = (source, name)
                        db.execute(
                            "DELETE FROM systems WHERE source=? AND system=?", params
                        )
                        db.execute(
                            "DELETE FROM covers WHERE source=? AND system=?", params
                        )
                    for name in stamps.keys() - fresh.keys():
                        db.execute(
                            "UPDATE systems SET checked=? WHERE source=? AND system=?",
                            (date, source, name),
                        )
                    for name, games in fresh.items():
                        step(tr("Guardando índice · {}").format(name))
                        db.execute(
                            "INSERT INTO systems VALUES(?,?,?,?,?)",
                            (
                                source,
                                name,
                                stamps[name],
                                date,
                                json.dumps(warnings[name]),
                            ),
                        )
                        db.executemany(
                            "INSERT INTO games VALUES(?,?,?,?)",
                            ((source, name, g.path, encode(g)) for g in games),
                        )
                db.execute(
                    "INSERT OR REPLACE INTO session VALUES(1,?,?)",
                    (json.dumps(sources), date),
                )
                if cards and cards[0].device_id:
                    db.execute(
                        "INSERT OR REPLACE INTO devices VALUES(?,?,?)",
                        (cards[0].device_id, json.dumps(portable), date),
                    )
                step(tr("Guardando índice · {}").format("SQLite"))
        except sqlite3.Error as exc:
            self.warning = str(exc)
        return result

    def restore(self, scope, step, device_id=None):
        """Load the last workspace without probing mounts or opening SSH."""
        if not self.path.is_file():
            return None
        with self.connect() as db:
            db.execute("BEGIN")
            if device_id:
                row = db.execute(
                    "SELECT sources,checked FROM devices WHERE id=?", (device_id,)
                ).fetchone()
            else:
                row = db.execute(
                    "SELECT sources,checked FROM session WHERE id=1"
                ).fetchone()
                if row:
                    # Recover the registered label only for the exact last session.
                    for data, stamp in db.execute(
                        "SELECT sources,checked FROM devices WHERE checked=?", (row[1],)
                    ):
                        if [
                            s[:2] if s else None for s in json.loads(data)
                        ] == json.loads(row[0]):
                            row = (data, stamp)
                            break
            if not row:
                return None
            pc, *cards = [
                Snapshot(*value) if value else None for value in json.loads(row[0])
            ]
            names = set()
            times = []

            def load(store, systems, progress):
                available = self.systems(db, store.key, None)
                names.update(available)
                selected = (
                    available.keys() & set(systems) if systems else available.keys()
                )
                times.extend(
                    t
                    for s, t in db.execute(
                        "SELECT system,checked FROM systems WHERE source=?",
                        (store.key,),
                    )
                    if s in selected
                )
                return self.read(db, store.key, selected, progress)

            left, views = read_libraries(pc, cards, False, step, scope, loader=load)
            return pc, cards, left, views, names, min(times, default=row[1])

    def edited(self, store, game, changes, digest):
        """Persist the edited card and force a fresh system scan next time."""
        source = key(store)
        try:
            with self.connect() as db, db:
                db.execute(
                    "UPDATE systems SET stamp=NULL WHERE source=? AND system=?",
                    (source, game.system),
                )
                row = db.execute(
                    "SELECT details FROM games WHERE source=? AND system=? AND path=?",
                    (source, game.system, game.path),
                ).fetchone()
                if row:
                    item = Game(game.path, *json.loads(row[0]))
                    item.data.update(changes)
                    item.xml_hash = digest
                    for k in ("image", "thumbnail"):
                        if k in changes:
                            item.art[k] = (
                                game.system + "/" + changes[k].removeprefix("./")
                            )
                    db.execute(
                        "UPDATE games SET details=? WHERE source=? AND system=? AND path=?",
                        (encode(item), source, game.system, game.path),
                    )
        except (sqlite3.Error, TypeError, ValueError) as exc:
            self.warning = str(exc)

    def preview(self, store, path, blob=None):
        """Keep only recently viewed thumbnails. Never persist full originals."""
        try:
            with self.connect() as db, db:
                params = (key(store), path.split("/", 1)[0], path)
                if blob is None:
                    row = db.execute(
                        "SELECT preview FROM covers WHERE source=? AND system=? AND path=?",
                        params,
                    ).fetchone()
                    return row[0] if row else None
                if len(blob) <= 1024 * 1024:
                    db.execute(
                        "INSERT OR REPLACE INTO covers VALUES(?,?,?,?,?)",
                        (*params, blob, time.time_ns()),
                    )
                    db.execute(
                        "DELETE FROM covers WHERE rowid IN (SELECT rowid FROM covers ORDER BY used DESC LIMIT -1 OFFSET 128)"
                    )
        except sqlite3.Error:
            pass

    @staticmethod
    def plan(source, target, left, right, paths, step):
        from .catalog import plan

        systems = {p.split("/", 1)[0] for p in paths}
        if not systems:
            return {}, {}
        current = []
        for store, previous in ((source, left), (target, right)):
            fresh, _ = scan(store, systems, step, strict=True)
            for path in paths:
                if fresh.get(path) != previous.get(path):
                    raise ValueError(
                        tr("La biblioteca cambió. Actualiza antes de copiar.")
                    )
            current.append(fresh)
        return plan(source, target, *current, paths, progress=step)
