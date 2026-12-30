#!/usr/bin/env bash
set -eu
test -f /.dockerenv && test "$HOME" = /home/tester || exit 1
test ! -e "$HOME/.ssh/known_hosts" || exit 1
S=$HOME
export XDG_STATE_HOME="$S/state"
mkdir -p "$S/card/psx" "$S/card/ports" "$S/.ssh"
ssh-keygen -q -t ed25519 -N '' -f "$S/host"
ssh-keygen -q -t ed25519 -N '' -f "$S/client"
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
mkdir -p "$S/card2/gb"
touch "$S/card/psx/Game.chd" "$S/card2/gb/Other.gb"
PYTHONPATH=/usr/share/pocket-romtool python3 - <<'PY'
from pathlib import Path
import getpass
import paramiko
from pocket import trust
from pocket.storage import connect
from pocket.cards import open_cards, read_libraries
home = Path.home()
def login():
    return connect("127.0.0.1",getpass.getuser(),49352,key=str(home/"client"),interactive=True)
try:
    login()
except trust.UnknownHost as prompt:
    assert prompt.address=="[127.0.0.1]:49352"
    assert prompt.key.get_base64()==(home/"host.pub").read_text().split()[1]
    assert not trust.pins().exists()
    prompt.remember()
else:
    raise AssertionError("Expected first contact")
with login() as ssh:
    config={"root": str(home/"card"),"root2": str(home/"card2")}
    cards=open_cards(config,ssh)
    _,views=read_libraries(None,cards,False,print)
    assert views[0].states=={"psx/Game.chd":"device","gb/Other.gb":"device"}
    # Stop in the middle of a large READDIR, then reuse the original SFTP
    # channel for the retry and confirm we don't need a stat call per save.
    from pocket import saves
    from unittest.mock import patch

    root = home / "card2" / "gb"
    for n in range(1100):
        (root / f"Sample {n}.state3").write_bytes(b"test")
    (root / "Sample 0.state3.png").write_bytes(b"preview")

    class StopRead(Exception):
        pass

    def stop(message):
        if " 32 partidas" in message or " 32 saves" in message:
            raise StopRead

    try:
        saves.discover(cards[1], progress=stop)
    except StopRead:
        pass
    else:
        raise AssertionError("Missing in-folder progress")

    with patch.object(cards[1],"stat",wraps=cards[1].stat) as calls:
        results = saves.discover(cards[1])
        assert len(results)==1100 and results[0].modified and results[0].preview
        assert calls.call_count < 10, calls.call_count
        print("SFTP cancel/retry OK, 1100 slots,",calls.call_count,"stat calls")
    assert cards[1].read("gb/Sample 0.state3")==b"test"
    from pocket.catalog import compare, scan, plan
    from pocket.storage import Store
    from pocket import remote
    from unittest.mock import patch
    import io

    assert all(c.backend=="SSH + Python" for c in cards)
    sample=home/"two cards ' ñ"
    for base in (sample,home/"PC"):
        d=base/"psx"
        (d/"Discs").mkdir(parents=True)
        (d/"Discs"/"Têst.cue").write_text('FILE "Têst.bin" BINARY')
        (d/"Discs"/"Têst.bin").write_bytes(b"T"*2100000)
        (d/"images").mkdir()
        (d/"images"/"box.png").write_bytes(b"pic")
        (d/"gamelist.xml").write_text("<gameList><game><path>./Discs/Têst.cue</path><image>./images/box.png</image></game></gameList>")
        (d/"symlink.zip").symlink_to(home/"client")
        (d/"nested").symlink_to(home/"PC")
        for i in range(500):
            (d/f"Game {i}.zip").write_bytes(b"rom")
    pc=Store(home/"PC")
    remote_card=Store(sample,ssh)
    local=scan(pc)
    with patch.object(remote_card.sftp,"listdir_attr",side_effect=AssertionError), patch.object(remote_card,"open",side_effect=AssertionError):
        fast=scan(remote_card)
        assert fast==local and len(fast[0])==501 and not fast[1], fast[1][:10]
        assert set(compare(local[0],fast[0],pc,remote_card,True).values())=={"equal"}
        assert plan(pc,remote_card,local[0],fast[0],["psx/Discs/Têst.cue"])==({}, {})
        (sample/"psx/Game 5.zip").write_bytes(b"bad")
        assert compare(local[0],fast[0],pc,remote_card,True)["psx/Game 5.zip"]=="conflict"
    assert remote_card.backend=="SSH + Python"
    remote_card.put("psx/Extra.zip",io.BytesIO(b"X"*1200000))
    assert remote_card.read("psx/Extra.zip")==b"X"*1200000
    # A large XML and an unrelated system on a second card. Verify both
    # paths, including cancellation partway through an SFTP directory.
    from pocket.cards import available_systems
    from pocket.ui import Cancelled

    (sample/"gba").mkdir()
    (sample/"gba/Ignore.gba").write_bytes(b"not PSX")
    xml = sample/"psx/gamelist.xml"
    xml.write_bytes(xml.read_bytes().replace(b"<gameList>", b"<gameList>"+b" "*(2*1024*1024)))
    assert available_systems(pc,[remote_card,cards[1]],lambda _:None)=={"psx","gb","gba"}
    for accelerated in (True,False):
        remote_card.fast=accelerated
        messages=[]
        _,views=read_libraries(pc,[remote_card,cards[1]],False,messages.append,["psx"])
        assert len(views[1].rows)==502 and not views[2].rows
        assert all(p.startswith("psx/") for p in views[0].states)
        assert any("gamelist.xml" in m and "MiB" in m for m in messages)
        assert not any("Ignore.gba" in m for m in messages)
        assert remote_card.fast==accelerated
    def cancel_scan(msg):
        if "psx" in msg and "128" in msg:
            raise Cancelled
    try:
        scan(remote_card,["psx"],cancel_scan)
    except Cancelled:
        pass
    else:
        raise AssertionError("Missing SFTP cancellation checkpoint")
    assert len(scan(remote_card,["psx"],lambda _:None)[0])==502
    remote_card.fast=True
    print("System filter OK, SSH + SFTP, XML progress, two cards, cancellation and retry")
    with patch.object(remote,"records",side_effect=remote.Unavailable):
        assert scan(remote_card)==scan(Store(sample))
    assert remote_card.backend=="SFTP"
    from pocket.library import Library
    db=Library(home/"offline"/"library.sqlite3")
    for accelerated in (True,False):
        remote_card.fast=accelerated
        # Both backends must notice a new nested game but skip unchanged systems.
        left,views=db.refresh(pc,[remote_card,cards[1]],False,lambda _:None)
        assert not db.warning and "gb/Other.gb" in views[0].rows
        assert remote_card.fast==accelerated, "unexpected SFTP fallback"
        with patch.object(remote_card, "read",side_effect=AssertionError), patch("pocket.library.scan",side_effect=AssertionError):
            cached,remaining=db.refresh(pc,[remote_card,cards[1]],False,lambda _:None)
            assert cached==left and remaining==views and db.reused==4, (db.updated,db.reused)
        new_file=sample/"psx/Discs/New.chd"
        new_file.write_bytes(b"disc")
        _,focus=db.refresh(pc,[remote_card,cards[1]],False,lambda _:None,["psx"])
        assert "psx/Discs/New.chd" in focus[0].rows and db.updated==1 and db.reused==1
        new_file.unlink()
        db.refresh(pc,[remote_card,cards[1]],False,lambda _:None,["psx"])
        assert db.updated==1
    _,saved,_,merged,folders,_=db.restore([],lambda _:None)
    assert len(saved)==2 and "gb/Other.gb" in merged[0].rows and "psx/Discs/New.chd" not in merged[0].rows
    print("SQLite OK, SSH + SFTP, partial refresh, nested change and offline dual-card view")
    from pocket.catalog import apply_metadata,parse
    from pocket.demo import poster
    from pocket.storage import CHUNK
    for use_python in (True,False):
        remote_card.fast=use_python
        phases=[]
        original=xml.read_bytes()
        title = "¡Niño & <aventura> 🎮! " + str(use_python)
        art=poster(title[:5])
        # Include enough text in a real node to keep the serialized XML above 1 MiB.
        desc="x"* (CHUNK+100)
        apply_metadata(remote_card,"psx",[("psx/Extra.zip",dict(name=title,desc=desc),dict(image=art,thumbnail=art))],True,progress=phases.append)
        updated=xml.read_bytes()
        assert len(updated)>CHUNK
        assert title in [g.findtext("name") for g in parse(updated).findall("game")]
        assert any("Reemplazando archivo" in p for p in phases)
        assert not list(sample.rglob("*.part"))
        assert remote_card.fast == use_python
        remote_card.restore(next(iter(remote_card.history())))
        assert xml.read_bytes()==original
    print("XML save + restore OK, UTF-8, covers, SSH and SFTP")
    remote_card.close()
    print("Remote Linux: 501 titles, batched hashes, conflict, upload and SFTP fallback OK")
    multidisc = home / "card2/psx"
    hidden = multidisc / ".hidden"
    hidden.mkdir(parents=True,exist_ok=True)
    names = [f".hidden/Example (Disc {n}).chd" for n in range(1,5)]
    playlist = multidisc/"Example.m3u"
    playlist.write_text("#EXTM3U\n"+"\n".join(names),encoding="utf-8-sig")
    for name in names:
        (multidisc/name).write_bytes(name.encode())
    from pocket.library import Library
    for use_python in (True,False):
        cards[1].fast = use_python
        cache = Library(home/f"discs-{use_python}.sqlite3")
        def catalogue():
            _,views = cache.refresh(None,cards,False,lambda _:None,["psx"])
            assert cards[1].fast == use_python
            return views[2].rows["psx/Example.m3u"]
        game = catalogue()
        assert game.disc_count == 4 and len(game.parts) == 5
        assert catalogue()==game and cache.reused==2
        (multidisc/names[2]).unlink()
        partial = catalogue()
        assert partial.disc_count==3 and partial.discs[2]["missing"]==["psx/"+names[2]]
        assert partial.issue
        (multidisc/names[2]).write_bytes(names[2].encode())
        assert catalogue()==game
    print("M3U OK, SD2, hidden discs, missing disc 3, SSH, SFTP and SQLite")
    from pocket import frontend as es
    for card,name in (("card","Old"),("card2","New")):
        theme=home/card/"themes"/name
        theme.mkdir(parents=True)
        (theme/"theme.xml").write_bytes(b"<theme/>")
    (home/"card/bgmusic").mkdir(exist_ok=True)
    settings=home/"frontend/es_settings.cfg"
    settings.parent.mkdir()
    original=b'<config><string name="ThemeSet" value="Old"/></config>'
    settings.write_bytes(original)
    (settings.parent/"themes").symlink_to(home/"card2/themes")
    (settings.parent/"music").symlink_to(home/"card/bgmusic")
    routes=es.discover(cards,es_dir=str(settings))
    themes=es.preferred(routes.themes)
    assert themes.linked and themes.card==2
    assert es.preferred(routes.music).linked and es.preferred(routes.music).card==1
    target=es.preferred(routes.settings)
    changed=es.activate(themes,"New",target,es.current(target))
    assert changed.name=="New" and settings.read_bytes()==original.replace(b"Old", b"New")
    target.store.restore(es.previous(target,changed))
    assert settings.read_bytes()==original
    print("ThemeSet OK, SD2 themes, SD1 music, external config and restore")
    from pocket import devices
    from pocket.library import key
    from pocket.device_panel import check
    assert devices.inspect(cards)==[None,None]
    device_id=devices.register(cards,[None,None])
    assert cards[0].card_id!=cards[1].card_id
    assert devices.inspect(cards)==[devices.read(c) for c in cards]
    report=check(cards,None,dict(es_dir=str(settings)),lambda _:None)
    assert report["theme_set_readable"] and report["cards"]==2
    slot=home/"card/psx/Identity.state3"
    slot.write_bytes(b"from SSH")
    backup=saves.snapshot(cards[0],saves.Save("psx/Identity.state3","Slot 3",8,""))
    mounted=[Store(home/"card2"), Store(home/"card")]
    assert devices.attach(mounted)==device_id
    assert key(mounted[1])==key(cards[0]) and key(mounted[0])==key(cards[1])
    assert backup in saves.history(mounted[1]) and backup not in saves.history(mounted[0])
    slot.write_bytes(b"now mounted")
    saves.restore(mounted[1],backup)
    assert slot.read_bytes()==b"from SSH"
    slot.unlink()
    assert device_id not in str(report)
    print("Identity OK, SSH to mounted SD, reversed card order, shared history, restore and compatibility")
    for c in cards:
        c.close()
original=trust.pins().read_bytes()
trust.pins().write_text("[127.0.0.1]:49352 "+(home/"client.pub").read_text())
try:
    login()
except ValueError as exc:
    assert "SHA256:" in str(exc)
else:
    raise AssertionError("Changed host accepted")
trust.pins().write_bytes(original)
print("SSH first contact, two SFTP roots and changed host OK")
PY
echo "[127.0.0.1]:49352 $(cat "$S/host.pub")" >"$S/.ssh/known_hosts"
args=(--host 127.0.0.1 --port 49352 --user "$(id -un)" --key "$S/client")
printf 'original' > "$S/card/psx/Example.state3"
printf 'preview' > "$S/card/psx/Example.state3.png"
romtool save-backup "$S/card" "${args[@]}" --apply
# Other fixtures also back up this card. Never select by timestamp or row position.
key=$(romtool save-history "$S/card" "${args[@]}" | python3 -c '
import json, sys
key, = [k for k, item in json.load(sys.stdin).items() if item["path"] == "psx/Example.state3"]
print(key)
')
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
