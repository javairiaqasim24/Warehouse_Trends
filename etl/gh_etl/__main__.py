"""Command line entry point.

    python -m gh_etl init-db            # create schema, Dim_Date, views
    python -m gh_etl run [--enrich N]   # one ETL run (trigger=cli)
    python -m gh_etl schedule           # daily scheduler (blocking)
"""
from __future__ import annotations

import argparse
import json
import sys

from .config import get_settings
from .db import init_warehouse
from .logging_setup import setup_logging


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gh_etl")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db")
    run = sub.add_parser("run")
    run.add_argument("--enrich", type=int, default=None, help="repos to enrich with issue/PR metrics")
    run.add_argument("--skip-discovery", action="store_true", help="only refresh already tracked repos")
    sub.add_parser("schedule")
    args = parser.parse_args(argv)

    settings = get_settings()
    setup_logging(settings.log_level, settings.log_dir)
    if args.cmd == "init-db":
        init_warehouse(settings)
        print("warehouse initialized")
        return 0
    if args.cmd == "run":
        from .pipeline import run_pipeline

        result = run_pipeline("cli", settings, enrich_limit=args.enrich, skip_discovery=args.skip_discovery)
        print(json.dumps(result, default=str, indent=2))
        return 0 if result["status"] in ("success", "partial", "skipped") else 1
    if args.cmd == "schedule":
        from .scheduler import start_scheduler

        start_scheduler(settings)
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
