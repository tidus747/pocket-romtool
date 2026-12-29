"""Build the native Debian 13 package as an unprivileged user, without pip."""

import gzip
import hashlib
import os
import subprocess
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "pocket-romtool"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
DEB_VERSION = VERSION + "-1"
OUTPUT = ROOT / "dist" / f"{NAME}_{DEB_VERSION}_all.deb"

# Keep Debian's Python packages separate from the wheel's PyPI dependencies.
CONTROL = f"""Package: {NAME}
Version: {DEB_VERSION}
Section: games
Priority: optional
Architecture: all
Maintainer: Pocket ROMtool contributors <tidus747@users.noreply.github.com>
Homepage: https://github.com/tidus747/pocket-romtool
Depends: python3 (>= 3.11), python3-pyside6.qtwidgets (>= 6.7), python3-paramiko (>= 3.5.1), python3-pil (>= 11), qt6-qpa-plugins, ca-certificates
Recommends: qt6-wayland, libqt6svg6, fonts-dejavu-core
Suggests: ffmpeg, openssh-client
Description: desktop and CLI manager for EmulationStation libraries
 Compare local ROM collections with a mounted card or SSH handheld,
 manage artwork and back up RetroArch saves and states.
 Includes a demo with fictional games. No ROMs are included.
"""
LAUNCHER = b"""#!/usr/bin/python3 -I
import sys
sys.path.insert(0, "/usr/share/pocket-romtool")
from pocket.cli import main
raise SystemExit(main())
"""


def build(stage):
    def put(rel, data, mode=0o644):
        dest = stage / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        dest.chmod(mode)

    for pattern in ("pocket/*.py", "pocket/scripts/*.py", "pocket/scripts/*.sh"):
        for source in ROOT.glob(pattern):
            put(Path("usr/share", NAME, source.relative_to(ROOT)), source.read_bytes())
    put("usr/bin/pocket-romtool", LAUNCHER, 0o755)
    (stage / "usr/bin/romtool").symlink_to(NAME)
    desktop = ROOT / "packaging/pocket-romtool.desktop"
    put("usr/share/applications/pocket-romtool.desktop", desktop.read_bytes())
    put(
        "usr/share/icons/hicolor/scalable/apps/pocket-romtool.svg",
        (ROOT / "docs/assets/mark.svg").read_bytes(),
    )
    doc = Path("usr/share/doc", NAME)
    put(doc / "copyright", (ROOT / "LICENSE").read_bytes())
    for name in ("README.md", "README.en.md"):
        put(doc / (name + ".gz"), gzip.compress((ROOT / name).read_bytes(), mtime=0))
    put(doc / "piensa3d.md", (ROOT / "packs/piensa3d/README.md").read_bytes())

    files = [p for p in sorted(stage.rglob("*")) if p.is_file() and not p.is_symlink()]
    size = sum((p.stat().st_size + 1023) // 1024 for p in files)
    put("DEBIAN/control", (CONTROL + f"Installed-Size: {size}\n").encode())
    sums = "".join(
        f"{hashlib.md5(p.read_bytes(), usedforsecurity=False).hexdigest()}  {p.relative_to(stage)}\n"
        for p in files
    )
    put("DEBIAN/md5sums", sums.encode())
    for directory in [stage, *stage.rglob("*")]:
        if directory.is_dir():
            directory.chmod(0o755)
    OUTPUT.parent.mkdir(exist_ok=True)
    subprocess.run(
        ["dpkg-deb", "--root-owner-group", "-Zxz", "--build", stage, OUTPUT],
        check=True,
        env={"SOURCE_DATE_EPOCH": "0", **os.environ},
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        build(Path(tmp))
