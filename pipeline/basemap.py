"""Self-hosted base map: split Protomaps vector tiles, fonts, and sprites."""

import datetime
import hashlib
import io
import json
import shutil
import subprocess
import tarfile

import httpx

from . import paths

PLANET = "https://build.protomaps.com/{date}.pmtiles"
ASSETS = "https://codeload.github.com/protomaps/basemaps-assets/tar.gz/refs/heads/main"
FONTS = ("Noto Sans Regular", "Noto Sans Medium", "Noto Sans Italic")
SPRITES = ("light", "dark")
MAX_ZOOM = 14  # the map overzooms vector tiles past this; z15 would more than double the size
MARGIN = (0.4, 0.3)  # degrees of longitude, latitude around the hospitals
CHUNK = 128 * 1024 * 1024  # piece size: far under CDN cache limits, and a cache miss fetches at most this much


def latest_build(client: httpx.Client) -> str:
    for days in range(10):
        day = (datetime.date.today() - datetime.timedelta(days=days)).strftime("%Y%m%d")
        if client.head(PLANET.format(date=day)).status_code == 200:
            return day
    raise SystemExit("no Protomaps planet build found in the last 10 days")


def split(tiles, out, info: dict, previous: list[str]) -> dict:
    digest = hashlib.sha256()
    with tiles.open("rb") as f:
        for block in iter(lambda: f.read(1 << 24), b""):
            digest.update(block)
    tag = digest.hexdigest()[:12]
    size = tiles.stat().st_size
    parts = [f"tiles/usa-{tag}-{i:02d}.bin" for i in range((size + CHUNK - 1) // CHUNK)]
    paths.ensure(out / "tiles")
    with tiles.open("rb") as f:
        for name in parts:
            data = f.read(CHUNK)
            dest = out / name
            if not (dest.exists() and dest.stat().st_size == len(data)):
                tmp = dest.with_suffix(".tmp")
                tmp.write_bytes(data)
                tmp.replace(dest)
    keep = set(parts) | set(previous)
    for old in [*out.glob("usa-*.bin"), *out.glob("tiles/usa-*.bin")]:
        if old.relative_to(out).as_posix() not in keep:
            old.unlink()
    return {**info, "size": size, "chunk": CHUNK, "parts": parts}


def _cluster_for(state: str | None, lat: float, lon: float) -> str:
    st = (state or "").strip().upper()
    if st == "AK" or (not st and lat >= 51.0):
        return "ak"
    if st == "HI" or (not st and lat <= 23.0 and lon <= -150.0):
        return "hi"
    return "conus"


def _expand_box(w: float, s: float, e: float, n: float, margin: tuple[float, float]) -> list[float]:
    return [
        max(-180.0, round(w - margin[0], 3)),
        max(-90.0, round(s - margin[1], 3)),
        min(180.0, round(e + margin[0], 3)),
        min(90.0, round(n + margin[1], 3)),
    ]


def _outside(box: list[float], ref: tuple[float, float, float, float] | list[float]) -> bool:
    w, s, e, n = box
    rw, rs, re_, rn = ref
    return w < rw or s < rs or e > re_ or n > rn


def cluster_boxes(hospitals: list[dict] | None = None, bounds: list[list[float]] | None = None,
                  margin: tuple[float, float] = MARGIN) -> dict[str, list[float]]:
    pts: dict[str, list[tuple[float, float]]] = {}
    for h in hospitals or []:
        st = h.get("state")
        for rec in (h, *(h.get("sites") or [])):
            if rec.get("lat") is not None and rec.get("lon") is not None:
                lat, lon = float(rec["lat"]), float(rec["lon"])
                pts.setdefault(_cluster_for(rec.get("state") or st, lat, lon), []).append((lat, lon))
    boxes = {
        name: _expand_box(min(c[1] for c in coords), min(c[0] for c in coords),
                          max(c[1] for c in coords), max(c[0] for c in coords), margin)
        for name in ("conus", "ak", "hi") if (coords := pts.get(name))
    }
    if not boxes and bounds:
        (s, w), (n, e) = bounds
        boxes["conus"] = _expand_box(w, s, e, n, margin)
    return boxes


def _box_ring(box: list[float]) -> list[list[float]]:
    w, s, e, n = box
    return [[w, s], [e, s], [e, n], [w, n], [w, s]]


def region_geojson(boxes: dict[str, list[float]]) -> dict:
    if not boxes:
        raise ValueError("at least one cluster bounding box is required")
    rings = [_box_ring(box) for box in boxes.values()]
    return {"type": "Polygon", "coordinates": [rings[0]]} if len(rings) == 1 else {"type": "MultiPolygon", "coordinates": [[r] for r in rings]}


def region_expanded(info: dict, wanted: dict[str, list[float]]) -> bool:
    if not wanted:
        return False
    recorded = info.get("regions")
    if isinstance(recorded, dict) and recorded:
        return any(not (prev := recorded.get(cluster)) or len(prev) != 4 or _outside(box, prev)
                   for cluster, box in wanted.items())
    old_bbox = info.get("bbox")
    if isinstance(old_bbox, str) and old_bbox:
        try:
            ref = tuple(float(x) for x in old_bbox.split(","))
            if len(ref) != 4:
                return True
        except ValueError:
            return True
        return any(_outside(box, ref) for box in wanted.values())
    return True


def run(force: bool = False) -> None:
    out = paths.ensure(paths.OUT / "_basemap")
    full = paths.ensure(paths.OUT / "_basemap_full")
    tiles = full / "usa.pmtiles"
    if (out / "usa.pmtiles").exists() and not tiles.exists():  # earlier layout: one file, published whole
        (out / "usa.pmtiles").replace(tiles)
    manifest = out / "usa.json"
    info = json.loads(manifest.read_text()) if manifest.exists() else {}
    hospitals_path = paths.OUT / "data" / "hospitals.json"
    hospitals = json.loads(hospitals_path.read_text()) if hospitals_path.exists() else None
    meta_path = paths.OUT / "data" / "meta.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    boxes = cluster_boxes(hospitals, meta.get("bounds"))
    if not boxes:
        raise SystemExit("no hospital coordinates or meta.json bounds found; run `pipeline build` first")
    bbox = (f"{min(b[0] for b in boxes.values()):.3f},{min(b[1] for b in boxes.values()):.3f},"
            f"{max(b[2] for b in boxes.values()):.3f},{max(b[3] for b in boxes.values()):.3f}")

    with httpx.Client(follow_redirects=True, timeout=120) as client:
        previous = [p for p in info.get("parts", []) if p.startswith("tiles/")]
        extracted = False
        if force or not tiles.exists() or region_expanded(info, boxes):
            build = latest_build(client)
            # This archive is a local file (never published), so it may be any size.
            pmtiles = shutil.which("pmtiles")
            if not pmtiles:
                raise SystemExit("pmtiles CLI not found; run inside `mise exec --`")
            region_file = full / "region.geojson"
            region_file.write_text(json.dumps(region_geojson(boxes)))
            tmp = tiles.with_suffix(".tmp.pmtiles")
            subprocess.run([pmtiles, "extract", PLANET.format(date=build), str(tmp),
                            f"--region={region_file}", f"--maxzoom={MAX_ZOOM}"], check=True)
            tmp.replace(tiles)
            info = {"planet_build": build, "bbox": bbox, "regions": boxes, "maxzoom": MAX_ZOOM}
            extracted = True
        if force or extracted or not all(p.startswith("tiles/") and (out / p).exists() for p in info.get("parts") or [""]):
            info = split(tiles, out, {k: info.get(k) for k in ("planet_build", "bbox", "regions", "maxzoom")}, previous)
            manifest.write_text(json.dumps(info))
        assets = out / "assets"
        if force or not assets.exists():
            shutil.rmtree(assets, ignore_errors=True)
            data = client.get(ASSETS).raise_for_status().content
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
                for m in tar.getmembers():
                    parts = m.name.split("/", 1)
                    if not m.isfile() or len(parts) < 2:
                        continue
                    rel = parts[1]  # drop "basemaps-assets-main/"
                    keep = (rel.startswith("fonts/") and rel.split("/")[1] in FONTS) or \
                           (rel.startswith("sprites/v4/") and rel.split("/")[-1].split(".")[0].split("@")[0] in SPRITES)
                    if keep:
                        dest = assets / rel
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        with tar.extractfile(m) as src:
                            dest.write_bytes(src.read())

    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"basemap: {tiles.name} {tiles.stat().st_size / 1e6:,.0f} MB in {len(info['parts'])} pieces, "
          f"assets and tiles {size / 1e6:,.0f} MB -> {out}")
