import sys

from app.config import get_settings
from app.services.backup import BackupError, create_archive


def main() -> int:
    try:
        archive = create_archive(get_settings())
    except BackupError as error:
        print(error, file=sys.stderr)
        return 1
    print(f"Created {archive}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
