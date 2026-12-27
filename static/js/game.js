/**
 * LyricsTraining Game Engine:
 * - Modes: Write (letter-by-letter), Choice (4 options, keys 1-4), Karaoke (synced sing-along)
 * - Difficulties: Beginner (10%), Intermediate (25%), Advanced (50%), Expert (100%)
 * - Styles: Relaxed (auto-pause at line end, auto-resume on completion) & Arcade (draining life bar + Game Over)
 * - Shortcuts: Backspace (Repeat Line), ArrowLeft/ArrowRight (Prev/Next Line), Tab (Skip Word), Ctrl+S (Capture active word)
 */

import {
  apiFetch,
  cleanWord,
  clearStatus,
  escapeHtml,
  findLineIndex,
  formatTime,
  normalize,
  showStatus,
  showToast,
} from "./api.js";

const DIFF_MULT = { beginner: 1.0, intermediate: 1.5, advanced: 2.2, expert: 3.5 };

export class GameEngine {
  constructor({ player, popover, getSettings, onProfileUpdate, onDeckChanged, onOpenInStudio }) {
    this.player = player;
    this.popover = popover;
    this.getSettings = getSettings;
    this.onProfileUpdate = onProfileUpdate;
    this.onDeckChanged = onDeckChanged;
    this.onOpenInStudio = onOpenInStudio;

    // Track & Lyrics state
    this.track = null; // { source, trackKey, youtubeId, exerciseId, title, artist, language, genre, durationMs, syncedLrc }
    this.lines = []; // [{ start_ms, end_ms, text }]
    this.prepared = []; // [{ skipped, words: [{ text, norm, masked, options, typed, solved, skippedWord, eliminated }] }]
    this.activeLineIdx = -1;
    this.activeBlank = null; // { lineIdx, wordIdx }

    // Session metrics
    this.score = 0;
    this.combo = 0;
    this.maxCombo = 0;
    this.hits = 0;
    this.mistakes = 0;
    this.skips = 0;
    this.totalGaps = 0;
    this.speedBonus = 0;
    this.sessionSaved = false;

    // Auto-pause & Arcade state
    this.pausedByApp = false;
    this.waitingLineIdx = -1;
    this.bypassAutoPauseLineIdx = -1;
    this.repeatLeadIn = null; // { targetLineIdx, targetStartMs, expiresAt }
    this.togglingPlayback = false;
    this.finishingSession = false;
    this.capturingWord = false;
    this.arcadeLife = 100; // 0..100
    this.arcadeGameOver = false;
    this.lastTickAt = performance.now();
    this.blankShownAt = performance.now();
    this.seekingByUser = false;

    // Saved vocabulary tracking & encounter notifications
    this.savedWords = {}; // { word_norm: { word, meaning, sentence, box, decks } }
    this.notifiedWordsInSong = new Set();
    this.encounterHideTimer = null;

    // Live lyrics sync offset (effectivePosMs = mediaPosMs + lyricsOffsetMs)
    this.lyricsOffsetMs = 0;
    this.syncMismatchDismissed = false;
    this.lastChoiceModeHintAt = 0;
    this.iframeFocusTimer = null;

    this._bindControls();
    this._bindKeyboard();
    this._startSyncLoop();
  }

  _isTextEntryTarget(target) {
    if (!target || target === document || target === window) return false;
    if (target.id === "write-direct-input") return false;
    const tag = (target.tagName || "").toUpperCase();
    if (tag === "TEXTAREA" || tag === "SELECT" || Boolean(target.isContentEditable)) {
      const panel = target.closest?.(".view-panel");
      if (panel && !panel.classList.contains("active")) return false;
      return true;
    }
    if (tag === "INPUT") {
      const type = String(target.type || "text").toLowerCase();
      if (["range", "button", "submit", "reset", "checkbox", "radio", "color", "file"].includes(type)) {
        return false;
      }
      const panel = target.closest?.(".view-panel");
      if (panel && !panel.classList.contains("active")) return false;
      return true;
    }
    return false;
  }

  _hasBlockingOverlayOpen() {
    if (!document.getElementById("settings-modal")?.classList.contains("hidden")) return true;
    if (!document.getElementById("summary-modal")?.classList.contains("hidden")) return true;
    if (!document.getElementById("card-editor-modal")?.classList.contains("hidden")) return true;
    if (this.popover?.isOpen?.()) return true;
    return false;
  }

  focusGameStage({ focusInput = false } = {}) {
    const playView = document.getElementById("view-play");
    if (!playView || !playView.classList.contains("active")) return;
    if (this._hasBlockingOverlayOpen()) return;
    try {
      const active = document.activeElement;
      if (
        active &&
        active !== document.body &&
        active.id !== "write-direct-input" &&
        active.id !== "lyrics-stage" &&
        typeof active.blur === "function"
      ) {
        active.blur();
      }
      window.focus?.();
      const mode = this.getSettings().mode;
      const directInput = document.getElementById("write-direct-input");
      if (focusInput && mode === "write" && directInput && !directInput.closest(".hidden")) {
        directInput.focus({ preventScroll: true });
      } else {
        document.getElementById("lyrics-stage")?.focus?.({ preventScroll: true });
      }
    } catch (_e) {}
  }

  _offsetStorageKey() {
    return this.track?.trackKey ? `lyricsync_offset:${this.track.trackKey}` : "";
  }

  _loadSavedOffset() {
    let saved = 0;
    try {
      const key = this._offsetStorageKey();
      if (key) {
        const raw = window.localStorage.getItem(key);
        if (raw !== null && raw !== "") {
          const parsed = Number(raw);
          if (Number.isFinite(parsed) && Math.abs(parsed) <= 300000) {
            saved = Math.round(parsed);
          }
        }
      }
    } catch (_e) {}
    this.lyricsOffsetMs = saved;
    this._renderSyncOffset();
  }

  _persistOffset() {
    try {
      const key = this._offsetStorageKey();
      if (!key) return;
      if (this.lyricsOffsetMs === 0) {
        window.localStorage.removeItem(key);
      } else {
        window.localStorage.setItem(key, String(this.lyricsOffsetMs));
      }
    } catch (_e) {}
  }

  _renderSyncOffset() {
    const el = document.getElementById("sync-offset-value");
    if (!el) return;
    const sec = this.lyricsOffsetMs / 1000;
    const formatted = `${sec > 0 ? "+" : ""}${sec.toFixed(1)} sn`;
    el.textContent = formatted;
    el.classList.toggle("is-shifted", this.lyricsOffsetMs !== 0);
  }

  adjustSyncOffset(deltaMs) {
    if (!this.track) return;
    this.lyricsOffsetMs = Math.max(-300000, Math.min(300000, Math.round(this.lyricsOffsetMs + deltaMs)));
    this._persistOffset();
    this._renderSyncOffset();
    this._resyncActiveLineAfterOffset();
  }

  resetSyncOffset({ silent = false } = {}) {
    this.lyricsOffsetMs = 0;
    this._persistOffset();
    this._renderSyncOffset();
    if (!silent) {
      this._resyncActiveLineAfterOffset();
      showToast("Senkron kaydırma sıfırlandı.", "info", 2000);
    }
  }

  snapSyncToActiveLine() {
    if (!this.track || !this.lines.length) return;
    const idx = Math.max(0, Math.min(this.activeLineIdx, this.lines.length - 1));
    const line = this.lines[idx];
    if (!line) return;
    const rawPos = this.player.getPositionMs();
    this.lyricsOffsetMs = Math.max(-300000, Math.min(300000, Math.round(line.start_ms - rawPos)));
    this._persistOffset();
    this._renderSyncOffset();
    this.pausedByApp = false;
    this.waitingLineIdx = -1;
    this.bypassAutoPauseLineIdx = -1;
    this.repeatLeadIn = null;
    this._hideWaitingPill();
    this._highlightActiveLine(idx, false);
    const sec = (this.lyricsOffsetMs / 1000).toFixed(1);
    showToast(`Sözler şu anki satıra eşitlendi (${this.lyricsOffsetMs > 0 ? `+${sec}` : sec} sn).`, "success", 2800);
  }

  _resyncActiveLineAfterOffset() {
    if (!this.lines.length || this.pausedByApp) return;
    const effPos = this.getEffectivePositionMs();
    const idx = findLineIndex(this.lines, effPos);
    if (idx !== -1 && idx !== this.activeLineIdx) {
      this.activeLineIdx = idx;
      this.bypassAutoPauseLineIdx = -1;
      this._highlightActiveLine(idx, false);
      if (this.getSettings().mode !== "karaoke") {
        this._selectFirstUnfinishedBlank(idx);
        this._renderChoicePanel();
      }
    }
  }

  getEffectivePositionMs() {
    return Math.max(0, this.player.getPositionMs() + this.lyricsOffsetMs);
  }

  showSyncMismatchBanner(message) {
    const banner = document.getElementById("sync-mismatch-banner");
    const textEl = document.getElementById("sync-mismatch-text");
    if (!banner || !textEl || !message || this.syncMismatchDismissed) return;
    textEl.textContent = message;
    banner.classList.remove("hidden");
  }

  hideSyncMismatchBanner() {
    document.getElementById("sync-mismatch-banner")?.classList.add("hidden");
  }

  async refreshSavedWords() {
    try {
      const data = await apiFetch("/api/cards/saved-index");
      this.savedWords = data.words || {};
      for (const wn of Array.from(this.notifiedWordsInSong)) {
        if (!this.savedWords[wn]) {
          this.notifiedWordsInSong.delete(wn);
        }
      }
      this._applySavedStylesToRenderedLyrics();
      this._renderSongSavedSummary();
    } catch (_e) {}
  }

  async togglePlayPause() {
    if (!this.track || this.togglingPlayback) return;
    this.togglingPlayback = true;
    try {
      let res;
      if (this.player.isPlaying) {
        this.pausedByApp = false;
        this.waitingLineIdx = -1;
        this._hideWaitingPill();
        res = await this.player.pause();
      } else {
        if (this.pausedByApp && this.waitingLineIdx >= 0) {
          // User explicitly chose to resume past the line-end auto-pause
          this.bypassAutoPauseLineIdx = this.waitingLineIdx;
        }
        this.pausedByApp = false;
        this.waitingLineIdx = -1;
        this._hideWaitingPill();
        if (this.activeLineIdx >= 0) {
          this._highlightActiveLine(this.activeLineIdx, false);
        }
        res = await this.player.play();
        if (
          res &&
          res.status !== "ok" &&
          res.status !== "control_forbidden" &&
          this.player.source === "spotify" &&
          this.track?.spotifyTrackId
        ) {
          res = await this.player.play({
            trackUri: `spotify:track:${this.track.spotifyTrackId}`,
            positionMs: this.player.getPositionMs(),
          });
        }
      }
      if (res && res.status !== "ok" && res.message) {
        showToast(res.message, "warning", 4000);
      }
    } finally {
      this.togglingPlayback = false;
      this._updatePlayPauseLabel();
    }
  }

  async stopSong() {
    if (!this.track) return;
    this.pausedByApp = false;
    this.waitingLineIdx = -1;
    this.bypassAutoPauseLineIdx = -1;
    this.repeatLeadIn = null;
    this._hideWaitingPill();
    this.popover?.hide();

    const res = await this.player.stop();
    if (res && res.status !== "ok" && res.message) {
      showToast(res.message, "warning", 4000);
    }

    if (this.lines.length) {
      this.activeLineIdx = 0;
      this._highlightActiveLine(0, false);
      if (this.getSettings().mode !== "karaoke") {
        this._selectFirstUnfinishedBlank(0);
        this._renderChoicePanel();
      }
    }
    const timeEl = document.getElementById("time-current");
    if (timeEl) timeEl.textContent = formatTime(0);
    const slider = document.getElementById("media-seek-slider");
    if (slider) slider.value = "0";
    this._updatePlayPauseLabel();
    const syncLabel = document.getElementById("sync-status-label");
    if (syncLabel && !this.player.isPlaying) syncLabel.textContent = "Durduruldu";
  }

  async seekToLine(lineIdx, { blankWordIdx = null, ensurePlaying = true } = {}) {
    const targetLine = this.lines[lineIdx];
    if (!targetLine) return;

    this.pausedByApp = false;
    this.waitingLineIdx = -1;
    this.bypassAutoPauseLineIdx = -1;
    this.repeatLeadIn = null;
    this._hideWaitingPill();
    this.popover?.hide();

    this.activeLineIdx = lineIdx;
    this._highlightActiveLine(lineIdx, false);
    this._checkLineSavedEncounters(lineIdx);

    const isKaraoke = this.getSettings().mode === "karaoke";
    if (!isKaraoke) {
      const targetWord = blankWordIdx !== null ? this.prepared[lineIdx]?.words[blankWordIdx] : null;
      if (targetWord && targetWord.masked && !targetWord.solved) {
        this.activeBlank = { lineIdx, wordIdx: blankWordIdx };
        this.blankShownAt = performance.now();
        this._syncActiveBlankClasses();
      } else {
        this._selectFirstUnfinishedBlank(lineIdx);
      }
      this._renderChoicePanel();
    }

    const mediaTargetMs = Math.max(0, Math.round(targetLine.start_ms - this.lyricsOffsetMs));
    let res = await this.player.seek(mediaTargetMs, { ensurePlaying });
    if (
      res &&
      res.status !== "ok" &&
      res.status !== "control_forbidden" &&
      this.player.source === "spotify" &&
      this.track?.spotifyTrackId
    ) {
      res = await this.player.play({
        trackUri: `spotify:track:${this.track.spotifyTrackId}`,
        positionMs: mediaTargetMs,
      });
    }
    if (res && res.status !== "ok" && res.message) {
      showToast(res.message, "warning", 4000);
    }
    this._updatePlayPauseLabel();
  }

  _bindControls() {
    document.getElementById("btn-repeat-line")?.addEventListener("click", () => this.repeatLine());
    document.getElementById("pill-repeat-btn")?.addEventListener("click", () => this.repeatLine());
    document.getElementById("btn-skip-word")?.addEventListener("click", () => this.skipWord());
    document.getElementById("pill-skip-btn")?.addEventListener("click", () => this.skipWord());
    document.getElementById("btn-restart-song")?.addEventListener("click", () => this.restartSong());
    document.getElementById("btn-finish-session")?.addEventListener("click", () => this.finishSession(false));
    document.getElementById("btn-capture-active")?.addEventListener("click", () => this.captureActiveWord());
    document.getElementById("btn-open-in-studio")?.addEventListener("click", () => {
      if (this.track && this.onOpenInStudio) this.onOpenInStudio(this.track);
    });

    document.getElementById("btn-play-pause")?.addEventListener("click", () => this.togglePlayPause());
    document.getElementById("btn-stop-song")?.addEventListener("click", () => this.stopSong());
    document.getElementById("saved-encounter-close")?.addEventListener("click", () => {
      document.getElementById("saved-encounter-bar")?.classList.add("hidden");
    });

    // Live sync offset controls
    document.querySelectorAll("[data-sync-delta]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const delta = Number(btn.dataset.syncDelta || 0);
        if (delta) this.adjustSyncOffset(delta);
      });
    });
    document.getElementById("btn-sync-snap")?.addEventListener("click", () => this.snapSyncToActiveLine());
    document.getElementById("btn-sync-reset")?.addEventListener("click", () => this.resetSyncOffset());
    document.getElementById("btn-sync-mismatch-dismiss")?.addEventListener("click", () => {
      this.syncMismatchDismissed = true;
      this.hideSyncMismatchBanner();
    });

    document.getElementById("btn-rewind-5")?.addEventListener("click", async () => {
      const pos = Math.max(0, this.player.getPositionMs() - 5000);
      this.pausedByApp = false;
      this.waitingLineIdx = -1;
      this.bypassAutoPauseLineIdx = -1;
      this.repeatLeadIn = null;
      this._hideWaitingPill();
      const idx = findLineIndex(this.lines, Math.max(0, pos + this.lyricsOffsetMs));
      if (idx >= 0) {
        this.activeLineIdx = idx;
        this._highlightActiveLine(idx, false);
        if (this.getSettings().mode !== "karaoke") {
          this._selectFirstUnfinishedBlank(idx);
          this._renderChoicePanel();
        }
      }
      const res = await this.player.seek(pos, { ensurePlaying: true });
      if (res && res.status !== "ok" && res.message) {
        showToast(res.message, "warning", 4000);
      }
    });

    const slider = document.getElementById("media-seek-slider");
    if (slider) {
      slider.addEventListener("input", () => {
        this.seekingByUser = true;
        const dur = this.player.getDurationMs() || this.track?.durationMs || 0;
        const target = Math.round((Number(slider.value) / 1000) * dur);
        document.getElementById("time-current").textContent = formatTime(target);
      });
      slider.addEventListener("change", async () => {
        this.seekingByUser = false;
        slider.blur();
        const dur = this.player.getDurationMs() || this.track?.durationMs || 0;
        const target = Math.round((Number(slider.value) / 1000) * dur);
        this.pausedByApp = false;
        this.waitingLineIdx = -1;
        this.bypassAutoPauseLineIdx = -1;
        this.repeatLeadIn = null;
        this._hideWaitingPill();
        const idx = findLineIndex(this.lines, Math.max(0, target + this.lyricsOffsetMs));
        if (idx >= 0) {
          this.activeLineIdx = idx;
          this._highlightActiveLine(idx, false);
          if (this.getSettings().mode !== "karaoke") {
            this._selectFirstUnfinishedBlank(idx);
            this._renderChoicePanel();
          }
        }
        const res = await this.player.seek(target);
        if (res && res.status !== "ok" && res.message) {
          showToast(res.message, "warning", 4000);
        }
        this.focusGameStage();
      });
      slider.addEventListener("pointerup", () => {
        slider.blur();
        this.focusGameStage();
      });
    }

    // Summary Modal buttons
    document.getElementById("sum-replay-btn")?.addEventListener("click", () => {
      this._hideSummary();
      this.restartSong();
    });
    document.getElementById("sum-close-btn")?.addEventListener("click", () => this._hideSummary());
    document.getElementById("sum-continue-relaxed")?.addEventListener("click", () => {
      this._hideSummary();
      this.arcadeGameOver = false;
      this.arcadeLife = 100;
      document.getElementById("style-btn-relaxed")?.click();
    });
  }

  _bindKeyboard() {
    // Reclaim keyboard focus automatically if the user clicks inside the cross-origin YouTube iframe
    window.addEventListener("blur", () => {
      const playView = document.getElementById("view-play");
      if (!playView || !playView.classList.contains("active")) return;
      if (this._hasBlockingOverlayOpen()) return;
      if (document.activeElement?.tagName === "IFRAME") {
        if (this.iframeFocusTimer) window.clearTimeout(this.iframeFocusTimer);
        this.iframeFocusTimer = window.setTimeout(() => {
          if (
            document.getElementById("view-play")?.classList.contains("active") &&
            !this._hasBlockingOverlayOpen() &&
            document.activeElement?.tagName === "IFRAME"
          ) {
            this.focusGameStage();
          }
        }, 180);
      }
    });

    // Clicking anywhere on the lyrics stage reclaims keyboard focus for instant typing
    document.getElementById("lyrics-stage")?.addEventListener("pointerdown", () => {
      if (!this._hasBlockingOverlayOpen()) {
        window.setTimeout(() => this.focusGameStage(), 0);
      }
    });

    // Direct input fallback for IME / dead keys / mobile / WebView2 focus edge cases
    const directInput = document.getElementById("write-direct-input");
    if (directInput) {
      directInput.addEventListener("input", () => {
        const val = directInput.value;
        if (!val) return;
        directInput.value = "";
        if (this.getSettings().mode !== "write") return;
        for (const ch of val) {
          if (ch.trim()) this.handleTypedChar(ch);
        }
      });
    }

    window.addEventListener("keydown", (ev) => {
      // Only active when Play view is visible
      const playView = document.getElementById("view-play");
      if (!playView || !playView.classList.contains("active")) return;

      // Ignore if typing inside an actual visible text input/textarea/select or modal open
      if (this._isTextEntryTarget(ev.target)) return;
      if (!document.getElementById("settings-modal")?.classList.contains("hidden")) return;
      if (!document.getElementById("summary-modal")?.classList.contains("hidden")) return;
      if (!document.getElementById("card-editor-modal")?.classList.contains("hidden")) return;

      const popoverOpen = Boolean(this.popover?.isOpen?.());

      // When word dictionary popover is open, allow Space (play/pause) but let the popover handle Enter / Ctrl+S / Esc
      if (popoverOpen) {
        if ((ev.code === "Space" || ev.key === " ") && !ev.ctrlKey && !ev.metaKey && !ev.altKey) {
          ev.preventDefault();
          if (document.activeElement && document.activeElement.tagName === "BUTTON") {
            document.activeElement.blur();
          }
          this.togglePlayPause();
        }
        return;
      }

      // Ctrl+S -> Capture active word as flashcard
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "s") {
        ev.preventDefault();
        this.captureActiveWord();
        return;
      }

      // Alt+Left / Alt+Right -> quick +/-0.25s lyrics sync nudge
      if (ev.altKey && !ev.ctrlKey && !ev.metaKey && (ev.key === "ArrowLeft" || ev.key === "ArrowRight")) {
        ev.preventDefault();
        this.adjustSyncOffset(ev.key === "ArrowRight" ? 250 : -250);
        return;
      }

      if (ev.ctrlKey || ev.metaKey || ev.altKey) return;

      // Space -> Toggle Play / Pause for both YouTube and Spotify
      if (ev.code === "Space" || ev.key === " ") {
        ev.preventDefault();
        if (document.activeElement && document.activeElement.tagName === "BUTTON") {
          document.activeElement.blur();
        }
        this.togglePlayPause();
        return;
      }

      if (ev.key === "Backspace") {
        ev.preventDefault();
        this.repeatLine();
        return;
      }

      if (ev.key === "ArrowLeft") {
        ev.preventDefault();
        this.stepLine(-1);
        return;
      }

      if (ev.key === "ArrowRight") {
        ev.preventDefault();
        this.stepLine(1);
        return;
      }

      if (ev.key === "Tab") {
        ev.preventDefault();
        this.skipWord();
        return;
      }

      const settings = this.getSettings();
      if (settings.mode === "choice") {
        const digit =
          ["1", "2", "3", "4"].includes(ev.key)
            ? ev.key
            : ev.code === "Digit1" || ev.code === "Numpad1"
            ? "1"
            : ev.code === "Digit2" || ev.code === "Numpad2"
            ? "2"
            : ev.code === "Digit3" || ev.code === "Numpad3"
            ? "3"
            : ev.code === "Digit4" || ev.code === "Numpad4"
            ? "4"
            : "";
        if (digit) {
          ev.preventDefault();
          this.chooseOption(Number(digit) - 1);
          return;
        }
        if (ev.key.length === 1 && /\p{L}/u.test(ev.key)) {
          const now = performance.now();
          if (now - this.lastChoiceModeHintAt > 6000) {
            this.lastChoiceModeHintAt = now;
            showToast("Şu an 'Seç (1–4)' modundasın — klavyeden kelime yazmak için üstten 'Yaz' moduna geç.", "info", 3800);
          }
        }
        return;
      }

      if (settings.mode === "write" && ev.key.length === 1 && !ev.isComposing) {
        const stripAccents = settings.strict_accents !== "true";
        const chNorm = normalize(ev.key, stripAccents);
        if (chNorm) {
          ev.preventDefault();
          this.handleTypedChar(ev.key);
        }
      }
    });
  }

  async loadTrack(trackInfo, lines = []) {
    this.track = {
      source: trackInfo.source || "youtube",
      trackKey: trackInfo.trackKey || (trackInfo.youtubeId ? `yt:${trackInfo.youtubeId}` : `sp:${trackInfo.artist}-${trackInfo.title}`),
      youtubeId: trackInfo.youtubeId || null,
      spotifyTrackId: trackInfo.spotifyTrackId || "",
      spotifyPlaylistId: trackInfo.spotifyPlaylistId || null,
      exerciseId: trackInfo.exerciseId || null,
      title: trackInfo.title || "Bilinmeyen Şarkı",
      artist: trackInfo.artist || "Bilinmeyen Sanatçı",
      language: trackInfo.language || "en",
      genre: trackInfo.genre || "Pop",
      durationMs: Number(trackInfo.durationMs || 0),
      lrcDurationMs: Number(trackInfo.lrcDurationMs || 0),
      syncWarning: trackInfo.syncWarning || "",
      syncedLrc: trackInfo.syncedLrc || "",
    };

    document.getElementById("current-track-title").textContent = this.track.title;
    document.getElementById("current-track-artist").textContent = this.track.artist;
    this.lines = lines || [];
    this.syncMismatchDismissed = false;
    this._loadSavedOffset();
    this.hideSyncMismatchBanner();
    if (this.track.source === "youtube" && this.track.syncWarning) {
      this.showSyncMismatchBanner(this.track.syncWarning);
    }

    if (!this.lines.length) {
      this.prepared = [];
      this._renderNoLyrics(trackInfo.lyricsMessage || "Bu şarkı için senkron şarkı sözü bulunamadı.");
      this._resetMetrics();
      return;
    }

    clearStatus();
    await this.prepareCurrentSong();
  }

  async prepareCurrentSong() {
    if (!this.track || !this.lines.length) return;
    const settings = this.getSettings();
    const rawLines = this.lines.map((l) => l.text);
    const prep = await apiFetch("/api/dictation/prepare", {
      method: "POST",
      body: {
        lines: rawLines,
        difficulty: settings.difficulty,
        language: this.track.language || "en",
        mode: settings.mode,
      },
    });

    this.prepared = (prep.lines || []).map((pl) => ({
      skipped: Boolean(pl.skipped),
      words: (pl.words || []).map((w) => ({
        ...w,
        typed: "",
        solved: !w.masked,
        skippedWord: false,
        eliminated: new Set(),
      })),
    }));

    this.totalGaps = Number(prep.total_gaps || 0);
    this._resetMetrics();
    this.activeLineIdx = 0;
    this._selectFirstUnfinishedBlank(0);
    this._renderLyrics();
    this._renderChoicePanel();
    this._updateHud();
  }

  _resetMetrics() {
    this.score = 0;
    this.combo = 0;
    this.maxCombo = 0;
    this.hits = 0;
    this.mistakes = 0;
    this.skips = 0;
    this.speedBonus = 0;
    this.sessionSaved = false;
    this.finishingSession = false;
    this.pausedByApp = false;
    this.waitingLineIdx = -1;
    this.bypassAutoPauseLineIdx = -1;
    this.repeatLeadIn = null;
    this.arcadeLife = 100;
    this.arcadeGameOver = false;
    this.blankShownAt = performance.now();
    this.notifiedWordsInSong.clear();
    document.getElementById("saved-encounter-bar")?.classList.add("hidden");
    this._hideWaitingPill();
    this._updateHud();
  }

  async restartSong() {
    if (!this.track) return;
    await this.prepareCurrentSong();
    await this.player.seek(0, { ensurePlaying: true });
  }

  /* ---------------- Core Sync Loop (50 ms) ---------------- */

  _startSyncLoop() {
    window.setInterval(() => {
      const now = performance.now();
      const dt = Math.min(0.25, (now - this.lastTickAt) / 1000);
      this.lastTickAt = now;

      if (!this.track) return;

      const rawPosMs = this.player.getPositionMs();
      const posMs = Math.max(0, rawPosMs + this.lyricsOffsetMs);
      const durMs = this.player.getDurationMs() || this.track.durationMs || 0;

      // Update timeline UI
      if (!this.seekingByUser) {
        document.getElementById("time-current").textContent = formatTime(rawPosMs);
        document.getElementById("time-duration").textContent = formatTime(durMs);
        const slider = document.getElementById("media-seek-slider");
        if (slider && durMs > 0) {
          slider.value = String(Math.min(1000, Math.round((rawPosMs / durMs) * 1000)));
        }
      }
      this._updatePlayPauseLabel();

      if (!this.lines.length || !this.prepared.length) return;

      // Live duration-mismatch check once YouTube player reports actual video duration
      if (
        this.track.source === "youtube" &&
        !this.syncMismatchDismissed &&
        !this.track.syncWarning &&
        durMs > 0
      ) {
        const lrcDurMs =
          this.track.lrcDurationMs ||
          (this.lines.length ? Number(this.lines[this.lines.length - 1].end_ms || 0) : 0);
        if (lrcDurMs > 0 && Math.abs(durMs - lrcDurMs) > 8000) {
          const diffS = Math.round(Math.abs(durMs - lrcDurMs) / 1000);
          const dir = durMs > lrcDurMs ? "daha uzun (klip introsu/outrosu olabilir)" : "daha kısa (kısaltılmış klip olabilir)";
          const msg = `Video süresi (${formatTime(durMs)}) şarkı sözü süresinden (${formatTime(lrcDurMs)}) ${diffS} sn ${dir}. Stüdyo videosuna geçebilir veya senkron kaydırmayı kullanabilirsiniz.`;
          this.track.syncWarning = msg;
          this.showSyncMismatchBanner(msg);
        }
      }

      const settings = this.getSettings();
      const isKaraoke = settings.mode === "karaoke";
      const isArcade = settings.game_style === "arcade" && !isKaraoke;

      // Arcade life bar drain when waiting at line end
      if (isArcade && !this.arcadeGameOver && this.pausedByApp && this.waitingLineIdx >= 0) {
        this.arcadeLife = Math.max(0, this.arcadeLife - dt * 11.5);
        this._updateArcadeBar();
        if (this.arcadeLife <= 0) {
          this.arcadeGameOver = true;
          this.player.pause();
          this.finishSession(true);
          return;
        }
      }

      // If currently paused by app waiting for blanks on waitingLineIdx, stay locked on that line
      if (this.pausedByApp && this.waitingLineIdx >= 0) {
        return;
      }

      // While playing the lead-in from the tail of the previous line (Backspace repeat),
      // keep the target line highlighted & active and prevent auto-pausing on the previous line
      if (this.repeatLeadIn) {
        if (
          posMs >= this.repeatLeadIn.targetStartMs - 150 ||
          performance.now() > this.repeatLeadIn.expiresAt
        ) {
          this.repeatLeadIn = null;
        } else {
          return;
        }
      }

      // Check if active line has reached end_ms while blanks remain incomplete
      if (!isKaraoke && this.activeLineIdx >= 0 && this.activeLineIdx < this.lines.length) {
        const curLine = this.lines[this.activeLineIdx];
        if (
          this.player.isPlaying &&
          this.activeLineIdx !== this.bypassAutoPauseLineIdx &&
          posMs > curLine.start_ms + 120 &&
          posMs >= curLine.end_ms - 80 &&
          this._hasUnfinishedBlanks(this.activeLineIdx)
        ) {
          this.waitingLineIdx = this.activeLineIdx;
          this.pausedByApp = true;
          this.player.pause();
          this._showWaitingPill();
          this._highlightActiveLine(this.activeLineIdx, true);
          return;
        }
      }

      // Normal line sync via binary search
      const idx = findLineIndex(this.lines, posMs);
      if (idx !== -1 && idx !== this.activeLineIdx) {
        this.activeLineIdx = idx;
        this.bypassAutoPauseLineIdx = -1;
        this._highlightActiveLine(idx, false);
        this._checkLineSavedEncounters(idx);
        if (!isKaraoke) {
          this._selectFirstUnfinishedBlank(idx);
          this._renderChoicePanel();
        }
      }

      // Auto-complete check at end of song
      if (
        !this.sessionSaved &&
        !isKaraoke &&
        this.totalGaps > 0 &&
        this.hits + this.skips >= this.totalGaps &&
        this.activeLineIdx === this.lines.length - 1
      ) {
        this.finishSession(false);
      }
    }, 50);
  }

  _hasUnfinishedBlanks(lineIdx) {
    const pl = this.prepared[lineIdx];
    if (!pl || pl.skipped) return false;
    return pl.words.some((w) => w.masked && !w.solved);
  }

  _selectFirstUnfinishedBlank(fromLineIdx) {
    const start = Math.max(0, fromLineIdx);
    const pl = this.prepared[start];
    if (pl && !pl.skipped) {
      const wIdx = pl.words.findIndex((w) => w.masked && !w.solved);
      if (wIdx !== -1) {
        this.activeBlank = { lineIdx: start, wordIdx: wIdx };
        this.blankShownAt = performance.now();
        this._syncActiveBlankClasses();
        return true;
      }
    }
    this.activeBlank = null;
    this._syncActiveBlankClasses();
    return false;
  }

  /* ---------------- Write Mode ---------------- */

  handleTypedChar(rawChar) {
    if (this.arcadeGameOver) return;
    if (!this.activeBlank) {
      if (this.activeLineIdx >= 0) this._selectFirstUnfinishedBlank(this.activeLineIdx);
      if (!this.activeBlank) return;
    }

    const { lineIdx, wordIdx } = this.activeBlank;
    const w = this.prepared[lineIdx]?.words[wordIdx];
    if (!w || w.solved) return;

    const stripAccents = this.getSettings().strict_accents !== "true";
    const expectedFull = normalize(w.text, stripAccents);
    const typedChar = normalize(rawChar, stripAccents);
    if (!typedChar) return;

    const nextIdx = w.typed.length;
    const expectedSlice = expectedFull.slice(nextIdx, nextIdx + typedChar.length);

    if (typedChar === expectedSlice) {
      w.typed += typedChar;
      this._updateWordDom(lineIdx, wordIdx);
      if (w.typed.length >= expectedFull.length) {
        this._completeBlank(lineIdx, wordIdx, false);
      }
    } else {
      this.mistakes += 1;
      this.combo = 0;
      if (this.getSettings().game_style === "arcade") {
        this.arcadeLife = Math.max(0, this.arcadeLife - 4);
        this._updateArcadeBar();
      }
      this._flashWrongBlank(lineIdx, wordIdx);
      this._updateHud();
    }
  }

  /* ---------------- Choice Mode ---------------- */

  chooseOption(optIndex) {
    if (this.arcadeGameOver || !this.activeBlank) return;
    const { lineIdx, wordIdx } = this.activeBlank;
    const w = this.prepared[lineIdx]?.words[wordIdx];
    if (!w || w.solved || !w.options || optIndex < 0 || optIndex >= w.options.length) return;
    if (w.eliminated.has(optIndex)) return;

    const picked = w.options[optIndex];
    const stripAccents = this.getSettings().strict_accents !== "true";
    if (normalize(picked, stripAccents) === normalize(w.text, stripAccents)) {
      this._completeBlank(lineIdx, wordIdx, false);
    } else {
      w.eliminated.add(optIndex);
      this.mistakes += 1;
      this.combo = 0;
      if (this.getSettings().game_style === "arcade") {
        this.arcadeLife = Math.max(0, this.arcadeLife - 8);
        this._updateArcadeBar();
      }
      this._renderChoicePanel(optIndex);
      this._updateHud();
    }
  }

  /* ---------------- Completion, Skip & Repeat ---------------- */

  _completeBlank(lineIdx, wordIdx, wasSkipped) {
    const w = this.prepared[lineIdx]?.words[wordIdx];
    if (!w || w.solved) return;

    w.solved = true;
    w.skippedWord = Boolean(wasSkipped);

    const diff = this.getSettings().difficulty || "beginner";
    const mult = DIFF_MULT[diff] || 1.0;

    if (wasSkipped) {
      this.skips += 1;
      this.combo = 0;
      this.score = Math.max(0, this.score - Math.round(50 * mult));
    } else {
      this.hits += 1;
      this.combo += 1;
      if (this.combo > this.maxCombo) this.maxCombo = this.combo;
      const elapsedSec = (performance.now() - this.blankShownAt) / 1000;
      const bonus = elapsedSec < 2.2 ? 35 : elapsedSec < 4.5 ? 15 : 0;
      this.speedBonus += bonus;
      this.score += Math.round((100 + this.combo * 15 + bonus) * mult);
      if (this.getSettings().game_style === "arcade") {
        this.arcadeLife = Math.min(100, this.arcadeLife + 12);
        this._updateArcadeBar();
      }
    }

    this._updateWordDom(lineIdx, wordIdx);

    // If the newly revealed word is already in the user's saved vocabulary, notify them now!
    const norm = normalize(w.text);
    if (norm && this.savedWords[norm]) {
      this._notifySavedEncounter(norm, lineIdx, wordIdx, true);
    }

    // Move to next blank on the same line
    const hasMore = this._selectFirstUnfinishedBlank(lineIdx);
    this._renderChoicePanel();
    this._updateHud();

    // Auto-resume ONLY if app caused the pause
    if (!hasMore && this.pausedByApp && this.waitingLineIdx === lineIdx) {
      this.pausedByApp = false;
      this.waitingLineIdx = -1;
      this._hideWaitingPill();
      this._highlightActiveLine(lineIdx, false);
      this.player.play();
    }

    // Check if all blanks across the entire song are done
    if (this.totalGaps > 0 && this.hits + this.skips >= this.totalGaps && !this.sessionSaved) {
      window.setTimeout(() => this.finishSession(false), 600);
    }
  }

  skipWord() {
    if (this.getSettings().mode === "karaoke" || this.arcadeGameOver) return;
    if (!this.activeBlank && this.activeLineIdx >= 0) {
      this._selectFirstUnfinishedBlank(this.activeLineIdx);
    }
    if (!this.activeBlank) return;
    this._completeBlank(this.activeBlank.lineIdx, this.activeBlank.wordIdx, true);
  }

  stepLine(delta) {
    if (!this.lines.length) return;
    const baseIdx = this.waitingLineIdx >= 0 ? this.waitingLineIdx : this.activeLineIdx >= 0 ? this.activeLineIdx : 0;
    const targetIdx = Math.max(0, Math.min(this.lines.length - 1, baseIdx + delta));
    this.seekToLine(targetIdx, { ensurePlaying: true });
  }

  repeatLine() {
    if (!this.lines.length) return;
    const idx = this.waitingLineIdx >= 0 ? this.waitingLineIdx : Math.max(0, this.activeLineIdx);
    const line = this.lines[idx];
    if (!line) return;

    // Start near the tail of the previous line (~1.1s–1.8s lead-in) so the target line enters naturally
    let targetMs;
    if (idx > 0) {
      const prevLine = this.lines[idx - 1];
      const prevDur = Math.max(0, line.start_ms - prevLine.start_ms);
      const leadInMs = Math.min(1800, Math.max(1100, Math.round(prevDur * 0.32)));
      targetMs = Math.max(prevLine.start_ms, line.start_ms - leadInMs);
    } else {
      targetMs = Math.max(0, line.start_ms - 1200);
    }

    this.pausedByApp = false;
    this.waitingLineIdx = -1;
    this.bypassAutoPauseLineIdx = -1;
    this.activeLineIdx = idx;
    this.repeatLeadIn =
      targetMs < line.start_ms
        ? {
            targetLineIdx: idx,
            targetStartMs: line.start_ms,
            expiresAt: performance.now() + Math.max(3500, line.start_ms - targetMs + 2200),
          }
        : null;
    this._hideWaitingPill();
    this._highlightActiveLine(idx, false);
    if (this.getSettings().mode !== "karaoke") {
      this._selectFirstUnfinishedBlank(idx);
      this._renderChoicePanel();
    }
    const mediaTargetMs = Math.max(0, Math.round(targetMs - this.lyricsOffsetMs));
    this.player.seek(mediaTargetMs, { ensurePlaying: true });
  }

  async captureActiveWord() {
    if (!this.track || !this.lines.length || this.capturingWord) return;
    const lineIdx = this.activeBlank ? this.activeBlank.lineIdx : this.activeLineIdx;
    if (lineIdx < 0 || lineIdx >= this.lines.length) return;
    const pl = this.prepared[lineIdx];
    const lineText = this.lines[lineIdx].text;
    let wordText = "";
    if (this.activeBlank) {
      wordText = pl?.words[this.activeBlank.wordIdx]?.text || "";
    } else if (pl?.words?.length) {
      wordText = pl.words.find((w) => normalize(w.text).length > 2)?.text || pl.words[0].text;
    }
    wordText = cleanWord(wordText);
    if (!wordText) return;

    this.capturingWord = true;
    const btn = document.getElementById("btn-capture-active");
    if (btn) btn.disabled = true;
    try {
      const res = await apiFetch("/api/cards/capture", {
        method: "POST",
        body: {
          artist: this.track.artist,
          title: this.track.title,
          word: wordText,
          sentence: lineText,
          spotify_track_id: this.track.spotifyTrackId || "",
          spotify_playlist_id: this.track.spotifyPlaylistId || null,
          auto_enrich: true,
        },
      });
      const syncedNames = (res.synced_playlists || []).map((p) => p.playlist_name);
      const syncSuffix = syncedNames.length ? ` · Senkron: ${syncedNames.join(", ")}` : "";
      const msg = res.created_deck
        ? `"${wordText}" kaydedildi (yeni deste: ${res.deck.name})${syncSuffix}`
        : `"${wordText}" şarkı destesine eklendi${syncSuffix}`;
      showToast(msg, "success", 3800);
      if (this.onDeckChanged) this.onDeckChanged(res);
    } catch (err) {
      showToast(err.message || "Kart eklenemedi.", err.status === 409 ? "info" : "error");
    } finally {
      this.capturingWord = false;
      if (btn) btn.disabled = false;
    }
  }

  /* ---------------- Session Finish & Summary ---------------- */

  async finishSession(isGameOver = false) {
    if (!this.track || this.finishingSession) return;
    this.pausedByApp = false;
    this.waitingLineIdx = -1;
    this.bypassAutoPauseLineIdx = -1;
    this._hideWaitingPill();
    await this.player.pause();
    this._updatePlayPauseLabel();

    const settings = this.getSettings();
    if (settings.mode === "karaoke") {
      showToast("Karaoke oturumu durduruldu.", "success");
      return;
    }
    if (this.sessionSaved) {
      document.getElementById("summary-modal")?.classList.remove("hidden");
      return;
    }
    this.finishingSession = true;
    this.sessionSaved = true;

    let resData = null;
    try {
      resData = await apiFetch("/api/sessions", {
        method: "POST",
        body: {
          exercise_id: this.track.exerciseId,
          source: this.track.source,
          track_key: this.track.trackKey,
          title: this.track.title,
          artist: this.track.artist,
          language: this.track.language,
          mode: settings.mode,
          difficulty: settings.difficulty,
          game_style: settings.game_style,
          hits: this.hits,
          mistakes: this.mistakes,
          skips: this.skips,
          total_gaps: this.totalGaps,
          max_combo: this.maxCombo,
          score: this.score,
          speed_bonus: this.speedBonus,
          completed: !isGameOver,
        },
      });
      if (resData.profile && this.onProfileUpdate) {
        this.onProfileUpdate(resData.profile);
      }
    } catch (_e) {
      // still show local summary
    } finally {
      this.finishingSession = false;
    }

    const sess = resData?.session;
    const grade = sess?.grade || (this.hits > 0 ? "B" : "D");
    const acc = sess?.accuracy ?? (this.hits + this.mistakes + this.skips > 0 ? this._calcAccuracy() : 0);
    const isBest = Boolean(resData?.is_new_best);

    const modal = document.getElementById("summary-modal");
    document.getElementById("summary-grade").textContent = isGameOver ? "!" : grade;
    document.getElementById("summary-title").textContent = isGameOver
      ? "Arcade Süre Doldu"
      : isBest
      ? "Yeni Kişisel Rekor!"
      : "Oturum Tamamlandı";
    document.getElementById("summary-subtitle").textContent = `${this.track.artist} — ${this.track.title}`;
    document.getElementById("sum-score").textContent = String(sess?.score ?? this.score);
    document.getElementById("sum-accuracy").textContent = `${acc}%`;
    document.getElementById("sum-counts").textContent = `${this.hits} / ${this.mistakes} / ${this.skips}`;
    document.getElementById("sum-combo").textContent = `${this.maxCombo}x`;
    document.getElementById("sum-continue-relaxed")?.classList.toggle("hidden", !isGameOver);
    modal?.classList.remove("hidden");
  }

  _hideSummary() {
    document.getElementById("summary-modal")?.classList.add("hidden");
  }

  /* ---------------- Rendering ---------------- */

  _renderLyrics() {
    const container = document.getElementById("lyrics-container");
    if (!container) return;

    const list = document.createElement("div");
    list.className = "lyrics-list";
    list.id = "lyrics-list";

    this.prepared.forEach((pl, lineIdx) => {
      const lineDiv = document.createElement("div");
      lineDiv.className = "lyric-line";
      lineDiv.dataset.lineIdx = String(lineIdx);
      if (lineIdx === this.activeLineIdx) lineDiv.classList.add("active");

      const seekBtn = document.createElement("button");
      seekBtn.type = "button";
      seekBtn.className = "lyric-seek-btn";
      seekBtn.title = "Bu satıra geç ve çal";
      const startMs = this.lines[lineIdx]?.start_ms ?? 0;
      seekBtn.innerHTML = `<span class="lyric-play-icon" aria-hidden="true">▶</span><span class="lyric-ts">${formatTime(startMs)}</span>`;
      seekBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        this.seekToLine(lineIdx);
      });
      lineDiv.appendChild(seekBtn);

      const wordsWrap = document.createElement("div");
      wordsWrap.className = "lyric-words";
      pl.words.forEach((w, wordIdx) => {
        wordsWrap.appendChild(this._buildWordNode(lineIdx, wordIdx, w));
      });
      lineDiv.appendChild(wordsWrap);

      lineDiv.addEventListener("click", (ev) => {
        if (ev.target.closest(".blank-slot")) return;
        // Clicking anywhere on a lyric line jumps to that line & plays (like Spotify).
        // Clicking a word on the ALREADY active line opens the dictionary popover instead.
        if (lineIdx === this.activeLineIdx && ev.target.closest(".lyric-word")) return;
        this.seekToLine(lineIdx);
      });

      list.appendChild(lineDiv);
    });

    container.innerHTML = "";
    container.appendChild(list);
    this._syncActiveBlankClasses();
    this._renderSongSavedSummary();
  }

  _applySavedStylesToRenderedLyrics() {
    document.querySelectorAll("#lyrics-list .lyric-word").forEach((el) => {
      const wn = normalize(el.textContent || "");
      const info = wn ? this.savedWords[wn] : null;
      el.classList.toggle("saved-vocab", Boolean(info));
      if (!info) {
        el.classList.remove("saved-encounter-pulse");
      }
      el.title = info
        ? `Kayıtlı kelimen${info.meaning ? `: ${info.meaning}` : ""} — Satıra geçmek için tıkla, sözlük için aktif satırda veya Shift+Tıkla`
        : "Satıra geçmek için tıkla · Sözlük/kart için aktif satırda veya Shift+Tıkla";
    });
  }

  _renderSongSavedSummary() {
    const el = document.getElementById("song-saved-summary");
    if (!el) return;
    if (!this.prepared.length) {
      el.classList.add("hidden");
      return;
    }
    const found = new Map();
    for (const pl of this.prepared) {
      for (const w of pl.words) {
        const wn = normalize(w.text);
        if (wn && this.savedWords[wn] && !found.has(wn)) {
          found.set(wn, this.savedWords[wn]);
        }
      }
    }
    if (!found.size) {
      el.classList.add("hidden");
      return;
    }
    const preview = Array.from(found.values())
      .slice(0, 6)
      .map((item) => `<em>${escapeHtml(item.word)}</em>`)
      .join(", ");
    const extra = found.size > 6 ? ` +${found.size - 6}` : "";
    el.innerHTML = `Bu şarkıda <strong>${found.size} kayıtlı kelimen</strong> geçiyor: ${preview}${extra}`;
    el.classList.remove("hidden");
  }

  _checkLineSavedEncounters(lineIdx) {
    const pl = this.prepared[lineIdx];
    if (!pl || !pl.words) return;
    pl.words.forEach((w, wordIdx) => {
      // Never spoil an unsolved hidden blank; wait until solved/revealed
      if (w.masked && !w.solved) return;
      const wn = normalize(w.text);
      if (wn && this.savedWords[wn] && !this.notifiedWordsInSong.has(wn)) {
        this._notifySavedEncounter(wn, lineIdx, wordIdx, false);
      }
    });
  }

  _notifySavedEncounter(wordNorm, lineIdx, wordIdx, fromSolve) {
    const info = this.savedWords[wordNorm];
    if (!info || this.notifiedWordsInSong.has(wordNorm)) return;
    this.notifiedWordsInSong.add(wordNorm);

    const bar = document.getElementById("saved-encounter-bar");
    const titleEl = document.getElementById("saved-encounter-title");
    const detailEl = document.getElementById("saved-encounter-detail");
    const meaningPart = info.meaning ? ` — ${info.meaning}` : "";
    const deckPart = info.decks?.length ? ` (${info.decks[0]})` : "";

    if (bar && titleEl && detailEl) {
      titleEl.textContent = fromSolve
        ? `Kayıtlı kelimeni hatırladın: "${info.word}"`
        : `Kayıtlı kelimen karşına çıktı: "${info.word}"`;
      detailEl.textContent = `${info.meaning || "Anlam girilmemiş"}${deckPart}`;
      bar.classList.remove("hidden");
      if (this.encounterHideTimer) window.clearTimeout(this.encounterHideTimer);
      this.encounterHideTimer = window.setTimeout(() => {
        bar.classList.add("hidden");
      }, 6500);
    }

    const wordEl = document.querySelector(
      `#lyrics-list [data-line-idx="${lineIdx}"][data-word-idx="${wordIdx}"]`
    );
    if (wordEl) {
      wordEl.classList.remove("saved-encounter-pulse");
      void wordEl.offsetWidth;
      wordEl.classList.add("saved-encounter-pulse");
    }

    showToast(`Kayıtlı kelimen karşına çıktı: "${info.word}"${meaningPart}`, "info", 4200);
  }

  _buildWordNode(lineIdx, wordIdx, w) {
    if (!w.masked || w.solved) {
      const span = document.createElement("span");
      span.className = "lyric-word";
      if (w.masked && w.solved) {
        span.classList.add(w.skippedWord ? "skipped" : "solved");
      }
      const wn = normalize(w.text);
      const savedInfo = wn ? this.savedWords[wn] : null;
      if (savedInfo) {
        span.classList.add("saved-vocab");
      }
      span.dataset.lineIdx = String(lineIdx);
      span.dataset.wordIdx = String(wordIdx);
      span.textContent = w.text;
      span.title = savedInfo
        ? `Kayıtlı kelimen${savedInfo.meaning ? `: ${savedInfo.meaning}` : ""} — Satıra geçmek için tıkla, sözlük için aktif satırda veya Shift+Tıkla`
        : "Satıra geçmek için tıkla · Sözlük/kart için aktif satırda veya Shift+Tıkla";
      span.addEventListener("click", (ev) => {
        // Spotify-like UX: clicking an inactive line's word jumps to that line;
        // clicking a word on the active line (or Shift/Alt+clicking any word) opens the dictionary popover.
        if (lineIdx === this.activeLineIdx || ev.shiftKey || ev.altKey) {
          ev.stopPropagation();
          this.popover.open({
            word: w.text,
            sentence: this.lines[lineIdx]?.text || "",
            anchorEl: span,
            sourceLang: this.track?.language || "en",
          });
          return;
        }
        ev.stopPropagation();
        this.seekToLine(lineIdx);
      });
      return span;
    }

    const slot = document.createElement("span");
    slot.className = "blank-slot";
    slot.dataset.lineIdx = String(lineIdx);
    slot.dataset.wordIdx = String(wordIdx);

    const stripAccents = this.getSettings().strict_accents !== "true";
    const expected = normalize(w.text, stripAccents);
    const len = Math.max(1, expected.length);

    for (let i = 0; i < len; i += 1) {
      const ch = document.createElement("span");
      ch.className = "blank-char";
      if (i < w.typed.length) {
        ch.textContent = w.typed[i];
        ch.classList.add("typed");
      } else {
        ch.textContent = "•";
        if (i === w.typed.length) ch.classList.add("cursor");
      }
      slot.appendChild(ch);
    }

    slot.addEventListener("click", (ev) => {
      ev.stopPropagation();
      if (lineIdx !== this.activeLineIdx) {
        this.seekToLine(lineIdx, { blankWordIdx: wordIdx });
        this.focusGameStage();
        return;
      }
      this.activeBlank = { lineIdx, wordIdx };
      this.blankShownAt = performance.now();
      this._syncActiveBlankClasses();
      this._renderChoicePanel();
      this.focusGameStage();
    });
    return slot;
  }

  _updateWordDom(lineIdx, wordIdx) {
    const selector = `[data-line-idx="${lineIdx}"][data-word-idx="${wordIdx}"]`;
    const oldEl = document.querySelector(`#lyrics-list ${selector}`);
    const w = this.prepared[lineIdx]?.words[wordIdx];
    if (!oldEl || !w) return;
    const fresh = this._buildWordNode(lineIdx, wordIdx, w);
    oldEl.replaceWith(fresh);
    this._syncActiveBlankClasses();
  }

  _flashWrongBlank(lineIdx, wordIdx) {
    const el = document.querySelector(`#lyrics-list [data-line-idx="${lineIdx}"][data-word-idx="${wordIdx}"]`);
    if (!el) return;
    el.classList.remove("wrong");
    void el.offsetWidth;
    el.classList.add("wrong");
    window.setTimeout(() => el.classList.remove("wrong"), 320);
  }

  _syncActiveBlankClasses() {
    document.querySelectorAll("#lyrics-list .blank-slot.active-blank").forEach((el) => {
      el.classList.remove("active-blank");
    });
    if (!this.activeBlank) return;
    const { lineIdx, wordIdx } = this.activeBlank;
    const el = document.querySelector(`#lyrics-list [data-line-idx="${lineIdx}"][data-word-idx="${wordIdx}"]`);
    if (el) el.classList.add("active-blank");
  }

  _highlightActiveLine(activeIdx, isWaiting) {
    const rows = document.querySelectorAll("#lyrics-list .lyric-line");
    rows.forEach((row, i) => {
      row.classList.toggle("active", i === activeIdx);
      row.classList.toggle("past", i < activeIdx);
      row.classList.toggle("waiting-pause", i === activeIdx && Boolean(isWaiting));
    });
    const activeRow = rows[activeIdx];
    const stage = document.getElementById("lyrics-stage");
    if (activeRow && stage) {
      // Scroll ONLY inside #lyrics-stage so the outer page never jumps or hides the Play Toolbar
      const rowRect = activeRow.getBoundingClientRect();
      const stageRect = stage.getBoundingClientRect();
      const desiredTop =
        stage.scrollTop + (rowRect.top - stageRect.top) - stage.clientHeight / 2 + rowRect.height / 2;
      stage.scrollTo({ top: Math.max(0, desiredTop), behavior: "smooth" });
    }
  }

  _renderChoicePanel(wrongFlashIdx = -1) {
    const panel = document.getElementById("choice-panel");
    const grid = document.getElementById("choice-options-grid");
    const writeHelper = document.getElementById("write-helper-card");
    const mode = this.getSettings().mode;

    if (panel) panel.classList.toggle("hidden", mode !== "choice");
    if (writeHelper) writeHelper.classList.toggle("hidden", mode !== "write");
    if (mode !== "choice" || !grid) return;

    if (!this.activeBlank) {
      grid.innerHTML = `<div class="deck-sub" style="grid-column:1/-1;text-align:center;padding:8px;">Bu satır tamamlandı, sıradaki boşluk bekleniyor...</div>`;
      return;
    }

    const { lineIdx, wordIdx } = this.activeBlank;
    const w = this.prepared[lineIdx]?.words[wordIdx];
    const opts = w?.options || [];

    grid.innerHTML = opts
      .map((opt, idx) => {
        const elim = w.eliminated.has(idx);
        const wrongCls = idx === wrongFlashIdx ? "wrong" : "";
        return `
          <button type="button" class="choice-btn ${elim ? "eliminated" : ""} ${wrongCls}" data-opt-idx="${idx}" ${elim ? "disabled" : ""}>
            <span class="choice-key">${idx + 1}</span>
            <span>${escapeHtml(opt)}</span>
          </button>
        `;
      })
      .join("");

    grid.querySelectorAll(".choice-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.chooseOption(Number(btn.dataset.optIdx));
      });
    });
  }

  _renderNoLyrics(message) {
    const container = document.getElementById("lyrics-container");
    if (!container) return;
    container.innerHTML = `
      <div class="empty-stage">
        <h3>Senkron Şarkı Sözü Bulunamadı</h3>
        <p>${escapeHtml(message)}</p>
        <div style="display:flex;gap:8px;flex-wrap:wrap;justify-content:center;">
          <button class="btn btn-primary" id="inline-search-lrc-btn" type="button">LRCLIB’de Farklı Sorguyla Ara</button>
          <button class="btn" id="inline-open-studio-btn" type="button">Stüdyo’da Kendin Senkronla</button>
        </div>
        <div style="width:100%;max-width:460px;margin-top:10px;">
          <textarea class="textarea" id="inline-paste-lrc" placeholder="Veya [00:12.00] formatında LRC yapıştırın..." style="min-height:90px;"></textarea>
          <button class="btn btn-sm" id="inline-apply-lrc-btn" type="button" style="margin-top:8px;">Yapıştırılan LRC’yi Yükle</button>
        </div>
      </div>
    `;

    document.getElementById("inline-open-studio-btn")?.addEventListener("click", () => {
      if (this.track && this.onOpenInStudio) this.onOpenInStudio(this.track);
    });

    document.getElementById("inline-search-lrc-btn")?.addEventListener("click", async () => {
      const q = window.prompt("LRCLIB arama sorgusu (Sanatçı Şarkı):", `${this.track?.artist || ""} ${this.track?.title || ""}`.trim());
      if (!q) return;
      try {
        const res = await apiFetch(`/api/lyrics/search?q=${encodeURIComponent(q)}&duration_ms=${this.track?.durationMs || 0}`);
        if (res.status === "ok" && res.lines?.length) {
          this.track.syncedLrc = res.synced_lrc || "";
          this.lines = res.lines;
          showToast("Senkron şarkı sözleri bulundu!", "success");
          await this.prepareCurrentSong();
        } else {
          showToast(res.message || "Eşleşen zaman damgalı söz bulunamadı.", "error");
        }
      } catch (err) {
        showToast(err.message || "Arama başarısız.", "error");
      }
    });

    document.getElementById("inline-apply-lrc-btn")?.addEventListener("click", async () => {
      const raw = document.getElementById("inline-paste-lrc")?.value || "";
      if (!raw.trim()) return;
      try {
        const res = await apiFetch("/api/lyrics/parse", {
          method: "POST",
          body: { lrc: raw, duration_ms: this.track?.durationMs || 0 },
        });
        if (res.status === "ok" && res.lines?.length) {
          this.track.syncedLrc = raw;
          this.lines = res.lines;
          showToast("LRC yüklendi!", "success");
          await this.prepareCurrentSong();
        } else {
          showToast(res.message || "Geçerli LRC satırı bulunamadı.", "error");
        }
      } catch (err) {
        showToast(err.message || "LRC çözümlenemedi.", "error");
      }
    });
  }

  _calcAccuracy() {
    const attempts = this.hits + this.mistakes + this.skips;
    return attempts > 0 ? Math.round((this.hits / attempts) * 100) : 100;
  }

  _updateHud() {
    document.getElementById("hud-score").textContent = String(this.score);
    document.getElementById("hud-combo").textContent = `${this.combo}x`;
    document.getElementById("hud-progress").textContent = `${this.hits + this.skips} / ${this.totalGaps}`;
    document.getElementById("hud-mistakes").textContent = String(this.mistakes);
    document.getElementById("hud-accuracy").textContent = `${this._calcAccuracy()}%`;
    this._updateArcadeBar();
  }

  _updateArcadeBar() {
    const settings = this.getSettings();
    const wrap = document.getElementById("arcade-life-wrap");
    if (!wrap) return;
    const show = settings.game_style === "arcade" && settings.mode !== "karaoke";
    wrap.classList.toggle("hidden", !show);
    if (!show) return;
    const fill = document.getElementById("arcade-life-fill");
    const pct = document.getElementById("arcade-life-pct");
    const clamped = Math.max(0, Math.min(100, this.arcadeLife));
    if (fill) {
      fill.style.transform = `scaleX(${(clamped / 100).toFixed(3)})`;
      fill.classList.toggle("warn", clamped <= 55 && clamped > 25);
      fill.classList.toggle("danger", clamped <= 25);
    }
    if (pct) pct.textContent = `${Math.round(clamped)}%`;
  }

  _showWaitingPill() {
    document.getElementById("lyrics-waiting-pill")?.classList.remove("hidden");
  }

  _hideWaitingPill() {
    document.getElementById("lyrics-waiting-pill")?.classList.add("hidden");
  }

  _updatePlayPauseLabel() {
    const btn = document.getElementById("btn-play-pause");
    const syncLabel = document.getElementById("sync-status-label");
    if (btn) btn.textContent = this.player.isPlaying ? "Duraklat" : "Oynat";
    if (syncLabel) {
      syncLabel.textContent = this.pausedByApp
        ? "Boşluk bekleniyor"
        : this.player.isPlaying
        ? this.player.source === "spotify"
          ? "Spotify senkron"
          : "YouTube senkron"
        : "Duraklatıldı";
    }
  }
}
