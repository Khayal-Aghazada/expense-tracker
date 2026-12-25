from app.config import Settings, provision_secrets
from app.core.permissions import secure_files


def main() -> None:
    provision_secrets()
    for path in secure_files(Settings()):
        print(f"Restricted {path}")


if __name__ == "__main__":
    main()
