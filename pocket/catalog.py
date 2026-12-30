"""Read the actual files and overlay EmulationStation's per-system metadata."""

import csv
import hashlib
import io
import json
import re
import stat
from itertools import chain
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import PurePosixPath as Path

from .i18n import tr
from .discs import bundles
from .devices import protect
from .remote_worker import DISC_FOLDERS
from .storage import CHUNK, relative

EXT = set(
    "zip 7z nes unif fds sfc smc fig gb gbc gba nds n64 z64 v64 ndd chd pbp iso cso bin cue m3u m3u8 md gen sms gg 32x sgd pce sg ngp ngc ngpc ws wsc lynx a26 a52 a78 atr xex cdi gdi raw rom col vec wad d64 tap tzx adf lha rvz gcm z80 dsk vb drc".split()
)
SKIP = set(
    "themes bios saves savestates screenshots videos images media manuals covers thumbnails bezels gamelists launchimages tools toolings scripts ports bgmusic splash splashscreens music downloaded_images lost+found".split()
)
SKIP.add("system volume information")
MEDIA = ("image", "thumbnail", "marquee")
FIELDS = (
    "name",
    "desc",
    "rating",
    "genre",
    "players",
    "publisher",
    "developer",
    "releasedate",
    "favorite",
    "playcount",
    "lastplayed",
    "video",
    "manual",
) + MEDIA
LABELS = {
    "psx": "PlayStation",
    "psp": "PSP",
    "snes": "Super Nintendo",
    "gb": "Game Boy",
    "gba": "Game Boy Advance",
    "gbc": "Game Boy Color",
    "nes": "NES",
    "megadrive": "Mega Drive",
    "n64": "Nintendo 64",
    "nds": "Nintendo DS",
    "dreamcast": "Dreamcast",
    "arcade": "Arcade",
    "genesis": "Genesis",
    "saturn": "Saturn",
}


def label(system):
    return LABELS.get(system.lower(), system.upper())


def title(path):
    return re.sub(
        r"\s*(\((?:Europe|Spain|Japan|USA|World|En|Fr|De|Es|Rev |Disc |Disk |Track )[^)]*\)|\[!\])",
        "",
        Path(path).stem,
        flags=re.I,
    ).strip()


def system_folders(entries, systems=None):
    return [
        name
        for name, mode, _ in entries
        if stat.S_ISDIR(mode)
        and not name.startswith(".")
        and name.lower() not in SKIP
        and (not systems or name in systems)
    ]


def walk(entries, folder):
    # Finish each SFTP directory stream before opening the next one.
    children = []
    for name, mode, size in entries(folder):
        if (
            name.startswith(".") and name.lower() not in DISC_FOLDERS
        ) or name.lower() in SKIP:
            continue
        rel = relative(folder + "/" + name)
        if stat.S_ISDIR(mode):
            children.append(rel)
        elif stat.S_ISREG(mode) and name.lower().split(".")[-1] in EXT:
            yield rel, size
    for child in children:
        yield from walk(entries, child)


def parse(raw):
    if raw is None:
        return ET.Element("gameList")
    if b"<!DOCTYPE" in raw.upper() or b"\0" in raw:
        raise ValueError(tr("XML no compatible"))
    doc = ET.fromstring(
        raw,
        parser=ET.XMLParser(
            target=ET.TreeBuilder(insert_comments=True, insert_pis=True)
        ),
    )
    if doc.tag != "gameList":
        raise ValueError(tr("Falta gameList"))
    return doc


def index(doc):
    games = {}
    for node in doc.findall("game"):
        path = relative((node.findtext("path") or "").strip())
        if path in games:
            raise ValueError(tr("Ruta duplicada en XML: ") + path)
        games[path] = node
    return games


@dataclass
class Game:
    path: str
    size: int
    data: dict = field(default_factory=dict)
    art: dict = field(default_factory=dict)
    parts: dict = field(default_factory=dict)
    issue: str = ""
    xml_hash: str | None = field(default=None, compare=False, repr=False)

    discs: list[dict] = field(default_factory=list)

    @property
    def disc_count(self):
        return sum(not disc["missing"] for disc in self.discs)

    @property
    def display_name(self):
        if self.discs:
            unit = tr("disco") if len(self.discs) == 1 else tr("discos")
            return f"{self.name}  ·  {self.disc_count}/{len(self.discs)} {unit}"
        tag = re.search(r"\((?:disc|disk)\s+[^)]+\)", Path(self.path).stem, re.I)
        return (
            self.name + " " + tag[0] if tag and tag[0] not in self.name else self.name
        )

    def matches(self, query):
        return query in (self.path + " " + self.name).casefold() or any(
            query in filename.casefold()
            for disc in self.discs
            for filename in [disc["path"], *disc["files"], *disc["missing"]]
        )

    @property
    def system(self):
        return self.path.split("/", 1)[0]

    @property
    def name(self):
        return self.data.get("name") or title(self.path) or Path(self.path).stem

    @property
    def missing(self):
        return [k for k in ("image", "thumbnail") if not self.art.get(k)] + [
            k for k in ("desc", "rating") if not self.data.get(k)
        ]

    def record(self):
        return dict(
            system=self.system,
            title=self.name,
            path=self.path,
            size=self.size,
            **{k: self.data.get(k, "") for k in FIELDS},
            missing="|".join(self.missing),
            issue=self.issue,
            disc_count=len(self.discs),
            discs_present=self.disc_count,
            disc_paths=[d["path"] for d in self.discs],
            missing_files=[p for d in self.discs for p in d["missing"]],
        )


def sort_key(game):
    normalized = unicodedata.normalize("NFD", game.name.casefold())
    return "".join(c for c in normalized if not unicodedata.combining(c)), game.path


def scan(store, systems=None, progress=None, *, strict=False):
    if getattr(store, "fast", False):
        from .remote import Unavailable, inventory

        try:
            snapshot = inventory(store, systems, SKIP, progress)
        except Unavailable:
            store.fast = False
            store.backend = "SFTP"
            if progress:
                progress(tr("Continuando por SFTP…"))
        else:
            store.backend = "SSH + Python"
            return _scan(snapshot, systems, progress, strict=strict)
    if progress and getattr(store, "sftp", None):
        with store.scan_reader() as reader:
            return _scan(store, systems, progress, reader, strict=strict)
    return _scan(store, systems, progress, strict=strict)


def _scan(store, systems, progress, reader=None, *, strict=False):
    def entries(folder=""):
        if progress and folder:
            progress(tr("Leyendo carpeta · {}").format(folder))
        source = (
            store.entries(folder)
            if reader is None
            else store.entry_stats(folder, reader)
        )
        for n, (name, mode, size, *_) in enumerate(source, 1):
            if progress and n % 128 == 0:
                progress(tr("{} · {} entradas").format(folder or "/", n))
            yield name, mode, size

    rows = {}
    errors = []
    folders = system_folders(entries(), systems)
    for number, system in enumerate(sorted(folders), 1):

        def report(stage, count, number=number, system=system):
            if progress:
                progress(f"{number}/{len(folders)} · {system} · {stage} · {count} ROMs")

        try:
            report(tr("Leyendo archivos"), len(rows))
            files = {}
            for path, size in walk(entries, system):
                files[path] = size
                if len(files) % 100 == 0:
                    report(tr("Leyendo archivos"), len(rows) + len(files))
            report(tr("Leyendo fichas"), len(rows))
        except (ValueError, OSError) as exc:
            if strict:
                raise
            errors.append(f"{system}: {exc}")
            continue
        broken = ""
        version = None
        try:
            raw = store.optional(system + "/gamelist.xml", progress=progress)
            version = hashlib.sha256(raw).hexdigest() if raw is not None else None
            nodes = index(parse(raw))
        except (ET.ParseError, ValueError, OSError, LookupError) as exc:
            if strict and isinstance(exc, OSError):
                raise
            broken = f"{system}/gamelist.xml: {exc}"
            errors.append(broken)
            nodes = {}
        for name in nodes:
            if system + "/" + name not in files:
                errors.append(tr("{}/{}: sin ROM compatible").format(system, name))
        listings = {}
        for path, parts, issue, discs in bundles(
            store, files, errors, progress, strict=strict
        ):
            node = nodes.get(path.split("/", 1)[1])
            data = (
                {k: (node.findtext(k) or "").strip() for k in FIELDS}
                if node is not None
                else {}
            )
            row = Game(
                path,
                sum(parts.values()),
                data,
                {},
                parts,
                issue or broken,
                version,
                discs,
            )
            for k in MEDIA:
                if not data.get(k):
                    continue
                try:
                    rel = system + "/" + relative(data[k])
                    parent = rel.rsplit("/", 1)[0]
                    if parent not in listings:
                        listings[parent] = set()
                        listings[parent] = {
                            n for n, m, s in entries(parent) if stat.S_ISREG(m) and s
                        }
                    if Path(rel).name not in listings[parent]:
                        raise ValueError
                    row.art[k] = rel
                except (ValueError, OSError) as exc:
                    if (
                        strict
                        and isinstance(exc, OSError)
                        and not isinstance(exc, FileNotFoundError)
                    ):
                        raise
                    errors.append(
                        tr("{}: {} sin resolver ({})").format(path, k, data[k])
                    )
            if data.get("rating"):
                try:
                    if not 0 <= float(data["rating"]) <= 1:
                        raise ValueError
                except ValueError:
                    errors.append(tr("{}: valoración no válida").format(path))
            rows[path] = row
            if len(rows) % 50 == 0:
                report(tr("Leyendo fichas"), len(rows))
        report(tr("Completado"), len(rows))
    return dict(sorted(rows.items(), key=lambda item: sort_key(item[1]))), errors


def disc_index(rows):
    """Match loose files to playlist members without creating extra library titles."""
    result = {}
    for game in rows.values():
        for disc in game.discs:
            path = disc["path"]
            if path not in game.parts or path in rows or path in result:
                continue
            parts = {p: game.parts[p] for p in disc["files"]}
            result[path] = Game(
                path,
                sum(parts.values()),
                parts=parts,
                issue=tr("Conjunto incompleto") if disc["missing"] else "",
            )
    return result


def _matching_hashes(a, b, left, right, paths, progress, reuse=()):
    """Reuse only results from this comparison or preflight."""
    checks = []
    for store in (a, b):
        if not getattr(store, "fast", False):
            checks.append({})
            continue
        parts = (
            part
            for path in paths
            if (x := left.get(path))
            and not x.issue
            and (y := right.get(path))
            and not y.issue
            and x.parts == y.parts
            for part in x.parts
        )
        checks.append(store.hashes(chain(parts, reuse), progress))

    def digest(store, cache, path):
        if path in cache:
            return cache[path]

        def report(total):
            progress(f"SHA-256 · {path} · {total // CHUNK} MiB")

        return store.digest(path, report) if progress else store.digest(path)

    return lambda path: digest(a, checks[0], path) == digest(b, checks[1], path)


def compare(left, right, a, b, verify=False, progress=None):
    result = {}
    paths = sorted(
        left.keys() | right.keys(),
        key=lambda p: sort_key(left.get(p) or right[p]),
    )
    # Only expose a member here if its counterpart is a standalone disc.
    # Preserve the grouped title keys for the library and save matching.
    left = disc_index(left) | left
    right = disc_index(right) | right
    if verify:
        same_content = _matching_hashes(a, b, left, right, paths, progress)
    for n, path in enumerate(paths, 1):
        if progress and (verify or n % 250 == 1):
            stage = "SHA-256" if verify else tr("Comparando")
            progress(f"{stage} · {n}/{len(paths)} · {path}")
        x, y = left.get(path), right.get(path)
        if (x and x.issue) or (y and y.issue):
            state = "blocked"
        elif not y:
            state = "pc"
        elif not x:
            state = "device"
        elif x.parts != y.parts:
            state = "conflict"
        elif not verify:
            state = "unchecked"
        elif all(same_content(p) for p in x.parts):
            state = "equal"
        else:
            state = "conflict"
        result[path] = state
    return result


def export(rows, fmt, comparison=None, card_info=None):
    records = []
    fields = list(Game("x/a", 0).record())
    if comparison is not None:
        states, pc, device = comparison
        fields.extend(("sync_state", "pc_missing", "device_missing"))
    if card_info:
        fields.append("device_card")
    for game in rows:
        rec = game.record()
        if fmt == "csv":
            for key in ("disc_paths", "missing_files"):
                rec[key] = "|".join(rec[key])
        if card_info:
            rec["device_card"] = card_info(game.path)
        if comparison is not None:
            p = game.path
            rec.update(
                sync_state=states[p],
                pc_missing="|".join(pc[p].missing) if p in pc else None,
                device_missing="|".join(device[p].missing) if p in device else None,
            )
        records.append(rec)
    return serialize(records, fields, fmt)


def export_discs(rows, fmt):
    fields = [
        "system",
        "title",
        "playlist",
        "disc",
        "path",
        "status",
        "size",
        "files",
        "missing_files",
    ]
    records = []
    for game in rows:
        for i, disc in enumerate(game.discs, 1):
            files = disc["files"]
            missing = disc["missing"]
            records.append(
                dict(
                    system=game.system,
                    title=game.name,
                    playlist=game.path,
                    disc=i,
                    path=disc["path"],
                    status="missing" if missing else "present",
                    size=sum(game.parts[f] for f in files),
                    files=files if fmt == "json" else "|".join(files),
                    missing_files=missing if fmt == "json" else "|".join(missing),
                )
            )
    return serialize(records, fields, fmt)


def serialize(records, fields, fmt):
    if fmt == "json":
        return json.dumps(records, ensure_ascii=False, indent=2)
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields)
    writer.writeheader()
    for rec in records:
        writer.writerow(
            {
                k: "'" + v
                if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                else v
                for k, v in rec.items()
            }
        )
    return out.getvalue()


def image_bytes(raw, width=900, fmt="PNG", target=None):
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(raw)) as im:
        if im.width * im.height > 20000000 or im.format not in (
            "PNG",
            "JPEG",
            "WEBP",
            "BMP",
        ):
            raise ValueError(tr("Usa una imagen PNG, JPG, WebP o BMP de hasta 20 MP"))
        im = ImageOps.exif_transpose(im)
        if target:
            im = ImageOps.fit(im, target, method=Image.Resampling.LANCZOS)
        else:
            im.thumbnail((width, width), Image.Resampling.LANCZOS)
        output = io.BytesIO()
        im.convert("RGBA" if fmt == "PNG" else "RGB").save(
            output, format=fmt, quality=94
        )
        return output.getvalue()


def validate_text(values):
    for key, value in values.items():
        if isinstance(value, str):
            invalid = re.search(
                r"[^\x09\x0A\x0D\x20-\uD7FF\uE000-\uFFFD\U00010000-\U0010FFFF]", value
            )
            if invalid:
                field = {"name": tr("Título"), "desc": tr("Sinopsis")}.get(key, key)
                raise ValueError(
                    tr(
                        "{} contiene un carácter XML no válido (U+{:04X}, posición {})."
                    ).format(field, ord(invalid[0]), invalid.start() + 1)
                )


def apply_metadata(
    store,
    system,
    changes,
    replace=False,
    expected=...,
    *,
    expected_sha=...,
    committed=None,
    progress=None,
):
    """One gamelist commit per system. Unrelated elements, folders and attributes survive."""
    xml = system + "/gamelist.xml"

    def stage(text):
        if progress:
            progress(text)

    stage(tr("Leyendo lista original") + " · " + xml)
    if getattr(store, "fast", False):
        from .remote import Unavailable, read_xml

        try:
            old = read_xml(store, system, progress)
        except Unavailable:
            stage(tr("Continuando por SFTP…"))
            old = store.optional(xml, progress=progress)
    else:
        old = store.optional(xml, progress=progress)
    digest = hashlib.sha256(old).hexdigest() if old is not None else None
    if (expected is not ... and expected != old) or (
        expected_sha is not ... and digest != expected_sha
    ):
        raise ValueError(
            tr("La lista cambió durante la edición. Actualiza la biblioteca.")
        )
    stage(tr("Validando lista original") + " · " + xml)
    doc = parse(old)
    nodes = index(doc)
    changed = 0
    for path, values, pictures in changes:
        validate_text(values)
        validate_text({"path": path})
        folder, name = relative(path).split("/", 1)
        if folder != system or not stat.S_ISREG(store.stat(path).st_mode):
            raise ValueError(path)
        node = nodes.get(name)
        if node is None:
            node = ET.SubElement(doc, "game")
            ET.SubElement(node, "path").text = "./" + name
            nodes[name] = node
        for key, val in (values | pictures).items():
            if (
                key not in FIELDS
                or val in ("", None)
                or ((node.findtext(key) or "").strip() and not replace)
            ):
                continue
            if key == "rating" and not 0 <= float(val) <= 1:
                raise ValueError("rating 0…1")
            if key in MEDIA:
                stage(tr("Preparando imagen") + " · " + key)
                blob = image_bytes(val, 260 if key == "thumbnail" else 900)
                dest = "media/pocket/" + hashlib.sha256(blob).hexdigest() + ".png"
                existing = store.optional(system + "/" + dest)
                if existing is None:
                    store.put(system + "/" + dest, io.BytesIO(blob), progress=progress)
                elif existing != blob:
                    raise ValueError(tr("Colisión en portada"))
                val = "./" + dest
            element = node.find(key)
            if element is None:
                element = ET.SubElement(node, key)
            element.text = str(val)
            if committed is not None:
                committed.setdefault(path, {})[key] = str(val)
            changed += 1
    if changed:
        stage(tr("Validando cambios") + " · " + xml)
        data = ET.tostring(doc, encoding="utf-8", xml_declaration=True)
        if len(data) > 24 * CHUNK:
            raise ValueError(tr("Demasiado grande: {}").format(xml))
        parse(data)
        store.edit(xml, old, data, progress=progress)
        if committed is not None:
            committed["digest"] = hashlib.sha256(data).hexdigest()
    return changed


def plan(source, target, rows, other, paths, metadata=True, progress=None):
    """Build only additive operations. Refuse conflicts and partial sets."""
    protect(source)
    protect(target)
    if source.identity == target.identity or (
        not source.sftp
        and not target.sftp
        and (
            Path(source.root).is_relative_to(target.root)
            or Path(target.root).is_relative_to(source.root)
        )
    ):
        raise ValueError(tr("Elige dos bibliotecas independientes"))
    files = {}
    edits = {}
    paths = list(paths)
    members = disc_index(other)
    # A playlist may be missing while its discs already exist on the other side.
    # Reuse only inventoried files and verify their bytes before skipping them.
    known = {}
    if any(p in rows and rows[p].discs and p not in other for p in paths):
        for existing in other.values():
            if not existing.issue:
                known.update(existing.parts)
    reuse = {
        part
        for path in paths
        if path in rows
        and rows[path].discs
        and not rows[path].issue
        and path not in other
        for part, size in rows[path].parts.items()
        if part != path and known.get(part) == size
    }
    same_content = _matching_hashes(
        source, target, rows, members | other, paths, progress, reuse
    )
    for n, path in enumerate(paths, 1):
        if progress:
            progress(f"{n}/{len(paths)} · {path}")
        game = rows.get(path)
        if not game or game.issue:
            raise ValueError(tr("No se puede copiar {}").format(path))
        dest = other.get(path) or members.get(path)
        if dest:
            if (
                dest.issue
                or game.parts != dest.parts
                or any(not same_content(p) for p in game.parts)
            ):
                raise ValueError(tr("Conflicto: ") + path)
        else:
            for part, size in game.parts.items():
                if part in files:
                    continue
                if game.discs and part != path and part in known:
                    if size != known[part] or not same_content(part):
                        raise ValueError(tr("Conflicto: ") + part)
                    continue
                target.path(part)
                try:
                    target.stat(part)
                except FileNotFoundError:
                    files[part] = size
                else:
                    raise ValueError(tr("Ya existe: ") + part)
        if metadata and path not in members:
            keep = (
                "name",
                "desc",
                "rating",
                "genre",
                "players",
                "developer",
                "publisher",
                "releasedate",
            )
            values = {
                k: game.data[k]
                for k in keep
                if game.data.get(k) and not (dest and dest.data.get(k))
            }
            art = {k: v for k, v in game.art.items() if not (dest and dest.data.get(k))}
            if values or art:
                system = game.system
                if system not in edits:
                    index(parse(target.optional(system + "/gamelist.xml")))
                edits.setdefault(system, []).append((path, values, art))
    return files, edits


def execute(source, target, operations, progress=lambda _: None):
    protect(source)
    protect(target)
    files, edits = operations
    total = sum(files.values())
    sent = 0
    for path, size in files.items():
        progress(path)

        def advance(n, base=sent, name=path):
            progress(f"{(base + n) / CHUNK:.1f} / {total / CHUNK:.1f} MiB · {name}")

        if source.stat(path).st_size != size:
            raise ValueError(tr("Tamaño modificado: ") + path)
        with source.open(path, read_ahead=True) as f:
            target.put(path, f, progress=progress, transferred=advance)
        sent += size
    for system, items in edits.items():
        progress(system + "/gamelist.xml")
        apply_metadata(
            target,
            system,
            (
                (p, v, {k: source.read(r) for k, r in art.items()})
                for p, v, art in items
            ),
            progress=progress,
        )
