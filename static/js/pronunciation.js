/**
 * Studio-quality pronunciation playback module.
 *
 * Uses backend `/api/pronounce` (Cambridge human US/UK recordings -> FreeDict human MP3 ->
 * Google Neural TTS, cached persistently in `data/tts_cache/`).
 *
 * Strict quality rule: NEVER fall back to low-quality Windows SAPI5 / wrong-language voices
 * (e.g. Turkish Microsoft Tolga or robotic David/Zira reading English).
 */

import { showToast } from "./api.js";

let activeAudio = null;
let activeObjectUrl = null;
let playSeq = 0;

// Session-level Blob cache so repeated listens in SRS / Quiz replay instantaneously
const sessionBlobCache = new Map();
const MAX_SESSION_CACHE = 100;

const HIGH_QUALITY_VOICE_RE =
  /\b(Natural|Neural|Google US English|Google UK English|Google español|Google français|Google Deutsch|Google italiano|Google português|Google 日本語|Google 한국의|Google Nederlands|Samantha|Alex|Daniel|Moira|Karen|Tessa|Serena|Allison|Ava|Andrew|Aria|Jenny|Guy|Sonia|Ryan|Emma|Brian)\b/i;

const LANG_PREFIX_MAP = {
  en: "en",
  es: "es",
  fr: "fr",
  de: "de",
  it: "it",
  pt: "pt",
  tr: "tr",
  ja: "ja",
  ko: "ko",
  nl: "nl",
};

export function stopPronunciation() {
  playSeq += 1;
  if (activeAudio) {
    try {
      activeAudio.pause();
      activeAudio.src = "";
    } catch (_e) {}
    activeAudio = null;
  }
  if (activeObjectUrl && typeof URL !== "undefined" && typeof URL.revokeObjectURL === "function") {
    try {
      URL.revokeObjectURL(activeObjectUrl);
    } catch (_e) {}
    activeObjectUrl = null;
  }
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    try {
      window.speechSynthesis.cancel();
    } catch (_e) {}
  }
}

function _playBlob(blob, seq) {
  return new Promise((resolve, reject) => {
    if (seq !== playSeq || typeof Audio === "undefined" || typeof URL === "undefined") {
      resolve(false);
      return;
    }
    const objUrl = URL.createObjectURL(blob);
    activeObjectUrl = objUrl;
    const audio = new Audio(objUrl);
    activeAudio = audio;
    audio.onended = () => {
      if (activeAudio === audio) {
        activeAudio = null;
      }
      if (activeObjectUrl === objUrl) {
        URL.revokeObjectURL(objUrl);
        activeObjectUrl = null;
      }
      resolve(true);
    };
    audio.onerror = () => {
      if (activeAudio === audio) activeAudio = null;
      if (activeObjectUrl === objUrl) {
        URL.revokeObjectURL(objUrl);
        activeObjectUrl = null;
      }
      reject(new Error("Audio decode/playback failed"));
    };
    const p = audio.play();
    if (p && typeof p.catch === "function") {
      p.catch((err) => reject(err));
    }
  });
}

function _playUrl(url, seq) {
  return new Promise((resolve, reject) => {
    if (!url || seq !== playSeq || typeof Audio === "undefined") {
      resolve(false);
      return;
    }
    const audio = new Audio(url);
    activeAudio = audio;
    audio.onended = () => {
      if (activeAudio === audio) activeAudio = null;
      resolve(true);
    };
    audio.onerror = () => {
      if (activeAudio === audio) activeAudio = null;
      reject(new Error("External audio playback failed"));
    };
    const p = audio.play();
    if (p && typeof p.catch === "function") {
      p.catch((err) => reject(err));
    }
  });
}

function _pickHighQualitySystemVoice(langCode, accent) {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return null;
  const voices = window.speechSynthesis.getVoices?.() || [];
  if (!voices.length) return null;

  const prefix = LANG_PREFIX_MAP[langCode] || langCode || "en";
  const preferredLocale = langCode === "en" ? (accent === "uk" ? "en-gb" : "en-us") : prefix;

  const matchingHQ = voices.filter((v) => {
    const vLang = String(v.lang || "").toLowerCase();
    const vName = String(v.name || "");
    if (!vLang.startsWith(prefix)) return false;
    return HIGH_QUALITY_VOICE_RE.test(vName);
  });
  if (!matchingHQ.length) return null;

  const exactLocale = matchingHQ.find((v) => String(v.lang || "").toLowerCase().startsWith(preferredLocale));
  return exactLocale || matchingHQ[0];
}

function _tryHighQualityBrowserSpeech(text, langCode, accent) {
  const voice = _pickHighQualitySystemVoice(langCode, accent);
  if (!voice || typeof SpeechSynthesisUtterance === "undefined") return false;
  try {
    window.speechSynthesis.cancel();
    const utt = new SpeechSynthesisUtterance(text);
    utt.voice = voice;
    utt.lang = voice.lang;
    utt.rate = 0.96;
    window.speechSynthesis.speak(utt);
    return true;
  } catch (_e) {
    return false;
  }
}

export async function speakText(
  text,
  { lang = "en", accent = "us", fallbackAudioUrl = "", silentError = false } = {}
) {
  const cleaned = String(text || "").trim();
  if (!cleaned) return false;

  stopPronunciation();
  const seq = playSeq;
  const langCode = String(lang || "en").toLowerCase().trim().slice(0, 2) || "en";
  const accentCode = String(accent || "us").toLowerCase().trim() === "uk" ? "uk" : "us";
  const cacheKey = `${langCode}:${accentCode}:${cleaned.toLowerCase()}`;

  // 1. Instant replay from session memory cache
  if (sessionBlobCache.has(cacheKey)) {
    try {
      await _playBlob(sessionBlobCache.get(cacheKey), seq);
      return true;
    } catch (_e) {
      sessionBlobCache.delete(cacheKey);
    }
  }

  // 2. Fetch studio-quality MP3 from local backend (/api/pronounce)
  try {
    const qs = new URLSearchParams({ text: cleaned, lang: langCode, accent: accentCode });
    const resp = await fetch(`/api/pronounce?${qs.toString()}`);
    if (seq !== playSeq) return false;

    const ct = resp.headers?.get?.("content-type") || "";
    if (resp.ok && typeof resp.blob === "function" && (!ct || ct.includes("audio"))) {
      const blob = await resp.blob();
      if (seq !== playSeq) return false;
      if (blob && blob.size >= 512) {
        if (sessionBlobCache.size >= MAX_SESSION_CACHE) {
          const oldestKey = sessionBlobCache.keys().next().value;
          sessionBlobCache.delete(oldestKey);
        }
        sessionBlobCache.set(cacheKey, blob);
        await _playBlob(blob, seq);
        return true;
      }
    }
  } catch (_e) {
    // Fall through to verified fallbacks only
  }

  if (seq !== playSeq) return false;

  // 3. Direct human recording URL from dictionary lookup (if available)
  if (fallbackAudioUrl) {
    try {
      await _playUrl(fallbackAudioUrl, seq);
      return true;
    } catch (_e) {}
  }

  if (seq !== playSeq) return false;

  // 4. Only allow browser SpeechSynthesis if a verified Neural/Natural matching-language voice exists
  if (_tryHighQualityBrowserSpeech(cleaned, langCode, accentCode)) {
    return true;
  }

  // 5. Never play robotic or wrong-language Windows SAPI5 voices
  if (!silentError) {
    showToast("Yüksek kaliteli telaffuz için internet bağlantısı gerekiyor.", "info", 3200);
  }
  return false;
}
