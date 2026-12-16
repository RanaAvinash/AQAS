"""The `aqas` command: start AQAS on this computer and open it in the browser."""

import argparse
import os
import socket
import sys
import threading
import urllib.request
import webbrowser
from pathlib import Path

DEFAULT_PORT = 8765


def default_data_dir() -> Path:
    return Path(os.environ.get("AQAS_HOME") or Path.home() / "AQAS")


def build_settings(data_dir: Path):
    """Settings for a local install: data lives in data_dir unless configured otherwise.

    Values from AQAS_ environment variables, a .env file in the current folder or a
    .env file in the data folder win over these defaults.
    """
    from app.config import Settings

    settings = Settings(_env_file=(".env", data_dir / ".env"))
    defaults = {
        "database_url": f"sqlite:///{(data_dir / 'aqas.db').as_posix()}",
        "storage_dir": data_dir / "storage",
    }
    updates = {k: v for k, v in defaults.items() if k not in settings.model_fields_set}
    return settings.model_copy(update=updates)


def port_in_use(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError:
            return True
    return False


def is_aqas(url: str) -> bool:
    """Whether the server at url is an AQAS that is already running."""
    try:
        with urllib.request.urlopen(f"{url}/api/health", timeout=2) as res:
            return b'"database"' in res.read()
    except OSError:
        return False


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="aqas", description="Start AQAS on this computer and open it in your browser."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=default_data_dir(),
        help="folder for your projects and files (default: AQAS_HOME or ~/AQAS)",
    )
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="port to listen on")
    parser.add_argument(
        "--no-browser", action="store_true", help="don't open the browser automatically"
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    data_dir = args.data_dir.expanduser().resolve()
    data_dir.mkdir(parents=True, exist_ok=True)

    import uvicorn

    from app.main import create_app

    settings = build_settings(data_dir)
    browser_host = "localhost" if args.host in ("127.0.0.1", "0.0.0.0", "::") else args.host
    url = f"http://{browser_host}:{args.port}"

    if port_in_use(args.host, args.port):
        if is_aqas(url):
            print(f"AQAS is already running at {url}", flush=True)
            if not args.no_browser:
                webbrowser.open(url)
            return 0
        print(
            f"Port {args.port} is already used by another program.\n"
            "Start AQAS on another port with --port, for example --port 8800.",
            file=sys.stderr,
        )
        return 1

    app = create_app(settings)
    if not app.state.web_app_served:
        print(
            "The web app has not been built, so only the API will run.\n"
            "Run the installer (scripts/install.sh or scripts\\install.bat) to build it.",
            file=sys.stderr,
        )

    print(f"AQAS is running at {url}", flush=True)
    print(f"Your projects are saved in {data_dir}")
    print("Keep this window open while you work. Press Ctrl+C to stop AQAS.", flush=True)
    if not args.no_browser and app.state.web_app_served:
        threading.Timer(1.5, webbrowser.open, args=(url,)).start()

    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
