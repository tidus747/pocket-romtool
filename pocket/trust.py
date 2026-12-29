"""First contact stops before authentication. Only the GUI can request a pin."""

import base64
import fcntl
import hashlib
import os
import re
from pathlib import Path

from .i18n import tr


def pins():
    return (
        Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
        / "pocket-romtool/known_hosts"
    )


def fingerprint(key):
    digest = hashlib.sha256(key.asbytes()).digest()
    return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")


class UnknownHost(Exception):
    def __init__(self, address, key):
        self.address, self.key = address, key
        super().__init__(f"{address}\n{key.get_name()}\n{fingerprint(key)}")

    def remember(self):
        import paramiko

        path = pins()
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(path, os.O_APPEND | os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "a+") as out:
            fcntl.flock(out, fcntl.LOCK_EX)
            saved = paramiko.HostKeys(str(path))
            if self.address in saved:
                if not saved.check(self.address, self.key):
                    raise ValueError(
                        tr("La clave SSH ha cambiado. Conexión bloqueada.")
                    )
                return
            out.write(f"{self.address} {self.key.get_name()} {self.key.get_base64()}\n")
            out.flush()


class FirstContact:
    def missing_host_key(self, client, hostname, key):
        raise UnknownHost(hostname, key)


def configure(client, host, port, interactive):
    import paramiko

    if not re.fullmatch(r"[a-zA-Z0-9_.:%-]+", host) or not 1 <= port <= 65535:
        raise ValueError(tr("Equipo o puerto SSH no válido."))
    address = host if port == 22 else f"[{host}]:{port}"
    # Load both sets explicitly. Never rewrite, merge or discard OpenSSH entries.
    known = Path.home() / ".ssh/known_hosts"
    if known.exists():
        client.load_host_keys(str(known))
    if pins().exists():
        saved = paramiko.HostKeys(str(pins()))
        if address in saved:
            keys = client.get_host_keys()
            for name, key in saved[address].items():
                if address in keys and not keys.check(address, key):
                    raise ValueError(
                        tr("La clave SSH ha cambiado. Conexión bloqueada.")
                    )
                keys.add(address, name, key)
    client.set_missing_host_key_policy(
        FirstContact() if interactive else paramiko.RejectPolicy()
    )
