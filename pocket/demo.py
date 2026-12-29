"""Small synthetic library. The files are text markers, never playable games."""

import math

from PIL import Image, ImageDraw, ImageFont

from .catalog import apply_metadata
from .storage import Store

GAMES = [
    (
        "gba",
        "Alpine Shift",
        "both",
        "0.91",
        "Carreras",
        "Derrapa entre puertos de montaña y esquiva las últimas placas de hielo antes de la puesta de sol.",
    ),
    (
        "psx",
        "Black Orbit",
        "pc",
        "0.84",
        "Estrategia",
        "Gestiona una estación en el límite del sistema solar.",
    ),
    (
        "snes",
        "Cinder Valley",
        "device",
        "",
        "Aventura",
        "Encuentra el último observatorio de la cordillera.",
    ),
    ("gba", "Drift Circuit", "pc", "", "Carreras", ""),
    (
        "gb",
        "Echo Falls",
        "both",
        "0.72",
        "Plataformas",
        "Explora una ciudad oculta tras la cascada.",
    ),
    ("snes", "Faro Norte", "both", "0.86", "Puzles", "Orienta los espejos del faro."),
    ("psx", "Gravity Club", "device", "", "Deportes", ""),
    ("gba", "Ion Runner", "pc", "0.79", "Acción", ""),
    ("snes", "Juniper", "both", "0.90", "Rol", "Encuentra la brújula de Juniper."),
    ("gb", "Moon Lake", "pc", "", "Puzles", ""),
    ("psx", "Nova Strike", "both", "0.81", "Acción", ""),
    ("gba", "Solar Relay", "pc", "", "Estrategia", ""),
    ("gb", "Tidal Signal", "device", "", "Acción", ""),
    ("gba", "Velvet Rally", "pc", "0.76", "Carreras", ""),
]


def poster(name, i=0):
    import io

    sky, sun, ridge = [
        ("#6744cc", "#ffdb76", "#34248a"),
        ("#1a4581", "#55edff", "#112452"),
        ("#ac3044", "#ffce7e", "#65182d"),
    ][i % 3]
    im = Image.new("RGB", (180, 215), sky)
    draw = ImageDraw.Draw(im)
    for y in range(60, 170):
        draw.line((0, y, 180, y), fill=(160 + i * 5, 80 + y // 2, 205 - y // 3))
    draw.ellipse((63, 57, 133, 127), fill=sun)
    for y in range(88, 130, 6):
        draw.line((57, y, 138, y), fill=sky, width=2)
    for layer, color in enumerate([ridge, "#19173e", "#0c0f23"]):
        for x in range(180):
            y = int(
                88
                + layer * 22
                + 28 * math.sin(x / 34 + layer * 2 + i)
                + 5 * math.sin(x / 4)
                + 3 * math.sin(x / 2)
            )
            draw.line((x, y, x, 215), fill=color)
            if layer == 0 and y < 74:
                draw.line((x, y, x, y + abs(74 - y) // 2), fill="#f7e4ff")
    for y in range(136, 215):
        x = 94 + int(23 * math.sin(y / 17))
        w = 1 + (y - 136) ** 2 // 210
        draw.line((x - w, y, x + w, y), fill="#9d86ff")
        draw.line((x - w, y, x - w + 1, y), fill=sun)
    draw.text(
        (10, 7),
        name.upper().replace(" ", "\n"),
        font=ImageFont.load_default(size=23),
        fill="white",
        spacing=0,
    )
    draw.text(
        (9, 198),
        "POCKET   /   " + str(i + 1).zfill(3),
        fill="white",
        font=ImageFont.load_default(size=10),
    )
    buf = io.BytesIO()
    im.resize((540, 645), Image.Resampling.NEAREST).save(buf, "PNG")
    return buf.getvalue()


def populate(root):
    for side in ("pc", "device"):
        folder = root / side
        folder.mkdir()
        store = Store(folder)
        for i, (system, name, location, rating, genre, desc) in enumerate(GAMES):
            if location not in ("both", side):
                continue
            path = (
                system
                + "/"
                + name
                + "."
                + ("chd" if system == "psx" else {"snes": "sfc"}.get(system, system))
            )
            (folder / system).mkdir(exist_ok=True)
            if name == "Nova Strike":
                path = "psx/Nova Strike.m3u"
                discs = [f"Nova Strike (Disc {n}).chd" for n in range(1, 5)]
                (folder / path).write_text("\n".join(discs))
                for disc in discs:
                    (folder / "psx" / disc).write_text(disc)
            else:
                (folder / path).write_text(
                    name + (" v2" if side == "device" and name == "Echo Falls" else "")
                )
            art = {} if i % 4 == 3 else {"image": poster(name, i)}
            if i % 2 == 0:
                art.update(thumbnail=art["image"])
            apply_metadata(
                store,
                system,
                [(path, dict(name=name, genre=genre, rating=rating, desc=desc), art)],
            )
    (root / "device" / "launchimages").mkdir()
    (root / "device" / "launchimages" / "loading.png").write_bytes(
        poster("Pocket Demo")
    )

    for sub in ("ports", "bgmusic", "splash"):
        (root / "device" / sub).mkdir()
    (root / "device/splash/splash.png").write_bytes(poster("Piensa Lab", 1))
    for side in ("pc", "device"):
        name = root / side / "gba" / "Alpine Shift"
        for ext in (".srm", ".state", ".state3", ".state.auto"):
            name.with_suffix(ext).write_bytes((side + " demo " + ext).encode() * 1024)
        name.with_suffix(".state3.png").write_bytes(poster("Alpine Shift"))
    (root / "device/psx/Gravity Club.mcr").write_bytes(b"example")
    settings = root / "device/.emulationstation/es_settings.cfg"
    settings.parent.mkdir()
    settings.write_text(
        '<config><string name="ThemeSet" value="Pocket Dark"/></config>'
    )
    for name in ("Pocket Dark", "Pocket Mint"):
        theme = root / "device/themes" / name
        theme.mkdir(parents=True)
        (theme / "theme.xml").write_text(
            "<theme><formatVersion>4</formatVersion></theme>"
        )
