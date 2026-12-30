"""One rooted file API for a workstation, a mounted card or a verified SSH peer."""

import ctypes
import hashlib
import io
import json
import os
import stat
import uuid
from contextlib import contextmanager, suppress
from pathlib import Path, PurePosixPath

from .i18n import tr

STATE = (
    Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state") / "pocket-romtool"
)
CHUNK = 1024 * 1024


def relative(name):
    if (
        not name
        or name.startswith("/")
        or "\\" in name
        or any(ord(c) < 32 for c in name)
    ):
        raise ValueError(tr("Ruta no válida: {!r}").format(name))
    p = PurePosixPath(name)
    if ".." in p.parts or not p.parts or name.startswith("~"):
        raise ValueError(tr("Ruta fuera de biblioteca: {!r}").format(name))
    return str(p)


def connect(host, user, port=22, password=None, key=None, *, interactive=False):
    import paramiko

    from . import trust

    ssh = paramiko.SSHClient()
    try:
        trust.configure(ssh, host, int(port), interactive)
        ssh.connect(
            host,
            port=int(port),
            username=user,
            password=password or None,
            key_filename=key or None,
            timeout=10,
            banner_timeout=10,
            auth_timeout=15,
            channel_timeout=25,
        )
        return ssh
    except paramiko.BadHostKeyException as exc:
        ssh.close()
        raise ValueError(
            tr("La clave SSH ha cambiado. Conexión bloqueada.")
            + "\n"
            + host
            + "\n"
            + trust.fingerprint(exc.key)
        ) from exc
    except Exception:
        ssh.close()
        raise


def probe(ssh):
    command = """cat /etc/os-release
uname -srmo
command -v systemctl >/dev/null && systemctl --version | head -1
for tool in apt apk pacman opkg nmcli networkctl emulationstation retroarch; do command -v "$tool"; done
cat /proc/device-tree/model 2>/dev/null; echo
df -Th 2>/dev/null || df -h
for dir in /roms /roms2 /storage/roms /userdata/roms /boot /storage/.config/emulationstation/themes; do
  if test -d "$dir"; then ls -ld "$dir"; fi
done
cat /sys/class/graphics/fb0/virtual_size 2>/dev/null
for f in "$HOME"/.config/retroarch*/retroarch.cfg /storage/.config/retroarch*/retroarch.cfg; do
  if test -r "$f"; then echo "$f"; grep -E '^(savefile_directory|savestate_directory|sort_savefiles_enable|sort_savestates_enable|savestate_thumbnail_enable|savestate_auto_save|savefiles_in_content_dir|savestates_in_content_dir)[[:space:]]*=' "$f"; fi
done
for f in "$HOME"/.emulationstation/es_systems.cfg /etc/emulationstation/es_systems.cfg /storage/.config/emulationstation/es_systems.cfg; do
  if test -r "$f"; then echo "$f"; grep -Ei '<path>.*(tools|ports|scripts|system)|<extension>.*[.]sh' "$f"; fi
done
for dir in /roms /roms2 /storage/roms /userdata/roms; do
  for d in ports tools themes bgmusic music launchimages splash; do test ! -d "$dir/$d" || ls -ld "$dir/$d"; done
done
for dir in "$HOME"/.emulationstation /home/ark/.emulationstation /storage/.config/emulationstation /userdata/system/configs/emulationstation /etc/emulationstation; do
  for f in themes music es_settings.cfg; do test ! -e "$dir/$f" || ls -ld "$dir/$f"; done
done
python3 -I -S -B -V 2>/dev/null
for tool in rsync ssh nmcli nmtui connmanctl; do command -v "$tool"; done"""
    _, out, _err = ssh.exec_command(command, timeout=12)
    return out.read(65536).decode(errors="replace").replace("\0", "")


def stream_hash(f, writer=None, progress=None):
    h = hashlib.sha256()
    total = 0
    while data := f.read(CHUNK):
        if writer:
            writer.write(data)
        if progress:
            total += len(data)
            progress(total)
        h.update(data)
    return h.hexdigest()


def publish_local(src, dst):
    # Linux RENAME_NOREPLACE also works on cards without hard links.
    libc = ctypes.CDLL(None, use_errno=True)
    if hasattr(libc, "renameat2"):
        if libc.renameat2(-100, os.fsencode(src), -100, os.fsencode(dst), 1):
            err = ctypes.get_errno()
            raise OSError(err, os.strerror(err), dst)
    else:
        os.link(src, dst)
        os.unlink(src)


class Store:
    def __init__(self, root, ssh=None, *, shared=None):
        self.owns_channel = shared is None
        self.ssh = ssh
        self.sftp = None
        self.fast = bool(ssh and os.getenv("POCKET_ROMTOOL_SFTP_ONLY") != "1")
        self.backend = "SFTP" if ssh else "Local"
        if not root or not str(root).strip():
            raise ValueError(tr("Elige la carpeta de ROMs"))
        if ssh:
            if not str(root).startswith("/"):
                raise ValueError(tr("Se necesita ruta SSH absoluta"))
            self.sftp = shared if shared is not None else ssh.open_sftp()
            self.sftp.get_channel().settimeout(45)
            self.root = self.sftp.normalize(str(root))
            transport = ssh.get_transport()
            self.identity = (
                transport.get_remote_server_key().get_base64()
                + "@"
                + transport.get_username()
                + ":"
                + self.root
            )
        else:
            self.root = str(Path(root).expanduser().resolve(strict=True))
            self.identity = self.root
        if self.root == "/" or not stat.S_ISDIR(self.stat("").st_mode):
            raise ValueError(tr("Elige una subcarpeta existente, no la raíz"))
        self.anchor = self.fingerprint()
        self.original_identity = self.identity
        self.device_id = self.card_id = ""
        self.identity_roots = ()

    def fingerprint(self):
        st = self.stat("")
        return getattr(st, "st_dev", None), getattr(st, "st_ino", None)

    def close(self):
        if self.sftp and self.owns_channel:
            self.sftp.close()

    def stat(self, rel):
        p = self.root + ("/" + relative(rel) if rel else "")
        return self.sftp.lstat(p) if self.sftp else os.lstat(p)

    def path(self, rel, parents=False):
        if self.fingerprint() != self.anchor:
            raise OSError(tr("Ha cambiado el montaje"))
        parts = relative(rel).split("/")
        for i in range(len(parts)):
            sub = "/".join(parts[: i + 1])
            try:
                mode = self.stat(sub).st_mode
            except FileNotFoundError:
                if parents and i < len(parts) - 1:
                    (self.sftp.mkdir if self.sftp else os.mkdir)(self.root + "/" + sub)
                    continue
                break
            if stat.S_ISLNK(mode) or not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                raise ValueError(tr("Enlace o archivo especial: {}").format(sub))
        return self.root + "/" + relative(rel)

    def entries(self, folder=""):
        for name, mode, size, _ in self.entry_stats(folder):
            yield name, mode, size

    def entry_stats(self, folder="", reader=None):
        """Keep modification times returned by READDIR. No per-save round trip."""
        p = self.path(folder) if folder else self.root
        if self.sftp:
            entries = (
                reader.listdir_iter(p, read_aheads=4)
                if reader
                else self.sftp.listdir_attr(p)
            )
            for a in entries:
                if "/" not in a.filename:
                    yield a.filename, a.st_mode, a.st_size, a.st_mtime
        else:
            with os.scandir(p) as it:
                for a in it:
                    s = a.stat(follow_symlinks=False)
                    yield a.name, s.st_mode, s.st_size, s.st_mtime

    @contextmanager
    def scan_reader(self):
        """Keep pending READDIR replies off the main channel on cancellation."""
        reader = None
        if self.sftp:
            import paramiko

            try:
                reader = self.sftp.get_channel().get_transport().open_sftp_client()
            except paramiko.ChannelException:
                # Limited SSH servers may only allow the existing channel.
                pass
        try:
            if reader is not None:
                reader.get_channel().settimeout(45)
            yield reader
        finally:
            if reader is not None:
                reader.close()

    def open(self, rel, mode="rb", *, read_ahead=False, concurrency=16):
        path = self.path(rel)
        f = (self.sftp.open if self.sftp else open)(path, mode)
        if self.sftp and read_ahead:
            try:
                f.prefetch(max_concurrent_requests=concurrency)
            except Exception:
                f.close()
                raise
        return f

    def read(self, rel, limit=24 * CHUNK, *, progress=None):
        with self.open(rel) as f:
            if self.sftp:
                size = f.stat().st_size
                if size is not None and 65536 < size <= limit:
                    f.prefetch(
                        file_size=size,
                        max_concurrent_requests=48
                        if rel.endswith("/gamelist.xml")
                        else 16,
                    )
            if self.sftp and size and size > CHUNK:
                buf = io.BytesIO()
                while buf.tell() <= limit:
                    if progress:
                        progress(
                            f"{rel} · {buf.tell() // CHUNK}/{(size + CHUNK - 1) // CHUNK} MiB"
                        )
                    block = f.read(min(CHUNK, limit + 1 - buf.tell()))
                    if not block:
                        break
                    buf.write(block)
                data = buf.getvalue()
            else:
                data = f.read(limit + 1)
            if len(data) > limit:
                raise ValueError(tr("Demasiado grande: {}").format(rel))
            return data

    def hashes(self, paths, progress=None):
        """One SSH request per batch. Do not retain hashes between operations."""
        from .remote import Unavailable, checksums

        paths = list(dict.fromkeys(paths))
        if self.fast and paths:
            try:
                result = checksums(self, paths, progress)
                self.backend = "SSH + Python"
                return result
            except Unavailable:
                self.fast = False
                self.backend = "SFTP"
                if progress:
                    progress(tr("Continuando por SFTP…"))
        result = {}
        for i, path in enumerate(paths, 1):

            def report(total, p=path, n=i):
                if progress:
                    progress(f"SHA-256 · {n}/{len(paths)} · {p} · {total // CHUNK} MiB")

            result[path] = self.digest(path, report)
        return result

    def verified_digest(self, rel, size, progress=None):
        if self.fast and size >= CHUNK:
            return self.hashes([rel], progress)[rel]
        if progress:
            with self.open(
                rel, read_ahead=True, concurrency=48 if "/gamelist.xml" in rel else 16
            ) as f:
                return stream_hash(
                    f, progress=lambda n: progress(f"{n * 100 // max(1, size)} %")
                )
        return self.digest(rel)

    def digest(self, rel, progress=None):
        with self.open(rel, read_ahead=progress is None) as f:
            return stream_hash(f, progress=progress)

    def optional(self, rel, *, progress=None):
        try:
            return self.read(rel, progress=progress) if progress else self.read(rel)
        except FileNotFoundError:
            return None

    def put(
        self,
        rel,
        source,
        previous=None,
        *,
        previous_digest=None,
        expected_digest=None,
        progress=None,
        transferred=None,
    ):
        """Stage, reread and publish. New files must never replace existing files."""

        def stage(text):
            if progress:
                progress(text + " · " + rel)

        def verify(path, size, text):
            stage(text)
            return self.verified_digest(
                path,
                size,
                (lambda info: stage(text + " · " + info)) if progress else None,
            )

        from .devices import protect

        protect(self)
        stage(tr("Preparando destino"))
        dst = self.path(rel, parents=True)
        tmp = rel + "." + uuid.uuid4().hex + ".part"
        temp = self.path(tmp)
        with self.open(tmp, "wx" if self.sftp else "xb") as f:
            try:
                if self.sftp:
                    f.set_pipelined(True)
                stage(tr("Escribiendo temporal"))

                def written(n):
                    if transferred:
                        transferred(n)
                    else:
                        stage(
                            tr("Escribiendo temporal") + f" · {(n + 1023) // 1024} KiB"
                        )

                checksum = stream_hash(
                    source, f, written if progress or transferred else None
                )
                f.flush()
                if not self.sftp:
                    os.fsync(f.fileno())
            except Exception:
                f.close()
                with suppress(OSError):
                    (self.sftp.remove if self.sftp else os.unlink)(temp)
                raise
        try:
            if (expected_digest is not None and checksum != expected_digest) or verify(
                tmp, self.stat(tmp).st_size, tr("Verificando temporal")
            ) != checksum:
                raise IOError(tr("Verificación SHA-256 fallida"))
            protect(self)
            if previous is None and previous_digest is None:
                stage(tr("Publicando archivo"))
                (self.sftp.rename if self.sftp else publish_local)(temp, dst)
            else:
                if verify(
                    rel,
                    len(previous) if previous is not None else self.stat(rel).st_size,
                    tr("Comprobando original"),
                ) != (
                    previous_digest
                    if previous_digest is not None
                    else hashlib.sha256(previous).hexdigest()
                ):
                    raise ValueError(tr("El destino cambió. Vuelve a analizar."))
                stage(tr("Reemplazando archivo"))
                mode = stat.S_IMODE(self.stat(rel).st_mode) & 0o777
                if stat.S_IMODE(self.stat(tmp).st_mode) != mode:
                    (self.sftp.chmod if self.sftp else os.chmod)(temp, mode)
                (self.sftp.posix_rename if self.sftp else os.replace)(temp, dst)
        finally:
            with suppress(FileNotFoundError, OSError):
                (self.sftp.remove if self.sftp else os.unlink)(temp)
        return checksum

    def backups(self):
        return STATE / "backups" / hashlib.sha256(self.identity.encode()).hexdigest()

    def edit(self, rel, old, new, *, progress=None):
        if old == new:
            return
        if progress:
            progress(tr("Guardando copia local") + " · " + rel)
        folder = self.backups()
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        from datetime import datetime

        ident = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        if old is not None:
            with (folder / (ident + ".bak")).open("xb") as f:
                f.write(old)
        info = dict(
            path=relative(rel),
            after=hashlib.sha256(new).hexdigest(),
            before=hashlib.sha256(old).hexdigest() if old is not None else None,
        )
        with (folder / (ident + ".json")).open("x") as f:
            json.dump(info, f)
        self.put(rel, io.BytesIO(new), old, progress=progress)
        return ident

    def history(self):
        return {
            p.stem: json.loads(p.read_text())
            for p in sorted(self.backups().glob("*.json"), reverse=True)
        }

    def restore(self, ident):
        from .devices import protect

        protect(self)
        info = self.history()[ident]
        rel = info["path"]
        current = self.read(rel)
        if hashlib.sha256(current).hexdigest() != info["after"]:
            raise ValueError(tr("El archivo cambió desde esta copia. No se toca."))
        if info["before"] is None:
            if not rel.endswith("/gamelist.xml"):
                raise ValueError(tr("Solo se puede retirar una lista creada aquí"))
            (self.sftp.remove if self.sftp else os.unlink)(self.path(rel))
        else:
            data = (self.backups() / (ident + ".bak")).read_bytes()
            if hashlib.sha256(data).hexdigest() != info["before"]:
                raise ValueError(tr("Copia dañada"))
            self.edit(rel, current, data)
