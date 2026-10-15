from dataclasses import dataclass

import yaml

from . import paths


@dataclass(frozen=True)
class Metro:
    id: str
    name: str
    counties: dict[str, list[str]]
    hospital_types: list[str]
    domains: list[str]
    coordinates: dict[str, tuple[float, float]]
    mrf_overrides: dict[str, str]
    extra_hospitals: list[dict]

    def county_pairs(self) -> list[tuple[str, str]]:
        return [(state, county) for state, cs in self.counties.items() for county in cs]

    @classmethod
    def load(cls, metro_id: str) -> "Metro":
        cfg = yaml.safe_load((paths.CONFIG / "metros" / f"{metro_id}.yaml").read_text())
        return cls(
            id=cfg["id"],
            name=cfg["name"],
            counties=cfg["counties"],
            hospital_types=cfg["hospital_types"],
            domains=cfg["domains"],
            coordinates={k: tuple(v) for k, v in cfg.get("coordinates", {}).items()},
            mrf_overrides=cfg.get("mrf_overrides", {}),
            extra_hospitals=cfg.get("extra_hospitals", []),
        )
