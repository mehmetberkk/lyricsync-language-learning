/**
 * My Spotify Playlists & Playlist-Synced Vocabulary View:
 * - Displays user's Spotify playlists + Liked Songs synced into local SQLite
 * - Shows track-by-track saved word counts
 * - Plays any track directly on Spotify OR bridges seamlessly to YouTube while preserving playlist word sync
 * - Saves words directly to a playlist's synced deck (with instant auto-translate) & launches SRS review for that playlist
 */

import { apiFetch, escapeHtml, formatTime, showToast } from "./api.js";

export class PlaylistsView {
  constructor({ onPlayOnSpotify, onPlayOnYouTube, onReviewDeck, onConnectSpotify, onOpenCardEditor, onDecksChanged }) {
    this.onPlayOnSpotify = onPlayOnSpotify;
    this.onPlayOnYouTube = onPlayOnYouTube;
    this.onReviewDeck = onReviewDeck;
    this.onConnectSpotify = onConnectSpotify;
    this.onOpenCardEditor = onOpenCardEditor;
    this.onDecksChanged = onDecksChanged;

    this.connected = false;
    this.user = null;
    this.playlists = [];
    this.selectedPlaylistId = null;
    this.activeDetail = null;
    this.subTab = "tracks"; // 'tracks' | 'words'
    this.filterText = "";
    this.trackFilterText = "";
    this.syncing = false;
    this.addingWord = false;

    this._bindEvents();
  }

  _bindEvents() {
    document.getElementById("pl-sync-btn")?.addEventListener("click", () => this.syncFromSpotify(true));
    document.getElementById("pl-setup-connect-btn")?.addEventListener("click", async () => {
      const cidInput = document.getElementById("pl-client-id-input");
      const cid = cidInput?.value.trim() || "";
      if (cid) {
        await apiFetch("/api/settings", { method: "PUT", body: { spotify_client_id: cid } });
      }
      if (this.onConnectSpotify) await this.onConnectSpotify();
    });

    document.getElementById("pl-copy-redirect-btn")?.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText("http://127.0.0.1:8888/callback");
        showToast("Redirect URI panoya kopyalandı!", "success");
      } catch (_e) {
        showToast("http://127.0.0.1:8888/callback", "info");
      }
    });

    document.getElementById("pl-search-input")?.addEventListener("input", (ev) => {
      this.filterText = ev.target.value.trim().toLowerCase();
      this._renderPlaylistSidebar();
    });

    document.getElementById("pl-subtab-tracks")?.addEventListener("click", () => {
      this.subTab = "tracks";
      this._renderDetailBody();
    });
    document.getElementById("pl-subtab-words")?.addEventListener("click", () => {
      this.subTab = "words";
      this._renderDetailBody();
    });

    document.getElementById("pl-review-btn")?.addEventListener("click", () => {
      const deckId = this.activeDetail?.playlist?.deck_id;
      if (deckId && this.onReviewDeck) this.onReviewDeck(deckId);
    });

    document.getElementById("pl-word-translate-btn")?.addEventListener("click", async () => {
      const wordEl = document.getElementById("pl-word-input");
      const meaningEl = document.getElementById("pl-meaning-input");
      const word = wordEl?.value.trim() || "";
      if (!word) return;
      try {
        const res = await apiFetch(`/api/dictionary?word=${encodeURIComponent(word)}&source_lang=en`);
        if (res.translation) {
          meaningEl.value = res.translation;
          showToast(`Çeviri bulundu: ${res.translation}`, "success");
        } else if (res.definitions?.[0]?.definition) {
          meaningEl.value = res.definitions[0].definition.slice(0, 120);
        } else {
          showToast("Otomatik çeviri bulunamadı, anlamı elle girebilirsiniz.", "info");
        }
      } catch (_e) {
        showToast("Çeviri servisine ulaşılamadı.", "error");
      }
    });

    document.getElementById("pl-add-word-form")?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      if (!this.selectedPlaylistId || this.addingWord) return;
      const wordEl = document.getElementById("pl-word-input");
      const meaningEl = document.getElementById("pl-meaning-input");
      const sentEl = document.getElementById("pl-sentence-input");
      const trackSel = document.getElementById("pl-track-select");
      const selectedOpt = trackSel?.selectedOptions?.[0];

      const word = wordEl.value.trim();
      if (!word) return;
      const submitBtn = ev.currentTarget?.querySelector('button[type="submit"]');
      this.addingWord = true;
      if (submitBtn) submitBtn.disabled = true;
      try {
        const res = await apiFetch(`/api/spotify/playlists/${encodeURIComponent(this.selectedPlaylistId)}/words`, {
          method: "POST",
          body: {
            word,
            meaning: meaningEl.value.trim(),
            sentence: sentEl.value.trim(),
            track_id: selectedOpt?.value || "",
            artist: selectedOpt?.dataset?.artist || "",
            title: selectedOpt?.dataset?.title || "",
            auto_enrich: true,
          },
        });
        wordEl.value = "";
        meaningEl.value = "";
        sentEl.value = "";
        const extra = (res.synced_playlists || []).map((p) => p.playlist_name);
        const extraNote = extra.length ? ` (+ ${extra.join(", ")} ile senkronlandı)` : "";
        showToast(`"${word}" çalma listesine kaydedildi${extraNote} — örnekler ve görsel hazırlanıyor...`, "success");
        await this.refresh({ keepSelection: true });
        if (this.onDecksChanged) this.onDecksChanged();
        window.setTimeout(() => {
          if (this.selectedPlaylistId) this.selectPlaylist(this.selectedPlaylistId);
        }, 3200);
      } catch (err) {
        showToast(err.message || "Kelime kaydedilemedi.", err.status === 409 ? "info" : "error");
      } finally {
        this.addingWord = false;
        if (submitBtn) submitBtn.disabled = false;
      }
    });
  }

  async refresh({ keepSelection = true, clientId = "" } = {}) {
    try {
      const data = await apiFetch("/api/spotify/playlists");
      this.connected = Boolean(data.connected);
      this.playlists = data.playlists || [];

      if (this.connected && !this.user) {
        const me = await apiFetch("/api/spotify/me");
        if (me.status === "ok") this.user = me;
      } else if (!this.connected) {
        this.user = null;
      }

      const cidInput = document.getElementById("pl-client-id-input");
      if (cidInput && clientId && !cidInput.value) cidInput.value = clientId;

      this._updateOnboardingVisibility();
      this._updateNavBadge();
      this._renderUserHeader();
      this._renderPlaylistSidebar();

      if (this.playlists.length) {
        const targetId =
          keepSelection && this.selectedPlaylistId && this.playlists.some((p) => p.id === this.selectedPlaylistId)
            ? this.selectedPlaylistId
            : this.playlists[0].id;
        await this.selectPlaylist(targetId);
      } else {
        this.selectedPlaylistId = null;
        this.activeDetail = null;
      }
    } catch (_e) {}
  }

  async syncFromSpotify(force = false) {
    if (this.syncing) return;
    this.syncing = true;
    const btn = document.getElementById("pl-sync-btn");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Senkronlanıyor...";
    }
    try {
      const res = await apiFetch(`/api/spotify/playlists/sync?force=${force ? "true" : "false"}`, {
        method: "POST",
      });
      if (res.status !== "ok") {
        showToast(res.message || "Spotify listeleri senkronlanamadı.", "error");
        return;
      }
      showToast(
        `${res.playlist_count} çalma listesi ve ${res.track_count} şarkı senkronlandı${
          res.synced_cards ? ` (+${res.synced_cards} kelime eşleştirildi)` : ""
        }!`,
        "success",
        4000
      );
      await this.refresh({ keepSelection: true });
      if (this.onDecksChanged) this.onDecksChanged();
    } catch (err) {
      showToast(err.message || "Senkronizasyon hatası.", "error");
    } finally {
      this.syncing = false;
      if (btn) {
        btn.disabled = false;
        btn.textContent = "Listeleri Senkronla";
      }
    }
  }

  _updateOnboardingVisibility() {
    const setupCard = document.getElementById("pl-setup-card");
    const workspace = document.getElementById("pl-workspace");
    const showSetup = !this.connected && this.playlists.length === 0;
    setupCard?.classList.toggle("hidden", !showSetup);
    workspace?.classList.toggle("hidden", showSetup);
  }

  _updateNavBadge() {
    const badge = document.getElementById("nav-pl-badge");
    if (!badge) return;
    badge.textContent = String(this.playlists.length);
    badge.classList.toggle("hidden", this.playlists.length === 0);
  }

  _renderUserHeader() {
    const nameEl = document.getElementById("pl-user-name");
    const subEl = document.getElementById("pl-user-sub");
    if (nameEl) {
      nameEl.textContent = this.user?.display_name || (this.connected ? "Spotify Bağlı" : "Çevrimdışı Önbellek");
    }
    if (subEl) {
      subEl.textContent = `${this.playlists.length} çalma listesi senkronlu`;
    }
  }

  _renderPlaylistSidebar() {
    const list = document.getElementById("pl-sidebar-list");
    if (!list) return;

    const filtered = this.playlists.filter(
      (p) => !this.filterText || p.name.toLowerCase().includes(this.filterText)
    );

    if (!filtered.length) {
      list.innerHTML = `
        <div class="empty-stage" style="padding:24px 8px;">
          <p>${this.connected ? "Henüz çalma listen çekilmedi. Yukarıdan 'Listeleri Senkronla'ya tıkla." : "Eşleşen çalma listesi yok."}</p>
        </div>
      `;
      return;
    }

    list.innerHTML = filtered
      .map(
        (pl) => `
      <button type="button" class="pl-list-item ${pl.id === this.selectedPlaylistId ? "active" : ""}" data-pl-id="${escapeHtml(pl.id)}">
        ${
          pl.image_url
            ? `<img class="pl-mini-cover" src="${escapeHtml(pl.image_url)}" alt="" />`
            : `<div class="pl-mini-cover pl-mini-placeholder">♪</div>`
        }
        <div style="min-width:0;flex:1;">
          <div class="deck-name">${escapeHtml(pl.name)}</div>
          <div class="deck-sub">${pl.track_count} şarkı · ${pl.word_count} kelime</div>
        </div>
        ${
          pl.word_count > 0
            ? `<span class="pl-word-pill">${pl.word_count}</span>`
            : ""
        }
      </button>
    `
      )
      .join("");

    list.querySelectorAll("[data-pl-id]").forEach((btn) => {
      btn.addEventListener("click", () => this.selectPlaylist(btn.dataset.plId));
    });
  }

  async selectPlaylist(playlistId) {
    this.selectedPlaylistId = playlistId;
    this._renderPlaylistSidebar();
    try {
      this.activeDetail = await apiFetch(`/api/spotify/playlists/${encodeURIComponent(playlistId)}`);
      this._renderDetailHeader();
      this._populateTrackSelect();
      this._renderDetailBody();
    } catch (err) {
      showToast(err.message || "Çalma listesi yüklenemedi.", "error");
    }
  }

  _renderDetailHeader() {
    const pl = this.activeDetail?.playlist;
    if (!pl) return;
    const cover = document.getElementById("pl-detail-cover");
    if (cover) {
      if (pl.image_url) {
        cover.src = pl.image_url;
        cover.classList.remove("hidden");
      } else {
        cover.classList.add("hidden");
      }
    }
    document.getElementById("pl-detail-title").textContent = pl.name;
    document.getElementById("pl-detail-meta").textContent =
      `${pl.track_count} şarkı · ${pl.word_count} senkronlu kelime · ${pl.due_count} tekrar bekliyor`;
    const revBtn = document.getElementById("pl-review-btn");
    if (revBtn) {
      revBtn.disabled = pl.word_count === 0;
      revBtn.textContent = pl.due_count > 0 ? `Listeyi Tekrar Et (${pl.due_count})` : "Listenin Kelimelerini Çalış";
    }
  }

  _populateTrackSelect() {
    const sel = document.getElementById("pl-track-select");
    if (!sel) return;
    const tracks = this.activeDetail?.tracks || [];
    sel.innerHTML =
      `<option value="">— Genel (Liste geneli) —</option>` +
      tracks
        .map(
          (t) =>
            `<option value="${escapeHtml(t.track_id)}" data-artist="${escapeHtml(t.artist)}" data-title="${escapeHtml(t.title)}">${escapeHtml(
              t.artist
            )} — ${escapeHtml(t.title)}</option>`
        )
        .join("");
  }

  _renderDetailBody() {
    const tracksTabBtn = document.getElementById("pl-subtab-tracks");
    const wordsTabBtn = document.getElementById("pl-subtab-words");
    const tracksPanel = document.getElementById("pl-tracks-panel");
    const wordsPanel = document.getElementById("pl-words-panel");

    tracksTabBtn?.classList.toggle("active", this.subTab === "tracks");
    wordsTabBtn?.classList.toggle("active", this.subTab === "words");
    tracksPanel?.classList.toggle("hidden", this.subTab !== "tracks");
    wordsPanel?.classList.toggle("hidden", this.subTab !== "words");

    const tracks = this.activeDetail?.tracks || [];
    const cards = this.activeDetail?.cards || [];
    if (tracksTabBtn) tracksTabBtn.textContent = `Şarkılar (${tracks.length})`;
    if (wordsTabBtn) wordsTabBtn.textContent = `Kaydedilen Kelimeler (${cards.length})`;

    if (this.subTab === "tracks") {
      this._renderTracksList(tracks);
    } else {
      this._renderWordsList(cards);
    }
  }

  _renderTracksList(tracks) {
    const wrap = document.getElementById("pl-tracks-list");
    if (!wrap) return;
    if (!tracks.length) {
      wrap.innerHTML = `<div class="empty-stage" style="padding:32px 12px;"><p>Bu çalma listesinde henüz şarkı bulunamadı.</p></div>`;
      return;
    }

    const plId = this.activeDetail?.playlist?.id || "";
    const contextUri = plId && plId !== "liked_songs" ? `spotify:playlist:${plId}` : "";

    wrap.innerHTML = tracks
      .map(
        (t, idx) => `
      <div class="pl-track-row" data-pl-row="${idx}" title="Spotify'da çalmak için tıklayın">
        ${
          t.album_art
            ? `<img class="pl-track-art" src="${escapeHtml(t.album_art)}" alt="" loading="lazy" />`
            : `<div class="pl-track-art pl-mini-placeholder">♪</div>`
        }
        <div style="min-width:0;flex:1;">
          <div class="deck-name" title="${escapeHtml(t.title)}">${escapeHtml(t.title)}</div>
          <div class="deck-sub">${escapeHtml(t.artist)}${t.album ? ` · ${escapeHtml(t.album)}` : ""} · ${formatTime(t.duration_ms)}</div>
        </div>
        ${
          t.word_count > 0
            ? `<span class="pl-word-pill" title="Bu şarkıdan kaydedilen kelime">${t.word_count} kelime</span>`
            : ""
        }
        <div class="pl-track-actions">
          <button type="button" class="btn btn-primary btn-sm" data-play-sp="${idx}" title="Spotify'da başlat ve senkron oyna">Spotify’da Çal</button>
          <button type="button" class="btn btn-sm" data-play-yt="${idx}" title="YouTube üzerinden dikte oyna (kelimeler yine bu listeye senkronlanır)">YouTube’da Oyna</button>
          <button type="button" class="btn btn-sm" data-quick-word="${idx}" title="Bu şarkıdan kelime kaydet">+ Kelime</button>
        </div>
      </div>
    `
      )
      .join("");

    wrap.querySelectorAll("[data-pl-row]").forEach((row) => {
      row.addEventListener("click", (ev) => {
        if (ev.target.closest("button")) return;
        const t = tracks[Number(row.dataset.plRow)];
        if (t && this.onPlayOnSpotify) {
          this.onPlayOnSpotify({
            track: t,
            playlistId: plId,
            contextUri,
          });
        }
      });
    });

    wrap.querySelectorAll("[data-play-sp]").forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const t = tracks[Number(btn.dataset.playSp)];
        if (t && this.onPlayOnSpotify) {
          this.onPlayOnSpotify({
            track: t,
            playlistId: plId,
            contextUri,
          });
        }
      });
    });

    wrap.querySelectorAll("[data-play-yt]").forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const t = tracks[Number(btn.dataset.playYt)];
        if (t && this.onPlayOnYouTube) {
          this.onPlayOnYouTube({
            track: t,
            playlistId: plId,
          });
        }
      });
    });

    wrap.querySelectorAll("[data-quick-word]").forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const t = tracks[Number(btn.dataset.quickWord)];
        if (!t) return;
        this.subTab = "words";
        this._renderDetailBody();
        const sel = document.getElementById("pl-track-select");
        if (sel) sel.value = t.track_id;
        document.getElementById("pl-word-input")?.focus();
      });
    });
  }

  _renderWordsList(cards) {
    const wrap = document.getElementById("pl-words-list");
    if (!wrap) return;
    if (!cards.length) {
      wrap.innerHTML = `
        <div class="empty-stage" style="padding:28px 12px;">
          <p>Bu çalma listesinde henüz kaydedilmiş kelime yok. Yukarıdan kelime ekleyebilir veya listedeki herhangi bir şarkıyı oynarken kelimeye tıklayarak otomatik senkronlayabilirsin.</p>
        </div>
      `;
      return;
    }

    wrap.innerHTML = cards
      .map((c) => {
        const examples = Array.isArray(c.examples) ? c.examples : [];
        const hasImg = Boolean(c.image_url);
        return `
      <div class="fc-row fc-row-rich ${hasImg ? "" : "no-img"}" data-pl-card-id="${c.id}">
        ${
          hasImg
            ? `<img class="fc-thumb" src="${escapeHtml(c.image_url)}" alt="${escapeHtml(c.word)}" loading="lazy" />`
            : ""
        }
        <div>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <span class="fc-word">${escapeHtml(c.word)}</span>
            <span class="deck-sub">Kutu ${c.box}/4</span>
            ${
              c.source_title
                ? `<span class="pl-song-tag">${escapeHtml(c.source_artist ? `${c.source_artist} — ${c.source_title}` : c.source_title)}</span>`
                : ""
            }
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
          <button type="button" class="btn btn-primary btn-sm" data-pl-enrich-card="${c.id}" title="Şarkı bağlamıyla anlam, çeviri ve örnek cümleler üret (görsel üretmez)">Detaylandır</button>
          <button type="button" class="btn btn-sm" data-pl-edit-card="${c.id}">Düzenle / Görsel</button>
          <button type="button" class="btn btn-danger btn-sm" data-pl-del-card="${c.id}">Sil</button>
        </div>
      </div>
    `;
      })
      .join("");

    wrap.querySelectorAll(".fc-row[data-pl-card-id]").forEach((row) => {
      row.addEventListener("click", (ev) => {
        if (ev.target.closest("button")) return;
        const id = Number(row.dataset.plCardId);
        const card = cards.find((c) => c.id === id);
        if (card && this.onOpenCardEditor) this.onOpenCardEditor(card);
      });
    });

    wrap.querySelectorAll("[data-pl-enrich-card]").forEach((btn) => {
      btn.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        const id = Number(btn.dataset.plEnrichCard);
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
          await this.selectPlaylist(this.selectedPlaylistId);
          if (this.onDecksChanged) this.onDecksChanged();
        } catch (err) {
          showToast(err.message || "Zenginleştirme başarısız.", "error");
          btn.disabled = false;
          btn.textContent = "Detaylandır";
        }
      });
    });

    wrap.querySelectorAll("[data-pl-edit-card]").forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const id = Number(btn.dataset.plEditCard);
        const card = cards.find((c) => c.id === id);
        if (card && this.onOpenCardEditor) this.onOpenCardEditor(card);
      });
    });

    wrap.querySelectorAll("[data-pl-del-card]").forEach((btn) => {
      btn.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        const id = Number(btn.dataset.plDelCard);
        try {
          await apiFetch(`/api/cards/${id}`, { method: "DELETE" });
          showToast("Kelime listeden silindi.", "success");
          await this.refresh({ keepSelection: true });
          if (this.onDecksChanged) this.onDecksChanged();
        } catch (err) {
          showToast(err.message || "Silinemedi.", "error");
        }
      });
    });
  }
}
