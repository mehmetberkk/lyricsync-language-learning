/**
 * Inline Word Dictionary & Translation Popover with audio pronunciation and one-click flashcard save.
 */

import { apiFetch, cleanWord, escapeHtml, showToast } from "./api.js";

export class WordPopover {
  constructor({ getContext, onCardSaved }) {
    this.getContext = getContext;
    this.onCardSaved = onCardSaved;
    this.el = document.getElementById("word-popover");
    this.currentWord = "";
    this.currentSentence = "";
    this.currentAudioUrl = "";
    this.currentImageUrl = "";
    this.currentLang = "en";
    this._bindEvents();
  }

  _bindEvents() {
    document.getElementById("pop-close-btn")?.addEventListener("click", () => this.hide());
    document.getElementById("pop-audio-btn")?.addEventListener("click", () => this.speak());
    document.getElementById("pop-save-card-btn")?.addEventListener("click", () => this.saveCard());

    document.addEventListener("click", (ev) => {
      if (!this.el || this.el.classList.contains("hidden")) return;
      if (this.el.contains(ev.target)) return;
      if (ev.target.closest(".lyric-word")) return;
      this.hide();
    });

    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && this.el && !this.el.classList.contains("hidden")) {
        this.hide();
      }
    });
  }

  async open({ word, sentence, anchorEl, sourceLang = "en" }) {
    const cleaned = cleanWord(word);
    if (!cleaned || !this.el) return;

    this.currentWord = cleaned;
    this.currentSentence = sentence || "";
    this.currentAudioUrl = "";
    this.currentImageUrl = "";
    this.currentLang = sourceLang || "en";

    document.getElementById("pop-word").textContent = cleaned;
    document.getElementById("pop-phonetic").textContent = "Yükleniyor...";
    const transEl = document.getElementById("pop-translation");
    transEl.classList.add("hidden");
    transEl.textContent = "";
    const imgEl = document.getElementById("pop-image");
    if (imgEl) {
      imgEl.classList.add("hidden");
      imgEl.src = "";
    }
    const defsEl = document.getElementById("pop-defs");
    defsEl.innerHTML = "";
    const meaningInput = document.getElementById("pop-meaning-input");
    meaningInput.value = "";

    this._positionNear(anchorEl);
    this.el.classList.remove("hidden");

    // Fetch preview image in parallel (non-blocking)
    apiFetch(`/api/enrichment/images?q=${encodeURIComponent(cleaned)}&limit=2`)
      .then((imgData) => {
        if (this.currentWord !== cleaned) return;
        const firstUrl = imgData?.images?.[0]?.url || "";
        if (firstUrl && imgEl) {
          this.currentImageUrl = firstUrl;
          imgEl.src = firstUrl;
          imgEl.alt = cleaned;
          imgEl.classList.remove("hidden");
        }
      })
      .catch(() => {});

    try {
      const qs = new URLSearchParams({ word: cleaned, source_lang: this.currentLang });
      const data = await apiFetch(`/api/dictionary?${qs.toString()}`);
      if (this.currentWord !== cleaned) return;

      if (data.status === "offline") {
        document.getElementById("pop-phonetic").textContent = "Çevrimdışı";
        defsEl.innerHTML = `<li>${escapeHtml(data.message || "Sözlük bilgisi alınamadı.")}</li>`;
        return;
      }

      document.getElementById("pop-phonetic").textContent = data.phonetic || "";
      this.currentAudioUrl = data.audio_url || "";

      if (data.translation) {
        transEl.textContent = data.translation;
        transEl.classList.remove("hidden");
        meaningInput.value = data.translation;
      }

      const defs = data.definitions || [];
      if (defs.length) {
        defsEl.innerHTML = defs
          .map(
            (d) =>
              `<li><strong>${escapeHtml(d.part_of_speech || "")}</strong> ${escapeHtml(d.definition)}${
                d.example ? `<br><em>"${escapeHtml(d.example)}"</em>` : ""
              }</li>`
          )
          .join("");
        if (!meaningInput.value) {
          meaningInput.value = defs[0].definition.slice(0, 120);
        }
      } else if (!data.translation) {
        defsEl.innerHTML = "<li>Tanım bulunamadı. Anlamı elle yazıp karta kaydedebilirsiniz.</li>";
      }
    } catch (_err) {
      document.getElementById("pop-phonetic").textContent = "";
      defsEl.innerHTML = "<li>Sözlük şu an kullanılamıyor.</li>";
    }
  }

  _positionNear(anchorEl) {
    const popW = 340;
    const popH = 320;
    let left = window.innerWidth / 2 - popW / 2;
    let top = window.innerHeight / 2 - popH / 2;
    if (anchorEl && typeof anchorEl.getBoundingClientRect === "function") {
      const rect = anchorEl.getBoundingClientRect();
      left = Math.min(window.innerWidth - popW - 14, Math.max(14, rect.left));
      top = rect.bottom + 10;
      if (top + popH > window.innerHeight - 14) {
        top = Math.max(14, rect.top - popH - 10);
      }
    }
    this.el.style.left = `${Math.round(left)}px`;
    this.el.style.top = `${Math.round(top)}px`;
  }

  hide() {
    if (this.el) this.el.classList.add("hidden");
  }

  speak() {
    if (this.currentAudioUrl) {
      const audio = new Audio(this.currentAudioUrl);
      audio.play().catch(() => this._speakTTS());
      return;
    }
    this._speakTTS();
  }

  _speakTTS() {
    if (!("speechSynthesis" in window) || !this.currentWord) return;
    window.speechSynthesis.cancel();
    const utt = new SpeechSynthesisUtterance(this.currentWord);
    const langMap = {
      en: "en-US",
      es: "es-ES",
      fr: "fr-FR",
      de: "de-DE",
      it: "it-IT",
      pt: "pt-BR",
      tr: "tr-TR",
      ja: "ja-JP",
      ko: "ko-KR",
      nl: "nl-NL",
    };
    utt.lang = langMap[this.currentLang] || "en-US";
    window.speechSynthesis.speak(utt);
  }

  async saveCard() {
    const ctx = this.getContext();
    const meaning = document.getElementById("pop-meaning-input")?.value.trim() || "";
    try {
      const res = await apiFetch("/api/cards/capture", {
        method: "POST",
        body: {
          artist: ctx.artist || "Bilinmeyen Sanatçı",
          title: ctx.title || "Bilinmeyen Şarkı",
          word: this.currentWord,
          sentence: this.currentSentence,
          meaning,
          image_url: this.currentImageUrl || "",
          spotify_track_id: ctx.spotifyTrackId || "",
          spotify_playlist_id: ctx.spotifyPlaylistId || null,
          auto_enrich: true,
        },
      });
      const syncedNames = (res.synced_playlists || []).map((p) => p.playlist_name);
      const syncNote = syncedNames.length ? ` · Spotify listelerinle senkronlandı: ${syncedNames.join(", ")}` : "";
      const baseNote = res.created_deck
        ? `Yeni deste "${res.deck.name}" oluşturuldu ve kart eklendi`
        : `"${this.currentWord}" desteye eklendi`;
      showToast(`${baseNote}${syncNote}`, "success", 3800);
      this.hide();
      if (this.onCardSaved) this.onCardSaved(res);
    } catch (err) {
      showToast(err.message || "Kart kaydedilemedi.", err.status === 409 ? "info" : "error");
    }
  }
}
