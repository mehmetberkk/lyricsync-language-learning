/**
 * Flashcards & 5-Box Spaced Repetition Review View:
 * - Automatic per-song decks ("Artist - Song Title") + Manual decks
 * - Create, rename, delete (with confirm) decks
 * - Add, edit, delete cards
 * - Interactive review flow: Front (word + sentence) -> Reveal (meaning) -> Rate (Again / Hard / Good)
 */

import { apiFetch, escapeHtml, showToast } from "./api.js";

export class FlashcardsView {
  constructor({ onWordsChanged, onOpenCardEditor } = {}) {
    this.onWordsChanged = onWordsChanged;
    this.onOpenCardEditor = onOpenCardEditor;
    this.decks = [];
    this.activeDeckId = null;
    this.cards = [];
    this.selectedCardIdx = -1;
    this.reviewQueue = [];
    this.reviewIndex = 0;
    this.reviewRevealed = false;
    this.inReviewMode = false;
    this.ratingInFlight = false;
    this.inQuizMode = false;
    this.quiz = {
      scopeAll: false,
      scopeLabel: "",
      mode: "meaning", // 'meaning' (EN->TR write) | 'word' (TR->EN write) | 'choice' (4-option)
      limit: 10,
      syncSrs: false,
      allCards: [],
      skippedNoMeaning: 0,
      queue: [],
      index: 0,
      score: 0,
      streak: 0,
      maxStreak: 0,
      correctCount: 0,
      wrongCount: 0,
      missedCards: [],
      hintLevel: 0,
      answered: false,
      lastResult: null,
      lastInput: "",
      checking: false,
    };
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
    document.getElementById("btn-start-quiz")?.addEventListener("click", () => this.startQuiz({ scopeAll: false }));
    document.getElementById("btn-quiz-all-cards")?.addEventListener("click", () => this.startQuiz({ scopeAll: true }));
    document.getElementById("btn-back-to-cards")?.addEventListener("click", () => this.exitStudyModes());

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
        this.exitStudyModes();
        await this.refreshDecks();
        this._renderEmptyDetail();
      } catch (err) {
        showToast(err.message || "Deste silinemedi.", "error");
      }
    });

    // Card list, Review & Quiz keyboard shortcuts
    document.addEventListener("keydown", (ev) => this._handleKeydown(ev));
  }

  _hasBlockingModalOpen() {
    return ["card-editor-modal", "settings-modal", "summary-modal", "word-popover"].some((id) => {
      const el = document.getElementById(id);
      return el && !el.classList.contains("hidden");
    });
  }

  _isEditableTarget(target) {
    if (!target) return false;
    const tag = (target.tagName || "").toUpperCase();
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || Boolean(target.isContentEditable);
  }

  _getDigitKey(ev) {
    if (ev.shiftKey) return "";
    if (["1", "2", "3", "4"].includes(ev.key)) return ev.key;
    if (ev.code === "Digit1" || ev.code === "Numpad1") return "1";
    if (ev.code === "Digit2" || ev.code === "Numpad2") return "2";
    if (ev.code === "Digit3" || ev.code === "Numpad3") return "3";
    if (ev.code === "Digit4" || ev.code === "Numpad4") return "4";
    return "";
  }

  _blurFocusedButton() {
    if (document.activeElement instanceof HTMLElement && document.activeElement.tagName === "BUTTON") {
      document.activeElement.blur();
    }
  }

  _handleKeydown(ev) {
    const view = document.getElementById("view-flashcards");
    if (!view || !view.classList.contains("active")) return;
    if (this._hasBlockingModalOpen()) return;
    if (ev.ctrlKey || ev.metaKey) return;

    const isEditable = this._isEditableTarget(ev.target);
    const keyLower = (ev.key || "").toLowerCase();

    if (this.inQuizMode) {
      this._handleQuizKeydown(ev, { isEditable, keyLower });
      return;
    }

    if (this.inReviewMode) {
      this._handleReviewKeydown(ev, { isEditable, keyLower });
      return;
    }

    this._handleCardListKeydown(ev, { isEditable, keyLower });
  }

  _handleReviewKeydown(ev, { isEditable, keyLower }) {
    if (isEditable) {
      if (ev.key === "Escape" && ev.target instanceof HTMLElement) {
        ev.preventDefault();
        ev.target.blur();
      }
      return;
    }
    if (ev.altKey) return;

    if (ev.key === "Escape") {
      ev.preventDefault();
      this.exitReview();
      return;
    }

    // Empty queue or completed review screen
    if (!this.reviewQueue.length || this.reviewIndex >= this.reviewQueue.length) {
      if (ev.key === "Enter" || ev.code === "Space") {
        ev.preventDefault();
        this.exitReview();
      }
      return;
    }

    const card = this.reviewQueue[this.reviewIndex];
    if (!card) return;

    if (ev.code === "Space") {
      ev.preventDefault();
      this.toggleReviewReveal();
      return;
    }

    if (ev.key === "Enter") {
      if (!this.reviewRevealed) {
        ev.preventDefault();
        this.revealReviewCard();
      } else if (!(ev.target instanceof HTMLElement && ev.target.hasAttribute("data-rate"))) {
        ev.preventDefault();
      }
      return;
    }

    if (ev.key === "Tab" && !ev.shiftKey) {
      ev.preventDefault();
      this.postponeReviewCard();
      return;
    }

    if (!ev.shiftKey && (keyLower === "d" || keyLower === "s")) {
      ev.preventDefault();
      this._speakWord(card.word);
      return;
    }

    if (!ev.shiftKey && keyLower === "e") {
      ev.preventDefault();
      this.editCurrentReviewCard();
      return;
    }

    if (this.reviewRevealed && !this.ratingInFlight) {
      const digit = this._getDigitKey(ev);
      if (digit === "1" || ev.key === "ArrowLeft") {
        ev.preventDefault();
        this.rateCurrentCard("again");
      } else if (digit === "2" || ev.key === "ArrowDown") {
        ev.preventDefault();
        this.rateCurrentCard("hard");
      } else if (digit === "3" || ev.key === "ArrowRight") {
        ev.preventDefault();
        this.rateCurrentCard("good");
      }
    }
  }

  _handleQuizKeydown(ev, { isEditable, keyLower }) {
    if (ev.key === "Escape") {
      ev.preventDefault();
      this.exitStudyModes();
      return;
    }

    if (!this.quiz.allCards.length) {
      if (!isEditable && ev.key === "Enter") {
        ev.preventDefault();
        this.exitStudyModes();
      }
      return;
    }

    // Quiz summary screen
    if (this.quiz.index >= this.quiz.queue.length) {
      if (isEditable || ev.altKey || ev.shiftKey) return;
      if (keyLower === "r") {
        ev.preventDefault();
        this._beginQuizRound(this.quiz.allCards);
      } else if (keyLower === "m" && this.quiz.missedCards.length) {
        ev.preventDefault();
        this.startQuiz({ scopeAll: this.quiz.scopeAll, customCards: [...this.quiz.missedCards] });
      }
      return;
    }

    const card = this.quiz.queue[this.quiz.index];
    if (!card) return;

    // Alt shortcuts work even while typing in the quiz answer input
    if (ev.altKey && !ev.shiftKey) {
      if (keyLower === "h" && !this.quiz.answered) {
        ev.preventDefault();
        this.revealQuizHint();
        return;
      }
      if (keyLower === "d" && this.quiz.mode !== "word") {
        ev.preventDefault();
        this._speakWord(card.word);
        return;
      }
      if (keyLower === "a" && !this.quiz.answered) {
        ev.preventDefault();
        this.submitQuizAnswer("", { skipped: true });
        return;
      }
      return;
    }

    if (this.quiz.answered) {
      if (ev.key === "Enter") {
        const activeId = ev.target?.id || "";
        if (activeId === "quiz-override-btn" || activeId === "quiz-speak-btn") return;
        ev.preventDefault();
        this.nextQuizQuestion();
        return;
      }
      if (isEditable) return;
      if (ev.code === "Space") {
        ev.preventDefault();
        this.nextQuizQuestion();
        return;
      }
      if (!ev.shiftKey && keyLower === "d" && this.quiz.mode !== "word") {
        ev.preventDefault();
        this._speakWord(card.word);
        return;
      }
      if (!ev.shiftKey && keyLower === "e" && !this.quiz.lastResult?.accepted && this.quiz.lastInput) {
        ev.preventDefault();
        this.overrideCurrentQuizAsCorrect();
      }
      return;
    }

    if (isEditable) return;

    if (this.quiz.mode === "choice") {
      const digit = this._getDigitKey(ev);
      if (["1", "2", "3", "4"].includes(digit)) {
        const idx = Number(digit) - 1;
        if (card.choices?.[idx]) {
          ev.preventDefault();
          this.submitQuizChoice(card.choices[idx]);
          return;
        }
      }
    }

    if (!ev.shiftKey && keyLower === "h") {
      ev.preventDefault();
      this.revealQuizHint();
    } else if (!ev.shiftKey && keyLower === "d" && this.quiz.mode !== "word") {
      ev.preventDefault();
      this._speakWord(card.word);
    } else if (ev.key === "Tab" && !ev.shiftKey) {
      ev.preventDefault();
      this.submitQuizAnswer("", { skipped: true });
    }
  }

  _handleCardListKeydown(ev, { isEditable, keyLower }) {
    if (isEditable) {
      if (ev.key === "Escape" && ev.target instanceof HTMLElement) {
        ev.preventDefault();
        ev.target.blur();
      }
      return;
    }
    if (ev.altKey || ev.shiftKey) return;

    if (ev.key === "Escape") {
      if (this.selectedCardIdx !== -1) {
        ev.preventDefault();
        this.selectedCardIdx = -1;
        this._syncSelectedCardRow();
      }
      return;
    }

    if (ev.key === "ArrowLeft" || ev.key === "ArrowRight") {
      if (this.decks.length > 1) {
        ev.preventDefault();
        this.stepDeck(ev.key === "ArrowRight" ? 1 : -1);
      }
      return;
    }

    if (ev.key === "ArrowDown" || keyLower === "j") {
      if (this.cards.length) {
        ev.preventDefault();
        this.stepSelectedCard(1);
      }
      return;
    }

    if (ev.key === "ArrowUp" || keyLower === "k") {
      if (this.cards.length) {
        ev.preventDefault();
        this.stepSelectedCard(-1);
      }
      return;
    }

    if (ev.key === "Enter") {
      const card = this.selectedCardIdx >= 0 ? this.cards[this.selectedCardIdx] : null;
      if (card && !(ev.target instanceof HTMLElement && ev.target.tagName === "BUTTON")) {
        ev.preventDefault();
        if (this.onOpenCardEditor) this.onOpenCardEditor(card);
      }
      return;
    }

    if (keyLower === "d") {
      const card = this.selectedCardIdx >= 0 ? this.cards[this.selectedCardIdx] : null;
      if (card) {
        ev.preventDefault();
        this._speakWord(card.word);
      }
      return;
    }

    if (keyLower === "r" && this.activeDeckId) {
      ev.preventDefault();
      this.startReview();
      return;
    }

    if (keyLower === "q" && this.activeDeckId && this.cards.length) {
      ev.preventDefault();
      this.startQuiz({ scopeAll: false });
      return;
    }

    if (keyLower === "n" && this.activeDeckId) {
      ev.preventDefault();
      const inp = document.getElementById("card-word-input");
      if (inp) {
        inp.focus();
        inp.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }
    }
  }

  stepDeck(delta) {
    if (!this.decks.length) return;
    const curIdx = this.decks.findIndex((d) => d.id === this.activeDeckId);
    const nextIdx =
      curIdx < 0
        ? 0
        : (curIdx + delta + this.decks.length) % this.decks.length;
    this._blurFocusedButton();
    this.selectDeck(this.decks[nextIdx].id);
  }

  stepSelectedCard(delta) {
    if (!this.cards.length) return;
    this._blurFocusedButton();
    if (this.selectedCardIdx < 0) {
      this.selectedCardIdx = delta >= 0 ? 0 : this.cards.length - 1;
    } else {
      this.selectedCardIdx = (this.selectedCardIdx + delta + this.cards.length) % this.cards.length;
    }
    this._syncSelectedCardRow({ scroll: true });
  }

  _syncSelectedCardRow({ scroll = false } = {}) {
    const list = document.getElementById("deck-cards-list");
    if (!list) return;
    const rows = Array.from(list.querySelectorAll(".fc-row[data-card-id]"));
    rows.forEach((row, idx) => {
      const active = idx === this.selectedCardIdx;
      row.classList.toggle("fc-row-selected", active);
      row.setAttribute("aria-selected", active ? "true" : "false");
      if (active && scroll) {
        row.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }
    });
  }

  syncEditedCard(updatedCard, { deletedId = null } = {}) {
    if (deletedId != null) {
      const rIdx = this.reviewQueue.findIndex((c) => c.id === deletedId);
      if (rIdx !== -1) {
        this.reviewQueue.splice(rIdx, 1);
        if (rIdx < this.reviewIndex) {
          this.reviewIndex = Math.max(0, this.reviewIndex - 1);
        } else if (rIdx === this.reviewIndex) {
          this.reviewRevealed = false;
        }
        if (this.inReviewMode) this._renderReviewCard();
      }
      return;
    }
    if (!updatedCard?.id) return;
    const rIdx = this.reviewQueue.findIndex((c) => c.id === updatedCard.id);
    if (rIdx !== -1) {
      this.reviewQueue[rIdx] = { ...this.reviewQueue[rIdx], ...updatedCard };
      if (this.inReviewMode && rIdx === this.reviewIndex) {
        this._renderReviewCard();
      }
    }
  }

  async refreshDecks({ reloadCards = true, selectDeckId = null } = {}) {
    try {
      this.decks = await apiFetch("/api/decks");
      this._renderDeckList();
      this._updateNavBadge();
      if (this.activeDeckId && !this.decks.some((d) => d.id === this.activeDeckId)) {
        this.activeDeckId = null;
      }
      if (selectDeckId && !this.inReviewMode && !this.inQuizMode && this.decks.some((d) => d.id === selectDeckId)) {
        await this.selectDeck(selectDeckId);
      } else if (!this.activeDeckId && !this.inQuizMode && this.decks.length) {
        await this.selectDeck(this.decks[0].id);
      } else if (this.activeDeckId) {
        this._updateDeckHeader();
        if (reloadCards && !this.inReviewMode && !this.inQuizMode) {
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
    this.selectedCardIdx = -1;
    this.inReviewMode = false;
    this.inQuizMode = false;
    this._renderDeckList();
    this._updateDeckHeader();
    document.getElementById("deck-cards-view")?.classList.remove("hidden");
    document.getElementById("deck-review-view")?.classList.add("hidden");
    document.getElementById("deck-quiz-view")?.classList.add("hidden");
    document.getElementById("add-card-form")?.classList.remove("hidden");
    document.getElementById("cards-shortcuts-bar")?.classList.remove("hidden");
    await this.loadCards(deckId);
  }

  _updateDeckHeader() {
    if (this.inQuizMode && this.quiz.scopeAll) {
      document.getElementById("active-deck-title").textContent = "Quiz Oyunu · Tüm Kartlarım";
      document.getElementById("active-deck-meta").textContent = `${this.quiz.allCards.length} quiz yapılabilir benzersiz kart`;
      document.getElementById("btn-start-quiz")?.classList.add("hidden");
      document.getElementById("btn-start-review")?.classList.add("hidden");
      document.getElementById("btn-back-to-cards")?.classList.remove("hidden");
      document.getElementById("btn-rename-deck")?.classList.add("hidden");
      document.getElementById("btn-delete-deck")?.classList.add("hidden");
      return;
    }

    const deck = this.decks.find((d) => d.id === this.activeDeckId);
    if (!deck) {
      this._renderEmptyDetail();
      return;
    }
    const studying = this.inReviewMode || this.inQuizMode;
    document.getElementById("active-deck-title").textContent = this.inQuizMode
      ? `Quiz Oyunu · ${deck.name}`
      : deck.name;
    document.getElementById("active-deck-meta").textContent = `${deck.card_count} kart · ${deck.due_count} tekrar bekliyor`;
    document.getElementById("btn-start-quiz")?.classList.toggle("hidden", studying || deck.card_count === 0);
    document.getElementById("btn-start-review")?.classList.toggle("hidden", studying);
    document.getElementById("btn-back-to-cards")?.classList.toggle("hidden", !studying);
    document.getElementById("btn-rename-deck")?.classList.toggle("hidden", studying);
    document.getElementById("btn-delete-deck")?.classList.toggle("hidden", studying);
  }

  _renderEmptyDetail() {
    this.selectedCardIdx = -1;
    document.getElementById("active-deck-title").textContent = "Bir deste seçin";
    document.getElementById("active-deck-meta").textContent = "";
    [
      "btn-start-quiz",
      "btn-start-review",
      "btn-back-to-cards",
      "btn-rename-deck",
      "btn-delete-deck",
      "add-card-form",
      "cards-shortcuts-bar",
    ].forEach((id) => {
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
      this.selectedCardIdx = -1;
      list.innerHTML = `<div class="empty-stage" style="padding:32px 12px;"><p>Bu destede henüz kart yok. Yukarıdaki formdan manuel kart ekleyebilirsiniz.</p></div>`;
      return;
    }
    if (this.selectedCardIdx >= this.cards.length) {
      this.selectedCardIdx = this.cards.length - 1;
    }

    list.innerHTML = this.cards
      .map((c, idx) => {
        const examples = Array.isArray(c.examples) ? c.examples : [];
        const hasImg = Boolean(c.image_url);
        const isSelected = idx === this.selectedCardIdx;
        return `
      <div class="fc-row fc-row-rich ${hasImg ? "" : "no-img"} ${isSelected ? "fc-row-selected" : ""}" data-card-id="${c.id}" data-card-idx="${idx}" aria-selected="${isSelected ? "true" : "false"}">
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
                  <div class="fc-example-item ${ex.from_song ? "fc-song-example" : ""}">
                    ${ex.from_song ? `<div class="fc-song-badge">♪ Şarkıdaki Cümle</div>` : ""}
                    <div class="fc-example-en">• ${escapeHtml(ex.text || "")}</div>
                    ${ex.translation ? `<div class="fc-example-tr">${escapeHtml(ex.translation)}</div>` : ""}
                  </div>`
                  )
                  .join("")}</div>`
              : ""
          }
        </div>
        <div style="display:flex;flex-direction:column;gap:6px;">
          <button type="button" class="btn btn-primary btn-sm" data-enrich-card="${c.id}" title="Şarkı bağlamıyla anlam, çeviri ve örnek cümleler üret (görsel üretmez)">Detaylandır</button>
          <button type="button" class="btn btn-sm" data-edit-card="${c.id}" title="Kartı büyüt, düzenle ve görseli oklarla seç">Düzenle / Görsel</button>
          <button type="button" class="btn btn-danger btn-sm" data-del-card="${c.id}">Sil</button>
        </div>
      </div>
    `;
      })
      .join("");

    // Clicking anywhere on a card expands it into the Card Editor modal
    list.querySelectorAll(".fc-row[data-card-id]").forEach((row) => {
      row.addEventListener("click", (ev) => {
        if (ev.target.closest("button")) return;
        this.selectedCardIdx = Number(row.dataset.cardIdx);
        this._syncSelectedCardRow();
        const id = Number(row.dataset.cardId);
        const card = this.cards.find((c) => c.id === id);
        if (card && this.onOpenCardEditor) this.onOpenCardEditor(card);
      });
    });

    list.querySelectorAll("[data-enrich-card]").forEach((btn) => {
      btn.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        const id = Number(btn.dataset.enrichCard);
        btn.disabled = true;
        btn.textContent = "Hazırlanıyor...";
        try {
          const res = await apiFetch(`/api/cards/${id}/enrich`, {
            method: "POST",
            body: { overwrite_meaning: true, generate_ai_image: false },
          });
          const label =
            res.provider && res.provider !== "free" && res.provider !== "cache"
              ? `${res.provider_label || "Yapay Zeka"} (şarkı bağlamı)`
              : "Zengin Sözlük";
          showToast(`Kart ${label} bağlamıyla güncellendi!`, "success");
          await this.loadCards(this.activeDeckId);
          if (this.onWordsChanged) this.onWordsChanged();
        } catch (err) {
          showToast(err.message || "Zenginleştirme başarısız.", "error");
          btn.disabled = false;
          btn.textContent = "Detaylandır";
        }
      });
    });

    list.querySelectorAll("[data-edit-card]").forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const id = Number(btn.dataset.editCard);
        const card = this.cards.find((c) => c.id === id);
        if (card && this.onOpenCardEditor) this.onOpenCardEditor(card);
      });
    });

    list.querySelectorAll("[data-del-card]").forEach((btn) => {
      btn.addEventListener("click", async (ev) => {
        ev.stopPropagation();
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
    this._blurFocusedButton();
    try {
      this.reviewQueue = await apiFetch(`/api/decks/${this.activeDeckId}/review`);
      this.reviewIndex = 0;
      this.reviewRevealed = false;
      this.ratingInFlight = false;
      this.inReviewMode = true;
      this.inQuizMode = false;
      document.getElementById("deck-cards-view")?.classList.add("hidden");
      document.getElementById("deck-quiz-view")?.classList.add("hidden");
      document.getElementById("deck-review-view")?.classList.remove("hidden");
      this._updateDeckHeader();
      this._renderReviewCard();
    } catch (err) {
      showToast(err.message || "Tekrar kuyruğu alınamadı.", "error");
    }
  }

  exitReview() {
    this.exitStudyModes();
  }

  exitStudyModes() {
    this._blurFocusedButton();
    this.inReviewMode = false;
    this.inQuizMode = false;
    this.ratingInFlight = false;
    document.getElementById("deck-cards-view")?.classList.remove("hidden");
    document.getElementById("deck-review-view")?.classList.add("hidden");
    document.getElementById("deck-quiz-view")?.classList.add("hidden");
    this._updateDeckHeader();
    if (this.activeDeckId) this.loadCards(this.activeDeckId);
  }

  revealReviewCard() {
    if (this.reviewRevealed) return;
    this.reviewRevealed = true;
    this._renderReviewCard();
  }

  toggleReviewReveal() {
    this.reviewRevealed = !this.reviewRevealed;
    this._renderReviewCard();
  }

  postponeReviewCard() {
    if (this.ratingInFlight || this.reviewIndex >= this.reviewQueue.length - 1) return;
    const [card] = this.reviewQueue.splice(this.reviewIndex, 1);
    if (!card) return;
    this.reviewQueue.push(card);
    this.reviewRevealed = false;
    showToast(`"${card.word}" oturum sonuna bırakıldı.`, "info", 2000);
    this._renderReviewCard();
  }

  editCurrentReviewCard() {
    const card = this.reviewQueue[this.reviewIndex];
    if (card && this.onOpenCardEditor) {
      this.onOpenCardEditor(card);
    }
  }

  async rateCurrentCard(rating) {
    const card = this.reviewQueue[this.reviewIndex];
    if (!card || this.ratingInFlight) return;
    this.ratingInFlight = true;
    document.querySelectorAll("#deck-review-view [data-rate]").forEach((b) => {
      b.disabled = true;
    });
    try {
      await apiFetch(`/api/cards/${card.id}/rate`, { method: "POST", body: { rating } });
      this.reviewIndex += 1;
      this.reviewRevealed = false;
      await this.refreshDecks({ reloadCards: false });
      this._renderReviewCard();
    } catch (err) {
      showToast(err.message || "Değerlendirme kaydedilemedi.", "error");
      document.querySelectorAll("#deck-review-view [data-rate]").forEach((b) => {
        b.disabled = false;
      });
    } finally {
      this.ratingInFlight = false;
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
          <button class="btn btn-primary" id="rev-done-back" type="button">Kart Listesine Dön <span class="kbd kbd-inline kbd-on-primary">Enter</span></button>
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
          <button class="btn btn-primary" id="rev-done-back" type="button">Kart Listesine Dön <span class="kbd kbd-inline kbd-on-primary">Enter</span></button>
        </div>
      `;
      document.getElementById("rev-done-back")?.addEventListener("click", () => this.exitReview());
      return;
    }

    const card = this.reviewQueue[this.reviewIndex];
    const examples = Array.isArray(card.examples) ? card.examples : [];
    const progressPct = Math.round((this.reviewIndex / this.reviewQueue.length) * 100);
    const canPostpone = this.reviewIndex < this.reviewQueue.length - 1;

    view.innerHTML = `
      <div class="review-shell">
        <div class="quiz-progress-track review-progress-track">
          <div class="quiz-progress-fill" style="width:${progressPct}%;"></div>
        </div>

        <div class="review-card">
          <div class="review-card-top">
            <span class="deck-sub">Kart <strong>${this.reviewIndex + 1} / ${this.reviewQueue.length}</strong> · Kutu ${card.box}/4</span>
            <div class="review-card-tools">
              <button type="button" class="btn btn-sm" id="rev-speak-btn" title="Telaffuzu dinle (D)">Dinle <span class="kbd kbd-inline">D</span></button>
              <button type="button" class="btn btn-sm" id="rev-edit-btn" title="Kartı düzenle (E)">Düzenle <span class="kbd kbd-inline">E</span></button>
              <button type="button" class="btn btn-sm" id="rev-postpone-btn" title="Oturum sonuna bırak (Tab)" ${canPostpone ? "" : "disabled"}>Sonraya <span class="kbd kbd-inline">Tab</span></button>
            </div>
          </div>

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
                      <div class="fc-example-item ${ex.from_song ? "fc-song-example" : ""}">
                        ${ex.from_song ? `<div class="fc-song-badge">♪ Şarkıdaki Cümle</div>` : ""}
                        <div class="fc-example-en">• ${escapeHtml(ex.text || "")}</div>
                        ${ex.translation ? `<div class="fc-example-tr">${escapeHtml(ex.translation)}</div>` : ""}
                      </div>`
                      )
                      .join("")}</div>`
                  : ""
              }
              <div class="rate-row">
                <button type="button" class="btn btn-danger review-rate-btn" data-rate="again" title="Tekrar (1 veya Sol Ok)">
                  <span>Tekrar</span>
                  <span class="review-rate-meta"><span class="kbd kbd-inline">1</span> <span class="kbd kbd-inline">←</span> · 10 dk</span>
                </button>
                <button type="button" class="btn btn-amber review-rate-btn" data-rate="hard" title="Zor (2 veya Aşağı Ok)">
                  <span>Zor</span>
                  <span class="review-rate-meta"><span class="kbd kbd-inline">2</span> <span class="kbd kbd-inline">↓</span> · 1 gün</span>
                </button>
                <button type="button" class="btn btn-primary review-rate-btn" data-rate="good" title="İyi (3 veya Sağ Ok)">
                  <span>İyi</span>
                  <span class="review-rate-meta"><span class="kbd kbd-inline kbd-on-primary">3</span> <span class="kbd kbd-inline kbd-on-primary">→</span> · 3+ gün</span>
                </button>
              </div>
              <div class="review-flip-row">
                <button type="button" class="btn btn-sm" id="rev-hide-answer" title="Ön yüze çevir (Space)">Ön Yüze Çevir <span class="kbd kbd-inline">Space</span></button>
              </div>
            `
              : `
              <div>
                <button type="button" class="btn btn-primary" id="rev-show-answer" title="Cevabı göster (Space veya Enter)">Cevabı Göster <span class="kbd kbd-inline kbd-on-primary">Space</span></button>
              </div>
            `
          }
        </div>

        <div class="shortcuts-box study-shortcuts-box" aria-label="Kart tekrarı klavye kısayolları">
          <span><span class="kbd">Space</span> / <span class="kbd">Enter</span> Cevabı göster · çevir</span>
          <span><span class="kbd">1</span> / <span class="kbd">←</span> Tekrar</span>
          <span><span class="kbd">2</span> / <span class="kbd">↓</span> Zor</span>
          <span><span class="kbd">3</span> / <span class="kbd">→</span> İyi</span>
          <span><span class="kbd">D</span> Dinle</span>
          <span><span class="kbd">Tab</span> Sonraya bırak</span>
          <span><span class="kbd">E</span> Düzenle</span>
          <span><span class="kbd">Esc</span> Kart listesi</span>
        </div>
      </div>
    `;

    document.getElementById("rev-show-answer")?.addEventListener("click", () => this.revealReviewCard());
    document.getElementById("rev-hide-answer")?.addEventListener("click", () => this.toggleReviewReveal());
    document.getElementById("rev-speak-btn")?.addEventListener("click", (ev) => {
      this._speakWord(card.word);
      ev.currentTarget?.blur();
    });
    document.getElementById("rev-edit-btn")?.addEventListener("click", (ev) => {
      ev.currentTarget?.blur();
      this.editCurrentReviewCard();
    });
    document.getElementById("rev-postpone-btn")?.addEventListener("click", (ev) => {
      ev.currentTarget?.blur();
      this.postponeReviewCard();
    });
    view.querySelectorAll("[data-rate]").forEach((btn) => {
      btn.addEventListener("click", () => this.rateCurrentCard(btn.dataset.rate));
    });
  }

  /* ---------------- Flashcard Quiz Game ---------------- */

  async startQuiz({ scopeAll = false, customCards = null } = {}) {
    if (!scopeAll && !this.activeDeckId && !customCards) {
      scopeAll = true;
    }
    this._blurFocusedButton();
    this.inReviewMode = false;
    this.inQuizMode = true;
    this.quiz.scopeAll = scopeAll;
    document.getElementById("deck-cards-view")?.classList.add("hidden");
    document.getElementById("deck-review-view")?.classList.add("hidden");
    document.getElementById("deck-quiz-view")?.classList.remove("hidden");

    if (Array.isArray(customCards)) {
      this.quiz.allCards = [...customCards];
      this.quiz.skippedNoMeaning = 0;
      this._beginQuizRound(customCards);
      this._updateDeckHeader();
      return;
    }

    try {
      const qs = new URLSearchParams();
      if (!scopeAll && this.activeDeckId) {
        qs.set("deck_id", String(this.activeDeckId));
      }
      const data = await apiFetch(`/api/quiz/cards${qs.toString() ? `?${qs.toString()}` : ""}`);
      this.quiz.scopeLabel = data.scope || (scopeAll ? "Tüm Kartlarım" : "Seçili Deste");
      this.quiz.allCards = data.cards || [];
      this.quiz.skippedNoMeaning = Number(data.skipped_no_meaning || 0);
      this._beginQuizRound(this.quiz.allCards);
      this._updateDeckHeader();
    } catch (err) {
      showToast(err.message || "Quiz kartları yüklenemedi.", "error");
      this.exitStudyModes();
    }
  }

  _beginQuizRound(pool) {
    const shuffled = [...pool];
    for (let i = shuffled.length - 1; i > 0; i -= 1) {
      const j = Math.floor(Math.random() * (i + 1));
      [shuffled[i], shuffled[j]] = [shuffled[j], shuffled[i]];
    }
    const limit = this.quiz.limit > 0 ? this.quiz.limit : shuffled.length;
    this.quiz.queue = shuffled.slice(0, Math.min(limit, shuffled.length));
    this.quiz.index = 0;
    this.quiz.score = 0;
    this.quiz.streak = 0;
    this.quiz.maxStreak = 0;
    this.quiz.correctCount = 0;
    this.quiz.wrongCount = 0;
    this.quiz.missedCards = [];
    this.quiz.hintLevel = 0;
    this.quiz.answered = false;
    this.quiz.lastResult = null;
    this.quiz.lastInput = "";
    this.quiz.checking = false;

    if (this.quiz.mode === "choice" && !this.quiz.queue.some((c) => Array.isArray(c.choices) && c.choices.length >= 4)) {
      this.quiz.mode = "meaning";
    }
    this._renderQuiz();
  }

  _buildLetterHint(text) {
    const clean = (text || "").trim();
    if (!clean) return "";
    return clean
      .split(/\s+/)
      .map((w) => {
        if (w.length <= 2) return w[0] + "_".repeat(Math.max(0, w.length - 1));
        return w[0] + " _".repeat(Math.min(w.length - 2, 7)) + " " + w[w.length - 1];
      })
      .join("   ");
  }

  _speakWord(word) {
    if (!word || !("speechSynthesis" in window)) return;
    try {
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(word);
      u.lang = "en-US";
      u.rate = 0.92;
      window.speechSynthesis.speak(u);
    } catch (_e) {}
  }

  async submitQuizAnswer(rawInput, { skipped = false } = {}) {
    const card = this.quiz.queue[this.quiz.index];
    if (!card || this.quiz.answered || this.quiz.checking) return;

    const answer = (rawInput || "").trim();
    if (!skipped && !answer) {
      document.getElementById("quiz-answer-input")?.focus();
      return;
    }

    if (skipped) {
      this.quiz.answered = true;
      this.quiz.lastInput = "";
      this.quiz.lastResult = {
        accepted: false,
        verdict: "wrong",
        similarity_pct: 0,
        matched_words: [],
        expected: this.quiz.mode === "word" ? card.word : card.display_meaning || card.meaning,
        feedback: `Atlandı — Doğru cevap: ${this.quiz.mode === "word" ? card.word : card.display_meaning || card.meaning}`,
      };
      this._applyQuizOutcome(card, false, { skipped: true });
      this._renderQuiz();
      return;
    }

    this.quiz.checking = true;
    const checkBtn = document.getElementById("quiz-submit-btn");
    if (checkBtn) checkBtn.disabled = true;

    try {
      const direction = this.quiz.mode === "word" ? "word" : "meaning";
      const res = await apiFetch("/api/quiz/check", {
        method: "POST",
        body: {
          card_id: card.id,
          answer,
          direction,
          word: card.word,
          meaning: card.meaning,
          details: card.details,
        },
      });
      this.quiz.answered = true;
      this.quiz.lastInput = answer;
      this.quiz.lastResult = res;
      this._applyQuizOutcome(card, Boolean(res.accepted), { verdict: res.verdict });
      this._renderQuiz();
    } catch (err) {
      showToast(err.message || "Cevap kontrol edilemedi.", "error");
    } finally {
      this.quiz.checking = false;
    }
  }

  submitQuizChoice(choiceText) {
    const card = this.quiz.queue[this.quiz.index];
    if (!card || this.quiz.answered) return;
    const expected = card.display_meaning || card.meaning || "";
    const accepted = choiceText.trim().toLowerCase() === expected.trim().toLowerCase();
    this.quiz.answered = true;
    this.quiz.lastInput = choiceText;
    this.quiz.lastResult = {
      accepted,
      verdict: accepted ? "exact" : "wrong",
      similarity_pct: accepted ? 100 : 0,
      matched_words: accepted ? [expected] : [],
      expected,
      feedback: accepted ? "Tam doğru!" : `Yanlış seçim — Doğru cevap: ${expected}`,
    };
    this._applyQuizOutcome(card, accepted, { verdict: accepted ? "exact" : "wrong" });
    this._renderQuiz();
  }

  _applyQuizOutcome(card, accepted, { verdict = "exact", skipped = false } = {}) {
    if (accepted) {
      this.quiz.correctCount += 1;
      this.quiz.streak += 1;
      this.quiz.maxStreak = Math.max(this.quiz.maxStreak, this.quiz.streak);
      const basePts = verdict === "exact" ? 100 : 85;
      const hintPenalty = this.quiz.hintLevel * 15;
      const streakBonus = Math.min(this.quiz.streak - 1, 5) * 10;
      this.quiz.score += Math.max(40, basePts - hintPenalty + streakBonus);
      if (this.quiz.syncSrs && card.id) {
        apiFetch(`/api/cards/${card.id}/rate`, { method: "POST", body: { rating: "good" } })
          .then(() => this.refreshDecks({ reloadCards: false }))
          .catch(() => {});
      }
    } else {
      this.quiz.wrongCount += 1;
      this.quiz.streak = 0;
      if (!this.quiz.missedCards.some((m) => m.id === card.id)) {
        this.quiz.missedCards.push(card);
      }
      if (this.quiz.syncSrs && !skipped && card.id) {
        apiFetch(`/api/cards/${card.id}/rate`, { method: "POST", body: { rating: "again" } })
          .then(() => this.refreshDecks({ reloadCards: false }))
          .catch(() => {});
      }
    }
  }

  overrideCurrentQuizAsCorrect() {
    const card = this.quiz.queue[this.quiz.index];
    if (!card || !this.quiz.answered || this.quiz.lastResult?.accepted) return;
    this.quiz.wrongCount = Math.max(0, this.quiz.wrongCount - 1);
    this.quiz.missedCards = this.quiz.missedCards.filter((m) => m.id !== card.id);
    this.quiz.lastResult = {
      ...this.quiz.lastResult,
      accepted: true,
      verdict: "close",
      feedback: "Eş anlamlı olarak doğru sayıldı!",
    };
    this._applyQuizOutcome(card, true, { verdict: "close" });
    this._renderQuiz();
  }

  revealQuizHint() {
    if (this.quiz.answered || this.quiz.hintLevel >= 2) return;
    this.quiz.hintLevel += 1;
    this._renderQuiz();
  }

  nextQuizQuestion() {
    if (!this.quiz.answered) return;
    this.quiz.index += 1;
    this.quiz.answered = false;
    this.quiz.lastResult = null;
    this.quiz.lastInput = "";
    this.quiz.hintLevel = 0;
    this._renderQuiz();
  }

  _computeQuizGrade(accuracy) {
    if (accuracy >= 95) return "S";
    if (accuracy >= 85) return "A";
    if (accuracy >= 70) return "B";
    if (accuracy >= 50) return "C";
    return "D";
  }

  _renderQuiz() {
    const view = document.getElementById("deck-quiz-view");
    if (!view) return;

    if (!this.quiz.allCards.length) {
      view.innerHTML = `
        <div class="empty-stage">
          <h3>Quiz yapılacak anlamlı kart bulunamadı</h3>
          <p>${
            this.quiz.skippedNoMeaning > 0
              ? `Bu kapsamda ${this.quiz.skippedNoMeaning} kartın Türkçe anlamı boş. Önce kartlara anlam ekleyin veya “Detaylandır” düğmesine basın.`
              : "Önce şarkılardan kelime yakalayın veya manuel kart ekleyin."
          }</p>
          <div style="display:flex;gap:10px;justify-content:center;flex-wrap:wrap;">
            ${
              !this.quiz.scopeAll
                ? `<button class="btn btn-amber" id="quiz-switch-all-btn" type="button">Tüm Kartlarla Quiz Yap</button>`
                : ""
            }
            <button class="btn btn-primary" id="quiz-empty-back" type="button">Kart Listesine Dön</button>
          </div>
        </div>
      `;
      document.getElementById("quiz-empty-back")?.addEventListener("click", () => this.exitStudyModes());
      document.getElementById("quiz-switch-all-btn")?.addEventListener("click", () => this.startQuiz({ scopeAll: true }));
      return;
    }

    const total = this.quiz.queue.length;
    const canChoice = this.quiz.allCards.length >= 4;

    // Summary screen when quiz finishes
    if (this.quiz.index >= total) {
      const answeredCount = this.quiz.correctCount + this.quiz.wrongCount;
      const accuracy = answeredCount > 0 ? Math.round((this.quiz.correctCount / answeredCount) * 100) : 100;
      const grade = this._computeQuizGrade(accuracy);

      view.innerHTML = `
        <div class="quiz-summary">
          <div class="summary-grade-big">${grade}</div>
          <h3 style="margin:0 0 4px;font-size:22px;">Quiz Tamamlandı!</h3>
          <p class="deck-sub" style="margin:0 0 18px;">${escapeHtml(this.quiz.scopeLabel)} · ${total} soru</p>

          <div class="stats-grid" style="grid-template-columns:repeat(auto-fit,minmax(120px,1fr));margin-bottom:18px;">
            <div class="stat-tile">
              <div class="stat-tile-label">Skor</div>
              <div class="stat-tile-val" style="color:var(--accent-emerald);">${this.quiz.score}</div>
            </div>
            <div class="stat-tile">
              <div class="stat-tile-label">Doğruluk</div>
              <div class="stat-tile-val">%${accuracy}</div>
            </div>
            <div class="stat-tile">
              <div class="stat-tile-label">Doğru / Yanlış</div>
              <div class="stat-tile-val">${this.quiz.correctCount} / ${this.quiz.wrongCount}</div>
            </div>
            <div class="stat-tile">
              <div class="stat-tile-label">En İyi Seri</div>
              <div class="stat-tile-val" style="color:var(--accent-amber);">${this.quiz.maxStreak}x</div>
            </div>
          </div>

          ${
            this.quiz.missedCards.length
              ? `
              <div class="quiz-missed-box">
                <div class="quiz-missed-title">Tekrar Edilmesi Gerekenler (${this.quiz.missedCards.length})</div>
                <div class="quiz-missed-list">
                  ${this.quiz.missedCards
                    .map(
                      (mc) => `
                    <div class="quiz-missed-row">
                      <strong>${escapeHtml(mc.word)}</strong>
                      <span>${escapeHtml(mc.display_meaning || mc.meaning || "—")}</span>
                    </div>
                  `
                    )
                    .join("")}
                </div>
              </div>
            `
              : `<div class="quiz-feedback ok" style="margin-bottom:16px;">Tüm soruları doğru bildin! Mükemmel hafıza!</div>`
          }

          <div style="display:flex;gap:10px;justify-content:center;flex-wrap:wrap;margin-top:14px;">
            ${
              this.quiz.missedCards.length
                ? `<button class="btn btn-amber" id="quiz-retry-missed" type="button" title="Yanlışlarla tekrar quiz (M)">Yanlışlarla Tekrar Quiz (${this.quiz.missedCards.length}) <span class="kbd kbd-inline">M</span></button>`
                : ""
            }
            <button class="btn btn-primary" id="quiz-restart-btn" type="button" title="Yeni quiz başlat (R)">Yeni Quiz (Karıştır) <span class="kbd kbd-inline kbd-on-primary">R</span></button>
            <button class="btn" id="quiz-done-back" type="button" title="Kart listesine dön (Esc)">Kart Listesine Dön <span class="kbd kbd-inline">Esc</span></button>
          </div>
        </div>
      `;

      document.getElementById("quiz-retry-missed")?.addEventListener("click", () => {
        const missed = [...this.quiz.missedCards];
        this.startQuiz({ scopeAll: this.quiz.scopeAll, customCards: missed });
      });
      document.getElementById("quiz-restart-btn")?.addEventListener("click", () => {
        this._beginQuizRound(this.quiz.allCards);
      });
      document.getElementById("quiz-done-back")?.addEventListener("click", () => this.exitStudyModes());
      return;
    }

    const card = this.quiz.queue[this.quiz.index];
    const progressPct = Math.round(((this.quiz.index + (this.quiz.answered ? 1 : 0)) / total) * 100);
    const res = this.quiz.lastResult;
    const examples = Array.isArray(card.examples) ? card.examples : [];

    const promptMain = this.quiz.mode === "word" ? card.display_meaning || card.meaning : card.word;
    const promptSub =
      this.quiz.mode === "word"
        ? "Bu Türkçe anlamın karşılığı olan yabancı kelimeyi yazın"
        : this.quiz.mode === "choice"
        ? "Doğru Türkçe anlamı seçin (1–4 tuşlarıyla da seçebilirsiniz)"
        : "Türkçe anlamını yazın — birebir yazmanız gerekmez, yakın anlam veya açıklamadaki anahtar kelimeler kabul edilir";

    const hintTarget = this.quiz.mode === "word" ? card.word : card.display_meaning || card.meaning;

    view.innerHTML = `
      <div class="quiz-shell">
        <!-- Quiz Mode & Settings Bar -->
        <div class="quiz-controls-bar">
          <div class="segmented" role="group" aria-label="Quiz modu">
            <button type="button" class="seg-btn ${this.quiz.mode === "meaning" ? "active emerald" : ""}" data-qmode="meaning">Anlamını Yaz (TR)</button>
            <button type="button" class="seg-btn ${this.quiz.mode === "word" ? "active emerald" : ""}" data-qmode="word">Kelimeyi Yaz</button>
            ${
              canChoice
                ? `<button type="button" class="seg-btn ${this.quiz.mode === "choice" ? "active emerald" : ""}" data-qmode="choice">4 Şık</button>`
                : ""
            }
          </div>

          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <select class="select" id="quiz-limit-select" style="width:auto;padding:5px 10px;font-size:12.5px;" aria-label="Soru sayısı">
              <option value="10" ${this.quiz.limit === 10 ? "selected" : ""}>10 Soru</option>
              <option value="20" ${this.quiz.limit === 20 ? "selected" : ""}>20 Soru</option>
              <option value="0" ${this.quiz.limit === 0 ? "selected" : ""}>Tümü (${this.quiz.allCards.length})</option>
            </select>
            ${
              this.activeDeckId
                ? `<button type="button" class="btn btn-sm" id="quiz-toggle-scope">${this.quiz.scopeAll ? "Sadece Seçili Deste" : "Tüm Kartlarım"}</button>`
                : ""
            }
            <label class="quiz-srs-toggle" title="Cevaplarınızı 5 kutulu aralıklı tekrar sistemine de işler">
              <input type="checkbox" id="quiz-sync-srs" ${this.quiz.syncSrs ? "checked" : ""} />
              <span>SRS’e işle</span>
            </label>
          </div>
        </div>

        <!-- Quiz HUD & Progress -->
        <div class="quiz-hud">
          <span>Soru <strong>${this.quiz.index + 1} / ${total}</strong></span>
          <span>Skor: <strong style="color:var(--accent-emerald);">${this.quiz.score}</strong></span>
          <span>Seri: <strong style="color:var(--accent-amber);">${this.quiz.streak}x</strong></span>
          <span>Doğru: <strong>${this.quiz.correctCount}</strong> · Yanlış: <strong>${this.quiz.wrongCount}</strong></span>
        </div>
        <div class="quiz-progress-track">
          <div class="quiz-progress-fill" style="width:${progressPct}%;"></div>
        </div>

        <!-- Active Quiz Card -->
        <div class="quiz-card">
          <div class="quiz-card-top">
            <span class="deck-sub">Kutu ${card.box}/4</span>
            ${
              this.quiz.mode !== "word"
                ? `<button type="button" class="btn btn-sm" id="quiz-speak-btn" title="Telaffuzu dinle (${this.quiz.mode === "choice" ? "D" : "Alt+D"})">Dinle <span class="kbd kbd-inline">${this.quiz.mode === "choice" ? "D" : "Alt+D"}</span></button>`
                : ""
            }
          </div>

          <h3 class="quiz-prompt-word">${escapeHtml(promptMain)}</h3>
          <p class="quiz-prompt-hint">${escapeHtml(promptSub)}</p>

          ${
            this.quiz.hintLevel >= 1 && !this.quiz.answered
              ? `
              <div class="quiz-hint-box">
                ${card.image_url ? `<img class="quiz-hint-img" src="${escapeHtml(card.image_url)}" alt="${escapeHtml(card.word)}" />` : ""}
                ${
                  card.sentence
                    ? `<div class="quiz-hint-sentence">Şarkıdan ipucu: “${escapeHtml(
                        this.quiz.mode === "word"
                          ? card.sentence.replace(new RegExp(card.word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "ig"), "_____")
                          : card.sentence
                      )}”</div>`
                    : ""
                }
                ${
                  this.quiz.hintLevel >= 2
                    ? `<div class="quiz-hint-letters">Harf ipucu: <code>${escapeHtml(this._buildLetterHint(hintTarget))}</code></div>`
                    : ""
                }
              </div>
            `
              : ""
          }

          ${
            !this.quiz.answered
              ? this.quiz.mode === "choice" && Array.isArray(card.choices) && card.choices.length >= 4
                ? `
                  <div class="quiz-choices-grid">
                    ${card.choices
                      .map(
                        (opt, i) => `
                      <button type="button" class="choice-btn quiz-choice-btn" data-qchoice="${escapeHtml(opt)}">
                        <span class="kbd">${i + 1}</span>
                        <span>${escapeHtml(opt)}</span>
                      </button>
                    `
                      )
                      .join("")}
                  </div>
                  <div class="quiz-aux-row">
                    <button type="button" class="btn btn-sm" id="quiz-hint-btn">${this.quiz.hintLevel === 0 ? "İpucu Göster" : "Daha Fazla İpucu"}</button>
                    <button type="button" class="btn btn-sm" id="quiz-skip-btn">Bilmiyorum</button>
                  </div>
                `
                : `
                  <form id="quiz-answer-form" class="quiz-input-row">
                    <input
                      type="text"
                      class="input quiz-input"
                      id="quiz-answer-input"
                      placeholder="${this.quiz.mode === "word" ? "Yabancı kelimeyi yazın..." : "Türkçe anlamını veya açıklamasını yazın..."}"
                      autocomplete="off"
                    />
                    <button type="submit" class="btn btn-primary" id="quiz-submit-btn">Kontrol Et</button>
                  </form>
                  <div class="quiz-aux-row">
                    <button type="button" class="btn btn-sm" id="quiz-hint-btn">${
                      this.quiz.hintLevel === 0 ? "İpucu (Cümle / Görsel)" : this.quiz.hintLevel === 1 ? "Harf İpucu Göster" : "İpuçları Açık"
                    }</button>
                    <button type="button" class="btn btn-sm" id="quiz-skip-btn">Bilmiyorum / Cevabı Gör</button>
                  </div>
                `
              : `
                <!-- Verdict & Card Reveal -->
                <div class="quiz-feedback ${res?.accepted ? (res.verdict === "exact" ? "ok" : "close") : "bad"}">
                  <div class="quiz-feedback-head">
                    <strong>${
                      res?.accepted
                        ? res.verdict === "exact"
                          ? "Doğru!"
                          : res.verdict === "close"
                          ? "Yakın Eşleşme — Doğru!"
                          : "Anahtar Kelimelerle Doğru!"
                        : "Bu Sefer Olmadı"
                    }</strong>
                    ${
                      res?.similarity_pct
                        ? `<span class="quiz-sim-pill">%${res.similarity_pct} eşleşme</span>`
                        : ""
                    }
                  </div>
                  ${
                    this.quiz.lastInput
                      ? `<div class="quiz-your-answer">Senin cevabın: <strong>${escapeHtml(this.quiz.lastInput)}</strong></div>`
                      : ""
                  }
                  <div>${escapeHtml(res?.feedback || "")}</div>
                </div>

                <div class="quiz-reveal-box">
                  ${card.image_url ? `<img class="review-image" src="${escapeHtml(card.image_url)}" alt="${escapeHtml(card.word)}" />` : ""}
                  <div class="review-meaning-box">
                    <span style="color:var(--ink-primary);">${escapeHtml(card.word)}</span>
                    <span style="color:var(--ink-muted);margin:0 8px;">→</span>
                    <span>${escapeHtml(card.meaning || card.display_meaning || "Anlam girilmemiş")}</span>
                  </div>
                  ${card.sentence ? `<p class="review-sentence">“${escapeHtml(card.sentence)}”</p>` : ""}
                  ${card.details ? `<p class="review-details">${escapeHtml(card.details)}</p>` : ""}
                  ${
                    examples.length
                      ? `<div class="fc-examples" style="text-align:left;">${examples
                          .slice(0, 2)
                          .map(
                            (ex) => `
                          <div class="fc-example-item ${ex.from_song ? "fc-song-example" : ""}">
                            ${ex.from_song ? `<div class="fc-song-badge">♪ Şarkıdaki Cümle</div>` : ""}
                            <div class="fc-example-en">• ${escapeHtml(ex.text || "")}</div>
                            ${ex.translation ? `<div class="fc-example-tr">${escapeHtml(ex.translation)}</div>` : ""}
                          </div>`
                          )
                          .join("")}</div>`
                      : ""
                  }
                </div>

                <div class="quiz-next-row">
                  ${
                    !res?.accepted && this.quiz.lastInput
                      ? `<button type="button" class="btn btn-amber btn-sm" id="quiz-override-btn" title="Eş anlamlı olarak doğru say (E)">Eş Anlamlıydı — Doğru Say <span class="kbd kbd-inline">E</span></button>`
                      : ""
                  }
                  <button type="button" class="btn btn-primary" id="quiz-next-btn">
                    ${this.quiz.index + 1 >= total ? "Sonucu Gör" : "Sonraki Soru"} <span class="kbd kbd-inline kbd-on-primary">Enter</span>
                  </button>
                </div>
              `
          }
        </div>

        <div class="shortcuts-box study-shortcuts-box quiz-shortcuts-box" aria-label="Quiz klavye kısayolları">
          ${
            this.quiz.mode === "choice"
              ? `<span><span class="kbd">1–4</span> Şık seç</span>
                 <span><span class="kbd">H</span> İpucu</span>
                 <span><span class="kbd">D</span> Dinle</span>
                 <span><span class="kbd">Tab</span> Bilmiyorum</span>`
              : `<span><span class="kbd">Enter</span> Kontrol et / Sonraki</span>
                 <span><span class="kbd">Alt+H</span> İpucu</span>
                 ${this.quiz.mode !== "word" ? `<span><span class="kbd">Alt+D</span> Dinle</span>` : ""}
                 <span><span class="kbd">Alt+A</span> Bilmiyorum</span>`
          }
          ${this.quiz.answered ? `<span><span class="kbd">Space</span> / <span class="kbd">Enter</span> Sonraki</span>` : ""}
          <span><span class="kbd">Esc</span> Kart listesi</span>
        </div>
      </div>
    `;

    // Wire quiz events
    view.querySelectorAll("[data-qmode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextMode = btn.dataset.qmode;
        if (nextMode === this.quiz.mode) return;
        this.quiz.mode = nextMode;
        this._beginQuizRound(this.quiz.allCards);
      });
    });

    document.getElementById("quiz-limit-select")?.addEventListener("change", (ev) => {
      this.quiz.limit = Number(ev.target.value) || 0;
      this._beginQuizRound(this.quiz.allCards);
    });

    document.getElementById("quiz-toggle-scope")?.addEventListener("click", () => {
      this.startQuiz({ scopeAll: !this.quiz.scopeAll });
    });

    document.getElementById("quiz-sync-srs")?.addEventListener("change", (ev) => {
      this.quiz.syncSrs = Boolean(ev.target.checked);
    });

    document.getElementById("quiz-speak-btn")?.addEventListener("click", (ev) => {
      this._speakWord(card.word);
      ev.currentTarget?.blur();
    });

    document.getElementById("quiz-answer-form")?.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const val = document.getElementById("quiz-answer-input")?.value || "";
      this.submitQuizAnswer(val);
    });

    view.querySelectorAll("[data-qchoice]").forEach((btn) => {
      btn.addEventListener("click", () => this.submitQuizChoice(btn.dataset.qchoice || ""));
    });

    document.getElementById("quiz-hint-btn")?.addEventListener("click", () => {
      this.revealQuizHint();
    });

    document.getElementById("quiz-skip-btn")?.addEventListener("click", () => {
      this.submitQuizAnswer("", { skipped: true });
    });

    document.getElementById("quiz-override-btn")?.addEventListener("click", () => {
      this.overrideCurrentQuizAsCorrect();
    });

    document.getElementById("quiz-next-btn")?.addEventListener("click", () => {
      this.nextQuizQuestion();
    });

    if (!this.quiz.answered) {
      const inp = document.getElementById("quiz-answer-input");
      if (inp) inp.focus();
    } else {
      const nextBtn = document.getElementById("quiz-next-btn");
      if (nextBtn) nextBtn.focus();
    }
  }
}
