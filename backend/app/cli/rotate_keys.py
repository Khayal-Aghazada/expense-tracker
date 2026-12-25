import argparse
import sys

from app.config import Settings, get_settings
from app.database import build_session_factory, default_engine
from app.services.backup import BackupError, create_archive
from app.services.key_rotation import KeyRotationError, rotate_keys


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Rotate the Fernet encryption key")
    parser.add_argument("--drop-old", action="store_true", help="remove previous keys after re-encrypting")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    settings = get_settings()
    try:
        backup = create_archive(settings)
        with build_session_factory(default_engine())() as session:
            rotated = rotate_keys(settings, session, Settings().fernet_keys, args.drop_old)
    except (BackupError, KeyRotationError) as error:
        print(error, file=sys.stderr)
        return 1
    print(f"Rotated {rotated} values; backup saved to {backup}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
