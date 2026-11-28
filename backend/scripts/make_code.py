"""Make a session code (a class, an event) or a partner code (a library, a senior center).

Players who join with an active code get higher rate limits, and the code is saved on them
and their rounds. Run from backend/:
  .venv/Scripts/python scripts/make_code.py session "Ms. Lee period 3"
  .venv/Scripts/python scripts/make_code.py partner "Powell Library" --code POWELL-LIB

It writes to the database DATABASE_URL points to (backend/.env), so with the Supabase URL
there the code works on the live site.
"""

from __future__ import annotations

import argparse
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import store  # noqa: E402
from app.config import get_settings  # noqa: E402

KINDS = ("session", "partner")
LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L, so a code read aloud can't be misheard


def make_code(kind: str, label: str, code: str | None = None) -> str:
    """Save a new active code and return it. Makes a random 6-character code if none is given."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    code = store.normalize_code(code) if code else "".join(secrets.choice(LETTERS) for _ in range(6))
    store.create_code(code, kind, label)
    return code


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kind", choices=KINDS)
    parser.add_argument("label", help='who the code is for, e.g. "Ms. Lee period 3"')
    parser.add_argument("--code", help="use this code instead of a random one")
    args = parser.parse_args()
    url = get_settings().database_url
    where = "Supabase (the live site)" if "supabase" in url else (url.split("://")[0] if url else "local file outsmart.db")
    code = make_code(args.kind, args.label, args.code)
    print(f"{code}  ({args.kind}: {args.label}), saved to {where}")


if __name__ == "__main__":
    main()
