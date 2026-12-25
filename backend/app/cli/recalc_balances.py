import argparse
import sys

from app.database import build_session_factory, default_engine
from app.services.integrity import IntegrityService


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Report card balance drift")
    parser.add_argument("--fix", action="store_true", help="correct drifting balances")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    with build_session_factory(default_engine())() as session:
        service = IntegrityService(session)
        entries = service.repair() if args.fix else service.scan()
    for entry in entries:
        print(f"user {entry.user_id} card {entry.drift.card_id} {entry.drift.label}: stored {entry.drift.stored}, expected {entry.drift.expected}")
    if not entries:
        print("No drift")
        return 0
    print(f"{'Fixed' if args.fix else 'Found'} {len(entries)} drifting card(s)")
    return 0 if args.fix else 1


if __name__ == "__main__":
    sys.exit(main())
