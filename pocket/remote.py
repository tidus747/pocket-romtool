"""Read-only SSH acceleration. Only bundled code goes into the command string."""

import json
import re
import shlex
import stat
from threading import Timer
from time import monotonic, sleep
from contextlib import closing
from pathlib import Path

from .i18n import tr
from .storage import CHUNK, relative


class Unavailable(Exception):
    """Retry via SFTP, never trust partial results."""


def records(store, request, progress=None):
    import paramiko

    source = Path(__file__).with_name("remote_worker.py").read_text(encoding="utf-8")
    command = "python3 -I -S -B -X utf8 -u -c " + shlex.quote(source)
    try:
        channel = store.ssh.get_transport().open_session(timeout=10)
        with closing(channel):
            channel.settimeout(45)
            # Paramiko's channel read timeout does not cover the exec reply.
            deadline = Timer(45, channel.close)
            deadline.daemon = True
            deadline.start()
            try:
                channel.exec_command(command)
            finally:
                deadline.cancel()
            channel.sendall(json.dumps({"root": store.root, **request}).encode("ascii"))
            channel.shutdown_write()
            with channel.makefile("rb", 65536) as out:
                allowance = 64 * CHUNK
                while True:
                    line = out.readline(CHUNK)
                    if not line.endswith(b"\n"):
                        raise Unavailable
                    rec = json.loads(line)
                    if not isinstance(rec, list):
                        raise Unavailable
                    if rec == ["done"]:
                        if out.read(1):
                            raise Unavailable
                        end = monotonic() + 10
                        while not channel.exit_status_ready():
                            if monotonic() >= end:
                                raise Unavailable
                            sleep(0.02)
                        if channel.recv_exit_status() != 0:
                            raise Unavailable
                        return
                    if len(rec) != 3:
                        raise Unavailable
                    kind, name, value = rec
                    if kind == "data":
                        if not isinstance(value, int) or not 0 <= value <= min(
                            24 * CHUNK, allowance
                        ):
                            raise Unavailable
                        allowance -= value
                        data = bytearray()
                        while len(data) < value:
                            if progress and value > CHUNK:
                                progress(
                                    f"{name} · {len(data) // CHUNK}/{(value + CHUNK - 1) // CHUNK} MiB"
                                )
                            block = out.read(min(value - len(data), CHUNK))
                            if not block:
                                raise Unavailable
                            data.extend(block)
                        value = bytes(data)
                    yield kind, name, value
    except (OSError, ValueError, EOFError, paramiko.SSHException) as exc:
        raise Unavailable from exc


class Inventory:
    """Short-lived catalogue input only. Never used to authorize writes."""

    def __init__(self, store):
        self.store = store
        self.folders = {}
        self.files = {}

    def entries(self, folder=""):
        if folder in self.folders:
            return self.folders[folder]
        return self.store.entries(folder)

    def optional(self, path, *, progress=None):
        if path in self.files:
            return self.files[path]
        parent, name = path.rsplit("/", 1)
        if any(n == name for n, _, _ in self.folders[parent]):
            return self.store.optional(path, progress=progress)
        return None

    def read(self, path, limit):
        if path not in self.files:
            return self.store.read(path, limit)
        data = self.files[path]
        if len(data) > limit:
            raise ValueError(tr("Demasiado grande: {}").format(path))
        return data


def inventory(store, systems, skip, progress):
    request = dict(op="index", systems=list(systems or []), skip=sorted(skip))
    view = Inventory(store)
    count = 0
    with closing(records(store, request, progress)) as stream:
        for kind, name, value in stream:
            if not isinstance(name, str):
                raise Unavailable
            if kind == "data" and name not in view.files:
                view.files[name] = value
            elif kind == "dir" and isinstance(value, list):
                items = view.folders.setdefault(name, [])
                for entry in value:
                    if not isinstance(entry, list) or len(entry) != 2:
                        raise Unavailable
                    leaf, size = entry
                    if (
                        not isinstance(leaf, str)
                        or "/" in leaf
                        or leaf in ("", ".", "..")
                        or not isinstance(size, int)
                        or size < -2
                    ):
                        raise Unavailable
                    mode = (
                        stat.S_IFDIR
                        if size == -1
                        else stat.S_IFLNK
                        if size == -2
                        else stat.S_IFREG
                    )
                    items.append((leaf, mode, max(size, 0)))
                count += len(value)
            else:
                raise Unavailable
            if progress:
                progress(tr("Índice SSH · {} entradas").format(count) + " · " + name)
    if "" not in view.folders:
        raise Unavailable
    return view


def read_xml(store, system, progress):
    request = dict(op="xml", system=system)
    with closing(records(store, request, progress)) as stream:
        item = next(stream, None)
        if not item or next(stream, None) is not None:
            raise Unavailable
        kind, name, value = item
        if name == system + "/gamelist.xml":
            if kind == "missing" and value is None:
                return None
            if kind == "data" and isinstance(value, bytes):
                return value
        raise Unavailable


def checksums(store, paths, progress):
    request = dict(op="hash", paths=[relative(p) for p in paths])
    result = {}
    with closing(records(store, request)) as stream:
        for kind, i, value in stream:
            if i != len(result) or not isinstance(i, int) or i >= len(paths):
                raise Unavailable
            if progress:
                progress(f"SSH · SHA-256 · {i + 1}/{len(paths)} · {paths[i]}")
            if (
                kind == "hash"
                and isinstance(value, str)
                and re.fullmatch("[0-9a-f]{64}", value)
            ):
                result[paths[i]] = value
            elif kind != "progress":
                raise Unavailable
    if len(result) != len(paths):
        raise Unavailable
    return result
