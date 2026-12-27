#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"

# Find Python 3 (PATH, Homebrew Apple Silicon/Intel, or python.org installer)
PY_BIN=""
for cand in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
  if command -v "$cand" >/dev/null 2>&1; then
    PY_BIN="$(command -v "$cand")"
    break
  elif [ -x "$cand" ]; then
    PY_BIN="$cand"
    break
  fi
done

if [ -z "$PY_BIN" ]; then
  echo "========================================================"
  echo "  [HATA] Bilgisayarinizda Python 3 bulunamadi!"
  echo "========================================================"
  echo ""
  echo "Lutfen Python 3.11 veya ustunu kurun:"
  echo "  1) https://www.python.org/downloads/ adresinden indirip kurun"
  echo "  veya Terminal'de: brew install python"
  echo ""
  echo "Kurulumdan sonra bu scripti tekrar calistirin."
  read -r -p "Kapatmak icin Enter'a basin..."
  exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
  echo "========================================================"
  echo "  LyricSync Studio - Ilk Kurulum Baslatiliyor (macOS)"
  echo "========================================================"
  echo ""
  echo "[1/3] Sanal ortam (.venv) olusturuluyor..."
  "$PY_BIN" -m venv .venv

  echo "[2/3] Gerekli paketler kuruluyor (30-60 saniye surebilir)..."
  ".venv/bin/python" -m pip install --upgrade pip >/dev/null 2>&1 || true
  if ! ".venv/bin/python" -m pip install -r requirements.txt; then
    echo ""
    echo "[Bilgi] Masaustu pencere paketi (pywebview) bu Python surumunde kurulamadi."
    echo "        Tarayici modu icin temel paketler kuruluyor..."
    ".venv/bin/python" -m pip install "fastapi>=0.115.0" "uvicorn>=0.30.0" "httpx>=0.27.0"
  fi
  echo ""
  echo "[3/3] Kurulum tamamlandi! LyricSync Studio aciliyor..."
fi

exec ".venv/bin/python" "$DIR/main.py" "$@"
