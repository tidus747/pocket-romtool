"""Explicit, user-initiated network lookups. No ROM uploads."""

import json
import os
import re
from pathlib import PurePosixPath
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .catalog import image_bytes, title
from .i18n import tr

PLATFORMS = {
    "psx": (7, "Sony - PlayStation"),
    "psp": (38, "Sony - PlayStation Portable"),
    "gba": (24, "Nintendo - Game Boy Advance"),
    "gb": (33, "Nintendo - Game Boy"),
    "gbc": (22, "Nintendo - Game Boy Color"),
    "nes": (18, "Nintendo - Nintendo Entertainment System"),
    "snes": (19, "Nintendo - Super Nintendo Entertainment System"),
    "megadrive": (29, "Sega - Mega Drive - Genesis"),
    "n64": (4, "Nintendo - Nintendo 64"),
    "nds": (20, "Nintendo - Nintendo DS"),
    "dreamcast": (23, "Sega - Dreamcast"),
    "saturn": (32, "Sega - Saturn"),
    "sms": (64, "Sega - Master System - Mark III"),
}
PLATFORMS["genesis"] = PLATFORMS["megadrive"]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(url, body=None, headers=None):
    req = Request(url, body, headers or {})
    req.add_header("User-Agent", "Pocket-ROMtool/0.1")
    with build_opener(NoRedirect).open(req, timeout=18) as res:
        data = res.read(10000001)
        if len(data) > 10000000:
            raise ValueError(tr("Respuesta demasiado grande"))
        return data


def lookup(game, provider):
    platform = PLATFORMS.get(game.system.lower())
    if not platform:
        raise ValueError(tr("Sistema sin proveedor configurado"))
    if provider == "libretro":
        name = re.sub(r'[&*/:`"<>?\\|]', "_", PurePosixPath(game.path).stem)
        url = (
            "https://thumbnails.libretro.com/"
            + quote(platform[1])
            + "/Named_Boxarts/"
            + quote(name)
            + ".png"
        )
        return [(name, {}, url)]
    client, token = os.getenv("IGDB_CLIENT_ID"), os.getenv("IGDB_TOKEN")
    if not client or not token:
        raise ValueError(
            tr("Define IGDB_CLIENT_ID e IGDB_TOKEN en el entorno. Consulta README.")
        )
    query = re.sub(r"[^\w .-]", " ", title(game.path))[:120]
    body = f'search "{query}"; fields name,summary,rating,cover.image_id,first_release_date; where platforms = ({platform[0]}); limit 8;'
    candidates = json.loads(
        request(
            "https://api.igdb.com/v4/games",
            body.encode(),
            {"Client-ID": client, "Authorization": "Bearer " + token},
        )
    )
    from datetime import datetime, timezone

    result = []
    for item in candidates:
        values = {}
        if item.get("summary"):
            values["desc"] = item["summary"][:600]
        if item.get("rating") is not None:
            values["rating"] = str(round(item["rating"] / 100, 4))
        image = item.get("cover", {}).get("image_id", "")
        url = (
            "https://images.igdb.com/igdb/image/upload/t_cover_big/" + image + ".jpg"
            if re.fullmatch(r"[a-zA-Z0-9_-]+", image)
            else ""
        )
        year = (
            datetime.fromtimestamp(item["first_release_date"], timezone.utc).year
            if item.get("first_release_date")
            else "?"
        )
        result.append((f"{item['name']} ({year}) · #{item['id']}", values, url))
    return result


def download(url):
    return image_bytes(request(url)) if url else None
