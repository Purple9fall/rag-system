"""Discover and download permitted documents for 01_photonicICfundamental."""
import argparse
import json
import logging
from pathlib import Path

from collection.pipeline import Collector
from collection.config_loader import DEFAULT_CONFIG, load_collection


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect photonic IC documents")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--topic", action="append", dest="topics", help="Repeat to select topics")
    parser.add_argument("--source", action="append", dest="sources", help="Select configured source IDs (repeatable)")
    parser.add_argument("--refresh-abstracts", action="store_true", help="Retry publisher and configured full-text fallback for existing abstracts")
    parser.add_argument("--dry-run", action="store_true", help="Search and download in memory, without writing files")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    config = load_collection(args.config)
    if args.sources:
        unknown = set(args.sources) - {s["id"] for s in config["sources"]}
        if unknown:
            parser.error(f"Unknown sources: {sorted(unknown)}")
        config["sources"] = [s for s in config["sources"] if s["id"] in args.sources]
    stats = Collector(config).run(args.topics, args.dry_run, args.refresh_abstracts)
    print(json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
