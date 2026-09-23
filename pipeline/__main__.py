import argparse

from . import basemap, build, discover, estimate, hospitals, ingest, medicare, storage
from .metro import Metro

STEPS = ["hospitals", "discover", "ingest", "medicare", "build", "basemap"]
EXTRA = ["estimate", "push", "pull"]


def main() -> None:
    parser = argparse.ArgumentParser(prog="pipeline", description="Medical Cost Map data pipeline")
    parser.add_argument("steps", nargs="+", choices=[*STEPS, *EXTRA, "all"])
    parser.add_argument("--metro", default="chicago")
    parser.add_argument("--keep-raw", action="store_true", help="keep downloaded price files after parsing")
    parser.add_argument("--force", action="store_true", help="redo work even if inputs are unchanged (ingest: re-fetch files; basemap: rebuild tiles)")
    parser.add_argument("--workers", type=int, default=ingest.WORKERS)
    args = parser.parse_args()

    metro = Metro.load(args.metro)
    for step in STEPS if "all" in args.steps else args.steps:
        if step == "hospitals":
            hospitals.run(metro)
        elif step == "discover":
            discover.run(metro)
        elif step == "ingest":
            ingest.run(metro, keep_raw=args.keep_raw, force=args.force, workers=args.workers)
        elif step == "medicare":
            medicare.run(metro)
        elif step == "build":
            build.run(metro)
        elif step == "push":
            storage.push(metro)
        elif step == "pull":
            storage.pull(metro)
        elif step == "basemap":
            basemap.run(metro, force=args.force)
        elif step == "estimate":
            estimate.run(metro)


if __name__ == "__main__":
    main()
