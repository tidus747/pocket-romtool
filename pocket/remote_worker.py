"""One-shot read-only helper for Linux with Python 3.7+. No package imports."""

import hashlib
import json
import os
import stat
import sys
from contextlib import contextmanager

DISC_FOLDERS = {
    ".hidden",
    ".discs",
    ".disks",
    ".multidisc",
    ".multidisk",
    ".multi-disc",
    ".multi-disk",
}
MIB = 1024 * 1024
DIR = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY


def send(*record):
    sys.stdout.buffer.write(
        json.dumps(record, separators=(",", ":")).encode("ascii") + b"\n"
    )


@contextmanager
def directory(parent, name):
    fd = os.open(name, DIR, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def regular(parent, name):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("Not a regular file")
        yield stream


def descend(parent, path):
    fd = os.dup(parent)
    try:
        for name in path:
            if not name or name in (".", ".."):
                raise ValueError("Invalid path")
            child = os.open(name, DIR, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def inventory(root, request):
    skip = set(request["skip"])
    art = {"images", "media", "covers", "thumbnails", "downloaded_images"}
    remaining = 64 * MIB
    systems = request["systems"]

    def visit(fd, folder, depth, artwork=False):
        nonlocal remaining
        if depth > 64:
            raise ValueError("Depth limit")
        if depth == 1:
            send("dir", folder, [])
        children = []
        batch = []
        with os.scandir(fd) as entries:
            for entry in entries:
                name = entry.name
                if (
                    name.startswith(".")
                    and (depth == 0 or name.lower() not in DISC_FOLDERS)
                ) or (depth == 0 and systems and name not in systems):
                    continue
                attrs = entry.stat(follow_symlinks=False)
                is_dir = stat.S_ISDIR(attrs.st_mode)
                if depth == 0 and (not is_dir or name.lower() in skip):
                    continue
                if is_dir:
                    if name.lower() in skip and name.lower() not in art:
                        continue
                    children.append(name)
                    batch.append([name, -1])
                elif stat.S_ISREG(attrs.st_mode):
                    batch.append([name, attrs.st_size])
                    xml = depth == 1 and name == "gamelist.xml"
                    descriptor = name.lower().endswith(
                        (".m3u", ".m3u8", ".cue", ".gdi")
                    )
                    if not artwork and (xml or descriptor):
                        size = attrs.st_size
                        if size <= min(remaining, 24 * MIB if xml else MIB):
                            with regular(fd, name) as stream:
                                raw = stream.read(size + 1)
                            if len(raw) != size:
                                raise ValueError("File changed")
                            send("data", folder + "/" + name, size)
                            sys.stdout.buffer.write(raw)
                            remaining -= size
                else:
                    # Preserve symlinks as untrusted entries. Never follow them.
                    batch.append([name, -2])
                if len(batch) >= 128:
                    send("dir", folder, batch)
                    batch = []
        send("dir", folder, batch)
        for name in children:
            with directory(fd, name) as child:
                visit(
                    child,
                    folder + "/" + name if folder else name,
                    depth + 1,
                    artwork or name.lower() in art,
                )

    visit(root, "", 0)


def signature(system, entries, skip, report):
    """Fingerprint nested catalogue inputs, without reading ROM contents."""
    digest = hashlib.sha256()
    pending = [system]
    count = 0
    art = {"images", "media", "covers", "thumbnails", "downloaded_images"}
    while pending:
        folder = pending.pop()
        if folder.count("/") > 64:
            raise ValueError("Depth limit")
        children = []
        rows = []
        report(folder, count)
        for name, mode, size, modified in entries(folder):
            if name.startswith(".") and name.lower() not in DISC_FOLDERS:
                continue
            if stat.S_ISDIR(mode):
                if name.lower() in skip and name.lower() not in art:
                    continue
                children.append(folder + "/" + name)
                rows.append((name, "d"))
            elif stat.S_ISREG(mode):
                # Invalidate pre-disc-detail SQLite entries only for affected systems.
                if name.lower().endswith((".m3u", ".m3u8", ".cue", ".gdi")):
                    rows.append((name, "descriptor-v2"))
                rows.append((name, "f", size, modified))
            else:
                rows.append((name, "x"))
            count += 1
            if count % 512 == 0:
                report(folder, count)
        pending.extend(sorted(children, reverse=True))
        digest.update(
            json.dumps([folder, sorted(rows)], separators=(",", ":")).encode("ascii")
        )
    return digest.hexdigest()


def stamps(root, request):
    skip = set(request["skip"])
    systems = set(request["systems"])

    def entries(folder):
        fd = descend(root, folder.split("/"))
        try:
            with os.scandir(fd) as listing:
                for entry in listing:
                    st = entry.stat(follow_symlinks=False)
                    yield (
                        entry.name,
                        st.st_mode,
                        st.st_size,
                        (st.st_mtime_ns, st.st_ctime_ns),
                    )
        finally:
            os.close(fd)

    def report(folder, count):
        send("progress", folder, count)

    with os.scandir(root) as items:
        for entry in items:
            name = entry.name
            if (
                not name.startswith(".")
                and name.lower() not in skip
                and (not systems or name in systems)
                and entry.is_dir(follow_symlinks=False)
            ):
                send("stamp", name, signature(name, entries, skip, report))


def read_xml(root, system):
    if not system or "/" in system or system in (".", ".."):
        raise ValueError("Invalid system")
    try:
        with directory(root, system) as fd, regular(fd, "gamelist.xml") as stream:
            size = os.fstat(stream.fileno()).st_size
            if size > 24 * MIB:
                raise ValueError("XML too large")
            send("data", system + "/gamelist.xml", size)
            while size:
                block = stream.read(min(size, MIB))
                if not block:
                    raise ValueError("XML truncated")
                sys.stdout.buffer.write(block)
                size -= len(block)
    except FileNotFoundError:
        send("missing", system + "/gamelist.xml", None)


def checksums(root, paths):
    for i, path in enumerate(paths):
        parts = path.split("/")
        fd = descend(root, parts[:-1])
        try:
            with regular(fd, parts[-1]) as stream:
                h = hashlib.sha256()
                total = 0
                while True:
                    data = stream.read(MIB)
                    if not data:
                        break
                    h.update(data)
                    total += len(data)
                    if total % (8 * MIB) == 0:
                        send("progress", i, total)
                send("hash", i, h.hexdigest())
        finally:
            os.close(fd)


def main():
    request = json.load(sys.stdin)
    path = request["root"]
    if not path.startswith("/") or path == "/":
        raise ValueError("Invalid root")
    with directory(None, "/") as top:
        root = descend(top, path[1:].split("/"))
    try:
        if request["op"] == "index":
            inventory(root, request)
        elif request["op"] == "stamps":
            stamps(root, request)
        elif request["op"] == "xml":
            read_xml(root, request["system"])
        elif request["op"] == "hash":
            checksums(root, request["paths"])
        else:
            raise ValueError("Invalid operation")
        send("done")
    finally:
        os.close(root)


if __name__ == "__main__":
    main()
