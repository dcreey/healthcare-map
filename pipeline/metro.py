from dataclasses import dataclass

import yaml

from . import paths


def closed_ccns() -> dict[str, str]:
    """Hospitals CMS still lists that have closed (`closed_hospitals:` in any config/metros/*.yaml), with the reason.
    They are left out of the site, of discovery and of QA."""
    out: dict[str, str] = {}
    for f in sorted((paths.CONFIG / "metros").glob("*.yaml")):
        out |= {str(k): v for k, v in (yaml.safe_load(f.read_text()).get("closed_hospitals") or {}).items()}
    return out


def unavailable_ccns() -> dict[str, dict]:
    """Hospitals with no price file to be had, as a person decided (`unavailable_hospitals:` in config/metros/*.yaml): each has
    `status` ("not possible": nothing exists or can be reached; "missing": none found yet) and a `reason`."""
    out: dict[str, dict] = {}
    for f in sorted((paths.CONFIG / "metros").glob("*.yaml")):
        out |= {str(k): v for k, v in (yaml.safe_load(f.read_text()).get("unavailable_hospitals") or {}).items()}
    return out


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
        located = (yaml.safe_load((paths.CONFIG / "located.yaml").read_text()) if (paths.CONFIG / "located.yaml").exists() else None) or {}
        found_domains = list((located.get("domains") or {}).get(metro_id, {}))
        return cls(
            id=cfg["id"],
            name=cfg["name"],
            counties=cfg["counties"],
            hospital_types=cfg["hospital_types"],
            domains=[*(cfg.get("domains") or []), *[d for d in found_domains if d not in (cfg.get("domains") or [])]],
            coordinates={k: tuple(v) for k, v in cfg.get("coordinates", {}).items()},
            mrf_overrides=cfg.get("mrf_overrides", {}),
            extra_hospitals=cfg.get("extra_hospitals", []),
            located_mrfs=dict((located.get("mrfs") or {}).get(metro_id, {})),
        )
