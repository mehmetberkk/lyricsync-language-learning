/**
 * Inline Word Dictionary & Translation Popover with:
 * - Audio pronunciation & dictionary lookup
 * - Candidate image carousel (Left/Right arrows) + instant AI image generation
 * - One-click song-context "AI ile Detaylandır" right inside the popover
 * - Viewport-safe positioning and Enter / Ctrl+S flashcard capture (or update)
 */

import { apiFetch, cleanWord, escapeHtml, showToast } from "./api.js";
import { speakText } from "./pronunciation.js";

export class WordPopover {
  constructor({ getContext, onCardSaved }) {
    this.getContext = getContext;
    this.onCardSaved = onCardSaved;
    this.el = document.getElementById("word-popover");
    this.anchorEl = null;
    this.currentWord = "";
    this.currentSentence = "";
    this.currentAudioUrl = "";
    this.currentLang = "en";

    // Image carousel & AI enrichment state
    this.images = []; // [{ url, title, source }]
    this.imageIdx = 0;
    this.currentDetails = "";
    this.currentExamples = [];
    this.currentImagePrompt = "";
    this.hasEnriched = false;
    this.hasCustomImage = false;
    this.aiGenCount = 0;

    this.saving = false;
    this.enriching = false;
    this.generatingImg = false;
    this.openSeq = 0;

    this._bindEvents();
  }

  isOpen() {
    return Boolean(this.el && !this.el.classList.contains("hidden"));
  }

  _selectedImageUrl() {
    return this.images[this.imageIdx]?.url || "";
  }

  _bindEvents() {
    document.getElementById("pop-close-btn")?.addEventListener("click", () => this.hide());
    document.getElementById("pop-audio-btn")?.addEventListener("click", () => this.speak());
    document.getElementById("pop-save-card-btn")?.addEventListener("click", () => this.saveCard());
    document.getElementById("pop-ai-enrich-btn")?.addEventListener("click", () => this.enrichWithAi());
    document.getElementById("pop-ai-img-btn")?.addEventListener("click", () => this.generateAiImage());
    document.getElementById("pop-img-prev")?.addEventListener("click", () => this.stepImage(-1));
    document.getElementById("pop-img-next")?.addEventListener("click", () => this.stepImage(1));

    const imgEl = document.getElementById("pop-image");
    if (imgEl) {
      imgEl.addEventListener("load", () => {
        if (this.isOpen()) this._reposition();
      });
      imgEl.addEventListener("error", () => {
        const badUrl = this._selectedImageUrl();
        if (!badUrl) return;
        this.images = this.images.filter((i) => i.url !== badUrl);
        this.imageIdx = Math.min(this.imageIdx, Math.max(0, this.images.length - 1));
        this._renderImageStage("Görsel bulunamadı — 'AI Görsel Üret' ile oluşturabilirsin");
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
      // (unless focused specifically on another popover button)
      if (ev.key === "Enter" && !ev.ctrlKey && !ev.metaKey && !ev.altKey && !ev.shiftKey) {
        const activeId = document.activeElement?.id || "";
        if (
          activeId === "pop-close-btn" ||
          activeId === "pop-audio-btn" ||
          activeId === "pop-ai-enrich-btn" ||
          activeId === "pop-ai-img-btn" ||
          activeId === "pop-img-prev" ||
          activeId === "pop-img-next"
        ) {
          return;
        }
        ev.preventDefault();
        ev.stopPropagation();
        this.saveCard();
      }
    });
  }

  async open({ word, sentence, anchorEl, sourceLang = "en" }) {
    const cleaned = cleanWord(word);
    if (!cleaned || !this.el) return;

    const seq = ++this.openSeq;
    this.anchorEl = anchorEl || null;
    this.currentWord = cleaned;
    this.currentSentence = sentence || "";
    this.currentAudioUrl = "";
    this.currentLang = sourceLang || "en";

    this.images = [];
    this.imageIdx = 0;
    this.currentDetails = "";
    this.currentExamples = [];
    this.currentImagePrompt = "";
    this.hasEnriched = false;
    this.hasCustomImage = false;
    this.aiGenCount = 0;

    document.getElementById("pop-word").textContent = cleaned;
    document.getElementById("pop-phonetic").textContent = "Yükleniyor...";
    const transEl = document.getElementById("pop-translation");
    transEl.classList.add("hidden");
    transEl.textContent = "";

    const aiPreview = document.getElementById("pop-ai-preview");
    if (aiPreview) aiPreview.classList.add("hidden");
    const aiDetails = document.getElementById("pop-ai-details");
    if (aiDetails) aiDetails.textContent = "";
    const aiExamples = document.getElementById("pop-ai-examples");
    if (aiExamples) aiExamples.innerHTML = "";

    const defsEl = document.getElementById("pop-defs");
    defsEl.innerHTML = "";
    const meaningInput = document.getElementById("pop-meaning-input");
    meaningInput.value = "";

    const enrichBtn = document.getElementById("pop-ai-enrich-btn");
    if (enrichBtn) {
      enrichBtn.disabled = false;
      enrichBtn.textContent = "AI ile Detaylandır";
    }
    const aiImgBtn = document.getElementById("pop-ai-img-btn");
    if (aiImgBtn) {
      aiImgBtn.disabled = false;
      aiImgBtn.textContent = "AI Görsel Üret";
    }

    this._renderImageStage("Görseller aranıyor...");

    this.el.classList.remove("hidden");
    this._reposition();
    window.requestAnimationFrame(() => {
      if (this.isOpen()) this._reposition();
    });

    // Fetch context-aware candidate preview images in parallel (using lyric sentence right away)
    const initialImgQs = new URLSearchParams({
      q: cleaned,
      sentence: this.currentSentence || "",
      lang: this.currentLang || "en",
      limit: "6",
    });
    apiFetch(`/api/enrichment/images?${initialImgQs.toString()}`)
      .then((imgData) => {
        if (seq !== this.openSeq || this.currentWord !== cleaned) return;
        const fetched = Array.isArray(imgData?.images) ? imgData.images : [];
        if (fetched.length) {
          this._mergeImages(fetched, { keepCurrentFirst: this.hasCustomImage });
        } else if (!this.images.length) {
          this._renderImageStage("Görsel bulunamadı — 'AI Görsel Üret' ile oluşturabilirsin");
        }
        window.requestAnimationFrame(() => {
          if (this.isOpen()) this._reposition();
        });
      })
      .catch(() => {
        if (seq === this.openSeq && !this.images.length) {
          this._renderImageStage("Görsel yüklenemedi — 'AI Görsel Üret' ile oluşturabilirsin");
        }
      });

    try {
      const qs = new URLSearchParams({ word: cleaned, source_lang: this.currentLang });
      const data = await apiFetch(`/api/dictionary?${qs.toString()}`);
      if (seq !== this.openSeq || this.currentWord !== cleaned) return;

      if (data.status === "offline") {
        document.getElementById("pop-phonetic").textContent = "Çevrimdışı";
        defsEl.innerHTML = `<li>${escapeHtml(data.message || "Sözlük bilgisi alınamadı.")}</li>`;
        this._reposition();
        return;
      }

      document.getElementById("pop-phonetic").textContent = data.phonetic || "";
      this.currentAudioUrl = data.audio_url || "";

      if (data.translation && !this.hasEnriched) {
        transEl.textContent = data.translation;
        transEl.classList.remove("hidden");
        if (!meaningInput.value.trim()) {
          meaningInput.value = data.translation;
        }
        // Refine preview images with Turkish/target meaning + lyric sentence if user hasn't picked one yet
        if (!this.hasCustomImage) {
          const ctxImgQs = new URLSearchParams({
            q: cleaned,
            sentence: this.currentSentence || "",
            meaning: data.translation,
            lang: this.currentLang || "en",
            limit: "6",
          });
          apiFetch(`/api/enrichment/images?${ctxImgQs.toString()}`)
            .then((imgData) => {
              if (seq !== this.openSeq || this.currentWord !== cleaned || this.hasCustomImage) return;
              const fetched = Array.isArray(imgData?.images) ? imgData.images : [];
              if (fetched.length) {
                this._mergeImages(fetched, { keepCurrentFirst: false });
                window.requestAnimationFrame(() => {
                  if (this.isOpen()) this._reposition();
                });
              }
            })
            .catch(() => {});
        }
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
        if (!meaningInput.value.trim() && !this.hasEnriched) {
          meaningInput.value = defs[0].definition.slice(0, 120);
        }
      } else if (!data.translation && !this.hasEnriched) {
        defsEl.innerHTML = "<li>Tanım bulunamadı. Anlamı elle yazabilir veya 'AI ile Detaylandır'a basabilirsiniz.</li>";
      }
      window.requestAnimationFrame(() => {
        if (this.isOpen()) this._reposition();
      });
    } catch (_err) {
      if (seq !== this.openSeq) return;
      document.getElementById("pop-phonetic").textContent = "";
      defsEl.innerHTML = "<li>Sözlük şu an kullanılamıyor.</li>";
      this._reposition();
    }
  }

  _mergeImages(newItems, { keepCurrentFirst = false } = {}) {
    const merged = [];
    const seen = new Set();
    const cur = keepCurrentFirst ? this.images[this.imageIdx] : null;
    if (cur?.url) {
      seen.add(cur.url);
      merged.push(cur);
    }
    for (const item of newItems || []) {
      if (item?.url && !seen.has(item.url)) {
        seen.add(item.url);
        merged.push(item);
      }
    }
    for (const old of this.images) {
      if (old?.url && !seen.has(old.url)) {
        seen.add(old.url);
        merged.push(old);
      }
    }
    this.images = merged;
    this.imageIdx = 0;
    this._renderImageStage();
  }

  stepImage(delta) {
    if (this.images.length <= 1) return;
    this.imageIdx = (this.imageIdx + delta + this.images.length) % this.images.length;
    this.hasCustomImage = true;
    this._renderImageStage();
  }

  _renderImageStage(emptyText = "Henüz görsel yok — 'AI Görsel Üret'e basabilirsin") {
    const stageEl = document.getElementById("pop-image-stage");
    const imgEl = document.getElementById("pop-image");
    const emptyEl = document.getElementById("pop-img-empty");
    const prevBtn = document.getElementById("pop-img-prev");
    const nextBtn = document.getElementById("pop-img-next");
    const badgeEl = document.getElementById("pop-img-badge");

    const cur = this.images[this.imageIdx] || null;
    stageEl?.classList.toggle("is-empty", !cur?.url);
    if (imgEl && emptyEl) {
      if (cur?.url) {
        imgEl.src = cur.url;
        imgEl.alt = this.currentWord || "";
        imgEl.classList.remove("hidden");
        emptyEl.classList.add("hidden");
      } else {
        imgEl.src = "";
        imgEl.classList.add("hidden");
        emptyEl.textContent = emptyText;
        emptyEl.classList.remove("hidden");
      }
    }

    const multi = this.images.length > 1;
    prevBtn?.classList.toggle("hidden", !multi);
    nextBtn?.classList.toggle("hidden", !multi);

    if (badgeEl) {
      if (cur?.url) {
        const srcTag = cur.source === "ai" || cur.url.startsWith("/api/card-images/") ? " · AI" : "";
        badgeEl.textContent = `${this.imageIdx + 1} / ${this.images.length}${srcTag}`;
        badgeEl.classList.remove("hidden");
      } else {
        badgeEl.classList.add("hidden");
      }
    }
  }

  async enrichWithAi() {
    if (!this.currentWord || this.enriching) return;
    const seq = this.openSeq;
    const wordAtStart = this.currentWord;
    this.enriching = true;

    const btn = document.getElementById("pop-ai-enrich-btn");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Detaylandırılıyor...";
    }

    const ctx = this.getContext();
    try {
      const qs = new URLSearchParams({
        word: wordAtStart,
        sentence: this.currentSentence || "",
        artist: ctx.artist || "",
        title: ctx.title || "",
        source_lang: this.currentLang || "en",
      });
      const res = await apiFetch(`/api/enrichment/word?${qs.toString()}`);
      if (seq !== this.openSeq || !this.isOpen() || this.currentWord !== wordAtStart) return;
      if (res.status !== "ok") {
        showToast(res.message || "Detaylandırma başarısız.", "error");
        return;
      }

      this.hasEnriched = true;
      this.currentDetails = String(res.details || "").trim();
      this.currentExamples = Array.isArray(res.examples) ? res.examples : [];

      const meaningInput = document.getElementById("pop-meaning-input");
      const transEl = document.getElementById("pop-translation");
      if (res.meaning) {
        if (meaningInput) meaningInput.value = res.meaning;
        if (transEl) {
          transEl.textContent = res.meaning;
          transEl.classList.remove("hidden");
        }
      }

      // Render AI details & song-context examples directly inside popover
      const preview = document.getElementById("pop-ai-preview");
      const badge = document.getElementById("pop-ai-badge");
      const detailsEl = document.getElementById("pop-ai-details");
      const examplesEl = document.getElementById("pop-ai-examples");

      const provLabel =
        res.provider && res.provider !== "free" && res.provider !== "cache"
          ? `${res.provider_label || "AI"} · Şarkı Bağlamı`
          : "Zengin Sözlük · Şarkı Bağlamı";

      if (badge) badge.textContent = provLabel;
      if (detailsEl) {
        detailsEl.textContent = this.currentDetails || "";
        detailsEl.classList.toggle("hidden", !this.currentDetails);
      }
      if (examplesEl) {
        if (this.currentExamples.length) {
          examplesEl.innerHTML = this.currentExamples
            .slice(0, 3)
            .map(
              (ex) => `
              <div class="pop-ai-ex ${ex.from_song ? "from-song" : ""}">
                ${ex.from_song ? `<span class="pop-ai-song-tag">♪ Şarkı</span>` : ""}
                <div class="pop-ai-ex-text">${escapeHtml(ex.text || "")}</div>
                ${ex.translation ? `<div class="pop-ai-ex-tr">${escapeHtml(ex.translation)}</div>` : ""}
              </div>
            `
            )
            .join("");
          examplesEl.classList.remove("hidden");
        } else {
          examplesEl.innerHTML = "";
          examplesEl.classList.add("hidden");
        }
      }
      if (preview && (this.currentDetails || this.currentExamples.length)) {
        preview.classList.remove("hidden");
      }

      // Refresh preview images with AI-derived visual query + contextual meaning unless user already picked a custom/AI image
      if (!this.hasCustomImage) {
        const bestQuery =
          (Array.isArray(res.image_queries) && res.image_queries[0]) || res.image_query || wordAtStart;
        const aiImgQs = new URLSearchParams({
          q: bestQuery,
          sentence: bestQuery === wordAtStart ? this.currentSentence || "" : "",
          meaning: res.meaning || "",
          lang: this.currentLang || "en",
          limit: "6",
        });
        apiFetch(`/api/enrichment/images?${aiImgQs.toString()}`)
          .then((imgData) => {
            if (seq !== this.openSeq || !this.isOpen() || this.currentWord !== wordAtStart || this.hasCustomImage) {
              return;
            }
            const fetched = Array.isArray(imgData?.images) ? imgData.images : [];
            if (fetched.length) {
              this._mergeImages(fetched, { keepCurrentFirst: false });
              window.requestAnimationFrame(() => {
                if (this.isOpen()) this._reposition();
              });
            }
          })
          .catch(() => {});
      }

      showToast(`${provLabel} hazır! Kaydet'e basarak karta ekleyebilirsin.`, "success", 3200);
      window.requestAnimationFrame(() => {
        if (this.isOpen()) this._reposition();
      });
    } catch (err) {
      showToast(err.message || "AI detaylandırma başarısız.", "error");
    } finally {
      this.enriching = false;
      if (btn && seq === this.openSeq) {
        btn.disabled = false;
        btn.textContent = this.hasEnriched ? "Tekrar Detaylandır" : "AI ile Detaylandır";
      }
    }
  }

  async generateAiImage() {
    if (!this.currentWord || this.generatingImg) return;
    const seq = this.openSeq;
    const wordAtStart = this.currentWord;
    this.generatingImg = true;

    const btn = document.getElementById("pop-ai-img-btn");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Görsel üretiliyor...";
    }

    try {
      this.aiGenCount += 1;
      const meaning = document.getElementById("pop-meaning-input")?.value.trim() || "";
      const res = await apiFetch("/api/enrichment/images/generate", {
        method: "POST",
        body: {
          word: wordAtStart,
          meaning,
          sentence: this.currentSentence || "",
          prompt: this.currentImagePrompt || "",
          variation: this.aiGenCount > 1 ? `alternative perspective #${this.aiGenCount}` : "",
        },
      });
      if (seq !== this.openSeq || !this.isOpen() || this.currentWord !== wordAtStart) return;
      if (res.image?.url) {
        this.hasCustomImage = true;
        this.images = [res.image, ...this.images.filter((i) => i.url !== res.image.url)];
        this.imageIdx = 0;
        this._renderImageStage();
        showToast("AI görsel üretildi! Kaydet'e basarak karta ekleyebilirsin.", "success", 3200);
        window.requestAnimationFrame(() => {
          if (this.isOpen()) this._reposition();
        });
      }
    } catch (err) {
      showToast(err.message || "AI görsel üretilemedi.", "error", 4500);
    } finally {
      this.generatingImg = false;
      if (btn && seq === this.openSeq) {
        btn.disabled = false;
        btn.textContent = this.aiGenCount > 0 ? "Yeni AI Görsel" : "AI Görsel Üret";
      }
    }
  }

  _reposition() {
    if (!this.el || this.el.classList.contains("hidden")) return;
    const margin = 14;
    const gap = 10;
    const topSafe = 72; // Stay clear of topbar

    const popRect = this.el.getBoundingClientRect();
    const popW = Math.min(popRect.width || 380, window.innerWidth - margin * 2);
    const maxAllowedH = Math.max(240, window.innerHeight - topSafe - margin);
    const popH = Math.min(popRect.height || 380, maxAllowedH);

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
    this.openSeq += 1;
    if (this.el) {
      const focused = document.activeElement;
      if (focused && this.el.contains(focused) && typeof focused.blur === "function") {
        focused.blur();
      }
      this.el.classList.add("hidden");
    }
    this.anchorEl = null;
  }

  async speak() {
    if (!this.currentWord) return;
    const btn = document.getElementById("pop-audio-btn");
    if (btn) btn.classList.add("is-speaking");
    try {
      await speakText(this.currentWord, {
        lang: this.currentLang || "en",
        fallbackAudioUrl: this.currentAudioUrl || "",
      });
    } finally {
      if (btn) btn.classList.remove("is-speaking");
    }
  }

  async saveCard() {
    if (this.saving || !this.currentWord) return;
    this.saving = true;
    const saveBtn = document.getElementById("pop-save-card-btn");
    const prevHtml = saveBtn?.innerHTML || 'Detaylı + Resimli Kart Kaydet <span class="kbd pop-save-kbd">Enter</span>';
    if (saveBtn) {
      saveBtn.disabled = true;
      saveBtn.textContent = "Kaydediliyor...";
    }
    const ctx = this.getContext();
    const meaning = document.getElementById("pop-meaning-input")?.value.trim() || "";
    const selectedImage = this._selectedImageUrl();
    const shouldUpdateExisting = this.hasEnriched || this.hasCustomImage;
    try {
      const res = await apiFetch("/api/cards/capture", {
        method: "POST",
        body: {
          artist: ctx.artist || "Bilinmeyen Sanatçı",
          title: ctx.title || "Bilinmeyen Şarkı",
          word: this.currentWord,
          sentence: this.currentSentence,
          meaning,
          details: this.currentDetails || "",
          examples: this.currentExamples || [],
          image_url: selectedImage,
          spotify_track_id: ctx.spotifyTrackId || "",
          spotify_playlist_id: ctx.spotifyPlaylistId || null,
          auto_enrich: !this.hasEnriched,
          update_if_exists: shouldUpdateExisting,
        },
      });
      const syncedNames = (res.synced_playlists || []).map((p) => p.playlist_name);
      const syncNote = syncedNames.length ? ` · Spotify listelerinle senkronlandı: ${syncedNames.join(", ")}` : "";
      const baseNote = res.updated_existing
        ? this.hasCustomImage && this.hasEnriched
          ? `"${this.currentWord}" kartı yeni AI bağlam ve görselle güncellendi`
          : this.hasCustomImage
          ? `"${this.currentWord}" kartının görseli güncellendi`
          : `"${this.currentWord}" kartı şarkı bağlamıyla güncellendi`
        : res.created_deck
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
