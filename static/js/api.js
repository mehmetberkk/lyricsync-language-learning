/**
 * Core API client, normalization, formatting, and UI notification helpers.
 *
 * Shared NORMALIZE_VECTORS (identical to tests/test_dictation_engine.py):
 * - "don't", "Dont", "DON'T", "dont" -> "dont"
 * - "Hello," -> "hello"
 * - "", "!!!" -> ""
 * - "rock'n'roll" -> "rocknroll"
 * - "1990s" -> "1990s"
 * - "corazón" -> "corazon" (stripAccents=true)
 * - "şarkı" -> "sarki" (stripAccents=true)
 */

export function normalize(str, stripAccents = true) {
  if (!str) return "";
  let text = String(str)
    .replace(/İ/g, "i")
    .replace(/I/g, "i")
    .replace(/ı/g, "i")
    .replace(/ß/g, "ss")
    .toLowerCase();
  if (stripAccents) {
    text = text.normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
  }
  return text.replace(/[^\p{L}\p{N}]/gu, "");
}

export function cleanWord(word) {
  return String(word || "")
    .trim()
    .replace(/^[.,!?;:"'()[\]{}<>…—–\-♪♫]+|[.,!?;:"'()[\]{}<>…—–\-♪♫]+$/g, "");
}

export function formatTime(ms) {
  const totalSec = Math.max(0, Math.floor((Number(ms) || 0) / 1000));
  const min = Math.floor(totalSec / 60);
  const sec = totalSec % 60;
  return `${min}:${String(sec).padStart(2, "0")}`;
}

export function formatLrcTime(ms) {
  const clamped = Math.max(0, Math.floor(Number(ms) || 0));
  const min = Math.floor(clamped / 60000);
  const sec = Math.floor((clamped % 60000) / 1000);
  const cs = Math.floor((clamped % 1000) / 10);
  return `${String(min).padStart(2, "0")}:${String(sec).padStart(2, "0")}.${String(cs).padStart(2, "0")}`;
}

export function findLineIndex(lines, positionMs) {
  if (!lines || !lines.length) return -1;
  let lo = 0;
  let hi = lines.length - 1;
  let ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (lines[mid].start_ms <= positionMs) {
      ans = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  return ans;
}

export function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

let toastStack = null;
function ensureToastStack() {
  if (!toastStack) {
    toastStack = document.createElement("div");
    toastStack.className = "toast-stack";
    document.body.appendChild(toastStack);
  }
  return toastStack;
}

export function showToast(message, variant = "info", durationMs = 3000) {
  const stack = ensureToastStack();
  const el = document.createElement("div");
  el.className = `toast ${variant}`;
  el.textContent = message;
  stack.appendChild(el);
  window.setTimeout(() => {
    el.remove();
  }, durationMs);
}

export function showStatus(message, variant = "warning") {
  const banner = document.getElementById("status-banner");
  const text = document.getElementById("status-text");
  if (!banner || !text) return;
  text.textContent = message;
  banner.className = `status-banner ${variant}`;
}

export function clearStatus() {
  const banner = document.getElementById("status-banner");
  if (banner) banner.classList.add("hidden");
}

export async function apiFetch(path, options = {}) {
  const opts = { ...options };
  if (opts.body && typeof opts.body === "object" && !(opts.body instanceof FormData)) {
    opts.headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
    opts.body = JSON.stringify(opts.body);
  }
  let res;
  try {
    res = await fetch(path, opts);
  } catch (_err) {
    throw { status: 0, message: "Sunucuya ulaşılamıyor. İnternet veya yerel sunucu bağlantısını kontrol edin." };
  }
  const contentType = res.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await res.json() : await res.text();
  if (!res.ok) {
    const msg = (data && (data.detail || data.message)) || `İstek hatası (${res.status})`;
    throw { status: res.status, message: msg, data };
  }
  return data;
}
