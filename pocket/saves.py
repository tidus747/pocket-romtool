"""Version individual saves, never infer a restore target from a game title."""

import hashlib
import json
import re
import stat
import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import PurePosixPath as Path

from . import storage
from .storage import Store, relative

SAVE = re.compile(
    r"(.+)\.(srm|sav|rtc|psrm|mcr|mcd|sra|eep|fla|dsv|state(?:\d+|\.auto)?)$", re.I
)
IGNORE = {
    "bios",
    "media",
    "images",
    "themes",
    "screenshots",
    "bgmusic",
    "ports",
    "tools",
    "toolings",
    "videos",
    "music",
    "launchimages",
    "manuals",
    "thumbnails",
    "system volume information",
}


@dataclass(frozen=True)
class Save:
    path: str
    kind: str
    size: int
    game: str = ""
    preview: str = ""
    modified: int = 0


def kind(extension):
    extension = extension.lower()
    if extension.startswith("state"):
        return "Auto" if extension == "state.auto" else "Slot " + (extension[5:] or "0")
    return extension.upper()


def discover(store, games=None, progress=None):
    """Match exact content paths first, then unique basenames. Never merge disks."""
    exact = defaultdict(set)
    names = defaultdict(set)
    for game in (games or {}).values():
        for path in game.parts:
            for candidate in (Path(path), Path(path).with_suffix("")):
                exact[str(candidate).casefold()].add(game.path)
                names[candidate.name.casefold()].add(game.path)

    def visit(folder, depth):
        if depth > 40:
            raise ValueError("Too many subdirectories")
        if progress:
            progress(store.root + "/" + folder)
        listing = list(store.entries(folder))
        regular = {n for n, m, _ in listing if stat.S_ISREG(m)}
        for name, mode, size in listing:
            if name.startswith(".") or name.casefold() in IGNORE:
                continue
            path = relative(folder + "/" + name if folder else name)
            if stat.S_ISDIR(mode):
                yield from visit(path, depth + 1)
            elif stat.S_ISREG(mode) and (match := SAVE.fullmatch(name)):
                stem, ext = match.groups()
                matches = exact.get(
                    str(Path(path).with_suffix("")).casefold()
                ) or names.get(stem.casefold(), set())
                game = next(iter(matches)) if len(matches) == 1 else ""
                preview = (
                    path + ".png"
                    if name + ".png" in regular and ext.lower().startswith("state")
                    else ""
                )
                yield Save(
                    path,
                    kind(ext),
                    size,
                    game,
                    preview,
                    int(store.stat(path).st_mtime or 0),
                )

    return sorted(visit("", 0), key=lambda s: s.path.casefold())


def vault(store):
    return storage.STATE / "saves" / hashlib.sha256(store.identity.encode()).hexdigest()


def history(store):
    folder = vault(store)
    items = {}
    for entry in sorted(folder.glob("*/snapshot.json"), reverse=True):
        if entry.parent.is_symlink() or entry.is_symlink():
            continue
        info = json.loads(entry.read_text(encoding="utf-8"))
        path = relative(info["path"])
        if not SAVE.fullmatch(Path(path).name) or path != info["path"]:
            raise ValueError(path)
        keys = set(info["files"])
        if keys not in ({path}, {path, path + ".png"}):
            raise ValueError("Invalid snapshot")
        items[entry.parent.name] = info
    return items


def snapshot(store, item):
    if not SAVE.fullmatch(Path(item.path).name) or (
        item.preview and item.preview != item.path + ".png"
    ):
        raise ValueError(item.path)
    now = datetime.now(timezone.utc)
    key = now.strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:12]
    folder = vault(store) / key
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    local = Store(folder)
    meta = dict(asdict(item), created=now.isoformat(timespec="seconds"), files={})
    for path in filter(None, (item.path, item.preview)):
        store.path(path)
        before = store.stat(path)
        if not before.st_size:
            raise ValueError("Empty save: " + path)
        with store.open(path) as f:
            digest = local.put(path, f)
        if store.digest(path) != digest:
            raise ValueError("Changed during backup: " + path)
        meta["files"][path] = digest
        if path == item.path:
            meta.update(size=before.st_size, modified=int(before.st_mtime or 0))
    # A directory is visible to history only after all files have been verified.
    import io

    local.put(
        "snapshot.json",
        io.BytesIO(json.dumps(meta, ensure_ascii=False, indent=2).encode()),
    )
    return key


def restore(store, key):
    info = history(store)[key]
    source = Store(vault(store) / key)
    path = info["path"]
    for rel, checksum in info["files"].items():
        if source.digest(rel) != checksum:
            raise ValueError("Damaged backup: " + rel)
    current = {}
    for rel in (path, path + ".png"):
        try:
            current[rel] = store.digest(rel)
        except FileNotFoundError:
            pass
    if all(current.get(p) == v for p, v in info["files"].items()):
        return None
    if (
        path + ".png" in current
        and path not in current
        and path + ".png" in info["files"]
    ):
        raise ValueError("Orphan thumbnail at destination")
    recovery = None
    if path in current:
        recovery = snapshot(
            store,
            Save(
                path,
                info["kind"],
                0,
                info["game"],
                path + ".png" if path + ".png" in current else "",
            ),
        )
    for rel, digest in info["files"].items():
        if current.get(rel) == digest:
            continue
        with source.open(rel) as f:
            store.put(rel, f, previous_digest=current.get(rel), expected_digest=digest)
    return recovery


def command(args, store):
    if args.action == "save-history":
        print(json.dumps(history(store), indent=2, ensure_ascii=False))
        return
    if args.action == "save-restore":
        if not args.id:
            raise ValueError("--id required")
        print(history(store)[args.id])
        if args.apply:
            print("Recovery:", restore(store, args.id))
    else:
        items = discover(store)
        if args.path:
            items = [i for i in items if i.path == args.path]
            if not items:
                raise ValueError(args.path)
        for item in items:
            print(item.kind, item.size, item.path, sep="\t")
            if args.action == "save-backup" and args.apply:
                print(snapshot(store, item))
    if args.action != "saves" and not args.apply:
        print("Dry run · --apply")
