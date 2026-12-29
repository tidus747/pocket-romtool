"""Install explicitly selected files on a mounted card or over SFTP, never run them."""

import io
import os
import re
import stat
import xml.etree.ElementTree as ET
from pathlib import Path

from .catalog import image_bytes
from .custom import prepare
from .storage import relative

BUNDLED = Path(__file__).parent / "scripts"
MENUS = ("ports", "tools", "scripts", "toolings")
MUSIC = ("bgmusic", "music")


def folders(store):
    return {n for n, m, _ in store.entries() if stat.S_ISDIR(m)}


def script_data(path):
    path = Path(path)
    if (
        path.is_symlink()
        or not path.is_file()
        or path.stat().st_size > 1024 * 1024
        or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._ -]*\.sh", path.name)
    ):
        raise ValueError("Invalid .sh file")
    text = path.read_text(encoding="utf-8")
    if "\0" in text or not text.startswith("#!"):
        raise ValueError("Missing shebang or binary script")
    return text.encode()


def install_script(store, menu, name, data):
    if menu not in MENUS or (menu != "toolings" and menu not in folders(store)):
        raise ValueError(menu)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._ -]*\.sh", name):
        raise ValueError(name)
    rel = relative(menu + "/" + name)
    store.put(rel, io.BytesIO(data))
    path = store.path(rel)
    if not store.stat(rel).st_mode & stat.S_IXUSR:
        (store.sftp.chmod if store.sftp else os.chmod)(path, 0o755)
    if not store.stat(rel).st_mode & stat.S_IXUSR:
        raise OSError("Check mount permissions: " + rel)
    return rel


def menu_fragment(device_root):
    if (
        not re.fullmatch(r"/[A-Za-z0-9_./ -]+", device_root)
        or ".." in device_root.split("/")
        or not device_root.strip("/ ")
    ):
        raise ValueError("Use the absolute ROM root on the handheld")
    root = ET.Element("system")
    for tag, val in [
        ("name", "toolings"),
        ("fullname", "Pocket Tools"),
        ("path", device_root.rstrip("/") + "/toolings"),
        ("extension", ".sh"),
        ("command", "/bin/sh %ROM%"),
        ("theme", "tools"),
    ]:
        ET.SubElement(root, tag).text = val
    ET.indent(root)
    return ET.tostring(root, encoding="unicode") + "\n"


def audio_file(path):
    path = Path(path)
    if (
        path.is_symlink()
        or not path.is_file()
        or path.stat().st_size > 64 * 1024 * 1024
    ):
        raise ValueError("Max 64 MiB")
    data = path.read_bytes()
    ext = path.suffix.lower()
    if ext == ".wav" and data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return data
    if ext == ".ogg" and data.startswith(b"OggS"):
        return data
    if ext == ".mp3" and (
        data.startswith(b"ID3")
        or (len(data) > 2 and data[0] == 255 and data[1] & 224 == 224)
    ):
        return data
    raise ValueError("MP3 / Ogg / WAV required")


def audio_plan(store, folder, file):
    if (
        folder not in MUSIC
        or folder not in folders(store)
        or Path(file).suffix.lower() not in (".ogg", ".mp3")
    ):
        raise ValueError(folder)
    return relative(folder + "/" + Path(file).name), None, audio_file(file)


def pack_plan(store, directory, *, audio=None, split=False):
    """Fixed layout, limited to documented user resources and new audio files."""
    root = Path(directory)
    plans = []
    for src, dst in [
        ("loading.png", "launchimages/loading.jpg"),
        ("splash.png", "splash/splash.png"),
    ]:
        p = root / src
        if not p.exists():
            continue
        if p.is_symlink() or not p.is_file() or p.stat().st_size > 24 * 1024 * 1024:
            raise ValueError(src)
        raw = p.read_bytes()
        if store is None:
            raise ValueError("Select an image destination")
        if store.optional(dst) is not None:
            old, new = prepare(store, dst, raw)
        elif dst.startswith("launchimages/") and "launchimages" in folders(store):
            old, new = None, image_bytes(raw, width=4096, fmt="JPEG")
        else:
            raise ValueError("Missing compatible target: " + dst)
        plans.append((store, dst, old, new))
    for p in sorted(root.iterdir()):
        if p.suffix.lower() in (".mp3", ".ogg"):
            if split and not audio:
                raise ValueError("Select a music destination")
            base, name = audio if audio else (store, "bgmusic")
            plans.append((base, *audio_plan(base, name, p)))
    for base, rel, old, _ in plans:
        if old is None:
            try:
                base.stat(rel)
            except FileNotFoundError:
                continue
            raise FileExistsError(rel)
    if not plans:
        raise ValueError("No matching media in pack")
    return plans if split else [item[1:] for item in plans]


def apply_pack(store, plans):
    for rel, old, new in plans:
        if old is None:
            store.put(rel, io.BytesIO(new))
        else:
            store.edit(rel, old, new)


def audio_locations(store, only=None):
    result = {}
    roots = folders(store)
    for folder in MUSIC:
        if folder in roots and (only is None or only == folder):
            result[folder] = sorted(
                n
                for n, mode, _ in store.entries(folder)
                if stat.S_ISREG(mode) and n.lower().endswith((".ogg", ".mp3"))
            )

    def themes(folder, depth):
        for name, mode, _ in store.entries(folder):
            if name.startswith("."):
                continue
            if stat.S_ISDIR(mode) and depth < 10:
                themes(relative(folder + "/" + name), depth + 1)
            elif stat.S_ISREG(mode) and name.lower().endswith((".ogg", ".mp3", ".wav")):
                result.setdefault(folder, []).append(name)

    if "themes" in roots and (only is None or only.startswith("themes/")):
        themes(only or "themes", 0)
    return result
