/**
 * Expanded Flashcard Detail & Editor Modal:
 * - Click any flashcard to expand it into a full editor dialog
 * - Browse sensible candidate images with Left/Right arrows (or keyboard ArrowLeft / ArrowRight)
 * - Search custom images or generate a tailored AI visual via Nano Banana 2 Lite
 * - Run song-context AI enrichment ("Bağlamla Detaylandır") that translates the song lyric sentence too
 * - Edit word, contextual meaning, song sentence, details, and bilingual example sentences
 */

import { apiFetch, escapeHtml, showToast } from "./api.js";
import { speakText } from "./pronunciation.js";

export class CardEditorModal {
  constructor({ onChanged } = {}) {
    this.onChanged = onChanged;
    this.backdrop = document.getElementById("card-editor-modal");
    this.card = null;
    this.images = []; // [{ url, title, source }]
    this.imageIdx = 0;
    this.examples = []; // [{ text, translation, from_song? }]
    this.saving = false;
    this.enriching = false;
    this.generatingImg = false;
    this.aiGenCount = 0;

    this._bindEvents();
  }

  isOpen() {
    return Boolean(this.backdrop && !this.backdrop.classList.contains("hidden"));
  }

  _bindEvents() {
    document.getElementById("ce-close-btn")?.addEventListener("click", () => this.close());
    document.getElementById("ce-cancel-btn")?.addEventListener("click", () => this.close());
    document.getElementById("ce-speak-btn")?.addEventListener("click", () => {
      const w = document.getElementById("ce-word")?.value.trim() || this.card?.word || "";
      if (w) speakText(w, { lang: "en" });
    });

    this.backdrop?.addEventListener("click", (ev) => {
      if (ev.target === this.backdrop) this.close();
    });

    document.getElementById("ce-img-prev")?.addEventListener("click", () => this.stepImage(-1));
    document.getElementById("ce-img-next")?.addEventListener("click", () => this.stepImage(1));
    document.getElementById("ce-img-search-btn")?.addEventListener("click", () => this.searchImages());
    document.getElementById("ce-img-ai-btn")?.addEventListener("click", () => this.generateAiImage());
    document.getElementById("ce-add-example-btn")?.addEventListener("click", () => this.addEmptyExample());
    document.getElementById("ce-enrich-btn")?.addEventListener("click", () => this.enrichCard());
    document.getElementById("ce-delete-btn")?.addEventListener("click", () => this.deleteCard());
    document.getElementById("ce-save-btn")?.addEventListener("click", () => this.save());

    const mainImg = document.getElementById("ce-main-img");
    if (mainImg) {
      mainImg.addEventListener("error", () => {
        const badUrl = this._selectedImageUrl();
        if (!badUrl) return;
        this.images = this.images.filter((i) => i.url !== badUrl);
        this.imageIdx = Math.min(this.imageIdx, Math.max(0, this.images.length - 1));
        this._renderImageStage();
      });
    }

    document.getElementById("ce-img-query")?.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        this.searchImages();
      }
    });

    document.addEventListener("keydown", (ev) => {
      if (!this.isOpen()) return;
      if (ev.key === "Escape") {
        ev.preventDefault();
        this.close();
        return;
      }
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "s") {
        ev.preventDefault();
        ev.stopPropagation();
        this.save();
        return;
      }
      const tag = (ev.target?.tagName || "").toUpperCase();
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (ev.key === "ArrowLeft") {
        ev.preventDefault();
        this.stepImage(-1);
      } else if (ev.key === "ArrowRight") {
        ev.preventDefault();
        this.stepImage(1);
      }
    });
  }

  async open(card) {
    if (!card || !this.backdrop) return;
    this.card = { ...card };
    this.aiGenCount = 0;
    this.examples = Array.isArray(card.examples)
      ? card.examples.map((ex) => ({
          text: String(ex.text || ""),
          translation: String(ex.translation || ""),
          from_song: Boolean(ex.from_song),
        }))
      : [];

    this.images = card.image_url
      ? [
          {
            url: card.image_url,
            title: "Mevcut Görsel",
            source: card.image_url.startsWith("/api/card-images/") ? "ai" : "current",
          },
        ]
      : [];
    this.imageIdx = 0;

    this._populateForm();
    this._renderImageStage();
    this.backdrop.classList.remove("hidden");

    // Load sensible candidate images asynchronously for the Left/Right arrow carousel
    const statusEl = document.getElementById("ce-img-status");
    if (statusEl) statusEl.textContent = "Mantıklı görseller yükleniyor...";
    try {
      const data = await apiFetch(`/api/cards/${card.id}/images?limit=8`);
      if (!this.isOpen() || this.card?.id !== card.id) return;
      const fetched = Array.isArray(data.images) ? data.images : [];
      if (fetched.length) {
        const curUrl = this._selectedImageUrl();
        this.images = fetched;
        const foundIdx = curUrl ? this.images.findIndex((i) => i.url === curUrl) : 0;
        this.imageIdx = foundIdx >= 0 ? foundIdx : 0;
      }
      const qInput = document.getElementById("ce-img-query");
      if (qInput && data.query && !qInput.value.trim()) {
        qInput.value = data.query;
      }
      this._renderImageStage();
    } catch (_e) {
      if (statusEl) statusEl.textContent = "";
    }
  }

  close() {
    this.backdrop?.classList.add("hidden");
    this.card = null;
  }

  _populateForm() {
    const c = this.card;
    if (!c) return;
    const titleEl = document.getElementById("ce-modal-title");
    if (titleEl) titleEl.textContent = c.word || "Kart Düzenle";
    const metaEl = document.getElementById("ce-modal-meta");
    if (metaEl) {
      const songPart = c.source_title
        ? `${c.source_artist ? `${c.source_artist} — ` : ""}${c.source_title} · `
        : "";
      metaEl.textContent = `${songPart}Kutu ${c.box ?? 0}/4`;
    }
    document.getElementById("ce-word").value = c.word || "";
    document.getElementById("ce-meaning").value = c.meaning || "";
    document.getElementById("ce-sentence").value = c.sentence || "";
    document.getElementById("ce-details").value = c.details || "";
    document.getElementById("ce-img-query").value = "";
    this._renderExamples();
  }

  _selectedImageUrl() {
    return this.images[this.imageIdx]?.url || "";
  }

  stepImage(delta) {
    if (this.images.length <= 1) return;
    this.imageIdx = (this.imageIdx + delta + this.images.length) % this.images.length;
    this._renderImageStage();
  }

  _renderImageStage() {
    const imgEl = document.getElementById("ce-main-img");
    const emptyEl = document.getElementById("ce-img-empty");
    const prevBtn = document.getElementById("ce-img-prev");
    const nextBtn = document.getElementById("ce-img-next");
    const badgeEl = document.getElementById("ce-img-badge");
    const statusEl = document.getElementById("ce-img-status");
    const thumbsEl = document.getElementById("ce-img-thumbs");

    const hasImages = this.images.length > 0;
    const cur = hasImages ? this.images[this.imageIdx] : null;

    if (imgEl && emptyEl) {
      if (cur?.url) {
        imgEl.src = cur.url;
        imgEl.alt = this.card?.word || "";
        imgEl.classList.remove("hidden");
        emptyEl.classList.add("hidden");
      } else {
        imgEl.src = "";
        imgEl.classList.add("hidden");
        emptyEl.classList.remove("hidden");
      }
    }

    if (prevBtn) prevBtn.disabled = this.images.length <= 1;
    if (nextBtn) nextBtn.disabled = this.images.length <= 1;

    if (badgeEl) {
      if (cur) {
        const srcLabel =
          cur.source === "ai"
            ? "AI Görsel"
            : cur.source === "bing"
            ? "Web"
            : cur.source === "wikimedia"
            ? "Wikimedia"
            : cur.source === "openverse"
            ? "Openverse"
            : cur.source === "wikipedia"
            ? "Wikipedia"
            : "Mevcut";
        badgeEl.textContent = `${this.imageIdx + 1} / ${this.images.length} · ${srcLabel}`;
        badgeEl.classList.remove("hidden");
      } else {
        badgeEl.classList.add("hidden");
      }
    }

    if (statusEl) {
      statusEl.textContent = cur?.title && cur.title !== "Mevcut Görsel" ? cur.title : "";
    }

    if (thumbsEl) {
      if (this.images.length <= 1) {
        thumbsEl.innerHTML = "";
        thumbsEl.classList.add("hidden");
      } else {
        thumbsEl.classList.remove("hidden");
        thumbsEl.innerHTML = this.images
          .map(
            (img, i) => `
          <button type="button" class="ce-thumb-btn ${i === this.imageIdx ? "active" : ""}" data-ce-thumb="${i}" title="${escapeHtml(
              img.title || `Görsel ${i + 1}`
            )}">
            <img src="${escapeHtml(img.url)}" alt="" loading="lazy" />
          </button>
        `
          )
          .join("");
        thumbsEl.querySelectorAll("[data-ce-thumb]").forEach((btn) => {
          btn.addEventListener("click", () => {
            this.imageIdx = Number(btn.dataset.ceThumb);
            this._renderImageStage();
          });
          const thumbImg = btn.querySelector("img");
          if (thumbImg) {
            thumbImg.addEventListener("error", () => {
              const badIdx = Number(btn.dataset.ceThumb);
              const badUrl = this.images[badIdx]?.url;
              if (!badUrl) return;
              const selectedUrl = this._selectedImageUrl();
              this.images = this.images.filter((img) => img.url !== badUrl);
              const newIdx = selectedUrl ? this.images.findIndex((img) => img.url === selectedUrl) : 0;
              this.imageIdx = newIdx >= 0 ? newIdx : Math.min(this.imageIdx, Math.max(0, this.images.length - 1));
              this._renderImageStage();
            });
          }
        });
      }
    }
  }

  async searchImages() {
    if (!this.card) return;
    const q = document.getElementById("ce-img-query")?.value.trim() || this.card.word;
    if (!q) return;
    const btn = document.getElementById("ce-img-search-btn");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Aranıyor...";
    }
    try {
      const data = await apiFetch(`/api/cards/${this.card.id}/images?q=${encodeURIComponent(q)}&limit=8`);
      const fetched = Array.isArray(data.images) ? data.images : [];
      if (!fetched.length) {
        showToast("Uygun görsel bulunamadı. Farklı İngilizce kelimelerle deneyin veya AI Görsel Üret'e basın.", "info");
        return;
      }
      this.images = fetched;
      // Jump straight to the first freshly searched result if current is at index 0
      this.imageIdx = fetched.length > 1 && fetched[0].source === "current" ? 1 : 0;
      this._renderImageStage();
      showToast(`${fetched.length} görsel bulundu — oklarla seçebilirsiniz.`, "success");
    } catch (err) {
      showToast(err.message || "Görsel aranamadı.", "error");
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = "Ara";
      }
    }
  }

  async generateAiImage() {
    if (!this.card || this.generatingImg) return;
    this.generatingImg = true;
    const btn = document.getElementById("ce-img-ai-btn");
    const prevText = btn?.textContent || "AI Görsel Üret";
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Üretiliyor...";
    }
    try {
      this.aiGenCount += 1;
      const customPrompt = document.getElementById("ce-img-query")?.value.trim() || "";
      const meaning = document.getElementById("ce-meaning")?.value.trim() || this.card.meaning || "";
      const sentence = document.getElementById("ce-sentence")?.value.trim() || this.card.sentence || "";
      const res = await apiFetch(`/api/cards/${this.card.id}/images/generate`, {
        method: "POST",
        body: {
          prompt: customPrompt,
          meaning,
          sentence,
          variation: this.aiGenCount > 1 ? `alternative perspective #${this.aiGenCount}` : "",
        },
      });
      if (res.image?.url) {
        this.images = [res.image, ...this.images.filter((i) => i.url !== res.image.url)];
        this.imageIdx = 0;
        this._renderImageStage();
        showToast("Bağlama özel AI görsel üretildi! Kaydet'e basarak karta sabitleyebilirsiniz.", "success");
      }
    } catch (err) {
      showToast(err.message || "AI görsel üretilemedi.", "error");
    } finally {
      this.generatingImg = false;
      if (btn) {
        btn.disabled = false;
        btn.textContent = prevText;
      }
    }
  }

  _renderExamples() {
    const wrap = document.getElementById("ce-examples-list");
    if (!wrap) return;
    if (!this.examples.length) {
      wrap.innerHTML = `<div class="deck-sub" style="padding:8px 2px;">Henüz örnek cümle yok. "Bağlamla Detaylandır"a basarak şarkı cümlesi çevirisi ve örnekler oluşturabilirsin.</div>`;
      return;
    }

    wrap.innerHTML = this.examples
      .map(
        (ex, i) => `
      <div class="ce-example-row ${ex.from_song ? "from-song" : ""}">
        <div class="ce-example-head">
          <span class="ce-example-badge ${ex.from_song ? "song" : ""}">${
            ex.from_song ? "♪ Şarkıdaki Cümle" : `Örnek ${i + 1}`
          }</span>
          <button type="button" class="icon-btn" data-ce-del-ex="${i}" title="Örneği kaldır" style="width:24px;height:24px;font-size:13px;">×</button>
        </div>
        <input type="text" class="input" data-ce-ex-text="${i}" value="${escapeHtml(ex.text || "")}" placeholder="Örnek cümle..." style="padding:7px 10px;font-size:13px;" />
        <input type="text" class="input" data-ce-ex-tr="${i}" value="${escapeHtml(ex.translation || "")}" placeholder="Türkçe anlamı / çevirisi..." style="padding:7px 10px;font-size:13px;" />
      </div>
    `
      )
      .join("");

    wrap.querySelectorAll("[data-ce-ex-text]").forEach((inp) => {
      inp.addEventListener("input", () => {
        const idx = Number(inp.dataset.ceExText);
        if (this.examples[idx]) this.examples[idx].text = inp.value;
      });
    });
    wrap.querySelectorAll("[data-ce-ex-tr]").forEach((inp) => {
      inp.addEventListener("input", () => {
        const idx = Number(inp.dataset.ceExTr);
        if (this.examples[idx]) this.examples[idx].translation = inp.value;
      });
    });
    wrap.querySelectorAll("[data-ce-del-ex]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.dataset.ceDelEx);
        this.examples.splice(idx, 1);
        this._renderExamples();
      });
    });
  }

  addEmptyExample() {
    this.examples.push({ text: "", translation: "", from_song: false });
    this._renderExamples();
  }

  async enrichCard() {
    if (!this.card || this.enriching) return;
    this.enriching = true;
    const btn = document.getElementById("ce-enrich-btn");
    const prevText = btn?.textContent || "Bağlamla Detaylandır";
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Bağlam analiz ediliyor...";
    }
    try {
      // First persist any edits to sentence/word so Gemini analyzes the latest lyric line
      const editedWord = document.getElementById("ce-word")?.value.trim();
      const editedSentence = document.getElementById("ce-sentence")?.value.trim();
      if (editedWord && (editedWord !== this.card.word || editedSentence !== (this.card.sentence || ""))) {
        await apiFetch(`/api/cards/${this.card.id}`, {
          method: "PATCH",
          body: { word: editedWord, sentence: editedSentence },
        });
      }

      const prevImgQuery = document.getElementById("ce-img-query")?.value || "";
      const res = await apiFetch(`/api/cards/${this.card.id}/enrich`, {
        method: "POST",
        body: { overwrite_meaning: true, generate_ai_image: false },
      });

      const updated = res.card;
      if (updated) {
        this.card = { ...this.card, ...updated };
        this.examples = Array.isArray(updated.examples)
          ? updated.examples.map((ex) => ({
              text: String(ex.text || ""),
              translation: String(ex.translation || ""),
              from_song: Boolean(ex.from_song),
            }))
          : [];
        this._populateForm();
      }

      const qInput = document.getElementById("ce-img-query");
      if (qInput) {
        qInput.value = prevImgQuery || res.image_query || "";
      }

      // Refresh candidate images using the newly enriched song context & meaning
      try {
        const imgRes = await apiFetch(`/api/cards/${this.card.id}/images?limit=8`);
        if (this.isOpen() && this.card?.id === updated?.id && Array.isArray(imgRes?.images) && imgRes.images.length) {
          const curUrl = this._selectedImageUrl();
          this.images = imgRes.images;
          const keepIdx = curUrl ? this.images.findIndex((i) => i.url === curUrl) : -1;
          // Jump to first newly found contextual photo if card had no image yet
          this.imageIdx = keepIdx >= 0 ? keepIdx : 0;
          if (qInput && imgRes.query && !prevImgQuery) qInput.value = imgRes.query;
          this._renderImageStage();
        }
      } catch (_e) {}

      const label =
        res.provider && res.provider !== "free" && res.provider !== "cache"
          ? `${res.provider_label || "Yapay Zeka"} (şarkı bağlamı)`
          : "Zengin Sözlük";
      showToast(`Kart ${label} bağlamıyla güncellendi!`, "success");
      if (this.onChanged) await this.onChanged(updated);
    } catch (err) {
      showToast(err.message || "Detaylandırma başarısız.", "error");
    } finally {
      this.enriching = false;
      if (btn) {
        btn.disabled = false;
        btn.textContent = prevText;
      }
    }
  }

  async save() {
    if (!this.card || this.saving) return;
    const word = document.getElementById("ce-word")?.value.trim() || "";
    if (!word) {
      showToast("Kelime boş olamaz.", "error");
      return;
    }
    const meaning = document.getElementById("ce-meaning")?.value.trim() || "";
    const sentence = document.getElementById("ce-sentence")?.value.trim() || "";
    const details = document.getElementById("ce-details")?.value.trim() || "";
    const imageUrl = this._selectedImageUrl();
    const cleanedExamples = this.examples
      .map((ex) => ({
        text: (ex.text || "").trim(),
        translation: (ex.translation || "").trim(),
        ...(ex.from_song ? { from_song: true } : {}),
      }))
      .filter((ex) => ex.text || ex.translation);

    this.saving = true;
    const btn = document.getElementById("ce-save-btn");
    const prevHtml = btn?.innerHTML || 'Kaydet <span class="kbd kbd-inline kbd-on-primary">Ctrl+S</span>';
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Kaydediliyor...";
    }
    try {
      const updated = await apiFetch(`/api/cards/${this.card.id}`, {
        method: "PATCH",
        body: {
          word,
          meaning,
          sentence,
          details,
          examples: cleanedExamples,
          image_url: imageUrl,
        },
      });
      showToast("Kart kaydedildi!", "success");
      this.close();
      if (this.onChanged) await this.onChanged(updated);
    } catch (err) {
      showToast(err.message || "Kart kaydedilemedi.", err.status === 409 ? "info" : "error");
    } finally {
      this.saving = false;
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = prevHtml;
      }
    }
  }

  async deleteCard() {
    if (!this.card) return;
    if (!window.confirm(`"${this.card.word}" kartını silmek istiyor musunuz?`)) return;
    const deletedId = this.card.id;
    try {
      await apiFetch(`/api/cards/${deletedId}`, { method: "DELETE" });
      showToast("Kart silindi.", "success");
      this.close();
      if (this.onChanged) await this.onChanged(null, { deletedId });
    } catch (err) {
      showToast(err.message || "Kart silinemedi.", "error");
    }
  }
}
