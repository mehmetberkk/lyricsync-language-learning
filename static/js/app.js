/**
 * LyricSync Studio Main App Orchestrator
 */

import { apiFetch, clearStatus, escapeHtml, showStatus, showToast } from "./api.js";
import { WordPopover } from "./dictionary.js";
import { StudioEditor } from "./editor.js";
import { FlashcardsView } from "./flashcards.js";
import { GameEngine } from "./game.js";
import { LibraryView } from "./library.js";
import { MediaController } from "./player.js";
import { PlaylistsView } from "./playlists.js";

class LyricSyncApp {
  constructor() {
    this.settings = {
      mode: "write",
      difficulty: "beginner",
      game_style: "relaxed",
      target_lang: "tr",
      strict_accents: "false",
      playback_speed: "1",
      spotify_client_id: "",
    };
    this.spotifyConnected = false;
    this.hasSpotifyClientId = false;
    this.currentView = "discover";
    this.spotifyLyricsSeq = 0;
    this.enrichRefreshTimer = null;

    this.player = new MediaController({
      onSpotifyPlayback: (data, trackChanged) => this._handleSpotifyPlayback(data, trackChanged),
      onSpotifyStatus: (data) => this._handleSpotifyStatus(data),
      onYouTubeError: () => {},
    });

    this.popover = new WordPopover({
      getContext: () => ({
        artist: this.game?.track?.artist || "Bilinmeyen Sanatçı",
        title: this.game?.track?.title || "Bilinmeyen Şarkı",
        spotifyTrackId: this.game?.track?.spotifyTrackId || "",
        spotifyPlaylistId: this.game?.track?.spotifyPlaylistId || null,
      }),
      onCardSaved: (res) => this._refreshAfterCardSave(res),
    });

    this.game = new GameEngine({
      player: this.player,
      popover: this.popover,
      getSettings: () => this.settings,
      onProfileUpdate: (profile) => this._updateHeaderProfile(profile),
      onDeckChanged: (res) => this._refreshAfterCardSave(res),
      onOpenInStudio: (track) => {
        this.studio.openWithExercise(track);
        this.switchView("studio");
      },
    });

    this.playlists = new PlaylistsView({
      onPlayOnSpotify: (payload) => this.playSpotifyPlaylistTrack(payload),
      onPlayOnYouTube: (payload) => this.playSpotifyTrackViaYouTube(payload),
      onReviewDeck: async (deckId) => {
        this.switchView("flashcards");
        await this.flashcards.refreshDecks();
        await this.flashcards.selectDeck(deckId);
        await this.flashcards.startReview();
      },
      onConnectSpotify: () => this.triggerSpotifyLogin(),
      onDecksChanged: () => {
        this.flashcards.refreshDecks();
        this.game.refreshSavedWords();
      },
    });

    this.library = new LibraryView({
      onPlayYouTube: (info) => this.playYouTube(info),
      onPlayExercise: (ex) => this.playExercise(ex),
      onEditInStudio: (ex) => {
        this.studio.openWithExercise(ex);
        this.switchView("studio");
      },
      onStartSpotify: () => this.startSpotifyLive(),
    });

    this.studio = new StudioEditor({
      onSaved: () => this.library.refreshExercises(),
      onSaveAndPlay: (ex) => this.playExercise(ex),
    });

    this.flashcards = new FlashcardsView({
      onWordsChanged: () => this.game.refreshSavedWords(),
    });
  }

  async init() {
    this._bindNav();
    this._bindToolbar();
    this._bindSettingsModal();
    this._bindMiscButtons();

    await Promise.all([
      this._loadSettings(),
      this._loadAuthStatus(),
      this.library.init(),
      this.flashcards.refreshDecks(),
      this.game.refreshSavedWords(),
      this.refreshProfile(),
    ]);
    await this.playlists.refresh({ keepSelection: false, clientId: this.settings.spotify_client_id || "" });

    this.studio.setLanguages(this.library.languages);
    this._applySettingsToUi();
  }

  /* ---------------- Navigation ---------------- */

  _bindNav() {
    document.querySelectorAll(".nav-tab").forEach((btn) => {
      btn.addEventListener("click", () => this.switchView(btn.dataset.view));
    });
    document.getElementById("brand-home")?.addEventListener("click", (ev) => {
      ev.preventDefault();
      this.switchView("discover");
    });
    document.getElementById("empty-go-discover")?.addEventListener("click", () => this.switchView("discover"));
    document.getElementById("empty-go-spotify")?.addEventListener("click", () => this.startSpotifyLive());
    document.getElementById("sum-discover-btn")?.addEventListener("click", () => {
      document.getElementById("summary-modal")?.classList.add("hidden");
      this.switchView("discover");
    });
    document.getElementById("status-close-btn")?.addEventListener("click", () => clearStatus());
  }

  _refreshAfterCardSave(res = null) {
    const selectDeckId = res?.deck?.id ? Number(res.deck.id) : null;
    this.flashcards.refreshDecks({ reloadCards: true, selectDeckId });
    this.playlists.refresh({ keepSelection: true });
    this.game.refreshSavedWords();

    if (this.enrichRefreshTimer) window.clearTimeout(this.enrichRefreshTimer);
    this.enrichRefreshTimer = window.setTimeout(() => {
      this.flashcards.refreshDecks({ reloadCards: true });
      this.playlists.refresh({ keepSelection: true });
      this.game.refreshSavedWords();
    }, 3500);
  }

  switchView(viewName) {
    const prevView = this.currentView;
    this.currentView = viewName;

    // Prevent simultaneous audio between Play and Studio YouTube players
    if (prevView === "studio" && viewName !== "studio") {
      this.studio.pausePreview();
    }
    if (viewName === "studio" && this.player.source === "youtube" && this.player.isPlaying) {
      this.player.pause();
    }

    document.querySelectorAll(".nav-tab").forEach((b) => b.classList.toggle("active", b.dataset.view === viewName));
    document.querySelectorAll(".view-panel").forEach((p) => p.classList.toggle("active", p.id === `view-${viewName}`));
    if (viewName === "flashcards") {
      this.flashcards.refreshDecks({ reloadCards: true });
    } else if (viewName === "playlists") {
      this.playlists.refresh({ keepSelection: true, clientId: this.settings.spotify_client_id || "" });
    } else if (viewName === "profile") {
      this.refreshProfile();
    } else if (viewName === "discover") {
      this.library.refreshExercises();
    }
  }

  /* ---------------- Play Toolbar & Settings ---------------- */

  _bindToolbar() {
    document.getElementById("src-btn-youtube")?.addEventListener("click", () => {
      this._setSourceUi("youtube");
      this.player.setSource("youtube");
    });
    document.getElementById("src-btn-spotify")?.addEventListener("click", () => {
      this.startSpotifyLive();
    });

    document.querySelectorAll("[data-mode]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await this._saveSettings({ mode: btn.dataset.mode });
        await this.game.prepareCurrentSong();
      });
    });

    document.querySelectorAll("[data-diff]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await this._saveSettings({ difficulty: btn.dataset.diff });
        await this.game.prepareCurrentSong();
      });
    });

    document.querySelectorAll("[data-style]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await this._saveSettings({ game_style: btn.dataset.style });
        this.game.arcadeLife = 100;
        this.game.arcadeGameOver = false;
        this.game._updateHud();
      });
    });

    document.getElementById("playback-speed-select")?.addEventListener("change", async (ev) => {
      const rate = ev.target.value;
      await this._saveSettings({ playback_speed: rate });
      this.player.setSpeed(Number(rate));
    });
  }

  _bindMiscButtons() {
    // YouTube non-embeddable rescue button
    document.getElementById("yt-find-alt-btn")?.addEventListener("click", async () => {
      if (!this.game.track) return;
      const q = `${this.game.track.artist} ${this.game.track.title} lyrics audio`;
      showToast("Gömülebilir alternatif YouTube videosu aranıyor...", "info");
      try {
        const res = await apiFetch(`/api/youtube/search?q=${encodeURIComponent(q)}&limit=8`);
        const alt = (res.results || []).find((r) => r.youtube_id !== this.game.track.youtubeId);
        if (!alt) {
          showToast("Alternatif video bulunamadı.", "error");
          return;
        }
        this.game.track.youtubeId = alt.youtube_id;
        this.player.loadYouTube(alt.youtube_id, { autoplay: true });
        showToast(`Alternatif yüklendi: ${alt.raw_title}`, "success");
      } catch (err) {
        showToast(err.message || "Alternatif aranamadı.", "error");
      }
    });
  }

  _setSourceUi(source) {
    document.getElementById("src-btn-youtube")?.classList.toggle("active", source === "youtube");
    document.getElementById("src-btn-youtube")?.classList.toggle("emerald", source === "youtube");
    document.getElementById("src-btn-spotify")?.classList.toggle("active", source === "spotify");
    document.getElementById("src-btn-spotify")?.classList.toggle("emerald", source === "spotify");
  }

  async _loadSettings() {
    try {
      this.settings = await apiFetch("/api/settings");
    } catch (_e) {}
  }

  async _saveSettings(patch) {
    try {
      this.settings = await apiFetch("/api/settings", { method: "PUT", body: patch });
      this._applySettingsToUi();
    } catch (err) {
      showToast(err.message || "Ayarlar kaydedilemedi.", "error");
    }
  }

  _applySettingsToUi() {
    document.querySelectorAll("[data-mode]").forEach((b) => {
      b.classList.toggle("active", b.dataset.mode === this.settings.mode);
    });
    document.querySelectorAll("[data-diff]").forEach((b) => {
      b.classList.toggle("active", b.dataset.diff === this.settings.difficulty);
    });
    document.querySelectorAll("[data-style]").forEach((b) => {
      const act = b.dataset.style === this.settings.game_style;
      b.classList.toggle("active", act);
      b.classList.toggle("amber", act && b.dataset.style === "arcade");
    });
    const speedSel = document.getElementById("playback-speed-select");
    if (speedSel && this.settings.playback_speed) {
      const normalizedRate = String(Number(this.settings.playback_speed) || 1);
      speedSel.value = normalizedRate;
      this.player.setSpeed(Number(normalizedRate));
    }
  }

  /* ---------------- Spotify Auth & Settings Modal ---------------- */

  _bindSettingsModal() {
    const modal = document.getElementById("settings-modal");
    const openModal = () => {
      document.getElementById("set-spotify-client-id").value = this.settings.spotify_client_id || "";
      document.getElementById("set-gemini-api-key").value = "";
      const gemStatus = document.getElementById("set-gemini-status");
      if (gemStatus) {
        gemStatus.textContent = this.settings.has_gemini_key
          ? "Durum: Gemini AI API anahtarı kayıtlı ve aktif (yeni anahtar girerek güncelleyebilirsiniz)"
          : "Durum: Ücretsiz sözlük + Openverse görsel modu aktif (isteğe bağlı Gemini API Key ekleyebilirsiniz)";
      }
      document.getElementById("set-target-lang").value = this.settings.target_lang || "tr";
      document.getElementById("set-strict-accents").value = this.settings.strict_accents || "false";
      document.getElementById("settings-spotify-logout")?.classList.toggle("hidden", !this.spotifyConnected);
      modal?.classList.remove("hidden");
    };
    const closeModal = () => modal?.classList.add("hidden");

    document.getElementById("open-settings-btn")?.addEventListener("click", openModal);
    document.getElementById("close-settings-btn")?.addEventListener("click", closeModal);
    document.getElementById("settings-cancel-btn")?.addEventListener("click", closeModal);

    document.getElementById("settings-form")?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const submitBtn = ev.currentTarget?.querySelector('button[type="submit"]');
      if (submitBtn?.disabled) return;
      if (submitBtn) submitBtn.disabled = true;
      try {
        const patch = {
          spotify_client_id: document.getElementById("set-spotify-client-id").value.trim(),
          target_lang: document.getElementById("set-target-lang").value,
          strict_accents: document.getElementById("set-strict-accents").value,
        };
        const gemKey = document.getElementById("set-gemini-api-key")?.value.trim() || "";
        if (gemKey) patch.gemini_api_key = gemKey;
        await this._saveSettings(patch);
        await this._loadAuthStatus();
        closeModal();
        showToast("Ayarlar kaydedildi.", "success");
      } finally {
        if (submitBtn) submitBtn.disabled = false;
      }
    });

    document.getElementById("settings-spotify-logout")?.addEventListener("click", async () => {
      await apiFetch("/api/auth/logout", { method: "POST" });
      await this._loadAuthStatus();
      closeModal();
      showToast("Spotify bağlantısı kesildi.", "info");
    });

    document.getElementById("spotify-auth-btn")?.addEventListener("click", async () => {
      if (this.spotifyConnected) {
        this.switchView("playlists");
        return;
      }
      if (!this.hasSpotifyClientId) {
        this.switchView("playlists");
        showToast("Spotify Client ID girip bağlanabilirsiniz.", "info");
        return;
      }
      await this.triggerSpotifyLogin();
    });
  }

  async triggerSpotifyLogin() {
    await this._loadAuthStatus();
    if (!this.hasSpotifyClientId) {
      showToast("Önce Spotify Client ID alanını doldurun.", "info");
      return;
    }
    try {
      const res = await apiFetch("/api/auth/login", { method: "POST" });
      if (res.status === "ok") {
        showToast("Spotify giriş sayfası tarayıcıda açıldı. Onaylayınca çalma listelerin otomatik senkronlanacak.", "info", 5500);
        const pollAuth = window.setInterval(async () => {
          await this._loadAuthStatus();
          if (this.spotifyConnected) {
            window.clearInterval(pollAuth);
            this.player.resetSpotifyControl();
            showToast("Spotify bağlandı! Çalma listelerin senkronlanıyor...", "success");
            await this.playlists.syncFromSpotify(true);
            this.switchView("playlists");
          }
        }, 2000);
        window.setTimeout(() => window.clearInterval(pollAuth), 90000);
      } else {
        showToast(res.message || "Spotify girişi başlatılamadı.", "error");
      }
    } catch (err) {
      showToast(err.message || "Spotify giriş hatası.", "error");
    }
  }

  async _loadAuthStatus() {
    try {
      const data = await apiFetch("/api/auth/status");
      this.spotifyConnected = Boolean(data.connected);
      this.hasSpotifyClientId = Boolean(data.has_client_id);
      const btn = document.getElementById("spotify-auth-btn");
      const label = document.getElementById("spotify-auth-label");
      if (btn) btn.classList.toggle("connected", this.spotifyConnected);
      if (label) label.textContent = this.spotifyConnected ? "Spotify Bağlı" : "Spotify Bağla";
    } catch (_e) {}
  }

  /* ---------------- Play Flows (YouTube & Spotify) ---------------- */

  async playYouTube({ url, artist = "", title = "", durationMs = 0, spotifyTrackId = "", spotifyPlaylistId = null }) {
    this.switchView("play");
    this._setSourceUi("youtube");
    showStatus("YouTube videosu ve senkron şarkı sözleri yükleniyor...", "info");

    try {
      const qs = new URLSearchParams({ url });
      if (artist) qs.set("artist", artist);
      if (title) qs.set("title", title);
      if (durationMs) qs.set("duration_ms", String(durationMs));
      const data = await apiFetch(`/api/youtube/resolve?${qs.toString()}`);

      if (data.status !== "ok") {
        showStatus(data.message || "YouTube videosu çözümlenemedi.", "error");
        return;
      }

      clearStatus();
      this.player.loadYouTube(data.youtube_id, { autoplay: true });
      await this.game.loadTrack(
        {
          source: "youtube",
          trackKey: `yt:${data.youtube_id}`,
          youtubeId: data.youtube_id,
          spotifyTrackId,
          spotifyPlaylistId,
          exerciseId: data.exercise_id,
          title: data.title,
          artist: data.artist,
          language: data.language || "en",
          genre: data.genre || "Pop",
          durationMs: data.duration_ms || durationMs,
          syncedLrc: data.synced_lrc || "",
          lyricsMessage: data.lyrics_message,
        },
        data.lines || []
      );
    } catch (err) {
      showStatus(err.message || "Video yüklenirken hata oluştu.", "error");
    }
  }

  async playSpotifyPlaylistTrack({ track, playlistId, contextUri }) {
    this.startSpotifyLive();
    this.activeSpotifyPlaylistId = playlistId || null;
    try {
      const body = contextUri
        ? { context_uri: contextUri, offset_uri: track.spotify_uri }
        : { track_uri: track.spotify_uri };
      const res = await apiFetch("/api/playback/play", { method: "POST", body });
      if (res.status !== "ok") {
        showToast(res.message || "Spotify'da başlatılamadı (Spotify uygulamanızın açık olduğundan emin olun).", "warning", 4500);
      } else {
        showToast(`Spotify'da çalınıyor: ${track.title}`, "success");
      }
    } catch (err) {
      showToast(err.message || "Spotify oynatma hatası.", "error");
    }
  }

  async playSpotifyTrackViaYouTube({ track, playlistId }) {
    showToast(`"${track.artist} - ${track.title}" YouTube'da aranıyor...`, "info");
    try {
      const q = `${track.artist} ${track.title} lyrics`;
      const res = await apiFetch(`/api/youtube/search?q=${encodeURIComponent(q)}&limit=5`);
      const first = (res.results || [])[0];
      if (!first) {
        showToast("YouTube eşleşmesi bulunamadı.", "error");
        return;
      }
      await this.playYouTube({
        url: first.youtube_id,
        artist: track.artist,
        title: track.title,
        durationMs: track.duration_ms || first.duration_ms || 0,
        spotifyTrackId: track.track_id,
        spotifyPlaylistId: playlistId || null,
      });
    } catch (err) {
      showToast(err.message || "YouTube araması başarısız.", "error");
    }
  }

  async playExercise(ex) {
    if (ex.youtube_id) {
      await this.playYouTube({
        url: ex.youtube_id,
        artist: ex.artist,
        title: ex.title,
        durationMs: ex.duration_ms || 0,
      });
      return;
    }
    try {
      const full = await apiFetch(`/api/exercises/${ex.id}`);
      this.switchView("play");
      await this.game.loadTrack(
        {
          source: full.source || "spotify",
          trackKey: `ex:${full.id}`,
          exerciseId: full.id,
          title: full.title,
          artist: full.artist,
          language: full.language || "en",
          genre: full.genre || "Pop",
          durationMs: full.duration_ms || 0,
          syncedLrc: full.synced_lrc || "",
        },
        full.lines || []
      );
    } catch (err) {
      showToast(err.message || "Alıştırma yüklenemedi.", "error");
    }
  }

  startSpotifyLive() {
    this.switchView("play");
    this._setSourceUi("spotify");
    this.player.setSource("spotify");
    if (!this.spotifyConnected) {
      showStatus("Spotify bağlı değil. Üst bardaki 'Spotify Bağla' düğmesiyle hesabınızı bağlayın.", "warning");
    }
  }

  async _handleSpotifyPlayback(data, trackChanged) {
    const tr = data.track;
    if (!tr) return;
    document.getElementById("spotify-track-title").textContent = tr.title || "Bilinmeyen Parça";
    document.getElementById("spotify-track-artist").textContent = tr.artist || "";
    document.getElementById("spotify-device-name").textContent = data.device_name ? `Cihaz: ${data.device_name}` : "";
    const art = document.getElementById("spotify-album-art");
    if (art && tr.album_art) art.src = tr.album_art;

    if (!trackChanged) return;
    const seq = ++this.spotifyLyricsSeq;

    try {
      const qs = new URLSearchParams({
        artist: tr.artist,
        title: tr.title,
        duration_ms: String(tr.duration_ms || 0),
        fallback_search: "true",
      });
      const lyr = await apiFetch(`/api/lyrics?${qs.toString()}`);
      if (seq !== this.spotifyLyricsSeq) return; // Ignore stale response after rapid track skips

      await this.game.loadTrack(
        {
          source: "spotify",
          trackKey: `sp:${tr.id || `${tr.artist}-${tr.title}`}`,
          spotifyTrackId: tr.id || "",
          spotifyPlaylistId: this.activeSpotifyPlaylistId || null,
          title: tr.title,
          artist: tr.artist,
          language: "en",
          durationMs: tr.duration_ms || 0,
          syncedLrc: lyr.synced_lrc || "",
          lyricsMessage: lyr.message,
        },
        lyr.status === "ok" ? lyr.lines : []
      );
    } catch (err) {
      showStatus(err.message || "Şarkı sözleri alınamadı.", "error");
    }
  }

  _handleSpotifyStatus(data) {
    if (data.status === "auth_expired" || data.status === "not_connected") {
      this._loadAuthStatus();
    }
    document.getElementById("spotify-track-title").textContent = "Spotify bekleniyor";
    document.getElementById("spotify-track-artist").textContent = data.message || "";
  }

  /* ---------------- Profile & Stats ---------------- */

  async refreshProfile() {
    try {
      const data = await apiFetch("/api/profile");
      this._updateHeaderProfile(data.profile);
      this._renderProfileView(data.profile, data.recent_sessions || []);
    } catch (_e) {}
  }

  _updateHeaderProfile(profile) {
    if (!profile) return;
    const el = document.getElementById("header-streak-text");
    if (el) el.textContent = `${profile.streak_days || 0} gün · Sv.${profile.level || 1}`;
  }

  _renderProfileView(profile, sessions) {
    const grid = document.getElementById("profile-stats-grid");
    if (grid && profile) {
      grid.innerHTML = `
        <div class="stat-tile">
          <div class="stat-tile-label">Seviye &amp; XP</div>
          <div class="stat-tile-val" style="color:var(--accent-emerald);">Seviye ${profile.level}</div>
          <div class="deck-sub">${profile.xp} XP (${profile.level_progress}/${profile.level_cap})</div>
        </div>
        <div class="stat-tile">
          <div class="stat-tile-label">Günlük Seri</div>
          <div class="stat-tile-val" style="color:var(--accent-amber);">${profile.streak_days} gün</div>
        </div>
        <div class="stat-tile">
          <div class="stat-tile-label">Toplam Skor</div>
          <div class="stat-tile-val">${profile.total_score}</div>
        </div>
        <div class="stat-tile">
          <div class="stat-tile-label">Çözülen Kelime</div>
          <div class="stat-tile-val">${profile.total_hits}</div>
        </div>
        <div class="stat-tile">
          <div class="stat-tile-label">Ortalama Doğruluk</div>
          <div class="stat-tile-val">${profile.avg_accuracy}%</div>
        </div>
        <div class="stat-tile">
          <div class="stat-tile-label">En Yüksek Kombo</div>
          <div class="stat-tile-val" style="color:var(--accent-sky);">${profile.best_combo}x</div>
        </div>
      `;
    }

    const tbody = document.getElementById("profile-history-body");
    if (!tbody) return;
    if (!sessions.length) {
      tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;color:var(--ink-secondary);padding:24px;">Henüz tamamlanmış bir oyun yok. Keşfet’ten ilk şarkını oyna!</td></tr>`;
      return;
    }

    tbody.innerHTML = sessions
      .map(
        (s) => `
      <tr>
        <td><strong>${escapeHtml(s.title)}</strong><br><span class="deck-sub">${escapeHtml(s.artist)}</span></td>
        <td>${escapeHtml(s.source === "spotify" ? "Spotify" : "YouTube")}</td>
        <td>${escapeHtml(s.mode)} / ${escapeHtml(s.difficulty)}</td>
        <td><span class="grade-badge ${escapeHtml(s.grade)}">${escapeHtml(s.grade)}</span></td>
        <td><strong>${s.score}</strong></td>
        <td>${s.accuracy}%</td>
        <td>${s.max_combo}x</td>
        <td class="deck-sub">${escapeHtml((s.played_at || "").slice(0, 10))}</td>
      </tr>
    `
      )
      .join("");
  }
}

window.addEventListener("DOMContentLoaded", () => {
  const app = new LyricSyncApp();
  app.init();
  window.__lyricSyncApp = app;
});
