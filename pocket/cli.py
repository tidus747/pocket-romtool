"""CLI uses the very same plans as the desktop."""

import argparse
import getpass
import json
import sys
from collections import Counter, defaultdict
from contextlib import ExitStack
from pathlib import Path

from .catalog import apply_metadata, compare, execute, export, export_discs, plan, scan
from .i18n import tr
from . import devices
from .cards import open_cards
from .providers import download, lookup
from .storage import Store, connect, probe


def run(args):
    with ExitStack() as stack:
        ssh = None
        if args.host:
            if not args.user:
                raise ValueError(tr("--user requerido"))
            ssh = connect(
                args.host,
                args.user,
                args.port,
                getpass.getpass() if args.password else None,
                args.key,
            )
            stack.callback(ssh.close)
        if args.device and args.action not in ("sync", "compare", "export"):
            raise ValueError(tr("--device solo para compare, sync o export"))
        if args.action == "probe":
            if not ssh:
                raise ValueError(tr("Usa --host y --user"))
            print(probe(ssh))
            return
        if not args.root:
            raise ValueError(tr("Falta ROOT"))
        if args.action == "identify":
            cards = open_cards(dict(root=args.root, root2=args.root2), ssh)
            for card in cards:
                stack.callback(card.close)
            tags = devices.inspect(cards)
            if args.apply:
                devices.register(cards, tags)
                tags = devices.inspect(cards)
            print(
                json.dumps(
                    [
                        dict(
                            root=c.root,
                            device_id=t[0] if t else None,
                            card_id=t[1] if t else None,
                        )
                        for c, t in zip(cards, tags, strict=True)
                    ],
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return
        if args.root2:
            raise ValueError("--root2: identify")
        if args.legacy_history and args.action not in (
            "save-history",
            "backups",
            "restore",
            "save-restore",
        ):
            raise ValueError(
                "--legacy-history: save-history, backups, restore, save-restore"
            )
        a = Store(args.root, ssh if not args.device else None)
        stack.callback(a.close)
        devices.attach([a])
        if args.legacy_history:
            a.identity = a.original_identity
        if args.action in ("saves", "save-backup", "save-restore", "save-history"):
            from .saves import command

            return command(args, a)
        if args.action == "backups":
            print(json.dumps(a.history(), indent=2))
            return
        if args.action == "restore":
            if not args.id:
                raise ValueError(tr("--id requerido"))
            print(a.history()[args.id])
            if args.apply:
                a.restore(args.id)
            return
        left, issues = scan(a, args.system)
        for msg in issues:
            print(msg, file=sys.stderr)
        comparison = None
        inventory = left
        if args.action == "export" and args.device:
            b = Store(args.device, ssh)
            stack.callback(b.close)
            devices.attach([b])
            right, issues = scan(b, args.system)
            for msg in issues:
                print(msg, file=sys.stderr)
            states = compare(left, right, a, b, args.verify)
            comparison = (states, left, right)
            inventory = {p: left.get(p) or right[p] for p in states}
        rows = [
            r
            for r in inventory.values()
            if (not args.missing or args.missing in r.missing)
            and (not args.search or r.matches(args.search.casefold()))
            and (not args.favorites or r.data.get("favorite") == "true")
            and (not args.never_played or r.data.get("playcount", "") in ("", "0"))
        ]
        if args.action in ("audit", "doctor", "scan"):
            for system in sorted({r.system for r in rows}):
                group = [r for r in rows if r.system == system]
                print(
                    system,
                    len(group),
                    dict(Counter(k for r in group for k in r.missing)),
                )
            print(tr("{} ROMs · {} incidencias").format(len(rows), len(issues)))
        elif args.action == "list":
            for r in rows:
                print(r.display_name, r.system, r.path, ",".join(r.missing), sep="\t")
        elif args.action in ("export", "discs"):
            data = (
                export_discs(rows, args.format)
                if args.action == "discs"
                else export(rows, args.format, comparison)
            )
            if args.output:
                with Path(args.output).open(
                    "x",
                    encoding="utf-8-sig" if args.format == "csv" else "utf-8",
                    newline="",
                ) as out:
                    out.write(data)
            else:
                print(data)
        elif args.action == "duplicates":
            groups = defaultdict(list)
            for r in rows:
                groups[r.size].append(r)
            for group in groups.values():
                if len(group) < 2:
                    continue
                hashes = defaultdict(list)
                for r in group:
                    hashes[tuple(a.digest(p) for p in r.parts)].append(r.path)
                for paths in hashes.values():
                    if len(paths) > 1:
                        print(*paths, sep="\t")
        elif args.action == "enrich":
            if not args.path:
                raise ValueError(tr("Elige una ROM con --path sistema/archivo"))
            row = left[args.path]
            if row.issue:
                raise ValueError(row.issue)
            options = lookup(row, args.provider)
            for i, (name, values, url) in enumerate(options, 1):
                print(i, name, values, url)
            if args.apply:
                if not 1 <= args.pick <= len(options):
                    raise ValueError(tr("Selecciona --pick N"))
                _, values, url = options[args.pick - 1]
                pics = {
                    k: True
                    for k in ("image", "thumbnail")
                    if url and not row.data.get(k)
                }
                if pics:
                    pics = dict.fromkeys(pics, download(url))
                print(
                    apply_metadata(a, row.system, [(row.path, values, pics)]),
                    tr("campos"),
                )
        else:
            if not args.device:
                raise ValueError(tr("--device requerido"))
            b = Store(args.device, ssh)
            stack.callback(b.close)
            devices.attach([b])
            right, errors = scan(b, args.system)
            for msg in errors:
                print(msg, file=sys.stderr)
            states = compare(left, right, a, b, args.verify)
            if args.action == "compare":
                for path, state in states.items():
                    print(state, path, sep="\t")
                return
            if args.pull:
                a, b, left, right = b, a, right, left
            paths = (
                args.path
                and [args.path]
                or [p for p in left if p not in right and not left[p].issue]
            )
            if not args.path and any(
                [args.search, args.missing, args.favorites, args.never_played]
            ):
                raise ValueError(tr("sync admite --system o --path"))
            ops = plan(a, b, left, right, paths, not args.rom_only)
            print(json.dumps(ops, ensure_ascii=False, indent=2))
            if args.apply:
                execute(a, b, ops, print)
            else:
                print(tr("Simulación. Usa --apply para escribir."))


def main():
    parser = argparse.ArgumentParser(prog="pocket-romtool")
    parser.add_argument(
        "action",
        nargs="?",
        default="gui",
        choices="gui identify scan list audit doctor export discs duplicates probe compare sync enrich backups restore saves save-backup save-restore save-history".split(),
    )
    parser.add_argument("root", nargs="?")
    for option in (
        "root2",
        "host",
        "user",
        "key",
        "device",
        "path",
        "id",
        "output",
        "search",
    ):
        parser.add_argument("--" + option)
    for option in (
        "apply",
        "legacy-history",
        "verify",
        "pull",
        "password",
        "rom-only",
        "favorites",
        "never-played",
        "demo",
    ):
        parser.add_argument("--" + option, action="store_true")
    parser.add_argument("--port", type=int, default=22)
    parser.add_argument("--pick", type=int, default=0)
    parser.add_argument("--provider", choices=["libretro", "igdb"], default="libretro")
    parser.add_argument("--system", action="append")
    parser.add_argument("--format", choices=["csv", "json"], default="csv")
    parser.add_argument("--missing", choices=["image", "thumbnail", "rating", "desc"])
    parser.add_argument("--lang", choices=("es", "en"))
    args = parser.parse_args()
    from .i18n import configure

    configure(args.lang)
    if args.action == "gui":
        from .gui import launch

        return launch(args)
    try:
        run(args)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
