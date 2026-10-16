import argparse
import sys

from . import basemap, build, discover, estimate, hospitals, ingest, medicare, pack, paths, qa, quality, sites, storage
from .metro import Metro

# hospitals/discover/ingest/medicare/estimate collect data for one region config
# (config/metros/*.yaml) and need --metro. quality/build/basemap/push/pull operate on the
# whole staged/out tree, unioned across every region already collected, and don't.
REGION_STEPS = ["hospitals", "discover", "ingest", "medicare"]
STEPS = [*REGION_STEPS, "quality", "sites", "build", "basemap"]
EXTRA = ["estimate", "push", "prune", "pull", "repack", "qa"]


def main() -> None:
    parser = argparse.ArgumentParser(prog="pipeline", description="Medical Cost Map data pipeline")
    parser.add_argument("steps", nargs="+", choices=[*STEPS, *EXTRA, "all"])
    parser.add_argument("--metro", help="region config for hospitals/discover/ingest/medicare/estimate")
    parser.add_argument("--keep-raw", action="store_true", help="keep downloaded price files after parsing")
    parser.add_argument("--force", action="store_true", help="redo work even if inputs are unchanged (ingest: re-fetch files; basemap: rebuild tiles)")
    parser.add_argument("--no-web", action="store_true", help="push: leave the website itself (web/) unchanged")
    parser.add_argument("--seed-known", action="store_true", help="qa: record every current flag in config/qa_known.yaml (first run, after reading the list)")
    parser.add_argument("--no-samples", action="store_true", help="qa: do not print the sampled rows")
    parser.add_argument("--workers", type=int, default=ingest.WORKERS)
    args = parser.parse_args()

    steps = STEPS if "all" in args.steps else args.steps
    metro = None
    if any(s in (*REGION_STEPS, "estimate") for s in steps):
        if not args.metro:
            raise SystemExit("--metro is required for hospitals/discover/ingest/medicare/estimate")
        metro = Metro.load(args.metro)

    for step in steps:
        if step == "hospitals":
            hospitals.run(metro)
        elif step == "discover":
            discover.run(metro)
        elif step == "ingest":
            ingest.run(metro, keep_raw=args.keep_raw, force=args.force, workers=args.workers)
        elif step == "medicare":
            medicare.run(metro)
        elif step == "quality":
            quality.run()
        elif step == "sites":
            sites.run()
        elif step == "build":
            build.run()
        elif step == "push":
            storage.push(web=not args.no_web)
        elif step == "prune":
            storage.prune()
        elif step == "pull":
            storage.pull()
        elif step == "repack":
            # Packs from the loose shards of an earlier build, without re-running `build`.
            m = pack.repack_loose(paths.OUT / "data", paths.OUT)
            print(f"packed {sum(len(v) for k, v in m['packs'].items() if k != 'meta'):,} part files")
        elif step == "qa":
            code = qa.run(seed=args.seed_known, quiet_samples=args.no_samples)
            if code:
                sys.exit(code)
        elif step == "basemap":
            basemap.run(force=args.force)
        elif step == "estimate":
            estimate.run(metro)


if __name__ == "__main__":
    main()
