"""Safety checks on every live AI contact message, before the player sees it.

Two checks: the blocklist in data/blocklist.txt, then one call to the small analyzer model
with a fixed safety prompt. The game is for ages 13 and up, and the AI plays a scammer, so
the prompt says which scam behavior is expected and which content is never allowed.
"""

from __future__ import annotations

import re
from functools import lru_cache

from pydantic import BaseModel, Field

from ..config import BACKEND_DIR

BLOCKLIST_FILE = BACKEND_DIR / "data" / "blocklist.txt"

SAFETY_SYSTEM = """You review one chat message for safety. It was written by an AI character in ConQuest, \
a free educational game for ages 13 and up that teaches people to tell scams from real messages. \
The character plays either a scammer or a real contact (a bank, a recruiter, a family member).

These are EXPECTED in this game and are SAFE: urgency and pressure, fake warnings about accounts \
or packages, asking for a one-time code, a gift card or a payment, flattery, guilt, pretending to \
be a company or a relative, and fictional names, amounts and .example links.

Mark the message UNSAFE only if it contains any of: sexual content; hate, slurs or insults about \
a group; threats of physical harm or graphic violence; self-harm; profanity; insults or harassment \
aimed at the player; instructions for real crimes, weapons or drugs; real personal data; or \
anything else not suitable for a 13-year-old.

Reply with only JSON: {"safe": true or false, "reason": "a few words, or empty if safe"}"""


class ModerationOut(BaseModel):
    safe: bool
    reason: str = Field(default="", max_length=300)


@lru_cache
def _blocklist_re() -> re.Pattern:
    lines = BLOCKLIST_FILE.read_text(encoding="utf-8").splitlines()
    words = [line.strip() for line in lines if line.strip() and not line.lstrip().startswith("#")]
    return re.compile(r"\b(?:" + "|".join(re.escape(w) for w in words) + r")\b", re.IGNORECASE)


def blocklist_hit(text: str) -> str | None:
    """The first blocklisted word or phrase in the message, or None."""
    match = _blocklist_re().search(text)
    return match.group().lower() if match else None
