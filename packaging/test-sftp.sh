#!/usr/bin/env bash
set -eu
test -f /.dockerenv && test "$HOME" = /home/tester || exit 1
test ! -e "$HOME/.ssh/known_hosts" || exit 1
S=$HOME
export XDG_STATE_HOME="$S/state"
mkdir -p "$S/card/psx" "$S/card/ports" "$S/.ssh"
ssh-keygen -q -t ed25519 -N '' -f "$S/host"
ssh-keygen -q -t ed25519 -N '' -f "$S/client"
echo "[127.0.0.1]:49352 $(cat "$S/host.pub")" >"$S/.ssh/known_hosts"
cat >"$S/sshd_config" <<CONF
HostKey $S/host
ListenAddress 127.0.0.1
Port 49352
PidFile $S/pid
AuthorizedKeysFile $S/client.pub
PasswordAuthentication no
PermitEmptyPasswords no
AuthenticationMethods publickey
KbdInteractiveAuthentication no
AllowUsers $(id -un)
DisableForwarding yes
Subsystem sftp internal-sftp
CONF
/usr/sbin/sshd -D -e -f "$S/sshd_config" 2>"$S/log" &
server=$!
trap 'kill "$server" 2>/dev/null || cat "$S/log"' EXIT
sleep 1
args=(--host 127.0.0.1 --port 49352 --user "$(id -un)" --key "$S/client")
printf 'original' > "$S/card/psx/Example.state3"
printf 'preview' > "$S/card/psx/Example.state3.png"
romtool save-backup "$S/card" "${args[@]}" --apply
key=$(romtool save-history "$S/card" "${args[@]}" | python3 -c "import json,sys; print(next(iter(json.load(sys.stdin))))")
printf 'now' > "$S/card/psx/Example.state3"
romtool save-restore "$S/card" "${args[@]}" --id "$key" --apply
test "$(cat "$S/card/psx/Example.state3")" = original
PYTHONPATH=/usr/share/pocket-romtool python3 - <<'PY'
from pocket.storage import connect,Store
from pocket.toolings import install_script,script_data,BUNDLED
from pathlib import Path
import getpass
with connect('127.0.0.1',getpass.getuser(),49352,key=str(Path.home()/'client')) as ssh:
 st=Store(Path.home()/'card',ssh)
 assert len(list(BUNDLED.glob('*.sh'))) == 3
 for p in BUNDLED.glob('*.sh'):
    install_script(st,'ports',p.name,script_data(p))
    assert (Path(st.root)/'ports'/p.name).read_bytes()==p.read_bytes()
 st.close()
PY
echo 'SSH/SFTP OK'
