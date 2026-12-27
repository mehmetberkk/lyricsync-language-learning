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
            "/static/js/pronunciation.js",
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


@pytest.mark.skipif(shutil.which("node") is None, reason="Node not installed")
def test_all_js_modules_have_valid_syntax():
    for js_file in sorted((STATIC / "js").glob("*.js")):
        proc = subprocess.run(
            ["node", "--check", str(js_file)],
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, f"Syntax error in {js_file.name}: {proc.stderr}"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node not installed")
def test_flashcards_review_and_list_keyboard_shortcuts():
    flashcards_js = (STATIC / "js" / "flashcards.js").as_uri()
    script = f"""
import assert from 'node:assert/strict';

const listeners = new Map();
function makeClassList(initial = []) {{
  const set = new Set(initial);
  return {{
    add: (...cls) => cls.forEach((c) => set.add(c)),
    remove: (...cls) => cls.forEach((c) => set.delete(c)),
    toggle: (c, force) => (force === undefined ? (set.has(c) ? set.delete(c) : set.add(c)) : force ? set.add(c) : set.delete(c)),
    contains: (c) => set.has(c),
  }};
}}
function makeEl(id, {{ tagName = 'DIV', classes = [] }} = {{}}) {{
  const el = {{
    id,
    tagName,
    className: '',
    value: '',
    textContent: '',
    innerHTML: '',
    disabled: false,
    dataset: {{}},
    classList: makeClassList(classes),
    addEventListener: () => {{}},
    querySelectorAll: () => [],
    querySelector: () => null,
    appendChild: () => {{}},
    remove: () => {{}},
    setAttribute: () => {{}},
    hasAttribute: () => false,
    scrollIntoView: () => {{}},
    focus: () => {{ globalThis.document.activeElement = el; }},
    blur: () => {{ globalThis.document.activeElement = null; }},
  }};
  return el;
}}

const elements = new Map([
  ['view-flashcards', makeEl('view-flashcards', {{ classes: ['active'] }})],
  ['card-editor-modal', makeEl('card-editor-modal', {{ classes: ['hidden'] }})],
  ['settings-modal', makeEl('settings-modal', {{ classes: ['hidden'] }})],
  ['summary-modal', makeEl('summary-modal', {{ classes: ['hidden'] }})],
  ['word-popover', makeEl('word-popover', {{ classes: ['hidden'] }})],
  ['deck-cards-view', makeEl('deck-cards-view')],
  ['deck-review-view', makeEl('deck-review-view', {{ classes: ['hidden'] }})],
  ['deck-quiz-view', makeEl('deck-quiz-view', {{ classes: ['hidden'] }})],
  ['deck-cards-list', makeEl('deck-cards-list')],
  ['deck-list', makeEl('deck-list')],
  ['active-deck-title', makeEl('active-deck-title')],
  ['active-deck-meta', makeEl('active-deck-meta')],
  ['card-word-input', makeEl('card-word-input', {{ tagName: 'INPUT' }})],
  ['cards-shortcuts-bar', makeEl('cards-shortcuts-bar')],
  ['btn-start-quiz', makeEl('btn-start-quiz', {{ tagName: 'BUTTON' }})],
  ['btn-start-review', makeEl('btn-start-review', {{ tagName: 'BUTTON' }})],
  ['btn-back-to-cards', makeEl('btn-back-to-cards', {{ tagName: 'BUTTON' }})],
  ['btn-rename-deck', makeEl('btn-rename-deck', {{ tagName: 'BUTTON' }})],
  ['btn-delete-deck', makeEl('btn-delete-deck', {{ tagName: 'BUTTON' }})],
  ['add-card-form', makeEl('add-card-form', {{ tagName: 'FORM' }})],
]);

globalThis.document = {{
  activeElement: null,
  body: makeEl('body', {{ tagName: 'BODY' }}),
  getElementById: (id) => elements.get(id) || null,
  querySelectorAll: () => [],
  createElement: (tag) => makeEl('', {{ tagName: tag.toUpperCase() }}),
  addEventListener: (type, fn) => {{
    if (!listeners.has(type)) listeners.set(type, []);
    listeners.get(type).push(fn);
  }},
}};
globalThis.HTMLElement = class HTMLElement {{}};
const spoken = [];
globalThis.SpeechSynthesisUtterance = class {{
  constructor(text) {{ this.text = text; }}
}};
globalThis.URL.createObjectURL = () => 'blob:mock-audio';
globalThis.URL.revokeObjectURL = () => {{}};
globalThis.Audio = class {{
  constructor(src) {{ this.src = src; }}
  play() {{ return Promise.resolve(); }}
  pause() {{}}
}};
globalThis.window = {{
  setTimeout: () => 0,
  clearTimeout: () => {{}},
  speechSynthesis: {{
    cancel: () => {{}},
    getVoices: () => [
      {{ name: 'Microsoft Tolga - Turkish (Turkey)', lang: 'tr-TR' }},
      {{ name: 'Microsoft David - English (United States)', lang: 'en-US' }},
    ],
    speak: (u) => spoken.push('BAD_SAPI:' + u.text),
  }},
}};

const fetchCalls = [];
function jsonRes(payload) {{
  return {{
    ok: true,
    status: 200,
    headers: {{ get: () => 'application/json' }},
    json: async () => payload,
    text: async () => JSON.stringify(payload),
  }};
}}
globalThis.fetch = async (url, opts = {{}}) => {{
  fetchCalls.push({{ url, method: opts.method || 'GET', body: opts.body ? JSON.parse(opts.body) : null }});
  if (url.startsWith('/api/pronounce')) {{
    const u = new URL('http://localhost' + url);
    spoken.push(u.searchParams.get('text'));
    return {{
      ok: true,
      status: 200,
      headers: {{ get: () => 'audio/mpeg' }},
      blob: async () => ({{ size: 1024 }}),
    }};
  }}
  if (url === '/api/decks') {{
    return jsonRes([
      {{ id: 1, name: 'Deck A', kind: 'manual', card_count: 2, due_count: 2 }},
      {{ id: 2, name: 'Deck B', kind: 'manual', card_count: 1, due_count: 1 }},
    ]);
  }}
  if (url === '/api/decks/1/review') {{
    return jsonRes([
      {{ id: 10, word: 'ephemeral', meaning: 'gecici', sentence: 'ephemeral light', box: 0, examples: [] }},
      {{ id: 11, word: 'resilient', meaning: 'dayanikli', sentence: 'stay resilient', box: 1, examples: [] }},
    ]);
  }}
  if (url.endsWith('/cards')) {{
    return jsonRes([
      {{ id: 10, word: 'ephemeral', meaning: 'gecici', sentence: 'ephemeral light', box: 0, examples: [] }},
      {{ id: 11, word: 'resilient', meaning: 'dayanikli', sentence: 'stay resilient', box: 1, examples: [] }},
    ]);
  }}
  if (url.includes('/rate')) {{
    await new Promise((r) => setTimeout(r, 10));
    return jsonRes({{ ok: true }});
  }}
  return jsonRes({{}});
}};

const {{ FlashcardsView }} = await import('{flashcards_js}');
const openedCards = [];
const fc = new FlashcardsView({{ onOpenCardEditor: (c) => openedCards.push(c.id) }});
fc.decks = [
  {{ id: 1, name: 'Deck A', kind: 'manual', card_count: 2, due_count: 2 }},
  {{ id: 2, name: 'Deck B', kind: 'manual', card_count: 1, due_count: 1 }},
];
fc.activeDeckId = 1;
fc.cards = [
  {{ id: 10, word: 'ephemeral', meaning: 'gecici', box: 0 }},
  {{ id: 11, word: 'resilient', meaning: 'dayanikli', box: 1 }},
];

function fireKey(key, extra = {{}}) {{
  let prevented = false;
  const ev = {{
    key,
    code: extra.code || (key === ' ' ? 'Space' : key),
    ctrlKey: Boolean(extra.ctrlKey),
    metaKey: Boolean(extra.metaKey),
    altKey: Boolean(extra.altKey),
    shiftKey: Boolean(extra.shiftKey),
    target: extra.target || globalThis.document.body,
    preventDefault: () => {{ prevented = true; }},
  }};
  for (const fn of listeners.get('keydown') || []) fn(ev);
  return prevented;
}}

// 1. Card list shortcuts: ArrowDown, Enter, D, N, Esc, ArrowRight/ArrowLeft (deck switch), R
assert.equal(fireKey('ArrowDown'), true);
assert.equal(fc.selectedCardIdx, 0);
assert.equal(fireKey('d'), true);
await new Promise((r) => setTimeout(r, 10));
assert.deepEqual(spoken, ['ephemeral']);
assert.equal(fireKey('Enter'), true);
assert.deepEqual(openedCards, [10]);
assert.equal(fireKey('n'), true);
assert.equal(globalThis.document.activeElement, elements.get('card-word-input'));
globalThis.document.activeElement = null;
assert.equal(fireKey('Escape'), true);
assert.equal(fc.selectedCardIdx, -1);
assert.equal(fireKey('ArrowRight'), true);
await new Promise((r) => setTimeout(r, 10));
assert.equal(fc.activeDeckId, 2);
assert.equal(fireKey('ArrowLeft'), true);
await new Promise((r) => setTimeout(r, 10));
assert.equal(fc.activeDeckId, 1);

// 2. Review mode shortcuts: R starts review
assert.equal(fireKey('r'), true);
await new Promise((r) => setTimeout(r, 15));
assert.equal(fc.inReviewMode, true);
assert.equal(fc.reviewQueue.length, 2);
assert.equal(fc.reviewRevealed, false);

// Pressing 1/ArrowLeft BEFORE revealing must NOT rate
fireKey('1');
fireKey('ArrowLeft');
assert.equal(fetchCalls.filter((c) => c.url.includes('/rate')).length, 0);

// Tab postpones first card to end of queue
assert.equal(fireKey('Tab'), true);
assert.equal(fc.reviewQueue[0].id, 11);
assert.equal(fc.reviewQueue[1].id, 10);

// D pronounces current review card via /api/pronounce (never robotic SAPI5)
assert.equal(fireKey('d'), true);
await new Promise((r) => setTimeout(r, 10));
assert.equal(spoken[spoken.length - 1], 'resilient');
assert.equal(spoken.some((s) => String(s).startsWith('BAD_SAPI:')), false);

// E opens card editor for current review card
assert.equal(fireKey('e'), true);
assert.equal(openedCards[openedCards.length - 1], 11);

// Modal open blocks review shortcuts
elements.get('card-editor-modal').classList.remove('hidden');
assert.equal(fireKey(' ', {{ code: 'Space' }}), false);
assert.equal(fc.reviewRevealed, false);
elements.get('card-editor-modal').classList.add('hidden');

// Live edited card sync updates review card in place
fc.syncEditedCard({{ id: 11, meaning: 'direncli' }});
assert.equal(fc.reviewQueue[0].meaning, 'direncli');

// Enter reveals, Space flips back, Space reveals again
assert.equal(fireKey('Enter'), true);
assert.equal(fc.reviewRevealed, true);
assert.equal(fireKey(' ', {{ code: 'Space' }}), true);
assert.equal(fc.reviewRevealed, false);
assert.equal(fireKey(' ', {{ code: 'Space' }}), true);
assert.equal(fc.reviewRevealed, true);

// Rapid double ArrowRight must only rate ONCE (in-flight guard)
assert.equal(fireKey('ArrowRight'), true);
assert.equal(fireKey('ArrowRight'), false);
await new Promise((r) => setTimeout(r, 30));
let rateCalls = fetchCalls.filter((c) => c.url.includes('/rate'));
assert.equal(rateCalls.length, 1);
assert.equal(rateCalls[0].url, '/api/cards/11/rate');
assert.equal(rateCalls[0].body.rating, 'good');
assert.equal(fc.reviewIndex, 1);
assert.equal(fc.reviewRevealed, false);

// Reveal second card and rate with Numpad1 ('again')
assert.equal(fireKey('Enter'), true);
assert.equal(fireKey('End', {{ code: 'Numpad1' }}), true);
await new Promise((r) => setTimeout(r, 30));
rateCalls = fetchCalls.filter((c) => c.url.includes('/rate'));
assert.equal(rateCalls.length, 2);
assert.equal(rateCalls[1].url, '/api/cards/10/rate');
assert.equal(rateCalls[1].body.rating, 'again');
assert.equal(fc.reviewIndex, 2);

// Enter on completed review screen returns to card list
assert.equal(fireKey('Enter'), true);
assert.equal(fc.inReviewMode, false);

// 3. Quiz mode shortcuts: choice 1-4, H hint, Alt+H inside input, Esc exit
fc.inQuizMode = true;
fc.quiz.allCards = [{{ id: 10, word: 'ephemeral', meaning: 'gecici', display_meaning: 'gecici', box: 0, choices: ['gecici', 'kalici', 'hizli', 'yavas'] }}];
fc.quiz.queue = [...fc.quiz.allCards];
fc.quiz.mode = 'choice';
fc.quiz.index = 0;
fc.quiz.answered = false;
fc.quiz.hintLevel = 0;

assert.equal(fireKey('h'), true);
assert.equal(fc.quiz.hintLevel, 1);
assert.equal(fireKey('h', {{ altKey: true, target: elements.get('card-word-input') }}), true);
assert.equal(fc.quiz.hintLevel, 2);
assert.equal(fireKey('1'), true);
assert.equal(fc.quiz.answered, true);
assert.equal(fc.quiz.correctCount, 1);
assert.equal(fireKey('Escape'), true);
assert.equal(fc.inQuizMode, false);

console.log('SHORTCUTS_OK');
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"Shortcut test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "SHORTCUTS_OK" in proc.stdout


@pytest.mark.skipif(shutil.which("node") is None, reason="Node not installed")
def test_game_engine_keyboard_typing_resists_slider_hidden_input_and_direct_input():
    game_js = (STATIC / "js" / "game.js").as_uri()
    script = f"""
import assert from 'node:assert/strict';

const winListeners = new Map();
const docListeners = new Map();
function makeClassList(initial = []) {{
  const set = new Set(initial);
  return {{
    add: (...cls) => cls.forEach((c) => set.add(c)),
    remove: (...cls) => cls.forEach((c) => set.delete(c)),
    toggle: (c, force) => (force === undefined ? (set.has(c) ? set.delete(c) : set.add(c)) : force ? set.add(c) : set.delete(c)),
    contains: (c) => set.has(c),
  }};
}}
function makeEl(id, {{ tagName = 'DIV', type = '', classes = [], parentPanel = null }} = {{}}) {{
  const elListeners = new Map();
  const el = {{
    id,
    tagName,
    type,
    value: '',
    textContent: '',
    innerHTML: '',
    disabled: false,
    dataset: {{}},
    style: {{}},
    classList: makeClassList(classes),
    addEventListener: (t, fn) => {{
      if (!elListeners.has(t)) elListeners.set(t, []);
      elListeners.get(t).push(fn);
    }},
    dispatch: (t, ev = {{}}) => {{
      for (const fn of elListeners.get(t) || []) fn(ev);
    }},
    querySelectorAll: () => [],
    querySelector: () => null,
    closest: (sel) => (sel === '.view-panel' ? parentPanel : null),
    appendChild: () => {{}},
    replaceWith: () => {{}},
    remove: () => {{}},
    focus: () => {{ globalThis.document.activeElement = el; }},
    blur: () => {{ if (globalThis.document.activeElement === el) globalThis.document.activeElement = globalThis.document.body; }},
  }};
  return el;
}}

const playPanel = makeEl('view-play', {{ classes: ['view-panel', 'active'] }});
const discoverPanel = makeEl('view-discover', {{ classes: ['view-panel'] }});
const slider = makeEl('media-seek-slider', {{ tagName: 'INPUT', type: 'range', parentPanel: playPanel }});
const hiddenSearch = makeEl('yt-search-input', {{ tagName: 'INPUT', type: 'text', parentPanel: discoverPanel }});
const directInput = makeEl('write-direct-input', {{ tagName: 'INPUT', type: 'text', parentPanel: playPanel }});
const lyricsStage = makeEl('lyrics-stage', {{ parentPanel: playPanel }});

const elements = new Map([
  ['view-play', playPanel],
  ['view-discover', discoverPanel],
  ['media-seek-slider', slider],
  ['yt-search-input', hiddenSearch],
  ['write-direct-input', directInput],
  ['lyrics-stage', lyricsStage],
  ['settings-modal', makeEl('settings-modal', {{ classes: ['hidden'] }})],
  ['summary-modal', makeEl('summary-modal', {{ classes: ['hidden'] }})],
  ['card-editor-modal', makeEl('card-editor-modal', {{ classes: ['hidden'] }})],
  ['hud-score', makeEl('hud-score')],
  ['hud-combo', makeEl('hud-combo')],
  ['hud-progress', makeEl('hud-progress')],
  ['hud-mistakes', makeEl('hud-mistakes')],
  ['hud-accuracy', makeEl('hud-accuracy')],
  ['arcade-life-wrap', makeEl('arcade-life-wrap', {{ classes: ['hidden'] }})],
  ['choice-panel', makeEl('choice-panel', {{ classes: ['hidden'] }})],
  ['choice-options-grid', makeEl('choice-options-grid')],
  ['write-helper-card', makeEl('write-helper-card')],
  ['lyrics-waiting-pill', makeEl('lyrics-waiting-pill', {{ classes: ['hidden'] }})],
]);

globalThis.document = {{
  activeElement: null,
  body: makeEl('body', {{ tagName: 'BODY' }}),
  getElementById: (id) => elements.get(id) || null,
  querySelector: () => null,
  querySelectorAll: () => [],
  createElement: (tag) => makeEl('', {{ tagName: tag.toUpperCase() }}),
  addEventListener: (type, fn) => {{
    if (!docListeners.has(type)) docListeners.set(type, []);
    docListeners.get(type).push(fn);
  }},
}};
globalThis.window = {{
  setInterval: () => 0,
  setTimeout: () => 0,
  clearTimeout: () => {{}},
  focus: () => {{}},
  localStorage: {{ getItem: () => null, setItem: () => {{}}, removeItem: () => {{}} }},
  addEventListener: (type, fn) => {{
    if (!winListeners.has(type)) winListeners.set(type, []);
    winListeners.get(type).push(fn);
  }},
}};
globalThis.performance = {{ now: () => 1000 }};

const {{ GameEngine }} = await import('{game_js}');
let currentSettings = {{ mode: 'write', difficulty: 'beginner', game_style: 'relaxed', strict_accents: 'false' }};
const game = new GameEngine({{
  player: {{ isPlaying: true, source: 'youtube', getPositionMs: () => 0, getDurationMs: () => 10000, play: async () => ({{ status: 'ok' }}), pause: async () => ({{ status: 'ok' }}) }},
  popover: {{ isOpen: () => false, hide: () => {{}} }},
  getSettings: () => currentSettings,
}});
game.lines = [{{ start_ms: 0, end_ms: 5000, text: 'hello world' }}];
game.prepared = [{{
  skipped: false,
  words: [
    {{ text: 'hello', norm: 'hello', masked: true, options: ['hello', 'world', 'night', 'light'], typed: '', solved: false, skippedWord: false, eliminated: new Set() }},
    {{ text: 'world', norm: 'world', masked: false, options: [], typed: '', solved: true, skippedWord: false, eliminated: new Set() }},
  ],
}}];
game.totalGaps = 1;
game.activeLineIdx = 0;
game.activeBlank = {{ lineIdx: 0, wordIdx: 0 }};

function fireWinKey(key, target = globalThis.document.body, extra = {{}}) {{
  let prevented = false;
  const ev = {{
    key,
    code: extra.code || key,
    ctrlKey: false,
    metaKey: false,
    altKey: false,
    isComposing: false,
    target,
    preventDefault: () => {{ prevented = true; }},
  }};
  for (const fn of winListeners.get('keydown') || []) fn(ev);
  return prevented;
}}

// 1) Range slider focused must NOT block typing 'h'
assert.equal(fireWinKey('h', slider), true);
assert.equal(game.prepared[0].words[0].typed, 'h');

// 2) Hidden input on inactive Discover view must NOT block typing 'e'
assert.equal(fireWinKey('e', hiddenSearch), true);
assert.equal(game.prepared[0].words[0].typed, 'he');

// 3) Direct input focused accepts keydown 'l' and IME input 'lo' without blocking
assert.equal(fireWinKey('l', directInput), true);
assert.equal(game.prepared[0].words[0].typed, 'hel');
directInput.value = 'lo';
directInput.dispatch('input');
assert.equal(directInput.value, '');
assert.equal(game.prepared[0].words[0].solved, true);
assert.equal(game.hits, 1);

console.log('GAME_TYPING_OK');
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"Game keyboard test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "GAME_TYPING_OK" in proc.stdout
