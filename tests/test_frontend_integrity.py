"""Frontend static asset, DOM ID wiring, and Python/JS normalize parity tests."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src import dictation_engine
from src.api import app

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"


def test_static_assets_served():
    with TestClient(app) as client:
        r_index = client.get("/")
        assert r_index.status_code == 200
        assert "/static/style.css" in r_index.text
        assert "/static/js/app.js" in r_index.text

        for asset in (
            "/static/tokens.css",
            "/static/style.css",
            "/static/icon.png",
            "/static/icon.ico",
            "/static/js/api.js",
            "/static/js/player.js",
            "/static/js/dictionary.js",
            "/static/js/card_editor.js",
            "/static/js/game.js",
            "/static/js/library.js",
            "/static/js/editor.js",
            "/static/js/flashcards.js",
            "/static/js/playlists.js",
            "/static/js/app.js",
        ):
            resp = client.get(asset)
            assert resp.status_code == 200, f"Missing static asset: {asset}"


def test_all_js_element_ids_exist_in_html():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    # Also include IDs dynamically created inside JS templates
    js_all = "\n".join(p.read_text(encoding="utf-8") for p in sorted((STATIC / "js").glob("*.js")))
    defined_ids = set(re.findall(r'\bid=["\']([^"\']+)["\']', html))
    defined_ids |= set(re.findall(r'\bid=["\']([^"\']+)["\']', js_all))
    defined_ids |= set(re.findall(r'\.id\s*=\s*["\']([^"\']+)["\']', js_all))

    referenced_ids = set(re.findall(r'getElementById\(["\']([^"\']+)["\']\)', js_all))
    missing = sorted(referenced_ids - defined_ids)
    assert missing == [], f"JS references DOM IDs not present in HTML/templates: {missing}"


def test_word_pools_have_no_duplicates():
    for lang, words in dictation_engine.WORD_POOLS.items():
        norms = [dictation_engine.normalize(w) for w in words]
        assert len(norms) == len(set(norms)), f"Duplicate entries found in WORD_POOLS['{lang}']"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node not installed")
def test_js_and_python_normalize_parity():
    vectors = [
        ("don't", "dont"),
        ("Dont", "dont"),
        ("DON'T", "dont"),
        ("dont", "dont"),
        ("Hello,", "hello"),
        ("", ""),
        ("!!!", ""),
        ("rock'n'roll", "rocknroll"),
        ("1990s", "1990s"),
        ("corazón", "corazon"),
        ("şarkı", "sarki"),
        ("İstanbul", "istanbul"),
        ("straße", "strasse"),
    ]
    api_js = (STATIC / "js" / "api.js").as_uri()
    script = (
        f"import {{ normalize }} from '{api_js}';\n"
        f"const inputs = {json.dumps([v[0] for v in vectors])};\n"
        "console.log(JSON.stringify(inputs.map(s => normalize(s, true))));\n"
    )
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        check=True,
    )
    js_results = json.loads(proc.stdout.strip())
    for (raw, expected), js_val in zip(vectors, js_results):
        py_val = dictation_engine.normalize(raw, strip_accents=True)
        assert py_val == expected, f"Python mismatch for {raw!r}: {py_val!r} != {expected!r}"
        assert js_val == py_val, f"JS/Python parity mismatch for {raw!r}: js={js_val!r} py={py_val!r}"
