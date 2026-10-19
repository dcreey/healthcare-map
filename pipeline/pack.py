"""Packed static output: a few thousand big files instead of millions of tiny ones.

Price data used to be one JSON file per (code, ZIP3): ~1M files for two states, ~17M nationwide.
Now every ZIP3 has a handful of pack files, and the browser reads just the byte range it needs.

  pack/{kind}/{zip3}-{part}-{hash}.bin   concatenated price JSON, one slice per code (or service)
  pack/meta/{bucket}-{hash}.json         {meta_key: description, category, ..., z} for ~1/256 of the codes
  manifest/packs.json                    {"build", "packs": {kind: {zip3: [part hash, ...]}, "meta": {bucket: hash}}}

kind is `cpt`, `hcpcs` or `core` (MS-DRG, APR-DRG and the curated services). A part holds at most
PART_BYTES, so a dense ZIP3 (Cleveland's CPT data is ~180 MB) spills into several parts. Part and
metadata names carry a hash of their content, so they are immutable: they can be cached forever and
a page that loaded an older manifest keeps reading consistent bytes.

A code's metadata says where its slices are: z = {zip3: [part, offset, length]}. There is no index
file to download. Metadata is needed anyway when someone picks a code, so locating the prices costs
no extra round trip. The previous build's files are kept (and pruned the build after), so a
browser holding last build's manifest still works while the new one is rolling out.
"""

import datetime
import hashlib
import json
import os
from array import array
from pathlib import Path

PART_BYTES = 64_000_000
META_BUCKETS = 256
KINDS = ("cpt", "hcpcs", "core")


def kind_of(code_type: str) -> str:
    return {"CPT": "cpt", "HCPCS": "hcpcs"}.get(code_type, "core")


def meta_key(code_type: str, code: str) -> str:
    return f"{code_type}/{code}"


def bucket_of(key: str) -> int:
    """FNV-1a 32-bit of the key, mod META_BUCKETS. web/app.js computes the same."""
    h = 0x811C9DC5
    for b in key.encode():
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return h % META_BUCKETS


def dumps(obj) -> bytes:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode()


class Packer:
    def __init__(self, root: Path):
        self.pack = root / "pack"
        self.manifest_path = root / "manifest" / "packs.json"
        self.previous = _hashes(json.loads(self.manifest_path.read_text())) if self.manifest_path.exists() else set()
        self.packs: dict[str, dict] = {k: {} for k in KINDS}
        self.locs: dict[str, array] = {}  # meta key -> flat (zip3, part, offset, length) ints
        self.metas: dict[int, dict[str, bytes]] = {}  # bucket -> meta key -> JSON bytes
        self.by_zip3: dict[str, dict] = {}  # zip3 -> {"packs": {kind: hashes}, "locs": {key: ints}}: what a ZIP3 added, to cache it

    def add_zip3(self, kind: str, zip3: str, slices: list[tuple[str, bytes]]) -> None:
        """Write one ZIP3's slices for a kind as one or more parts. `slices` is (meta key, JSON bytes)."""
        if not slices:
            return
        slices.sort(key=lambda s: s[0])
        parts: list[list[tuple[str, bytes]]] = [[]]
        size = 0
        for key, body in slices:
            if size and size + len(body) > PART_BYTES:
                parts.append([])
                size = 0
            parts[-1].append((key, body))
            size += len(body)
        folder = self.pack / kind
        folder.mkdir(parents=True, exist_ok=True)
        hashes = []
        for i, part in enumerate(parts):
            digest, offset, tmp = hashlib.sha1(), 0, folder / f"{zip3}-{i}.tmp"
            with open(tmp, "wb") as f:
                for key, body in part:
                    f.write(body)
                    digest.update(body)
                    self.locs.setdefault(key, array("I")).extend((int(zip3), i, offset, len(body)))
                    mine = self.by_zip3.setdefault(zip3, {"packs": {}, "locs": {}})["locs"]
                    mine.setdefault(key, []).extend((int(zip3), i, offset, len(body)))
                    offset += len(body)
            h = digest.hexdigest()[:10]
            os.replace(tmp, folder / f"{zip3}-{i}-{h}.bin")
            hashes.append(h)
        self.packs[kind][zip3] = hashes
        self.by_zip3.setdefault(zip3, {"packs": {}, "locs": {}})["packs"][kind] = hashes

    def add_cached_zip3(self, zip3: str, packs: dict[str, list[str]], locs: dict[str, list[int]]) -> None:
        """Take a ZIP3 as an earlier build wrote it (its part files are already in pack/): no slices to re-pack."""
        for kind, hashes in packs.items():
            self.packs[kind][zip3] = hashes
        for key, flat in locs.items():
            self.locs.setdefault(key, array("I")).extend(flat)
        self.by_zip3[zip3] = {"packs": packs, "locs": locs}

    def z(self, key: str) -> dict[str, list[int]]:
        """Where a key's slices are: {zip3: [part, offset, length]}."""
        flat = self.locs.get(key, ())
        found = {f"{flat[i]:03d}": [flat[i + 1], flat[i + 2], flat[i + 3]] for i in range(0, len(flat), 4)}
        return dict(sorted(found.items()))   # the same bytes whichever ZIP3s came from the cache

    def add_meta(self, key: str, doc: dict) -> None:
        self.metas.setdefault(bucket_of(key), {})[key] = dumps(doc | {"z": self.z(key)})

    def finish(self) -> dict:
        """Write the metadata buckets and the manifest, then delete files older than last build's."""
        folder = self.pack / "meta"
        folder.mkdir(parents=True, exist_ok=True)
        meta = {}
        for b in range(META_BUCKETS):
            docs = self.metas.get(b, {})
            body = b"{" + b",".join(dumps(k) + b":" + v for k, v in sorted(docs.items())) + b"}"
            h = hashlib.sha1(body).hexdigest()[:10]
            (folder / f"{b:02x}-{h}.json").write_bytes(body)
            meta[f"{b:02x}"] = h
        manifest = {"build": datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
                    "packs": self.packs | {"meta": meta}}
        keep = _hashes(manifest) | self.previous
        for path in self.pack.rglob("*"):
            if path.is_file() and path.suffix in (".bin", ".json", ".tmp") and path.name not in keep:
                path.unlink()
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        if self.manifest_path.exists():  # kept for `pipeline qa`'s rebuild diff; outside out/, so never published
            prev = self.manifest_path.parents[2] / "qa" / "packs.prev.json"
            prev.parent.mkdir(parents=True, exist_ok=True)
            prev.write_bytes(self.manifest_path.read_bytes())
        self.manifest_path.write_text(json.dumps(manifest, separators=(",", ":")))
        return manifest


def _hashes(manifest: dict) -> set[str]:
    """File names a manifest refers to."""
    names = set()
    for kind, by_key in manifest["packs"].items():
        for key, value in by_key.items():
            if kind == "meta":
                names.add(f"{key}-{value}.json")
            else:
                names.update(f"{key}-{i}-{h}.bin" for i, h in enumerate(value))
    return names


def repack_loose(out: Path, root: Path) -> dict:
    """Convert loose shards (code/{TYPE}/{code}/{zip3}.json, service/{id}/{zip3}.json, and their meta.json)
    from an earlier build into packs, without re-running the build. Slices are copied byte for byte."""
    by_zip3: dict[str, list[tuple[str, str, Path]]] = {}  # zip3 -> (kind, meta key, file)
    metas: dict[str, dict] = {}
    for type_dir in sorted((out / "code").iterdir()):
        for code_dir in sorted(type_dir.iterdir()):
            key = meta_key(type_dir.name, code_dir.name)
            for f in code_dir.iterdir():
                if f.name == "meta.json":
                    metas[key] = json.loads(f.read_text())
                else:
                    by_zip3.setdefault(f.stem, []).append((kind_of(type_dir.name), key, f))
    svc_metas = {}
    for svc_dir in sorted((out / "service").iterdir()):
        key = f"svc/{svc_dir.name}"
        for f in svc_dir.iterdir():
            if f.name == "meta.json":
                svc_metas[key] = json.loads(f.read_text())
            else:
                by_zip3.setdefault(f.stem, []).append(("core", key, f))
    packer = Packer(root)
    for zip3, files in sorted(by_zip3.items()):
        for kind in KINDS:
            packer.add_zip3(kind, zip3, [(k, f.read_bytes()) for kd, k, f in files if kd == kind])
    for key, doc in metas.items():
        packer.add_meta(key, doc)
    for key, doc in svc_metas.items():
        add_on_locations(doc, packer)
        packer.add_meta(key, doc)
    return packer.finish()


def add_on_locations(service_meta: dict, packer: Packer) -> None:
    """Give each add-on the locations of its code's slices, so ticking it needs no metadata fetch."""
    for a in service_meta.get("add_ons") or []:
        c = a["codes"][0]
        a["z"] = packer.z(meta_key(c["type"], c["code"]))
