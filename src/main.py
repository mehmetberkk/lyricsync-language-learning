"""Cross-platform Desktop App launcher for LyricSync Studio (Windows frameless & macOS/Linux native pywebview, --web fallback)."""

from __future__ import annotations

import argparse
import ctypes
import io
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import httpx
import uvicorn

from src.api import app
from src.paths import DATA_DIR, RESOURCE_DIR, STATIC_DIR, is_frozen

BASE_DIR = RESOURCE_DIR
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8888
LOG_FILE = DATA_DIR / "app.log"
WEBVIEW_STORAGE_DIR = DATA_DIR / "webview_data"
ICON_ICO = STATIC_DIR / "icon.ico"
ICON_PNG = STATIC_DIR / "icon.png"
APP_USER_MODEL_ID = "LyricSyncStudio.Desktop.App"


def _set_windows_app_id() -> None:
    """Ensure Windows Taskbar displays our custom LyricSync Studio icon instead of generic Python."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass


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


def _is_lyricsync_running(host: str, port: int) -> bool:
    try:
        resp = httpx.get(f"http://{host}:{port}/api/health", timeout=0.6)
        return resp.status_code == 200 and bool(resp.json().get("ok"))
    except Exception:
        return False


def _focus_existing_window(title: str = "LyricSync Studio") -> bool:
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, title)
        if not hwnd:
            return False
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def _show_error_dialog(title: str, message: str) -> None:
    """Show a native dialog when running as a windowless desktop executable."""
    if not is_frozen():
        return
    try:
        if sys.platform == "win32":
            ctypes.windll.user32.MessageBoxW(0, message, title, 0x10)
        elif sys.platform == "darwin":
            safe_msg = message.replace('"', '\\"')
            safe_title = title.replace('"', '\\"')
            subprocess.run(
                [
                    "osascript",
                    "-e",
                    f'display alert "{safe_title}" message "{safe_msg}" as critical',
                ],
                check=False,
                timeout=10,
            )
    except Exception:
        pass


def _create_loopback_sockets(host: str, port: int) -> list[socket.socket] | None:
    """Bind IPv4 127.0.0.1 and (best-effort) IPv6 ::1 so both `localhost` and `127.0.0.1` connect instantly."""
    if host not in ("127.0.0.1", "localhost"):
        return None
    sockets: list[socket.socket] = []

    sock_v4 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock_v4.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock_v4.bind(("127.0.0.1", port))
        sock_v4.listen(128)
        sockets.append(sock_v4)
    except OSError:
        sock_v4.close()
        return None

    if socket.has_ipv6:
        sock_v6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        try:
            sock_v6.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "IPV6_V6ONLY"):
                sock_v6.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            sock_v6.bind(("::1", port))
            sock_v6.listen(128)
            sockets.append(sock_v6)
        except OSError:
            sock_v6.close()

    return sockets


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
    sockets = _create_loopback_sockets(host, port)

    def _run_server() -> None:
        try:
            server.run(sockets=sockets)
        finally:
            for s in sockets or []:
                try:
                    s.close()
                except OSError:
                    pass

    thread = threading.Thread(target=_run_server, daemon=True, name="uvicorn-server")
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


class DesktopWindowApi:
    """JS-to-Python bridge for custom frameless window controls (minimize, maximize, fullscreen, close)."""

    def __init__(self) -> None:
        self._window = None
        self._maximized = True

    def attach(self, window) -> None:
        self._window = window

    def _run_on_ui(self, fn) -> None:
        win = self._window
        if not win or not getattr(win, "native", None):
            return
        native = win.native
        try:
            from System import Func, Type  # type: ignore[import-not-found]

            if getattr(native, "InvokeRequired", False):
                native.Invoke(Func[Type](fn))
            else:
                fn()
        except Exception:
            fn()

    def apply_working_area_maximize(self) -> None:
        """Keep frameless maximized window cleanly aligned to the screen WorkingArea (above Windows taskbar)."""
        win = self._window
        if not win or not getattr(win, "native", None):
            return

        def _apply():
            try:
                import System.Windows.Forms as WinForms  # type: ignore[import-not-found]

                form = win.native
                area = WinForms.Screen.FromControl(form).WorkingArea
                form.MaximizedBounds = area
                form.Bounds = area
                form.WindowState = WinForms.FormWindowState.Maximized
                self._maximized = True
            except Exception:
                pass

        self._run_on_ui(_apply)

    def minimize(self) -> dict[str, bool]:
        if self._window:
            self._window.minimize()
        return {"ok": True}

    def toggle_maximize(self) -> dict[str, bool]:
        win = self._window
        if not win:
            return {"maximized": self._maximized}

        def _toggle():
            try:
                import System.Windows.Forms as WinForms  # type: ignore[import-not-found]

                form = win.native
                if getattr(form, "is_fullscreen", False):
                    form.toggle_fullscreen()
                    self._maximized = False
                    return
                if form.WindowState == WinForms.FormWindowState.Maximized:
                    form.WindowState = WinForms.FormWindowState.Normal
                    self._maximized = False
                else:
                    area = WinForms.Screen.FromControl(form).WorkingArea
                    form.MaximizedBounds = area
                    form.WindowState = WinForms.FormWindowState.Maximized
                    self._maximized = True
            except Exception:
                if self._maximized:
                    win.restore()
                    self._maximized = False
                else:
                    win.maximize()
                    self._maximized = True

        self._run_on_ui(_toggle)
        return {"maximized": self._maximized}

    def toggle_fullscreen(self) -> dict[str, bool]:
        if self._window:
            self._window.toggle_fullscreen()
        return {"ok": True}

    def is_maximized(self) -> dict[str, bool]:
        return {"maximized": self._maximized}

    def uses_custom_chrome(self) -> dict[str, bool]:
        """Windows uses frameless custom titlebar buttons; macOS/Linux use native window controls."""
        return {"custom": sys.platform == "win32"}

    def close(self) -> dict[str, bool]:
        if self._window:
            self._window.destroy()
        return {"ok": True}


def main(argv: list[str] | None = None) -> None:
    _ensure_stdio()
    _set_windows_app_id()

    parser = argparse.ArgumentParser(description="LyricSync Studio Desktop App")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--web", action="store_true", help="Masaüstü penceresi yerine tarayıcıda aç")
    parser.add_argument("--no-browser", action="store_true", help="Yalnızca arka plan sunucusunu başlat")
    parser.add_argument("--desktop", action="store_true", help="Masaüstü uygulamasında aç (varsayılan)")
    args = parser.parse_args(argv)

    # Use `localhost` for UI origin so YouTube IFrame embeds allow music videos
    # (YouTube rejects copyrighted music embeds when Referer is raw IP `127.0.0.1`),
    # while Spotify OAuth callback stays on `http://127.0.0.1:8888/callback`.
    ui_host = "localhost" if args.host == "127.0.0.1" else args.host
    url = f"http://{ui_host}:{args.port}"

    if not args.no_browser and _is_port_in_use(args.host, args.port) and _is_lyricsync_running(args.host, args.port):
        if args.web or not _focus_existing_window():
            webbrowser.open(url)
        return

    try:
        server, thread = start_server(host=args.host, port=args.port)
    except SystemExit:
        _show_error_dialog(
            "LyricSync Studio",
            f"Port {args.port} zaten başka bir uygulama tarafından kullanılıyor.\n\n"
            "Lütfen portu kullanan uygulamayı kapatıp LyricSync Studio'yu tekrar açın.",
        )
        raise

    if not wait_until_ready(host=args.host, port=args.port, timeout=10.0):
        stop_server(server, thread)
        print("Hata: Sunucu zamanında başlatılamadı.", file=sys.stderr)
        _show_error_dialog(
            "LyricSync Studio",
            "Yerel sunucu zamanında başlatılamadı. Lütfen uygulamayı tekrar açın.",
        )
        raise SystemExit(1)

    print(f"LyricSync Studio çalışıyor -> {url}")

    use_desktop = not args.web and not args.no_browser
    if use_desktop:
        try:
            import webview  # type: ignore[import-not-found]

            is_windows = sys.platform == "win32"
            win_api = DesktopWindowApi()
            window_kwargs: dict[str, object] = {
                "js_api": win_api,
                "width": 1380,
                "height": 880,
                "min_size": (980, 640),
                "frameless": is_windows,
                "easy_drag": False,
                "maximized": is_windows,
                "shadow": True,
                "text_select": True,
                "background_color": "#0b0d11",
            }
            window = webview.create_window("LyricSync Studio", url, **window_kwargs)
            win_api.attach(window)

            start_kwargs: dict[str, object] = {"private_mode": False}
            try:
                WEBVIEW_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
                start_kwargs["storage_path"] = str(WEBVIEW_STORAGE_DIR)
            except Exception:
                pass
            if is_windows:
                def _on_start():
                    win_api.apply_working_area_maximize()

                start_kwargs["func"] = _on_start
                if ICON_ICO.is_file():
                    start_kwargs["icon"] = str(ICON_ICO)
            elif sys.platform.startswith("linux") and ICON_PNG.is_file():
                start_kwargs["icon"] = str(ICON_PNG)

            webview.start(**start_kwargs)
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
