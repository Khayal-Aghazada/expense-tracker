import argparse
import sys
from pathlib import Path

from app.config import load_settings
from app.services.backup import BackupError, restore_archive


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Restore a backup archive")
    parser.add_argument("archive", type=Path)
    parser.add_argument("--force", action="store_true", help="overwrite the existing database")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        safety = restore_archive(load_settings(), args.archive, args.force)
    except BackupError as error:
        print(error, file=sys.stderr)
        return 1
    print(f"Restored {args.archive}" + (f"; previous state saved to {safety}" if safety else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
