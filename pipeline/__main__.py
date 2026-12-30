import argparse
import contextlib
import sys
from pathlib import Path

from . import basemap, build, manual as manual_mod, discover, estimate, hospitals, ingest, medicare, pack, paths, qa, quality, resources, sites, storage
from .metro import Metro

# hospitals/discover/ingest/estimate collect data for one region config
# (config/metros/*.yaml) and need --metro. medicare/quality/sites/build/basemap/push/pull operate on the
# whole staged/out tree, unioned across every region already collected, and don't.
REGION_STEPS = ["hospitals", "discover", "ingest"]
STEPS = [*REGION_STEPS, "medicare", "quality", "sites", "build", "basemap"]
EXTRA = ["estimate", "push", "prune", "pull", "repack", "qa", "refresh", "manual", "stage-push", "stage-pull", "compact"]


def main() -> None:
    parser = argparse.ArgumentParser(prog="pipeline", description="Medical Cost Map data pipeline")
    parser.add_argument("steps", nargs="+", choices=[*STEPS, *EXTRA, "all"])
    parser.add_argument("--metro", help="region config for hospitals/discover/ingest/estimate/stage-*: an id, several separated by commas (ingest then pipelines them: one region downloads while the previous is parsed), or all")
    parser.add_argument("--keep-raw", action="store_true", help="keep downloaded price files after parsing")
    parser.add_argument("--force", action="store_true", help="redo work even if inputs are unchanged (ingest: re-fetch files; basemap: rebuild tiles)")
    parser.add_argument("--no-web", action="store_true", help="push: leave the website itself (web/) unchanged")
    parser.add_argument("--seed-known", action="store_true", help="qa: record every current flag in config/qa_known.yaml (first run, after reading the list)")
    parser.add_argument("--record-new", action="store_true", help="qa: append the NEW flags to config/qa_known.yaml (after reading them)")
    parser.add_argument("--no-push", action="store_true", help="refresh: stop after build and QA, publish nothing")
    parser.add_argument("--no-locate", action="store_true", help="discover: do not search the web for hospitals without a price file")
    parser.add_argument("--ccn", help="manual: the hospital a hand-provided file belongs to")
    parser.add_argument("--file", help="manual: path of the file to provide")
    parser.add_argument("--no-samples", action="store_true", help="qa: do not print the sampled rows")
    parser.add_argument("--no-cms-validate", action="store_true", help="ingest/refresh: skip running @cmsgov/hpt-validator-cli on raw files")
    parser.add_argument("--workers", type=int, default=ingest.WORKERS)
    args = parser.parse_args()

    steps = STEPS if "all" in args.steps else args.steps
    metro = metros = None
    if any(s in (*REGION_STEPS, "estimate", "stage-push", "stage-pull", "compact") for s in steps) or (args.metro and "qa" in steps):
        if not args.metro:
            raise SystemExit("--metro is required for hospitals/discover/ingest/estimate/stage-push/stage-pull")
        ids = (sorted(p.stem for p in (paths.CONFIG / "metros").glob("*.yaml")) if args.metro == "all"
               else [m for m in args.metro.split(",") if m])
        metros = [Metro.load(m) for m in ids]
        metro = metros[0]
        if len(metros) > 1 and not set(steps) <= {"hospitals", "discover", "ingest", "medicare", "stage-push", "stage-pull", "compact"}:
            raise SystemExit("several regions in --metro work only with hospitals/discover/ingest/medicare/stage-push/stage-pull")

    heavy = {"ingest", "build", "qa", "repack", "refresh", "compact"} & set(steps)
    with resources.single_heavy_run(" ".join(steps)) if heavy else contextlib.nullcontext():
        _run_steps(steps, args, metro, metros)


def refresh(args) -> None:
    """The whole pipeline, for every region in config/metros/, then publish: what to run once a month.

    Per region: the CMS hospital list, discovery (configured sites, then a web search for hospitals still without a price
    file), ingest of the files that changed (twice: the second pass retries downloads that failed). Then national Medicare
    benchmarks, quality ratings, site classification, build, QA, and, only if QA passes (no NEW flag), publish. A new state
    is one new config/metros/{state}.yaml. Exits 1 if QA finds something to review; nothing is published then."""
    import duckdb
    for metro_id in sorted(p.stem for p in (paths.CONFIG / "metros").glob("*.yaml")):
        print(f"\n===== {metro_id} =====", flush=True)
        metro = Metro.load(metro_id)
        hospitals.run(metro)
        discover.run(metro, locate_new=not args.no_locate)
        for attempt in (1, 2):
            ingest.run(metro, keep_raw=args.keep_raw, force=args.force and attempt == 1, workers=args.workers,
                       run_cms_validate=not args.no_cms_validate)
    medicare.run()
    quality.run()
    sites.run()
    build.run()
    covered, total = duckdb.connect().execute(
        f"select (select count(distinct ccn) from read_parquet('{paths.STAGED}/*/mrf_index.parquet') where http_status = 200), "
        f"(select count(distinct ccn) from read_parquet('{paths.STAGED}/*/hospitals.parquet'))").fetchone()
    print(f"\nhospitals with a price file: {covered} of {total}")
    code = qa.run(quiet_samples=True)
    if code:
        sys.exit(code)
    if args.no_push:
        print("QA passed; --no-push: nothing published")
    else:
        storage.push(web=not args.no_web)


def _run_steps(steps, args, metro, metros) -> None:
    if "manual" in steps:
        if args.ccn and args.file:
            manual_mod.add(args.ccn, Path(args.file).expanduser())
        else:
            manual_mod.report()
        return
    if "refresh" in steps:
        refresh(args)
        return
    ran_build = ran_ingest = False
    for step in steps:
        if step == "hospitals":
            for m in metros:
                hospitals.run(m)
        elif step == "discover":
            for m in metros:
                discover.run(m, locate_new=not args.no_locate)
        elif step == "ingest":
            ingest.run_many(metros, keep_raw=args.keep_raw, force=args.force, workers=args.workers,
                            run_cms_validate=not args.no_cms_validate)
            ran_ingest = True
        elif step == "medicare":
            medicare.run()
        elif step == "compact":
            ingest.compact_all(metros)
        elif step in ("stage-push", "stage-pull"):
            for m in metros:
                storage.stage(m.id, push=step == "stage-push")
        elif step == "quality":
            quality.run()
        elif step == "sites":
            sites.run()
        elif step == "build":
            build.run()
            ran_build = True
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
            code = qa.run(seed=args.seed_known, record=args.record_new, quiet_samples=args.no_samples, ccns=qa.region_ccns(metro.id) if metro else None)
            if code:
                sys.exit(code)
        elif step == "basemap":
            basemap.run(force=args.force)
        elif step == "estimate":
            estimate.run(metro)

    # Every run that changes data is followed by QA, even one that touched a single metro: a build gets the full
    # check; an ingest not followed by a build gets the staged-data checks for that metro's hospitals. Failing QA
    # (a NEW flag) makes the command exit 1, and `push` will not publish a build that has not passed.
    if "qa" not in steps and (ran_build or ran_ingest):
        code = 0
        if ran_build:
            code = qa.run(quiet_samples=True)
        else:
            for m in metros:
                code = qa.run(quiet_samples=True, staged_only=True, ccns=qa.region_ccns(m.id), region=m.id) or code
        if code:
            sys.exit(code)


if __name__ == "__main__":
    main()
