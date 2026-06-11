"""Tournament tier helpers shared across filters and trading."""

from __future__ import annotations

ITF_KEYWORDS = ("m15", "m25", "w15", "w25", "w35", "w50", "w60", "w75", "w100", "itf")


def is_itf_tournament(tournament: str) -> bool:
    t = tournament.lower()
    return any(k in t for k in ITF_KEYWORDS)
