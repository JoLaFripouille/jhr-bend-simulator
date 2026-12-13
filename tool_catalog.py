"""Présélection documentaire d'outillage par interface et longueur."""

from dataclasses import dataclass
from math import ceil


@dataclass(frozen=True)
class ToolPair:
    mount: str
    opening: int
    punch: str
    punch_angle: int
    die: str
    die_angle: int
    lengths: tuple[int, int]
    punch_url: str
    die_url: str


WILA = "WILA New Standard"
ROLLERI = "Rolleri R1 européen"
WILA_BASE = "https://www.wilatooling.com/products/press-brake-tooling/new-standard-tooling/new-standard-premium/"
ROLLERI_BASE = "https://www.rolleritools.com/tools-6437/press-brakes/tools/type-r1-"

CATALOG = (
    ToolPair(WILA, 12, "BIU-013", 86, "OZU-311", 86, (515, 255),
             WILA_BASE + "biu-013/", WILA_BASE + "ozu-311/"),
    ToolPair(WILA, 16, "BIU-013", 86, "OZU-312", 86, (515, 255),
             WILA_BASE + "biu-013/", WILA_BASE + "ozu-312/"),
    ToolPair(ROLLERI, 12, "P.120.85.R1", 85, "T80.12.88", 88, (835, 415),
             ROLLERI_BASE + "punches/p12085r1-6696", ROLLERI_BASE + "dies/t801288-6909"),
    ToolPair(ROLLERI, 16, "P.120.85.R1", 85, "T80.16.88", 88, (835, 415),
             ROLLERI_BASE + "punches/p12085r1-6696", ROLLERI_BASE + "dies/t801688-6910"),
)


def select_segments(required, lengths, available=None):
    """Cherche le moins de segments, puis le plus faible dépassement."""
    long, short = lengths
    maximum = ceil(required / short)
    if available is not None:
        maximum = min(maximum, int(available // short))
    for count in range(ceil(required / long), maximum + 1):
        long_count = max(0, ceil((required - count * short) / (long - short)))
        total = count * short + long_count * (long - short)
        if long_count <= count and (available is None or total <= available):
            return (long,) * long_count + (short,) * (count - long_count)
    return ()


def find_tools(required, mount=None, opening=None, available=None):
    for pair in CATALOG:
        if (mount and pair.mount != mount) or (opening and pair.opening != opening):
            continue
        segments = select_segments(required, pair.lengths, available)
        if segments:
            yield pair, segments
