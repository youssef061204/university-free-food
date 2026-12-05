"""CLI: python -m freefood [--only ams,reddit] [--out public/data/events.json]"""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

from .pipeline import ROOT, run


def main() -> None:
    ap = argparse.ArgumentParser(description="Collect free-food listings for Queen's students.")
    ap.add_argument("--config", type=Path, default=ROOT / "config" / "sources.yaml")
    ap.add_argument("--out", type=Path, default=ROOT / "public" / "data" / "events.json")
    ap.add_argument("--only", help="comma-separated source ids to run")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    doc = run(args.config, args.out, only=set(args.only.split(",")) if args.only else None)
    print(f"wrote {args.out}: {doc['counts']}")
    for s in doc["sources"]:
        status = "SKIP " + s["skipped"] if s["skipped"] else ("ok" if s["ok"] else "FAIL " + s["error"])
        print(f"  {s['id']:<18} fetched={s['fetched']:<4} kept={s['kept']:<3} {status}")


if __name__ == "__main__":
    main()
