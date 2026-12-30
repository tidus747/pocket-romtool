"""Discover EmulationStation resources independently of the selected ROM card."""

import hashlib
import re
import stat
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from xml.parsers import expat
from xml.sax.saxutils import quoteattr
import xml.etree.ElementTree as ET

from .i18n import tr
from .devices import scope
from .storage import Store, relative

SETTINGS = "es_settings.cfg"
ES_DIRS = (
    "/home/ark/.emulationstation",
    "/storage/.config/emulationstation",
    "/userdata/system/configs/emulationstation",
)
MUSIC = ("bgmusic", "music")
ART = ("launchimages", "splash", "splashscreens")


@dataclass
class Target:
    store: Store
    folder: str
    card: int = 0
    linked: bool = False
    explicit: bool = False
    exists: bool = True

    @property
    def path(self):
        return str(PurePosixPath(self.store.root) / self.folder)

    def title(self):
        prefix = f"SD {self.card} · " if self.card else ""
        note = tr(" · ruta de ES") if self.linked else ""
        if not self.exists:
            note = (
                tr(" · carpeta nueva")
                if self.folder == "themes"
                else tr(" · sin imágenes detectadas")
            )
        return prefix + self.path + note


@dataclass
class Layout:
    themes: dict = field(default_factory=dict)
    music: dict = field(default_factory=dict)
    images: dict = field(default_factory=dict)
    settings: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)


def preferred(choices, saved=None):
    if saved:
        return choices.get(saved)
    for attr in ("explicit", "linked", "exists"):
        matches = [option for option in choices.values() if getattr(option, attr)]
        if matches:
            return matches[0] if len(matches) == 1 else None
    return None


def discover(cards, extra=None, es_dir="", step=lambda _: None):
    """List only roots and known ES locations. Resolve ES directory aliases on SSH."""
    result = Layout()
    first = cards[0]
    sftp = first.sftp
    roots = {card.root: card for card in cards}
    numbers = {PurePosixPath(c.root): i for i, c in enumerate(cards, 1)}
    explicit = extra.root if extra else None
    if extra:
        roots.setdefault(extra.root, extra)

    def root(path):
        if path not in roots:
            roots[path] = scope(Store(path, first.ssh, shared=sftp), cards)
        return roots[path]

    def choice(table, base, folder, linked=False, exists=True, manual=False):
        card = next(
            (
                numbers[p]
                for p in (PurePosixPath(base.root), *PurePosixPath(base.root).parents)
                if p in numbers
            ),
            0,
        )
        target = Target(base, folder, card, linked, manual, exists)
        existing = table.setdefault(target.path, target)
        existing.linked |= linked
        existing.explicit |= manual
        existing.exists |= exists

    candidates = {}

    def settings_dir(path, manual=False):
        if path:
            candidates[path] = candidates.get(path, False) or manual

    if es_dir:
        path = PurePosixPath(es_dir)
        settings_dir(str(path.parent if path.name == SETTINGS else path), True)
    if sftp:
        settings_dir(sftp.normalize(".").rstrip("/") + "/.emulationstation")
        for path in ES_DIRS:
            settings_dir(path)

    # A user may point Resources directly at /roms/themes or /roms/bgmusic.
    scan_roots = list(dict.fromkeys(card.root for card in cards))
    if extra and extra.root not in scan_roots:
        path = PurePosixPath(extra.root)
        if path.name in ("themes", *MUSIC, *ART) and str(path.parent) != "/":
            base = root(str(path.parent))
            if base.root not in scan_roots:
                scan_roots.append(base.root)
        else:
            scan_roots.append(extra.root)
    for path in scan_roots:
        step(path)
        store = root(path)
        entries = {n: m for n, m, _ in store.entries()}
        dirs = {n for n, m in entries.items() if stat.S_ISDIR(m)}
        for name in ("themes", *MUSIC):
            if name in dirs or (name == "themes" and name not in entries):
                choice(
                    result.themes if name == "themes" else result.music,
                    store,
                    name,
                    exists=name in dirs,
                    manual=explicit in (path, path + "/" + name),
                )
        images = bool(
            dirs.intersection(ART)
            or set(entries).intersection(
                ("splash.png", "splash.bmp", "loading.jpg", "logo.bmp")
            )
        )
        choice(
            result.images,
            store,
            "",
            exists=images,
            manual=explicit == path or any(explicit == path + "/" + n for n in ART),
        )
        if SETTINGS in entries:
            settings_dir(path)
        for sub in (
            ".emulationstation",
            "emulationstation",
            ".config/emulationstation",
        ):
            if sub.split("/")[0] in dirs:
                settings_dir(path + "/" + sub)

    # Never follow symlinks on a mounted SD into the workstation's own OS.
    # SSH can resolve the firmware's standard links to existing user folders.
    def find(path):
        if sftp:
            resolved = sftp.normalize(path)
            if not stat.S_ISDIR(sftp.stat(resolved).st_mode):
                raise NotADirectoryError(path)
            return root(resolved)
        if path not in roots:
            from pathlib import Path

            local = Path(path).expanduser()
            if (
                any(p.is_symlink() for p in (local, *local.parents))
                or not local.is_dir()
            ):
                raise FileNotFoundError(path)
            path = str(local.resolve())
        return root(path)

    if sftp:
        candidates.setdefault("/etc/emulationstation", False)
    for path, manual in candidates.items():
        step(path)
        try:
            base = find(path)
            listing = {n: m for n, m, _ in base.entries()}
            if SETTINGS in listing and stat.S_ISREG(listing[SETTINGS]):
                if manual or (not es_dir and path != "/etc/emulationstation"):
                    choice(result.settings, base, SETTINGS, manual=manual)
            elif manual:
                result.warnings.append(tr("No se encontró es_settings.cfg en ") + path)
            for name in ("themes", "music"):
                if name not in listing:
                    continue
                try:
                    if stat.S_ISDIR(listing[name]):
                        if path != "/etc/emulationstation":
                            choice(
                                result.themes if name == "themes" else result.music,
                                base,
                                name,
                                linked=True,
                            )
                    elif sftp and stat.S_ISLNK(listing[name]):
                        actual = PurePosixPath(sftp.normalize(base.root + "/" + name))
                        if actual.name not in (
                            ("themes",) if name == "themes" else MUSIC
                        ):
                            continue
                        parent = str(actual.parent)
                        if parent not in scan_roots and parent not in (
                            "/roms",
                            "/roms2",
                            "/storage/roms",
                            "/userdata",
                        ):
                            continue
                        dest = find(parent)
                        if stat.S_ISDIR(dest.stat(actual.name).st_mode):
                            choice(
                                result.themes if name == "themes" else result.music,
                                dest,
                                actual.name,
                                linked=True,
                            )
                except (FileNotFoundError, NotADirectoryError):
                    continue
        except (FileNotFoundError, NotADirectoryError):
            if manual:
                result.warnings.append(tr("No se encontró la carpeta de ajustes."))
        except (OSError, ValueError) as exc:
            result.warnings.append(path + " · " + str(exc))
    return result


@dataclass(frozen=True)
class Setting:
    data: bytes
    name: str
    start: int
    end: int

    def change(self, name):
        updated = (
            self.data[: self.start] + quoteattr(name).encode() + self.data[self.end :]
        )
        if parse_setting(updated).name != name:
            raise ValueError(tr("No se pudo validar el tema."))
        return updated


def parse_setting(data):
    """Parse both legacy XML fragments and <config>. Patch one attribute only."""
    error = tr("Se necesita un único ajuste ThemeSet de tipo string en XML UTF-8.")
    if len(data) > 4 * 1024 * 1024 or b"\0" in data or b"<!DOCTYPE" in data.upper():
        raise ValueError(error)
    data.decode("utf-8")
    stripped = data.removeprefix(b"\xef\xbb\xbf")
    stripped = re.sub(rb"^\s*<\?xml\s+[^?]*\?>", b"", stripped, count=1)
    prefix = b"<wrapper>"
    offset = len(data) - len(stripped) - len(prefix)
    parser = expat.ParserCreate("UTF-8")
    stack = []
    matches = []

    def opened(tag, attrs):
        if attrs.get("name") == "ThemeSet":
            if (
                stack not in (["wrapper"], ["wrapper", "config"])
                or tag != "string"
                or "value" not in attrs
            ):
                raise ValueError(error)
            # Expat identifies the real start tag, skipping comments and processing instructions.
            index = parser.CurrentByteIndex + offset + len(b"<string")
            token = re.compile(rb"""\s+([^\s=/>]+)\s*=\s*("[^"]*"|'[^']*')""")
            while match := token.match(data, index):
                if match[1] == b"value":
                    matches.append(Setting(data, attrs["value"], *match.span(2)))
                    break
                index = match.end()
        stack.append(tag)

    parser.StartElementHandler = opened
    parser.EndElementHandler = lambda tag: stack.pop()
    try:
        parser.Parse(prefix + stripped + b"</wrapper>", True)
    except expat.ExpatError as exc:
        raise ValueError(error) from exc
    if len(matches) != 1:
        raise ValueError(error)
    return matches[0]


def current(target):
    return parse_setting(target.store.read(SETTINGS, 4 * 1024 * 1024))


def installed(target):
    if not target.exists:
        return []
    return sorted(
        (
            n
            for n, m, _ in target.store.entries("themes")
            if not n.startswith(".") and stat.S_ISDIR(m)
        ),
        key=str.casefold,
    )


def validate_theme(target, name):
    if not name or "/" in name or name.startswith(".") or relative(name) != name:
        raise ValueError(tr("Nombre de tema no válido."))
    store = target.store
    folder = "themes/" + name
    store.path(folder)
    contents = list(store.entries(folder))
    files = (
        [folder + "/theme.xml"]
        if any(n == "theme.xml" for n, _, _ in contents)
        else [
            folder + "/" + n + "/theme.xml"
            for n, m, _ in contents
            if stat.S_ISDIR(m) and not n.startswith(".")
        ]
    )
    for path in files:
        try:
            raw = store.read(path, 4 * 1024 * 1024)
        except FileNotFoundError:
            continue
        try:
            if (
                b"<!DOCTYPE" in raw.upper()
                or b"\0" in raw
                or ET.fromstring(raw).tag != "theme"
            ):
                raise ValueError(tr("No se pudo validar el tema."))
        except (ET.ParseError, LookupError) as exc:
            raise ValueError(tr("No se pudo validar el tema.")) from exc
        return
    raise ValueError(tr("Falta theme.xml"))


def activate(themes, name, config, expected, step=lambda _: None):
    step(tr("Validando tema…"))
    validate_theme(themes, name)
    actual = current(config)
    if actual.data != expected.data:
        raise ValueError(tr("Los ajustes cambiaron. Vuelve a leerlos."))
    updated = actual.change(name)
    if actual.name == name:
        return actual
    config.store.edit(SETTINGS, actual.data, updated, progress=step)
    check = current(config)
    if check.data != updated:
        raise ValueError(tr("EmulationStation ha vuelto a cambiar los ajustes."))
    return check


def previous(config, setting):
    digest = hashlib.sha256(setting.data).hexdigest()
    for ident, info in config.store.history().items():
        if info["path"] == SETTINGS and info["after"] == digest and info["before"]:
            return ident
