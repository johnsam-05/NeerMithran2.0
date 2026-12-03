"""Run the gateway: ``python -m neermithran``."""

from __future__ import annotations

import argparse
import logging

import uvicorn

from .api import create_app
from .config import load_config
from .service import Gateway


def main() -> None:
    parser = argparse.ArgumentParser(description="NeerMithran 2.0 gateway")
    parser.add_argument("--port", type=int, help="HTTP port (default 8000)")
    parser.add_argument("--debug", action="store_true", help="verbose logging")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    config = load_config()
    app = create_app(Gateway(config))
    port = args.port or config.port
    print(f"\n  NeerMithran gateway → http://localhost:{port}\n")
    uvicorn.run(app, host=config.host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
