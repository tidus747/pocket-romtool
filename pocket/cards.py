"""Each card owns its own file namespace, game lists and backup identity."""

from dataclasses import dataclass, field, replace
from pathlib import PurePosixPath

from .catalog import compare, disc_index, scan, sort_key, system_folders
from .i18n import tr
from .devices import protect
from .storage import Store


def open_cards(config, ssh=None):
    cards = []
    try:
        for key in ("root", "root2"):
            if key == "root" or config.get(key):
                cards.append(Store(config[key], ssh))
        if len(cards) == 2:
            a, b = [PurePosixPath(c.root) for c in cards]
            if a.is_relative_to(b) or b.is_relative_to(a):
                raise ValueError(
                    tr("Las carpetas de ROMs deben ser distintas y no estar anidadas.")
                )
        return cards
    except Exception:
        for card in cards:
            card.close()
        raise


@dataclass
class Index:
    rows: dict
    states: dict
    errors: list
    members: set = field(default_factory=set)

    def contains(self, path):
        return path in self.rows or path in self.members


def available_systems(pc, cards, step):
    """Offer the union of root directories without descending into them."""
    found = set()
    for store in [pc, *cards]:
        if store:
            step(store.root)
            found.update(system_folders(store.entries()))
    return found


def read_libraries(pc, cards, verify, step, systems=None, *, loader=scan):
    def read(st, name):
        if isinstance(st, Store):
            protect(st)

        def progress(message):
            step(f"{name} · {st.root}\n{message}")

        progress(tr("Leyendo carpetas…"))
        rows, errors = loader(st, systems=systems, progress=progress)
        return rows, [name + " · " + e for e in errors]

    left, issues = read(pc, "PC") if pc else ({}, [])
    views = []
    for i, card in enumerate(cards, 1):
        name = f"SD {i}" if len(cards) > 1 else "R36"
        rows, errors = read(card, name)
        states = compare(
            left,
            rows,
            pc,
            card,
            verify,
            lambda msg, name=name, card=card: step(f"{name} · {card.root}\n{msg}"),
        )
        views.append(Index(rows, states, issues + errors, set(disc_index(rows))))
    if not cards:
        views.append(Index({}, compare(left, {}, pc, None), issues))
    if len(cards) == 2:
        # Keep a single comparison per relative path. Ambiguous entries have
        # their own per-card views and cannot authorize a write in this one.
        a, b = views
        rows = b.rows | a.rows
        errors = a.errors + b.errors[len(issues) :]
        for path in a.rows.keys() & b.rows.keys():
            warning = tr("En ambas tarjetas. Elige SD 1 o SD 2.")
            errors.append(f"{path} · {warning}")
            rows[path] = replace(rows[path], issue=warning)
        states = {}
        for path in sorted(
            a.states.keys() | b.states.keys(),
            key=lambda p: sort_key(left.get(p) or rows[p]),
        ):
            present = [v for v in (a, b) if v.contains(path)]
            if len(present) == 2:
                states[path] = "blocked"
            else:
                states[path] = (
                    present[0].states[path]
                    if present
                    else a.states.get(path, b.states.get(path))
                )
        views.insert(0, Index(rows, states, errors))
    return left, views
