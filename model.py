"""Données métier du prototype. Toutes les longueurs sont en millimètres."""

import json
from dataclasses import asdict, dataclass
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile


@dataclass(frozen=True)
class Sheet:
    width: float = 180.0
    thickness: float = 2.0
    flange: float = 33.0
    inner_radius: float = 2.0


@dataclass(frozen=True)
class Segment:
    center: float
    length: float = 86.0

    def __post_init__(self):
        if not isfinite(self.center) or not isfinite(self.length) or self.length <= 0:
            raise ValueError("Position ou longueur de segment invalide.")

    @property
    def span(self):
        return (self.center - self.length / 2, self.center + self.length / 2)


@dataclass(frozen=True)
class Setup:
    punch_a: Segment = Segment(-46)
    punch_b: Segment = Segment(46)
    die_a: Segment = Segment(-46)
    die_b: Segment = Segment(46)

    def save(self, path: Path):
        content = json.dumps({"version": 1, "segments": asdict(self)}, indent=2) + "\n"
        with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as handle:
            temporary = Path(handle.name)
        try:
            temporary.write_text(content, encoding="utf-8")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)

    @classmethod
    def load(cls, path: Path):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["version"] != 1:
            raise ValueError("Version de montage inconnue.")
        values = data["segments"]
        if values.keys() != cls.__dataclass_fields__.keys():
            raise ValueError("Le montage doit contenir les deux poinçons et les deux matrices.")
        return cls(**{name: Segment(**value) for name, value in values.items()})


@dataclass(frozen=True)
class Tooling:
    opening: float = 12.0
    nose_radius: float = 1.0
    tool_half_width: float = 13.0
