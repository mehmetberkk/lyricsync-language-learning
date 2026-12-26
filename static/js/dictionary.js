/**
 * Inline Word Dictionary & Translation Popover with audio pronunciation,
 * viewport-safe positioning, and one-click / Enter / Ctrl+S flashcard save.
 */

import { apiFetch, cleanWord, escapeHtml, showToast } from "./api.js";

export class WordPopover {
  constructor({ getContext, onCardSaved }) {
    this.getContext = getContext;
    this.onCardSaved = onCardSaved;
    this.el = document.getElementById("word-popover");
    this.anchorEl = null;
    this.currentWord = "";
    this.currentSentence = "";
    this.currentAudioUrl = "";
    this.currentImageUrl = "";
    this.currentLang = "en";
    this.saving = false;
    this._bindEvents();
  }

  isOpen() {
    return Boolean(this.el && !this.el.classList.contains("hidden"));
  }

  _bindEvents() {
    document.getElementById("pop-close-btn")?.addEventListener("click", () => this.hide());
    document.getElementById("pop-audio-btn")?.addEventListener("click", () => this.speak());
    document.getElementById("pop-save-card-btn")?.addEventListener("click", () => this.saveCard());

    const imgEl = document.getElementById("pop-image");
    if (imgEl) {
      imgEl.addEventListener("load", () => {
        if (this.isOpen()) this._reposition();
      });
    }

    window.addEventListener("resize", () => {
      if (this.isOpen()) this._reposition();
    });

    document.addEventListener("click", (ev) => {
      if (!this.isOpen()) return;
      if (this.el.contains(ev.target)) return;
      if (ev.target.closest(".lyric-word")) return;
      this.hide();
    });

    document.addEventListener("keydown", (ev) => {
      if (!this.isOpen()) return;

      if (ev.key === "Escape") {
        ev.preventDefault();
        this.hide();
        return;
      }

      // Ctrl+S while popover is open -> save the clicked popover word directly
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "s") {
        ev.preventDefault();
        ev.stopPropagation();
        this.saveCard();
        return;
      }

      // Enter while popover is open -> quick-save clicked word to deck
      // (unless focused specifically on close or audio button)
      if (ev.key === "Enter" && !ev.ctrlKey && !ev.metaKey && !ev.altKey && !ev.shiftKey) {
        const activeId = document.activeElement?.id || "";
        if (activeId === "pop-close-btn" || activeId === "pop-audio-btn") return;
        ev.preventDefault();
        ev.stopPropagation();
        this.saveCard();
      }
    });
  }

  async open({ word, sentence, anchorEl, sourceLang = "en" }) {
    const cleaned = cleanWord(word);
    if (!cleaned || !this.el) return;

    this.anchorEl = anchorEl || null;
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

    this.el.classList.remove("hidden");
    this._reposition();
    window.requestAnimationFrame(() => {
      if (this.isOpen()) this._reposition();
    });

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
          window.requestAnimationFrame(() => {
            if (this.isOpen()) this._reposition();
          });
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
        this._reposition();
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
      window.requestAnimationFrame(() => {
        if (this.isOpen()) this._reposition();
      });
    } catch (_err) {
      document.getElementById("pop-phonetic").textContent = "";
      defsEl.innerHTML = "<li>Sözlük şu an kullanılamıyor.</li>";
      this._reposition();
    }
  }

  _reposition() {
    if (!this.el || this.el.classList.contains("hidden")) return;
    const margin = 14;
    const gap = 10;
    const topSafe = 72; // Stay clear of topbar

    const popRect = this.el.getBoundingClientRect();
    const popW = Math.min(popRect.width || 340, window.innerWidth - margin * 2);
    const maxAllowedH = Math.max(220, window.innerHeight - topSafe - margin);
    const popH = Math.min(popRect.height || 340, maxAllowedH);

    let left = (window.innerWidth - popW) / 2;
    let top = topSafe + Math.max(0, (window.innerHeight - topSafe - margin - popH) / 2);

    const anchor = this.anchorEl && this.anchorEl.isConnected ? this.anchorEl : null;
    if (anchor && typeof anchor.getBoundingClientRect === "function") {
      const rect = anchor.getBoundingClientRect();
      left = Math.min(window.innerWidth - popW - margin, Math.max(margin, rect.left));

      const spaceBelow = window.innerHeight - rect.bottom - margin - gap;
      const spaceAbove = rect.top - topSafe - gap;

      if (popH <= spaceBelow) {
        top = rect.bottom + gap;
      } else if (popH <= spaceAbove) {
        top = rect.top - popH - gap;
      } else if (spaceAbove >= spaceBelow) {
        top = Math.max(topSafe, rect.top - popH - gap);
      } else {
        top = Math.min(window.innerHeight - popH - margin, rect.bottom + gap);
      }
    }

    // Final strict viewport clamp so the Save button is NEVER pushed off-screen
    top = Math.min(window.innerHeight - popH - margin, Math.max(topSafe, top));
    left = Math.min(window.innerWidth - popW - margin, Math.max(margin, left));

    this.el.style.left = `${Math.round(left)}px`;
    this.el.style.top = `${Math.round(top)}px`;
  }

  hide() {
    if (this.el) this.el.classList.add("hidden");
    this.anchorEl = null;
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
    if (this.saving || !this.currentWord) return;
    this.saving = true;
    const saveBtn = document.getElementById("pop-save-card-btn");
    const prevHtml = saveBtn?.innerHTML || 'Detaylı + Resimli Kart Kaydet <span class="kbd">Enter</span>';
    if (saveBtn) {
      saveBtn.disabled = true;
      saveBtn.textContent = "Kaydediliyor...";
    }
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
    } finally {
      this.saving = false;
      if (saveBtn) {
        saveBtn.disabled = false;
        saveBtn.innerHTML = prevHtml;
      }
    }
  }
}
