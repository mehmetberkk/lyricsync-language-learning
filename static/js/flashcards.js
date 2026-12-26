/**
 * Flashcards & 5-Box Spaced Repetition Review View:
 * - Automatic per-song decks ("Artist - Song Title") + Manual decks
 * - Create, rename, delete (with confirm) decks
 * - Add, edit, delete cards
 * - Interactive review flow: Front (word + sentence) -> Reveal (meaning) -> Rate (Again / Hard / Good)
 */

import { apiFetch, escapeHtml, showToast } from "./api.js";

export class FlashcardsView {
  constructor({ onWordsChanged } = {}) {
    this.onWordsChanged = onWordsChanged;
    this.decks = [];
    this.activeDeckId = null;
    this.cards = [];
    this.reviewQueue = [];
    this.reviewIndex = 0;
    this.reviewRevealed = false;
    this.inReviewMode = false;
    this.creatingDeck = false;
    this.addingCard = false;

    this._bindEvents();
  }

  _bindEvents() {
    document.getElementById("create-deck-form")?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      if (this.creatingDeck) return;
      const input = document.getElementById("new-deck-name");
      const name = input?.value.trim() || "";
      if (!name) return;
      const submitBtn = ev.currentTarget?.querySelector('button[type="submit"]');
      this.creatingDeck = true;
      if (submitBtn) submitBtn.disabled = true;
      try {
        const created = await apiFetch("/api/decks", { method: "POST", body: { name } });
        input.value = "";
        showToast(`"${created.name}" destesi oluşturuldu.`, "success");
        await this.refreshDecks({ reloadCards: false, selectDeckId: created.id });
      } catch (err) {
        showToast(err.message || "Deste oluşturulamadı.", "error");
      } finally {
        this.creatingDeck = false;
        if (submitBtn) submitBtn.disabled = false;
      }
    });

    document.getElementById("add-card-form")?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      if (!this.activeDeckId || this.addingCard) return;
      const wordEl = document.getElementById("card-word-input");
      const meaningEl = document.getElementById("card-meaning-input");
      const sentEl = document.getElementById("card-sentence-input");
      const submitBtn = ev.currentTarget?.querySelector('button[type="submit"]');
      this.addingCard = true;
      if (submitBtn) submitBtn.disabled = true;
      try {
        await apiFetch(`/api/decks/${this.activeDeckId}/cards`, {
          method: "POST",
          body: {
            word: wordEl.value.trim(),
            meaning: meaningEl.value.trim(),
            sentence: sentEl.value.trim(),
            auto_enrich: true,
          },
        });
        wordEl.value = "";
        meaningEl.value = "";
        sentEl.value = "";
        showToast("Kart eklendi (detaylı örnekler ve görsel hazırlanıyor)...", "success");
        await this.refreshDecks({ reloadCards: true });
        if (this.onWordsChanged) this.onWordsChanged();
        window.setTimeout(() => {
          if (this.activeDeckId && !this.inReviewMode) this.loadCards(this.activeDeckId);
        }, 3200);
      } catch (err) {
        showToast(err.message || "Kart eklenemedi.", err.status === 409 ? "info" : "error");
      } finally {
        this.addingCard = false;
        if (submitBtn) submitBtn.disabled = false;
      }
    });

    document.getElementById("btn-start-review")?.addEventListener("click", () => this.startReview());
    document.getElementById("btn-back-to-cards")?.addEventListener("click", () => this.exitReview());

    document.getElementById("btn-rename-deck")?.addEventListener("click", async () => {
      const deck = this.decks.find((d) => d.id === this.activeDeckId);
      if (!deck) return;
      const nextName = window.prompt("Yeni deste adı:", deck.name);
      if (!nextName || nextName.trim() === deck.name) return;
      try {
        await apiFetch(`/api/decks/${deck.id}`, { method: "PATCH", body: { name: nextName.trim() } });
        showToast("Deste yeniden adlandırıldı.", "success");
        await this.refreshDecks();
        this._updateDeckHeader();
      } catch (err) {
        showToast(err.message || "Yeniden adlandırılamadı.", "error");
      }
    });

    document.getElementById("btn-delete-deck")?.addEventListener("click", async () => {
      const deck = this.decks.find((d) => d.id === this.activeDeckId);
      if (!deck) return;
      if (!window.confirm(`"${deck.name}" destesini ve içindeki ${deck.card_count} kartı silmek istiyor musunuz?`)) {
        return;
      }
      try {
        await apiFetch(`/api/decks/${deck.id}`, { method: "DELETE" });
        showToast("Deste silindi.", "success");
        this.activeDeckId = null;
        this.exitReview();
        await this.refreshDecks();
        this._renderEmptyDetail();
      } catch (err) {
        showToast(err.message || "Deste silinemedi.", "error");
      }
    });

    // Review keyboard shortcuts: Space reveal, 1 Again, 2 Hard, 3 Good
    document.addEventListener("keydown", (ev) => {
      const view = document.getElementById("view-flashcards");
      if (!view || !view.classList.contains("active") || !this.inReviewMode) return;
      const tag = (ev.target?.tagName || "").toUpperCase();
      if (tag === "INPUT" || tag === "TEXTAREA") return;
      if (ev.code === "Space" && !this.reviewRevealed) {
        ev.preventDefault();
        this.revealReviewCard();
      } else if (this.reviewRevealed && ["1", "2", "3"].includes(ev.key)) {
        ev.preventDefault();
        const map = { "1": "again", "2": "hard", "3": "good" };
        this.rateCurrentCard(map[ev.key]);
      }
    });
  }

  async refreshDecks({ reloadCards = true, selectDeckId = null } = {}) {
    try {
      this.decks = await apiFetch("/api/decks");
      this._renderDeckList();
      this._updateNavBadge();
      if (this.activeDeckId && !this.decks.some((d) => d.id === this.activeDeckId)) {
        this.activeDeckId = null;
      }
      if (selectDeckId && !this.inReviewMode && this.decks.some((d) => d.id === selectDeckId)) {
        await this.selectDeck(selectDeckId);
      } else if (!this.activeDeckId && this.decks.length) {
        await this.selectDeck(this.decks[0].id);
      } else if (this.activeDeckId) {
        this._updateDeckHeader();
        if (reloadCards && !this.inReviewMode) {
          await this.loadCards(this.activeDeckId);
        }
      }
    } catch (_e) {}
  }

  _updateNavBadge() {
    const totalDue = this.decks.reduce((acc, d) => acc + Number(d.due_count || 0), 0);
    const badge = document.getElementById("nav-due-badge");
    if (!badge) return;
    badge.textContent = String(totalDue);
    badge.classList.toggle("hidden", totalDue === 0);
  }

  _renderDeckList() {
    const list = document.getElementById("deck-list");
    if (!list) return;
    if (!this.decks.length) {
      list.innerHTML = `<div class="deck-sub" style="padding:10px 2px;">Henüz deste yok.</div>`;
      return;
    }

    list.innerHTML = this.decks
      .map(
        (d) => `
      <button type="button" class="deck-item ${d.id === this.activeDeckId ? "active" : ""}" data-deck-id="${d.id}">
        <div style="min-width:0;">
          <div class="deck-name">${escapeHtml(d.name)}</div>
          <div class="deck-sub">${
            d.kind === "playlist" ? "Spotify çalma listesi" : d.kind === "song" ? "Şarkı destesi" : "Manuel deste"
          } · ${d.card_count} kart</div>
        </div>
        ${
          d.due_count > 0
            ? `<span class="badge-count" style="background:var(--accent-amber-dim);color:var(--accent-amber);padding:2px 8px;border-radius:999px;font-size:11.5px;font-weight:700;">${d.due_count}</span>`
            : ""
        }
      </button>
    `
      )
      .join("");

    list.querySelectorAll("[data-deck-id]").forEach((btn) => {
      btn.addEventListener("click", () => this.selectDeck(Number(btn.dataset.deckId)));
    });
  }

  async selectDeck(deckId) {
    this.activeDeckId = deckId;
    this.inReviewMode = false;
    this._renderDeckList();
    this._updateDeckHeader();
    document.getElementById("deck-cards-view")?.classList.remove("hidden");
    document.getElementById("deck-review-view")?.classList.add("hidden");
    document.getElementById("add-card-form")?.classList.remove("hidden");
    await this.loadCards(deckId);
  }

  _updateDeckHeader() {
    const deck = this.decks.find((d) => d.id === this.activeDeckId);
    if (!deck) {
      this._renderEmptyDetail();
      return;
    }
    document.getElementById("active-deck-title").textContent = deck.name;
    document.getElementById("active-deck-meta").textContent = `${deck.card_count} kart · ${deck.due_count} tekrar bekliyor`;
    document.getElementById("btn-start-review")?.classList.toggle("hidden", this.inReviewMode);
    document.getElementById("btn-back-to-cards")?.classList.toggle("hidden", !this.inReviewMode);
    document.getElementById("btn-rename-deck")?.classList.toggle("hidden", this.inReviewMode);
    document.getElementById("btn-delete-deck")?.classList.toggle("hidden", this.inReviewMode);
  }

  _renderEmptyDetail() {
    document.getElementById("active-deck-title").textContent = "Bir deste seçin";
    document.getElementById("active-deck-meta").textContent = "";
    ["btn-start-review", "btn-back-to-cards", "btn-rename-deck", "btn-delete-deck", "add-card-form"].forEach((id) => {
      document.getElementById(id)?.classList.add("hidden");
    });
    const list = document.getElementById("deck-cards-list");
    if (list) {
      list.innerHTML = `<div class="empty-stage" style="padding:36px 12px;"><p>Soldan bir deste seçin veya yeni manuel deste oluşturun.</p></div>`;
    }
  }

  async loadCards(deckId) {
    try {
      this.cards = await apiFetch(`/api/decks/${deckId}/cards`);
      this._renderCards();
    } catch (err) {
      showToast(err.message || "Kartlar yüklenemedi.", "error");
    }
  }

  _renderCards() {
    const list = document.getElementById("deck-cards-list");
    if (!list) return;
    if (!this.cards.length) {
      list.innerHTML = `<div class="empty-stage" style="padding:32px 12px;"><p>Bu destede henüz kart yok. Yukarıdaki formdan manuel kart ekleyebilirsiniz.</p></div>`;
      return;
    }

    list.innerHTML = this.cards
      .map((c) => {
        const examples = Array.isArray(c.examples) ? c.examples : [];
        const hasImg = Boolean(c.image_url);
        return `
      <div class="fc-row fc-row-rich ${hasImg ? "" : "no-img"}" data-card-id="${c.id}">
        ${
          hasImg
            ? `<img class="fc-thumb" src="${escapeHtml(c.image_url)}" alt="${escapeHtml(c.word)}" loading="lazy" />`
            : ""
        }
        <div>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <span class="fc-word">${escapeHtml(c.word)}</span>
            <span class="deck-sub">Kutu ${c.box}/4</span>
          </div>
          <div class="fc-meaning">${c.meaning ? escapeHtml(c.meaning) : "<em style='color:var(--ink-muted)'>Anlam eklenmedi</em>"}</div>
          ${c.sentence ? `<div class="fc-sentence">Şarkıdan: "${escapeHtml(c.sentence)}"</div>` : ""}
          ${c.details ? `<div class="fc-details">${escapeHtml(c.details)}</div>` : ""}
          ${
            examples.length
              ? `<div class="fc-examples">${examples
                  .map(
                    (ex) => `
                  <div class="fc-example-item">
                    <div class="fc-example-en">• ${escapeHtml(ex.text || "")}</div>
                    ${ex.translation ? `<div class="fc-example-tr">${escapeHtml(ex.translation)}</div>` : ""}
                  </div>`
                  )
                  .join("")}</div>`
              : ""
          }
        </div>
        <div style="display:flex;flex-direction:column;gap:6px;">
          <button type="button" class="btn btn-primary btn-sm" data-enrich-card="${c.id}" title="Detaylı açıklama, örnek cümleler ve görsel üret">Detaylandır</button>
          <button type="button" class="btn btn-sm" data-swap-img="${c.id}" title="Farklı görsel bul">Resim Bul</button>
          <button type="button" class="btn btn-sm" data-edit-card="${c.id}">Düzenle</button>
          <button type="button" class="btn btn-danger btn-sm" data-del-card="${c.id}">Sil</button>
        </div>
      </div>
    `;
      })
      .join("");

    list.querySelectorAll("[data-enrich-card]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = Number(btn.dataset.enrichCard);
        btn.disabled = true;
        btn.textContent = "Hazırlanıyor...";
        try {
          const res = await apiFetch(`/api/cards/${id}/enrich`, {
            method: "POST",
            body: { overwrite_meaning: false },
          });
          const label = res.provider === "gemini" ? "Gemini AI" : "Zengin Sözlük";
          showToast(`Kart ${label} + görsel ile güncellendi!`, "success");
          await this.loadCards(this.activeDeckId);
          if (this.onWordsChanged) this.onWordsChanged();
        } catch (err) {
          showToast(err.message || "Zenginleştirme başarısız.", "error");
          btn.disabled = false;
          btn.textContent = "Detaylandır";
        }
      });
    });

    list.querySelectorAll("[data-swap-img]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = Number(btn.dataset.swapImg);
        const card = this.cards.find((c) => c.id === id);
        if (!card) return;
        const query = window.prompt("Görsel arama kelimesi (İngilizce önerilir):", card.word);
        if (!query || !query.trim()) return;
        try {
          const data = await apiFetch(`/api/enrichment/images?q=${encodeURIComponent(query.trim())}&limit=6`);
          const imgs = (data.images || []).map((x) => x.url).filter(Boolean);
          if (!imgs.length) {
            showToast("Uygun ücretsiz görsel bulunamadı. Farklı bir İngilizce kelime deneyin.", "info");
            return;
          }
          const curIdx = imgs.indexOf(card.image_url);
          const nextUrl = imgs[(curIdx + 1) % imgs.length];
          await apiFetch(`/api/cards/${id}`, { method: "PATCH", body: { image_url: nextUrl } });
          showToast("Kart görseli güncellendi!", "success");
          await this.loadCards(this.activeDeckId);
        } catch (err) {
          showToast(err.message || "Görsel aranamadı.", "error");
        }
      });
    });

    list.querySelectorAll("[data-edit-card]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = Number(btn.dataset.editCard);
        const card = this.cards.find((c) => c.id === id);
        if (!card) return;
        const nextMeaning = window.prompt(`"${card.word}" için anlam (TR veya EN):`, card.meaning || "");
        if (nextMeaning === null) return;
        try {
          await apiFetch(`/api/cards/${id}`, { method: "PATCH", body: { meaning: nextMeaning } });
          showToast("Kart güncellendi.", "success");
          await this.loadCards(this.activeDeckId);
          if (this.onWordsChanged) this.onWordsChanged();
        } catch (err) {
          showToast(err.message || "Kart güncellenemedi.", "error");
        }
      });
    });

    list.querySelectorAll("[data-del-card]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = Number(btn.dataset.delCard);
        try {
          await apiFetch(`/api/cards/${id}`, { method: "DELETE" });
          showToast("Kart silindi.", "success");
          await this.refreshDecks();
          await this.loadCards(this.activeDeckId);
          if (this.onWordsChanged) this.onWordsChanged();
        } catch (err) {
          showToast(err.message || "Kart silinemedi.", "error");
        }
      });
    });
  }

  /* ---------------- Spaced Repetition Review ---------------- */

  async startReview() {
    if (!this.activeDeckId) return;
    try {
      this.reviewQueue = await apiFetch(`/api/decks/${this.activeDeckId}/review`);
      this.reviewIndex = 0;
      this.reviewRevealed = false;
      this.inReviewMode = true;
      document.getElementById("deck-cards-view")?.classList.add("hidden");
      document.getElementById("deck-review-view")?.classList.remove("hidden");
      this._updateDeckHeader();
      this._renderReviewCard();
    } catch (err) {
      showToast(err.message || "Tekrar kuyruğu alınamadı.", "error");
    }
  }

  exitReview() {
    this.inReviewMode = false;
    document.getElementById("deck-cards-view")?.classList.remove("hidden");
    document.getElementById("deck-review-view")?.classList.add("hidden");
    this._updateDeckHeader();
    if (this.activeDeckId) this.loadCards(this.activeDeckId);
  }

  revealReviewCard() {
    this.reviewRevealed = true;
    this._renderReviewCard();
  }

  async rateCurrentCard(rating) {
    const card = this.reviewQueue[this.reviewIndex];
    if (!card) return;
    try {
      await apiFetch(`/api/cards/${card.id}/rate`, { method: "POST", body: { rating } });
      this.reviewIndex += 1;
      this.reviewRevealed = false;
      await this.refreshDecks();
      this._renderReviewCard();
    } catch (err) {
      showToast(err.message || "Değerlendirme kaydedilemedi.", "error");
    }
  }

  _renderReviewCard() {
    const view = document.getElementById("deck-review-view");
    if (!view) return;

    if (!this.reviewQueue.length) {
      view.innerHTML = `
        <div class="empty-stage">
          <h3>Tekrar edilecek kart yok</h3>
          <p>Bu destede şu an vadesi gelmiş kart bulunmuyor. Harika gidiyorsun!</p>
          <button class="btn btn-primary" id="rev-done-back" type="button">Kart Listesine Dön</button>
        </div>
      `;
      document.getElementById("rev-done-back")?.addEventListener("click", () => this.exitReview());
      return;
    }

    if (this.reviewIndex >= this.reviewQueue.length) {
      view.innerHTML = `
        <div class="empty-stage">
          <h3>Tekrar Oturumu Tamamlandı</h3>
          <p>Bu destedeki ${this.reviewQueue.length} kartın tamamını gözden geçirdin.</p>
          <button class="btn btn-primary" id="rev-done-back" type="button">Kart Listesine Dön</button>
        </div>
      `;
      document.getElementById("rev-done-back")?.addEventListener("click", () => this.exitReview());
      return;
    }

    const card = this.reviewQueue[this.reviewIndex];
    const examples = Array.isArray(card.examples) ? card.examples : [];
    view.innerHTML = `
      <div class="review-card">
        <div class="deck-sub">Kart ${this.reviewIndex + 1} / ${this.reviewQueue.length} · Kutu ${card.box}/4</div>
        <h3 class="review-word">${escapeHtml(card.word)}</h3>
        ${card.sentence ? `<p class="review-sentence">"${escapeHtml(card.sentence)}"</p>` : ""}
        ${
          this.reviewRevealed
            ? `
            ${card.image_url ? `<img class="review-image" src="${escapeHtml(card.image_url)}" alt="${escapeHtml(card.word)}" />` : ""}
            <div class="review-meaning-box">${card.meaning ? escapeHtml(card.meaning) : "Anlam girilmemiş"}</div>
            ${card.details ? `<p class="review-details">${escapeHtml(card.details)}</p>` : ""}
            ${
              examples.length
                ? `<div class="fc-examples" style="text-align:left;">${examples
                    .map(
                      (ex) => `
                    <div class="fc-example-item">
                      <div class="fc-example-en">• ${escapeHtml(ex.text || "")}</div>
                      ${ex.translation ? `<div class="fc-example-tr">${escapeHtml(ex.translation)}</div>` : ""}
                    </div>`
                    )
                    .join("")}</div>`
                : ""
            }
            <div class="rate-row">
              <button type="button" class="btn btn-danger" data-rate="again">Tekrar (1)<br><small>10 dk</small></button>
              <button type="button" class="btn btn-amber" data-rate="hard">Zor (2)<br><small>1 gün</small></button>
              <button type="button" class="btn btn-primary" data-rate="good">İyi (3)<br><small>3+ gün</small></button>
            </div>
          `
            : `
            <div>
              <button type="button" class="btn btn-primary" id="rev-show-answer">Cevabı Göster (Space)</button>
            </div>
          `
        }
      </div>
    `;

    document.getElementById("rev-show-answer")?.addEventListener("click", () => this.revealReviewCard());
    view.querySelectorAll("[data-rate]").forEach((btn) => {
      btn.addEventListener("click", () => this.rateCurrentCard(btn.dataset.rate));
    });
  }
}
