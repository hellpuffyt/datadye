"""Invent a person. Everything follows from the seed, so a real person cannot be put in the file."""

import hashlib
import json
import secrets
from pathlib import Path

SYLLABLES = (
    "bax bem bov bru cax cel cov dax dem dov dru fax fen fov gax gem gov gru hax hev hov jax jev jov "
    "kax kev kov kru lax lev lov lux max mev mox nax nev nov pax pev pov qua qui rax rev rov rux sax "
    "sev sov tax tev tov tru vax vel vov wax wev wov yax yev zax zel"
).split()
AREAS = "202 206 212 213 215 303 305 312 313 404 415 503 512 602 617 702".split()


def invent(seed: str = "") -> dict[str, str]:
    seed = seed or secrets.token_hex(8)
    numbers = hashlib.sha256(f"datadye {seed}".encode()).digest()
    # The name and the address share no word, so a hit says which of the two it was.
    words = ["".join(SYLLABLES[n % 64] for n in numbers[i : i + 3]) for i in range(0, 12, 3)]
    return {
        "note": "Invented by datadye. Not a real person.",
        "seed": seed,
        "name": f"{words[0].capitalize()} {words[1].capitalize()}",
        "email": f"{words[2]}.{words[3]}@example.com",
        "phone": f"+1 {AREAS[numbers[12] % 16]} 555 01{numbers[13] % 100:02}",
    }


def load(path: Path) -> dict[str, str]:
    try:
        person = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"cannot read {path}: {error}") from error
    seed = person.get("seed") if isinstance(person, dict) else None
    if not isinstance(seed, str) or not seed or person != invent(seed):
        raise ValueError(f"{path} is not an unchanged file from 'datadye new'; datadye only follows invented people")
    return invent(seed)
