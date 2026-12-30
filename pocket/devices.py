"""Portable library identity. A marker is a label, never an SSH credential."""

import io
import json
import re
import uuid
from pathlib import PurePosixPath

from .i18n import tr

MARKER = ".pocket-romtool-id.json"


def read(card):
    try:
        data = card.read(MARKER, 512)
    except FileNotFoundError:
        return None
    try:
        info = json.loads(data.decode("ascii"))
        if (
            isinstance(info, dict)
            and set(info) == {"version", "device", "card"}
            and type(info["version"]) is int
            and info["version"] == 1
            and all(
                isinstance(info[k], str) and re.fullmatch("[0-9a-f]{32}", info[k])
                for k in ("device", "card")
            )
            and info["device"] != info["card"]
        ):
            return info["device"], info["card"]
    except (ValueError, RecursionError):
        pass
    raise ValueError(
        tr("Identificador no válido. Revisa el archivo sin sobrescribirlo.")
        + " "
        + card.root
        + "/"
        + MARKER
    )


def inspect(cards):
    tags = [read(c) for c in cards]
    found = [tag for tag in tags if tag]
    if len({tag[0] for tag in found}) > 1:
        raise ValueError(
            tr("Las tarjetas pertenecen a distintas consolas. Conéctalas por separado.")
        )
    if len(set(found)) != len(found):
        raise ValueError(
            tr(
                "Identificador de tarjeta repetido. Comprueba si es un clon o el mismo montaje."
            )
        )
    return tags


def attach(cards, tags=None):
    """Only attach a complete, validated set. No writes on discovery."""
    if tags is None:
        tags = inspect(cards)
    if any(tags) and not all(tags):
        raise ValueError(tr("Falta identificar una de las tarjetas."))
    for card, tag in zip(cards, tags, strict=True):
        if tag:
            card.device_id, card.card_id = tag
            card.identity = "pocket:v1:" + ":".join(tag)
            card.identity_roots = (card,)
        elif card.device_id:
            raise ValueError(tr("La tarjeta ha cambiado. Vuelve a conectar."))
    return cards[0].device_id


def register(cards, expected, step=lambda _: None):
    """Create missing markers only. A partial write can safely be retried."""
    if inspect(cards) != expected:
        raise ValueError(tr("La tarjeta ha cambiado. Vuelve a conectar."))
    device = next((tag[0] for tag in expected if tag), None) or uuid.uuid4().hex
    wanted = list(expected)
    for i, card in enumerate(cards):
        if expected[i]:
            continue
        key = uuid.uuid4().hex
        step(card.root + "/" + MARKER)
        raw = (
            json.dumps(
                dict(version=1, device=device, card=key), sort_keys=True
            ).encode()
            + b"\n"
        )
        card.put(MARKER, io.BytesIO(raw))
        wanted[i] = (device, key)
    if inspect(cards) != wanted:
        raise ValueError(tr("La tarjeta ha cambiado. Vuelve a conectar."))
    return attach(cards, wanted)


def protect(store):
    for card in store.identity_roots:
        if read(card) != (card.device_id, card.card_id):
            raise ValueError(tr("La tarjeta ha cambiado. Vuelve a conectar."))


def scope(store, cards):
    """Give child resource directories the same scope as their parent SD."""
    if not store or not cards or not cards[0].device_id or store in cards:
        return store
    for card in cards:
        if PurePosixPath(store.root).is_relative_to(card.root):
            rel = str(PurePosixPath(store.root).relative_to(card.root))
            store.identity = card.identity + ("/" + rel if rel != "." else "")
            store.identity_roots = (card,)
            return store
    store.identity = (
        "pocket:extra:" + cards[0].device_id + ":" + store.original_identity
    )
    store.identity_roots = tuple(cards)
    return store


def profile_key(profile):
    return profile.get("profile_key") or profile.get("profile") or profile["root"]


def check_profile(previous, tags):
    expected = previous.get("device_id")
    if expected and not any(tag and tag[0] == expected for tag in tags):
        raise ValueError(
            tr(
                "Esta consola no coincide con el perfil. Elige otro perfil o crea una conexión nueva."
            )
        )


def remember(config, profile, cards, alias=None):
    """Keep distinct connection profiles, even when SSH and USB share a label."""
    profiles = config.setdefault("profiles", {})
    key = profile_key(profile)
    device = cards[0].device_id
    previous = profiles.get(key, {})
    if device:
        profile["device_id"] = device
        profile["card_ids"] = [c.card_id for c in cards]
        info = config.setdefault("devices", {}).setdefault(device, {})
        info["alias"] = alias or info.get("alias") or profile.get("profile") or "R36"
        info["cards"] = list(dict.fromkeys(info.get("cards", []) + profile["card_ids"]))
        info["transport"] = "USB" if profile["kind"] else "SSH"
        if previous and previous.get("kind") != profile["kind"]:
            key = next(
                (
                    k
                    for k, p in profiles.items()
                    if p.get("device_id") == device
                    and p.get("kind") == profile["kind"]
                    and p.get("profile") == profile.get("profile")
                ),
                key + " · " + info["transport"] + " · " + device[:8],
            )
            previous = profiles.get(key, {})
        check_profile(previous, [(device, c.card_id) for c in cards])
        profile["profile_key"] = key
    if all(
        previous.get(k) == profile.get(k)
        for k in (
            "kind",
            "root",
            "root2",
            "host",
            "port",
            "user",
            "visual",
            "es_dir",
            "device_id",
            "card_ids",
        )
    ):
        profile["destinations"] = previous.get("destinations", {})
    else:
        profile.pop("destinations", None)
    config["last"] = profiles[key] = profile


def label_for(config, device):
    if not device:
        return tr("Sin identificar")
    alias = config.get("devices", {}).get(device, {}).get("alias", "R36")
    return f"{alias} · {device[:8]}"
