"""Explicit visual resources; never touch boot partitions or guess active themes."""

import io
import stat
from pathlib import Path

from PIL import Image

from .catalog import image_bytes
from .i18n import tr
from .storage import relative

FOLDERS = ("launchimages", "splash", "splashscreens", "themes")
FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".bmp": "BMP"}


def assets(store, folder="", depth=0, *, include_themes=True):
    for name, mode, _ in store.entries(folder):
        if name.startswith(".") or (
            not folder and not include_themes and name == "themes"
        ):
            continue
        rel = relative(folder + "/" + name if folder else name)
        if stat.S_ISDIR(mode) and (folder or name in FOLDERS) and depth < 10:
            yield from assets(store, rel, depth + 1)
        elif (
            stat.S_ISREG(mode)
            and Path(name).suffix.lower() in FORMATS
            and (folder or Path(name).stem.lower() in ("splash", "loading", "logo"))
        ):
            yield rel


def prepare(store, rel, raw):
    if relative(rel).split("/")[0] not in FOLDERS and rel not in (
        "splash.png",
        "splash.bmp",
        "loading.jpg",
        "logo.bmp",
    ):
        raise ValueError(tr("Recurso de solo lectura"))
    old = store.read(rel)
    with Image.open(io.BytesIO(old)) as im:
        if (
            im.format != FORMATS[Path(rel).suffix.lower()]
            or im.width * im.height > 20000000
        ):
            raise ValueError(tr("Formato no compatible"))
        return old, image_bytes(raw, fmt=im.format, target=im.size)


def theme_files(folder):
    if Path(folder).is_symlink():
        raise ValueError(tr("Enlace en el tema"))
    folder = Path(folder).resolve(strict=True)
    if not folder.name or folder.name.startswith("."):
        raise ValueError(tr("Nombre de tema no válido."))
    files = []
    for p in folder.rglob("*"):
        if p.is_symlink():
            raise ValueError(tr("Enlace en el tema"))
        if not p.is_file():
            continue
        if p.suffix.lower() not in {
            ".xml",
            ".png",
            ".jpg",
            ".jpeg",
            ".bmp",
            ".webp",
            ".svg",
            ".ttf",
            ".otf",
            ".wav",
            ".ogg",
            ".mp3",
            ".md",
            ".txt",
        }:
            raise ValueError(tr("Recurso no admitido: ") + p.name)
        files.append(
            (
                p,
                relative(
                    "themes/" + folder.name + "/" + p.relative_to(folder).as_posix()
                ),
            )
        )
    if not any(p.name == "theme.xml" for p, _ in files):
        raise ValueError(tr("Falta theme.xml"))
    return files


def install(store, files, progress=None):
    base = "/".join(files[0][1].split("/")[:2])
    try:
        store.stat(base)
    except FileNotFoundError:
        pass
    else:
        raise ValueError(tr("El tema ya existe. Usa otro nombre."))
    for i, (p, dst) in enumerate(
        sorted(files, key=lambda pair: pair[0].suffix.lower() == ".xml"), 1
    ):
        if progress:
            progress(f"{i}/{len(files)} · {dst}")
        with p.open("rb") as f:
            store.put(dst, f)
