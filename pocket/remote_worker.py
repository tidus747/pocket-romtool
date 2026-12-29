"""One-shot read-only helper for Linux with Python 3.7+. No package imports."""

import hashlib
import json
import os
import stat
import sys
from contextlib import contextmanager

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
        children = []
        batch = []
        with os.scandir(fd) as entries:
            for entry in entries:
                name = entry.name
                if name.startswith("."):
                    continue
                attrs = entry.stat(follow_symlinks=False)
                is_dir = stat.S_ISDIR(attrs.st_mode)
                if depth == 0:
                    if (
                        not is_dir
                        or name.lower() in skip
                        or (systems and name not in systems)
                    ):
                        continue
                if is_dir:
                    if name.lower() in skip and name.lower() not in art:
                        continue
                    children.append(name)
                    batch.append([name, -1])
                elif stat.S_ISREG(attrs.st_mode):
                    batch.append([name, attrs.st_size])
                    xml = depth == 1 and name == "gamelist.xml"
                    descriptor = name.lower().endswith((".m3u", ".cue", ".gdi"))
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
        elif request["op"] == "hash":
            checksums(root, request["paths"])
        else:
            raise ValueError("Invalid operation")
        send("done")
    finally:
        os.close(root)


if __name__ == "__main__":
    main()
