from dataclasses import dataclass

import yaml

from . import paths


def _metro_ccn_map(key: str) -> dict[str, object]:
    out: dict[str, object] = {}
    for f in sorted((paths.CONFIG / "metros").glob("*.yaml")):
        out |= {str(k): v for k, v in (yaml.safe_load(f.read_text()).get(key) or {}).items()}
    return out


def closed_ccns() -> dict[str, str]:
    return _metro_ccn_map("closed_hospitals")


def unavailable_ccns() -> dict[str, dict]:
    return _metro_ccn_map("unavailable_hospitals")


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
    located_mrfs: dict[str, str] = None  # ccn -> direct price-file URL found by `locate`

    def county_pairs(self) -> list[tuple[str, str]]:
        return [(state, county) for state, cs in self.counties.items() for county in cs]

    @classmethod
    def load(cls, metro_id: str) -> "Metro":
        cfg = yaml.safe_load((paths.CONFIG / "metros" / f"{metro_id}.yaml").read_text())
        located_path = paths.CONFIG / "located.yaml"
        located = (yaml.safe_load(located_path.read_text()) if located_path.exists() else None) or {}
        base_domains = cfg.get("domains") or []
        found_domains = list((located.get("domains") or {}).get(metro_id, {}))
        return cls(
            id=cfg["id"],
            name=cfg["name"],
            counties=cfg["counties"],
            hospital_types=cfg["hospital_types"],
            domains=[*base_domains, *[d for d in found_domains if d not in base_domains]],
            coordinates={k: tuple(v) for k, v in cfg.get("coordinates", {}).items()},
            mrf_overrides=cfg.get("mrf_overrides", {}),
            extra_hospitals=cfg.get("extra_hospitals", []),
            located_mrfs=dict((located.get("mrfs") or {}).get(metro_id, {})),
        )
