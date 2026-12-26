"""Native Windows Desktop App launcher for LyricSync Studio (pywebview default, --web fallback)."""

from __future__ import annotations

import argparse
import io
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

import httpx
import uvicorn

from src.api import app

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8888
LOG_FILE = Path("data/app.log")


def _ensure_stdio() -> None:
    """Under Windows pythonw.exe, sys.stdout/sys.stderr are None; redirect safely to data/app.log."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        stream = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
    except Exception:
        stream = io.StringIO()
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def _is_port_in_use(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def start_server(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    log_level: str = "warning",
) -> tuple[uvicorn.Server, threading.Thread]:
    _ensure_stdio()
    if _is_port_in_use(host, port):
        print(
            f"Hata: {host}:{port} portu zaten kullanımda. "
            "Diğer LyricSync Studio penceresini kapatın veya farklı bir port seçin.",
            file=sys.stderr,
        )
        raise SystemExit(1)

    has_tty = bool(sys.stderr and hasattr(sys.stderr, "isatty") and sys.stderr.isatty())
    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level=log_level,
        log_config=None if not has_tty else uvicorn.config.LOGGING_CONFIG,
        use_colors=has_tty,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True, name="uvicorn-server")
    thread.start()
    return server, thread


def wait_until_ready(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    timeout: float = 10.0,
) -> bool:
    deadline = time.monotonic() + timeout
    url = f"http://{host}:{port}/api/health"
    while time.monotonic() < deadline:
        try:
            resp = httpx.get(url, timeout=0.5)
            if resp.status_code == 200 and resp.json().get("ok"):
                return True
        except Exception:
            pass
        time.sleep(0.1)
    return False


def stop_server(server: uvicorn.Server, thread: threading.Thread | None = None, timeout: float = 5.0) -> None:
    server.should_exit = True
    if thread is not None and thread.is_alive():
        thread.join(timeout=timeout)


def main(argv: list[str] | None = None) -> None:
    _ensure_stdio()
    parser = argparse.ArgumentParser(description="LyricSync Studio Desktop App")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--web", action="store_true", help="Masaüstü penceresi yerine tarayıcıda aç")
    parser.add_argument("--no-browser", action="store_true", help="Yalnızca arka plan sunucusunu başlat")
    parser.add_argument("--desktop", action="store_true", help="Masaüstü uygulamasında aç (varsayılan)")
    args = parser.parse_args(argv)

    server, thread = start_server(host=args.host, port=args.port)
    if not wait_until_ready(host=args.host, port=args.port, timeout=10.0):
        stop_server(server, thread)
        print("Hata: Sunucu zamanında başlatılamadı.", file=sys.stderr)
        raise SystemExit(1)

    url = f"http://{args.host}:{args.port}"
    print(f"LyricSync Studio çalışıyor -> {url}")

    use_desktop = not args.web and not args.no_browser
    if use_desktop:
        try:
            import webview  # type: ignore[import-not-found]

            webview.create_window(
                "LyricSync Studio",
                url,
                width=1380,
                height=880,
                min_size=(980, 640),
                background_color="#0b0d11",
            )
            webview.start()
            stop_server(server, thread)
            return
        except Exception as exc:
            print(f"Masaüstü penceresi başlatılamadı ({exc}); varsayılan tarayıcı açılıyor...", file=sys.stderr)

    if not args.no_browser:
        webbrowser.open(url)

    try:
        while thread.is_alive():
            thread.join(timeout=0.5)
    except KeyboardInterrupt:
        print("\nLyricSync Studio kapatılıyor...")
    finally:
        stop_server(server, thread)


if __name__ == "__main__":
    main()
