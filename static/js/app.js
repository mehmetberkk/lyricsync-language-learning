/**
 * LyricSync Studio Main App Orchestrator
 */

import { apiFetch, clearStatus, escapeHtml, showStatus, showToast } from "./api.js";
import { CardEditorModal } from "./card_editor.js";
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
      ai_provider: "auto",
      ai_model: "",
      ai_base_url: "",
      ai_auto_image: "false",
      ai_auto_text: "auto",
    };
    this.spotifyConnected = false;
    this.hasSpotifyClientId = false;
    this.currentView = "discover";
    this.spotifyLyricsSeq = 0;
    this.enrichRefreshTimer = null;
    this.failedYouTubeIds = new Set();
    this.autoRescueInFlight = false;
    this.autoRescueCount = 0;

    this.player = new MediaController({
      onSpotifyPlayback: (data, trackChanged) => this._handleSpotifyPlayback(data, trackChanged),
      onSpotifyStatus: (data) => this._handleSpotifyStatus(data),
      onYouTubeError: (code) => this._handleYouTubeError(code),
      onStateChange: () => {
        if (this.currentView === "play" && document.activeElement?.tagName === "IFRAME") {
          window.setTimeout(() => this.game?.focusGameStage(), 80);
        }
      },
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

    this.cardEditor = new CardEditorModal({
      onChanged: async (updatedCard, meta = {}) => {
        this.flashcards.syncEditedCard(updatedCard, meta);
        await Promise.all([
          this.flashcards.refreshDecks({ reloadCards: true }),
          this.playlists.refresh({ keepSelection: true }),
          this.game.refreshSavedWords(),
        ]);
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
      onOpenCardEditor: (card) => this.cardEditor.open(card),
      onDecksChanged: () => {
        this.flashcards.refreshDecks({ reloadCards: true });
        this.game.refreshSavedWords();
      },
    });

    this.library = new LibraryView({
      onPlayYouTube: (info) => this.playYouTube(info),
      onPlayExercise: (ex) => this.playExercise(ex),
      onPlaySpotify: (info) => this.playOnSpotifyBySearch(info),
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
      onWordsChanged: () => {
        this.game.refreshSavedWords();
        this.playlists.refresh({ keepSelection: true });
      },
      onOpenCardEditor: (card) => this.cardEditor.open(card),
    });
  }

  async init() {
    this._bindNav();
    this._bindToolbar();
    this._bindSettingsModal();
    this._bindMiscButtons();
    this._initDesktopWindowControls();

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

  _initDesktopWindowControls() {
    const controls = document.getElementById("window-controls");
    const activateDesktopChrome = async () => {
      if (!window.pywebview?.api) return;
      let useCustom = true;
      try {
        if (typeof window.pywebview.api.uses_custom_chrome === "function") {
          const res = await window.pywebview.api.uses_custom_chrome();
          useCustom = Boolean(res?.custom);
        }
      } catch (_e) {}
      if (useCustom) {
        document.body.classList.add("desktop-app");
        controls?.classList.remove("hidden");
      }
    };

    if (window.pywebview?.api) {
      activateDesktopChrome();
    } else {
      window.addEventListener("pywebviewready", activateDesktopChrome, { once: true });
    }

    document.getElementById("win-min-btn")?.addEventListener("click", () => {
      window.pywebview?.api?.minimize?.();
    });
    document.getElementById("win-max-btn")?.addEventListener("click", () => {
      window.pywebview?.api?.toggle_maximize?.();
    });
    document.getElementById("win-close-btn")?.addEventListener("click", () => {
      window.pywebview?.api?.close?.();
    });

    // Double-click empty topbar area to toggle maximize/restore
    document.getElementById("app-topbar")?.addEventListener("dblclick", (ev) => {
      if (!window.pywebview?.api) return;
      if (ev.target.closest("button, a, input, select")) return;
      window.pywebview.api.toggle_maximize?.();
    });

    // F11 toggles true borderless fullscreen in desktop mode
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "F11" && window.pywebview?.api?.toggle_fullscreen) {
        ev.preventDefault();
        window.pywebview.api.toggle_fullscreen();
      }
    });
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

    // Always clear focus from inputs/buttons on the previous hidden view
    if (document.activeElement && document.activeElement !== document.body && typeof document.activeElement.blur === "function") {
      document.activeElement.blur();
    }

    document.querySelectorAll(".nav-tab").forEach((b) => b.classList.toggle("active", b.dataset.view === viewName));
    document.querySelectorAll(".view-panel").forEach((p) => p.classList.toggle("active", p.id === `view-${viewName}`));
    if (viewName === "play") {
      this.game.refreshSavedWords();
      this.game.focusGameStage();
    } else if (viewName === "flashcards") {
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
        btn.blur();
        await this._saveSettings({ mode: btn.dataset.mode });
        await this.game.prepareCurrentSong();
        this.game.focusGameStage();
      });
    });

    document.querySelectorAll("[data-diff]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        btn.blur();
        await this._saveSettings({ difficulty: btn.dataset.diff });
        await this.game.prepareCurrentSong();
        this.game.focusGameStage();
      });
    });

    document.querySelectorAll("[data-style]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        btn.blur();
        await this._saveSettings({ game_style: btn.dataset.style });
        this.game.arcadeLife = 100;
        this.game.arcadeGameOver = false;
        this.game._updateHud();
        this.game.focusGameStage();
      });
    });

    document.getElementById("playback-speed-select")?.addEventListener("change", async (ev) => {
      const rate = ev.target.value;
      ev.target.blur();
      await this._saveSettings({ playback_speed: rate });
      this.player.setSpeed(Number(rate));
      this.game.focusGameStage();
    });
  }

  _bindMiscButtons() {
    document.getElementById("btn-play-on-spotify")?.addEventListener("click", async () => {
      const tr = this.game?.track;
      if (!tr) {
        this.startSpotifyLive();
        return;
      }
      const curPos = this.player.getPositionMs();
      await this.playOnSpotifyBySearch({
        artist: tr.artist,
        title: tr.title,
        spotifyTrackId: tr.spotifyTrackId || "",
        durationMs: tr.durationMs || 0,
        exerciseId: tr.exerciseId || null,
        language: tr.language || "en",
        genre: tr.genre || "Pop",
        positionMs: curPos > 1000 ? curPos : 0,
      });
    });

    // YouTube non-embeddable rescue button
    document.getElementById("yt-find-alt-btn")?.addEventListener("click", async () => {
      await this._findAndLoadYouTubeAlternative({ auto: false });
    });

    // Duration mismatch -> one-click studio-duration YouTube video swap
    document.getElementById("btn-sync-find-studio")?.addEventListener("click", async () => {
      await this._findSyncedStudioVideo();
    });
  }

  async _findSyncedStudioVideo() {
    const tr = this.game?.track;
    if (!tr || this.autoRescueInFlight) return;
    const currentId = this.player.currentVideoId || tr.youtubeId;
    if (currentId) this.failedYouTubeIds.add(currentId);
    const targetDur = Number(tr.lrcDurationMs || 0);

    this.autoRescueInFlight = true;
    const btn = document.getElementById("btn-sync-find-studio");
    if (btn) btn.disabled = true;
    showToast("Sözlerle aynı sürede stüdyo/audio YouTube videosu aranıyor...", "info");
    try {
      const qs = new URLSearchParams({
        artist: tr.artist || "",
        title: tr.title || "",
        duration_ms: String(targetDur || 0),
        exclude: Array.from(this.failedYouTubeIds).join(","),
      });
      const res = await apiFetch(`/api/youtube/match?${qs.toString()}`);
      if (res.status !== "ok" || !res.video?.youtube_id) {
        showToast(res.message || "Stüdyo süresine uygun alternatif video bulunamadı.", "error");
        return;
      }
      const vid = res.video;
      tr.youtubeId = vid.youtube_id;
      tr.trackKey = `yt:${vid.youtube_id}`;
      tr.durationMs = Number(vid.duration_ms || targetDur || tr.durationMs || 0);
      this.game.resetSyncOffset({ silent: true });
      this.game.hideSyncMismatchBanner();
      this.player.loadYouTube(vid.youtube_id, { autoplay: true });
      showToast(`Senkron stüdyo videosu yüklendi: ${vid.raw_title || vid.title} (${vid.duration_text})`, "success", 4200);
    } catch (err) {
      showToast(err.message || "Stüdyo videosu aranamadı.", "error");
    } finally {
      this.autoRescueInFlight = false;
      if (btn) btn.disabled = false;
    }
  }

  async _handleYouTubeError(code) {
    const vid = this.player.currentVideoId || this.game.track?.youtubeId;
    if (vid) this.failedYouTubeIds.add(vid);
    // Automatically rescue embed-blocked videos (101/150/153) up to 2 times per song
    if ([101, 150, 153].includes(Number(code)) && this.game.track && this.autoRescueCount < 2) {
      this.autoRescueCount += 1;
      await this._findAndLoadYouTubeAlternative({ auto: true });
    }
  }

  async _findAndLoadYouTubeAlternative({ auto = false } = {}) {
    if (!this.game.track || this.autoRescueInFlight) return;
    const currentId = this.player.currentVideoId || this.game.track.youtubeId;
    if (currentId) this.failedYouTubeIds.add(currentId);

    this.autoRescueInFlight = true;
    const btn = document.getElementById("yt-find-alt-btn");
    if (btn) btn.disabled = true;
    showToast(
      auto
        ? "Bu video gömülü oynatmaya kapalı — gömülebilir alternatif otomatik aranıyor..."
        : "Gömülebilir alternatif YouTube videosu aranıyor...",
      "info"
    );
    try {
      const qs = new URLSearchParams({
        artist: this.game.track.artist || "",
        title: this.game.track.title || "",
        duration_ms: String(this.game.track.lrcDurationMs || this.game.track.durationMs || 0),
        exclude: Array.from(this.failedYouTubeIds).join(","),
      });
      const res = await apiFetch(`/api/youtube/alternative?${qs.toString()}`);
      if (res.status !== "ok" || !res.video?.youtube_id) {
        if (!auto) {
          showToast(res.message || "Gömülebilir alternatif video bulunamadı.", "error");
        }
        return;
      }
      const alt = res.video;
      this.game.track.youtubeId = alt.youtube_id;
      this.player.loadYouTube(alt.youtube_id, { autoplay: true });
      showToast(`Gömülebilir alternatif yüklendi: ${alt.raw_title || alt.title}`, "success");
    } catch (err) {
      if (!auto) {
        showToast(err.message || "Alternatif aranamadı.", "error");
      }
    } finally {
      this.autoRescueInFlight = false;
      if (btn) btn.disabled = false;
    }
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

  _detectProviderHint(key) {
    const k = (key || "").trim();
    if (!k) return "";
    if (k.startsWith("AIza") || k.startsWith("AQ.")) return "Google Gemini";
    if (k.startsWith("sk-ant-")) return "Anthropic (Claude)";
    if (k.startsWith("sk-or-")) return "OpenRouter";
    if (k.startsWith("gsk_")) return "Groq";
    if (k.startsWith("xai-")) return "xAI (Grok)";
    if (k.startsWith("sk-")) return "OpenAI (ChatGPT)";
    return "OpenAI Uyumlu";
  }

  _syncAiSettingsFields() {
    const providerSel = document.getElementById("set-ai-provider");
    const modelInput = document.getElementById("set-ai-model");
    const keyInput = document.getElementById("set-ai-api-key");
    const baseUrlField = document.getElementById("set-ai-base-url-field");
    const statusEl = document.getElementById("set-ai-status");
    const clearBtn = document.getElementById("set-ai-clear-btn");

    const selected = providerSel?.value || "auto";
    const providers = Array.isArray(this.settings.ai_providers) ? this.settings.ai_providers : [];
    const meta = providers.find((p) => p.id === selected);

    if (baseUrlField) {
      baseUrlField.classList.toggle("hidden", selected !== "custom");
    }
    if (modelInput) {
      modelInput.placeholder = meta?.default_model
        ? `Varsayılan: ${meta.default_model}`
        : selected === "custom"
        ? "Örn. llama3.1 veya mistral"
        : "Varsayılan model otomatik seçilir";
    }
    if (keyInput) {
      keyInput.placeholder =
        meta?.placeholder ||
        "AIza... / sk-... / sk-ant-... / sk-or-... / gsk_... (boşsa ücretsiz mod)";
    }
    if (clearBtn) {
      clearBtn.classList.toggle("hidden", !(this.settings.has_ai_key || this.settings.has_gemini_key));
    }

    if (statusEl) {
      const typedKey = keyInput?.value.trim() || "";
      if (typedKey) {
        if (selected === "auto") {
          const hint = this._detectProviderHint(typedKey);
          statusEl.textContent = `Algılanan sağlayıcı: ${hint} — Kaydet'e veya Test Et'e basabilirsiniz.`;
        } else {
          statusEl.textContent = `Yeni ${meta?.label || selected} anahtarı girildi — Kaydet'e veya Test Et'e basabilirsiniz.`;
        }
      } else if (this.settings.has_ai_key || this.settings.has_gemini_key) {
        const activeLabel = this.settings.ai_provider_label || "Yapay Zeka";
        const imgNote = this.settings.ai_supports_image
          ? "metin + görsel üretimi destekli"
          : "sadece metin destekli (görseller ücretsiz web aramasından)";
        statusEl.textContent = `Durum: ${activeLabel} aktif (${imgNote}). Yeni anahtar girerek güncelleyebilirsiniz.`;
      } else {
        statusEl.textContent =
          "Durum: Ücretsiz sözlük + Openverse görsel modu aktif (istediğiniz herhangi bir AI API anahtarını ekleyebilirsiniz).";
      }
    }
  }

  _bindSettingsModal() {
    const modal = document.getElementById("settings-modal");
    const openModal = () => {
      document.getElementById("set-spotify-client-id").value = this.settings.spotify_client_id || "";
      const provSel = document.getElementById("set-ai-provider");
      if (provSel) provSel.value = this.settings.ai_provider || "auto";
      const modelInput = document.getElementById("set-ai-model");
      if (modelInput) modelInput.value = this.settings.ai_model || "";
      const baseUrlInput = document.getElementById("set-ai-base-url");
      if (baseUrlInput) baseUrlInput.value = this.settings.ai_base_url || "";
      const keyInput = document.getElementById("set-ai-api-key");
      if (keyInput) keyInput.value = "";
      document.getElementById("set-target-lang").value = this.settings.target_lang || "tr";
      document.getElementById("set-strict-accents").value = this.settings.strict_accents || "false";
      const aiTextEl = document.getElementById("set-ai-auto-text");
      if (aiTextEl) aiTextEl.value = this.settings.ai_auto_text || "auto";
      document.getElementById("settings-spotify-logout")?.classList.toggle("hidden", !this.spotifyConnected);
      this._syncAiSettingsFields();
      modal?.classList.remove("hidden");
    };
    const closeModal = () => modal?.classList.add("hidden");

    document.getElementById("open-settings-btn")?.addEventListener("click", openModal);
    document.getElementById("close-settings-btn")?.addEventListener("click", closeModal);
    document.getElementById("settings-cancel-btn")?.addEventListener("click", closeModal);
    document.getElementById("set-ai-provider")?.addEventListener("change", () => this._syncAiSettingsFields());
    document.getElementById("set-ai-api-key")?.addEventListener("input", () => this._syncAiSettingsFields());

    document.getElementById("set-ai-test-btn")?.addEventListener("click", async () => {
      const btn = document.getElementById("set-ai-test-btn");
      if (!btn || btn.disabled) return;
      const prevText = btn.textContent;
      btn.disabled = true;
      btn.textContent = "Test ediliyor...";
      try {
        const res = await apiFetch("/api/settings/test-ai", {
          method: "POST",
          body: {
            ai_provider: document.getElementById("set-ai-provider")?.value || "auto",
            ai_api_key: document.getElementById("set-ai-api-key")?.value.trim() || "",
            ai_model: document.getElementById("set-ai-model")?.value.trim() || "",
            ai_base_url: document.getElementById("set-ai-base-url")?.value.trim() || "",
          },
        });
        const statusEl = document.getElementById("set-ai-status");
        if (statusEl && res.message) statusEl.textContent = res.message;
        showToast(res.message || "Bağlantı testi tamamlandı.", res.status === "ok" ? "success" : "error", 4500);
      } catch (err) {
        showToast(err.message || "Bağlantı testi başarısız.", "error");
      } finally {
        btn.disabled = false;
        btn.textContent = prevText;
      }
    });

    document.getElementById("set-ai-clear-btn")?.addEventListener("click", async () => {
      await this._saveSettings({ clear_ai_key: true });
      const keyInput = document.getElementById("set-ai-api-key");
      if (keyInput) keyInput.value = "";
      this._syncAiSettingsFields();
      showToast("AI API anahtarı kaldırıldı. Ücretsiz sözlük modu aktif.", "info");
    });

    document.getElementById("settings-form")?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const submitBtn = ev.currentTarget?.querySelector('button[type="submit"]');
      if (submitBtn?.disabled) return;
      if (submitBtn) submitBtn.disabled = true;
      try {
        const patch = {
          spotify_client_id: document.getElementById("set-spotify-client-id").value.trim(),
          ai_provider: document.getElementById("set-ai-provider")?.value || "auto",
          ai_model: document.getElementById("set-ai-model")?.value.trim() || "",
          ai_base_url: document.getElementById("set-ai-base-url")?.value.trim() || "",
          target_lang: document.getElementById("set-target-lang").value,
          strict_accents: document.getElementById("set-strict-accents").value,
          ai_auto_image: "false",
          ai_auto_text: document.getElementById("set-ai-auto-text")?.value || "auto",
        };
        const aiKey = document.getElementById("set-ai-api-key")?.value.trim() || "";
        if (aiKey) patch.ai_api_key = aiKey;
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
      this.failedYouTubeIds = new Set();
      this.autoRescueCount = 0;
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
          lrcDurationMs: data.lrc_duration_ms || 0,
          syncWarning: data.sync_warning || "",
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
    this._renderSpotifyCardMeta({
      title: track.title,
      artist: track.artist,
      albumArt: track.album_art || "",
      deviceName: "",
    });
    try {
      const body = contextUri
        ? { context_uri: contextUri, offset_uri: track.spotify_uri, track_uri: track.spotify_uri }
        : { track_uri: track.spotify_uri };
      const res = await apiFetch("/api/playback/play", { method: "POST", body });
      if (res.status !== "ok") {
        showToast(res.message || "Spotify'da başlatılamadı (Spotify uygulamanızın açık olduğundan emin olun).", "warning", 4500);
        return;
      }
      if (res.device_name) {
        this._renderSpotifyCardMeta({
          title: track.title,
          artist: track.artist,
          albumArt: track.album_art || "",
          deviceName: res.device_name,
        });
      }
      this.player.primeSpotifyTrack({
        id: track.track_id,
        durationMs: track.duration_ms || 0,
        progressMs: 0,
        isPlaying: true,
      });
      const devNote = res.device_name ? ` (${res.device_name})` : "";
      showToast(`Spotify'da çalınıyor${devNote}: ${track.title}`, "success");
      await this._loadSpotifyLyricsForTrack({
        id: track.track_id,
        title: track.title,
        artist: track.artist,
        duration_ms: track.duration_ms || 0,
        playlistId: playlistId || null,
      });
    } catch (err) {
      showToast(err.message || "Spotify oynatma hatası.", "error");
    }
  }

  async playOnSpotifyBySearch({
    artist,
    title,
    spotifyTrackId = "",
    durationMs = 0,
    exerciseId = null,
    language = "en",
    genre = "Pop",
    positionMs = 0,
  }) {
    if (!this.spotifyConnected) {
      this.switchView("playlists");
      showToast("Önce Spotify hesabını bağla, sonra şarkılar doğrudan Spotify'da çalabilir.", "info", 4500);
      return;
    }
    showToast(`Spotify'da açılıyor: ${artist} — ${title}...`, "info", 2400);
    try {
      const res = await apiFetch("/api/playback/play-search", {
        method: "POST",
        body: {
          artist: artist || "",
          title: title || "",
          spotify_track_id: spotifyTrackId || "",
          position_ms: Math.max(0, Math.round(positionMs || 0)),
        },
      });
      if (res.status !== "ok") {
        showToast(res.message || "Spotify'da başlatılamadı. Spotify uygulamanızın açık olduğundan emin olun.", "warning", 4500);
        return;
      }
      const spTrack = res.track || {};
      const finalTitle = spTrack.title || title;
      const finalArtist = spTrack.artist || artist;
      const finalDur = Number(spTrack.duration_ms || durationMs || 0);
      const finalPos = Math.max(0, Math.round(positionMs || 0));

      this.switchView("play");
      this._setSourceUi("spotify");
      this.player.setSource("spotify");
      this.player.primeSpotifyTrack({
        id: spTrack.id || spotifyTrackId || "",
        durationMs: finalDur,
        progressMs: finalPos,
        isPlaying: true,
      });
      this._renderSpotifyCardMeta({
        title: finalTitle,
        artist: finalArtist,
        albumArt: spTrack.album_art || "",
        deviceName: res.device_name || "",
      });

      const devNote = res.device_name ? ` (${res.device_name})` : "";
      showToast(`Spotify'da çalınıyor${devNote}: ${finalTitle}`, "success");

      // If this exact song is already loaded with lyrics, just re-tag it to Spotify without resetting progress!
      const alreadyLoaded =
        this.game?.track &&
        this.game.lines?.length > 0 &&
        this.game.track.title.toLowerCase() === finalTitle.toLowerCase() &&
        this.game.track.artist.toLowerCase() === finalArtist.toLowerCase();

      if (alreadyLoaded) {
        this.game.track.source = "spotify";
        if (spTrack.id) this.game.track.spotifyTrackId = spTrack.id;
        if (finalDur > 0) this.game.track.durationMs = finalDur;
        this.game._updatePlayPauseLabel();
        return;
      }

      await this._loadSpotifyLyricsForTrack({
        id: spTrack.id || spotifyTrackId || "",
        title: finalTitle,
        artist: finalArtist,
        duration_ms: finalDur,
        exerciseId,
        language,
        genre,
      });
    } catch (err) {
      showToast(err.message || "Spotify oynatma hatası.", "error");
    }
  }

  _renderSpotifyCardMeta({ title, artist, albumArt = "", deviceName = "" }) {
    const tEl = document.getElementById("spotify-track-title");
    const aEl = document.getElementById("spotify-track-artist");
    const dEl = document.getElementById("spotify-device-name");
    const art = document.getElementById("spotify-album-art");
    if (tEl) tEl.textContent = title || "Bilinmeyen Parça";
    if (aEl) aEl.textContent = artist || "";
    if (dEl) dEl.textContent = deviceName ? `Cihaz: ${deviceName}` : "";
    if (art && albumArt) art.src = albumArt;
  }

  async _loadSpotifyLyricsForTrack(tr) {
    const seq = ++this.spotifyLyricsSeq;
    try {
      const qs = new URLSearchParams({
        artist: tr.artist || "",
        title: tr.title || "",
        duration_ms: String(tr.duration_ms || 0),
        fallback_search: "true",
      });
      const lyr = await apiFetch(`/api/lyrics?${qs.toString()}`);
      if (seq !== this.spotifyLyricsSeq) return;

      await this.game.loadTrack(
        {
          source: "spotify",
          trackKey: `sp:${tr.id || `${tr.artist}-${tr.title}`}`,
          spotifyTrackId: tr.id || "",
          spotifyPlaylistId: tr.playlistId ?? this.activeSpotifyPlaylistId ?? null,
          exerciseId: tr.exerciseId || null,
          title: tr.title,
          artist: tr.artist,
          language: tr.language || "en",
          genre: tr.genre || "Pop",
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

  async playSpotifyTrackViaYouTube({ track, playlistId }) {
    showToast(`"${track.artist} - ${track.title}" için stüdyo senkronlu YouTube videosu aranıyor...`, "info");
    try {
      const qs = new URLSearchParams({
        artist: track.artist || "",
        title: track.title || "",
        duration_ms: String(track.duration_ms || 0),
      });
      const res = await apiFetch(`/api/youtube/match?${qs.toString()}`);
      const best = res.status === "ok" ? res.video : null;
      if (!best?.youtube_id) {
        showToast(res.message || "Uygun YouTube eşleşmesi bulunamadı.", "error");
        return;
      }
      await this.playYouTube({
        url: best.youtube_id,
        artist: track.artist,
        title: track.title,
        durationMs: best.duration_ms || track.duration_ms || 0,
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
    this._renderSpotifyCardMeta({
      title: tr.title,
      artist: tr.artist,
      albumArt: tr.album_art || "",
      deviceName: data.device_name || "",
    });

    if (!trackChanged) return;
    await this._loadSpotifyLyricsForTrack(tr);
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
