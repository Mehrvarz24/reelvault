import os

import uvicorn

from .app import create_app


def main():
    uvicorn.run(create_app(), host=os.getenv("REELVAULT_HOST", "0.0.0.0"), port=int(os.getenv("REELVAULT_PORT", "8080")))


if __name__ == "__main__":
    main()
