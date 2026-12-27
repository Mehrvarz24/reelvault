"""Generate local Docker credentials without printing or overwriting them."""
import os
import secrets
from pathlib import Path


def main():
    directory = Path(__file__).resolve().parent
    template = (directory / ".env.example").read_text().splitlines()
    values = {
        "REELVAULT_API_KEY": secrets.token_urlsafe(32),
        "REELVAULT_SECRET_KEY": secrets.token_urlsafe(48),
        "REELVAULT_BASE_URL": "http://localhost:8080",
    }
    try:
        fd = os.open(directory / ".env", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise SystemExit(".env already exists. Your settings are unchanged.") from None
    with os.fdopen(fd, "w") as out:
        for line in template:
            key = line.partition("=")[0]
            print(f"{key}={values[key]}" if key in values else line, file=out)
        print("REELVAULT_BIND=127.0.0.1", file=out)
    print("Run docker compose up -d --build and sign in at http://localhost:8080/admin with REELVAULT_API_KEY from .env.")


if __name__ == "__main__":
    main()
