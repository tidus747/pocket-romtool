"""Resolve playlist entries using the inventory, never by opening a path from text."""

import re
import shlex
from pathlib import PurePosixPath as Path

from .i18n import tr
from .storage import CHUNK, relative

PLAYLIST = (".m3u", ".m3u8")
DESCRIPTORS = (*PLAYLIST, ".cue", ".gdi")


def references(ext, data):
    lines = data.decode("utf-8-sig").splitlines()
    if ext == ".cue":
        refs = []
        for line in lines:
            if re.match(r"\s*FILE\s", line, re.I):
                match = re.fullmatch(r"\s*FILE\s+(.+?)\s+\S+\s*", line, re.I)
                if not match:
                    raise ValueError(tr("Pista CUE no válida"))
                refs.append(match[1].strip('"'))
        return refs
    if ext == ".gdi":
        return [shlex.split(s)[4] for s in lines[1:] if s.strip()]
    return [s.strip() for s in lines if s.strip() and not s.lstrip().startswith("#")]


def resolve(path, ref, root):
    """Keep every component inside this system, even for nested playlists."""
    if len(ref) >= 2 and ref[0] == ref[-1] == '"':
        ref = ref[1:-1]
    ref = ref.replace(chr(92), "/")
    if not ref or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", ref):
        raise ValueError(ref)
    base = list(Path(path).parent.parts)
    absolute = ref.startswith("/")
    if absolute:
        if not root or ".." in Path(ref).parts:
            raise ValueError(ref)
        ref = str(Path(ref).relative_to(Path(root) / base[0]))
        base = base[:1]
    for part in Path(ref).parts:
        if part == "..":
            if len(base) == 1:
                raise ValueError(ref)
            base.pop()
        else:
            base.append(part)
    return relative("/".join(base)), absolute


def bundles(store, files, errors, progress=None, *, strict=False):
    """One catalogue title per playlist, with physical files in dependency order."""
    root = getattr(getattr(store, "store", store), "root", None)
    edges = {}
    failed = set()
    absolute = set()
    for n, path in enumerate(files, 1):
        ext = Path(path).suffix.lower()
        if ext not in DESCRIPTORS:
            continue
        if progress:
            progress(tr("Leyendo pistas · {}/{} · {}").format(n, len(files), path))
        entries = edges[path] = []
        try:
            refs = references(ext, store.read(path, CHUNK))
            if not refs:
                raise ValueError(tr("Pistas ausentes o no admitidas"))
            for ref in refs:
                try:
                    child, fixed = resolve(path, ref, root)
                    if fixed:
                        absolute.add(path)
                    entries.append(child)
                except ValueError:
                    # Keep the original label for diagnostics only.
                    entries.append(None)
                    failed.add(path)
                    errors.append(tr("{}: ruta no admitida · {}").format(path, ref))
        except (OSError, ValueError, IndexError) as exc:
            if strict and isinstance(exc, OSError):
                raise
            errors.append(f"{path}: {exc}")
            failed.add(path)

    def collect(path, parents, parts, missing):
        if path is None or path not in files:
            missing.append(path or tr("Ruta no admitida"))
            return
        if path in parents or len(parents) > 12:
            missing.append(tr("Referencia circular o demasiado profunda · ") + path)
            return
        if path in parts:
            return
        if path in failed:
            missing.append(path)
        for child in edges.get(path, ()):
            collect(child, parents | {path}, parts, missing)
        parts[path] = files[path]

    groups = {}
    children = set()
    for n, (path, entries) in enumerate(edges.items(), 1):
        if progress and n % 64 == 1:
            progress(tr("Agrupando pistas · {}/{} · {}").format(n, len(edges), path))
        parts, missing, discs = {}, [], []
        playlist = path.lower().endswith(PLAYLIST)
        for child in entries:
            members, problems = {}, []
            collect(child, {path}, members, problems)
            parts.update(members)
            missing.extend(problems)
            if playlist:
                discs.append(
                    dict(path=child or "", files=list(members), missing=problems)
                )
        parts[path] = files[path]
        issue = ""
        if missing or path in failed:
            issue = tr("Conjunto incompleto")
            if missing:
                issue += " · " + ", ".join(dict.fromkeys(missing))
            errors.append(f"{path}: {issue}")
        elif any(p in absolute for p in parts):
            issue = tr("Ruta absoluta en la lista. Usa rutas relativas para copiar.")
            errors.append(f"{path}: {issue}")
        # Keep broken descriptors visible, including cycles. Valid discs of an
        # incomplete playlist remain accessible in the ordered disc view.
        children.update(
            p
            for p in parts
            if p != path
            and not p.lower().endswith(PLAYLIST)
            and (playlist or not issue)
        )
        groups[path] = parts, issue, discs

    for path, size in files.items():
        if path in children or any(p.startswith(".") for p in Path(path).parts):
            continue
        parts, issue, discs = groups.get(path, ({path: size}, "", []))
        yield path, parts, issue, discs
