"""Use real rsync, substituting a local pipe for the remote shell only."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from pocket.toolings import BUNDLED


class Sender(unittest.TestCase):
    @unittest.skipUnless(shutil.which("rsync"), "CI installs rsync")
    def test_only_send_saves(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            roms = root / "User ROMs"
            tools = roms / "ports"
            tools.mkdir(parents=True)
            out = root / "PocketSaves"
            out.mkdir()
            script = tools / "Pocket-Send-Saves.sh"
            shutil.copyfile(BUNDLED / script.name, script)
            good = [
                "psx/Sample.state3",
                "psx/Sample.state3.png",
                "gb/Twin.SRM",
                "gb/Game A.state.auto",
                "nes/Action.state1122",
                "psx/Sample.mcr",
                "test.sav",
            ]
            excluded = [
                "psx/Sample.state3.zip",
                "psx/Sample.state3secret",
                "psx/Sample.iso",
                "gb/Twin.gb",
                "bios/secret.sav",
                ".hidden/state.srm",
                "psx/.hidden.sav",
                "ports/other.srm",
            ]
            for name in good + excluded:
                dest = roms / name
                dest.parent.mkdir(exist_ok=True, parents=True)
                dest.write_text(name)
            (roms / "linked.srm").symlink_to(roms / "psx/Sample.iso")
            shim = root / "ssh"
            shim.write_text("""#!/bin/sh
while [ "$1" = -o ]; do shift 2; done
[ "$1" = pocket-pc ] && [ "$2" = rsync ] && [ "$3" = --server ] || exit 3
shift 2
exec rsync "$@"
""")
            shim.chmod(0o700)
            subprocess.run(
                ["sh", str(script)],
                cwd=root,
                env={**os.environ, "PATH": tmp + os.pathsep + os.environ["PATH"]},
                check=True,
                timeout=25,
            )
            (folder,) = out.iterdir()
            result = {
                str(p.relative_to(folder)): p.read_text()
                for p in folder.rglob("*")
                if p.is_file()
            }
            self.assertEqual(result, {name: name for name in good})
