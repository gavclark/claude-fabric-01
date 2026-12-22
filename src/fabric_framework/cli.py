"""Command line: check config, show a plan, and run locally."""

import argparse
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

from fabric_framework.config import config_version, load_entities
from fabric_framework.errors import FrameworkError
from fabric_framework.planner import LAYERS, build_plan, describe_plan


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fabric-framework", description=__doc__)
    parser.add_argument(
        "--config", type=Path, default=Path("examples"), help="config folder"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("validate", help="check every config file")

    plan = commands.add_parser("plan", help="show what would run, without running it")
    run = commands.add_parser("run", help="load new batches (needs Java)")
    for command in (plan, run):
        command.add_argument("--entities", default="*", help="name or pattern")
        command.add_argument("--layers", nargs="+", choices=LAYERS, default=LAYERS)
    run.add_argument("--lake", default=".lake", help="local lake folder")
    run.add_argument("--force", action="store_true", help="reload loaded batches")

    land = commands.add_parser("land", help="copy a local file into Landing")
    land.add_argument("entity")
    land.add_argument("file", type=Path)
    land.add_argument(
        "--extract-ts",
        type=datetime.fromisoformat,
        required=True,
        help="when the source was read, for example 2026-12-01T18:00:00Z",
    )
    land.add_argument("--lake", default=".lake", help="local lake folder")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the command line.

    Args:
        argv: Arguments, or None to use the real ones.

    Returns:
        Exit code: 0 for success, 1 for failure.
    """
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger("fabric_framework").setLevel(logging.INFO)
    try:
        return _run_command(args)
    except FrameworkError as error:
        print(f"ERROR\n{error}", file=sys.stderr)
        return 1


def _run_command(args: argparse.Namespace) -> int:
    entities = load_entities(args.config)
    if args.command == "validate":
        print(f"{len(entities)} entities valid, version {config_version(entities)}")
        return 0
    if args.command == "plan":
        plan = build_plan(entities, args.entities, args.layers)
        print(describe_plan(plan, entities))
        return 0

    # Imported here so that validate and plan work without Spark or Java.
    from fabric_framework.lake import Lake

    lake = Lake.local(str(Path(args.lake).resolve()))
    if args.command == "land":
        return _land(args, lake, {entity.entity for entity in entities})

    from fabric_framework.local import local_session
    from fabric_framework.runner import run

    commit = os.environ.get("GIT_COMMIT", "unknown")
    result = run(
        local_session(), lake, entities, args.entities, args.layers, args.force, commit
    )
    print(f"run {result.run_id}: {'succeeded' if result.succeeded else 'FAILED'}")
    return 0 if result.succeeded else 1


def _land(args: argparse.Namespace, lake, names: set[str]) -> int:
    from fabric_framework.landing import land_local_file

    if args.entity not in names:
        raise FrameworkError(f"unknown entity '{args.entity}'")
    if args.extract_ts.tzinfo is None:
        raise FrameworkError("--extract-ts needs a time zone, for example a final Z")
    if not args.file.is_file():
        raise FrameworkError(f"file not found: {args.file}")
    batch = land_local_file(lake, args.entity, args.file, args.extract_ts)
    print(f"landed batch {batch.batch_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
