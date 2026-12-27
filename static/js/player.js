/**
 * Unified Media Controller abstracting:
 *  - YouTube IFrame Player API (zero backend polling, exact local timestamps, playback speed)
 *  - Spotify Web API proxy (<= 1 poll / 2s, 429 Retry-After compliance, 50ms client interpolation)
 */

import { apiFetch, clearStatus, showStatus } from "./api.js";

let ytApiReady = Boolean(window.YT && window.YT.Player);
const ytReadyCallbacks = [];

const prevReady = window.onYouTubeIframeAPIReady;
window.onYouTubeIframeAPIReady = () => {
  ytApiReady = true;
  if (typeof prevReady === "function") prevReady();
  while (ytReadyCallbacks.length) {
    const cb = ytReadyCallbacks.shift();
    try {
      cb();
    } catch (_e) {
      // ignore
    }
  }
};

export function whenYouTubeReady(cb) {
  if (ytApiReady || (window.YT && window.YT.Player)) {
    ytApiReady = true;
    cb();
  } else {
    ytReadyCallbacks.push(cb);
  }
}

export class MediaController {
  constructor(callbacks = {}) {
    this.callbacks = callbacks;
    this.source = "youtube"; // 'youtube' | 'spotify'
    this.isPlaying = false;
    this.durationMs = 0;

    // YouTube state
    this.ytPlayer = null;
    this.ytReady = false;
    this.pendingVideoId = null;
    this.pendingAutoplay = true;
    this.currentVideoId = null;
    this.playbackRate = 1.0;
    this.ytPendingSeek = null; // { targetMs, expiresAt }

    // Spotify state
    this.spotifyAnchor = { progressMs: 0, at: performance.now() };
    this.spotifyTrackId = null;
    this.spotifyControlAllowed = true;
    this.spotifyPollTimer = null;
    this.spotifyNextPollAt = 0;
    this.spotifySuppressPollUntil = 0;
    this.spotifyCommandSeq = 0;
    this.spotifyPollingActive = false;
    this.lastSpotifyError = null;
  }

  resetSpotifyControl() {
    this.spotifyControlAllowed = true;
  }

  primeSpotifyTrack({ id = "", durationMs = 0, progressMs = 0, isPlaying = true } = {}) {
    this.spotifyControlAllowed = true;
    this.spotifyCommandSeq += 1;
    this.spotifySuppressPollUntil = performance.now() + 2400;
    if (id) this.spotifyTrackId = id;
    if (durationMs > 0) this.durationMs = Number(durationMs);
    this.isPlaying = Boolean(isPlaying);
    this.spotifyAnchor = {
      progressMs: Math.max(0, Math.round(progressMs)),
      at: performance.now(),
    };
    if (this.lastSpotifyError) {
      clearStatus();
      this.lastSpotifyError = null;
    }
  }

  setSource(source) {
    if (this.source === source) return;
    if (this.source === "youtube" && this.ytPlayer && this.ytReady) {
      try {
        this.ytPlayer.pauseVideo();
      } catch (_e) {}
    }
    this.source = source;
    this.isPlaying = false;
    this.ytPendingSeek = null;

    const ytStage = document.getElementById("youtube-stage");
    const spStage = document.getElementById("spotify-stage");
    const speedSel = document.getElementById("playback-speed-select");
    if (ytStage) ytStage.classList.toggle("hidden", source !== "youtube");
    if (spStage) spStage.classList.toggle("hidden", source !== "spotify");
    if (speedSel) speedSel.classList.toggle("hidden", source !== "youtube");

    if (source === "spotify") {
      this.spotifyControlAllowed = true;
      this.startSpotifyPolling();
    } else {
      this.stopSpotifyPolling();
    }
  }

  /* ---------------- YouTube ---------------- */

  loadYouTube(videoId, { autoplay = true } = {}) {
    this.setSource("youtube");
    this.currentVideoId = videoId;
    this.pendingVideoId = videoId;
    this.pendingAutoplay = autoplay;
    this.ytPendingSeek = null;
    this.hideYouTubeError();

    if (this.ytPlayer && this.ytReady) {
      try {
        if (autoplay) {
          this.ytPlayer.loadVideoById(videoId);
        } else {
          this.ytPlayer.cueVideoById(videoId);
        }
        this.ytPlayer.setPlaybackRate(this.playbackRate);
      } catch (_e) {
        this.pendingVideoId = videoId;
      }
      return;
    }

    whenYouTubeReady(() => {
      if (this.ytPlayer) return;
      const host = document.getElementById("yt-player-host");
      if (!host) return;
      const initialVideoId = this.pendingVideoId || videoId;
      const initialAutoplay = this.pendingAutoplay;
      this.ytPlayer = new window.YT.Player(host, {
        width: "100%",
        height: "100%",
        videoId: initialVideoId,
        playerVars: {
          autoplay: initialAutoplay ? 1 : 0,
          enablejsapi: 1,
          rel: 0,
          modestbranding: 1,
          playsinline: 1,
          origin: window.location.origin,
        },
        events: {
          onReady: (ev) => {
            this.ytReady = true;
            try {
              const iframe = ev.target.getIframe?.();
              if (iframe) iframe.setAttribute("referrerpolicy", "strict-origin-when-cross-origin");
            } catch (_e) {}
            try {
              ev.target.setPlaybackRate(this.playbackRate);
            } catch (_e) {}
            const dur = Math.round((ev.target.getDuration?.() || 0) * 1000);
            if (dur > 0) this.durationMs = dur;
            if (this.pendingVideoId && this.pendingVideoId !== initialVideoId) {
              if (this.pendingAutoplay) {
                ev.target.loadVideoById(this.pendingVideoId);
              } else {
                ev.target.cueVideoById(this.pendingVideoId);
              }
            }
          },
          onStateChange: (ev) => {
            const YTState = window.YT?.PlayerState || { PLAYING: 1, PAUSED: 2, ENDED: 0 };
            this.isPlaying = ev.data === YTState.PLAYING;
            const dur = Math.round((ev.target.getDuration?.() || 0) * 1000);
            if (dur > 0) this.durationMs = dur;
            if (this.callbacks.onStateChange) {
              this.callbacks.onStateChange({ isPlaying: this.isPlaying, ended: ev.data === YTState.ENDED });
            }
          },
          onError: (ev) => {
            this.isPlaying = false;
            this.showYouTubeError(ev.data);
            if (this.callbacks.onYouTubeError) {
              this.callbacks.onYouTubeError(ev.data);
            }
          },
        },
      });
    });
  }

  showYouTubeError(code) {
    const overlay = document.getElementById("yt-error-overlay");
    const desc = document.getElementById("yt-error-desc");
    const extLink = document.getElementById("yt-open-external-link");
    if (!overlay) return;
    if (desc) {
      if (code === 101 || code === 150) {
        desc.textContent = "Bu YouTube videosu kanal sahibi tarafından gömülü oynatmaya kapatılmış.";
      } else if (code === 153) {
        desc.textContent = "YouTube oynatıcı kimlik/Referer doğrulaması başarısız oldu (kod 153). Sayfayı http://localhost:8888 üzerinden açın veya alternatif video deneyin.";
      } else {
        desc.textContent = `YouTube oynatma hatası (kod ${code}). Alternatif bir video deneyebilirsiniz.`;
      }
    }
    if (extLink) {
      if (this.currentVideoId) {
        extLink.href = `https://www.youtube.com/watch?v=${encodeURIComponent(this.currentVideoId)}`;
        extLink.classList.remove("hidden");
      } else {
        extLink.classList.add("hidden");
      }
    }
    overlay.classList.remove("hidden");
  }

  hideYouTubeError() {
    const overlay = document.getElementById("yt-error-overlay");
    if (overlay) overlay.classList.add("hidden");
  }

  setSpeed(rate) {
    this.playbackRate = Number(rate) || 1.0;
    if (this.source === "youtube" && this.ytPlayer && this.ytReady) {
      try {
        this.ytPlayer.setPlaybackRate(this.playbackRate);
      } catch (_e) {}
    }
  }

  /* ---------------- Spotify ---------------- */

  startSpotifyPolling() {
    if (this.spotifyPollingActive) return;
    this.spotifyPollingActive = true;
    this.spotifyNextPollAt = 0;
    this._pollSpotify();
    this.spotifyPollTimer = window.setInterval(() => {
      if (!this.spotifyPollingActive || this.source !== "spotify") return;
      const now = performance.now();
      if (now < this.spotifyNextPollAt || now < this.spotifySuppressPollUntil) return;
      this._pollSpotify();
    }, 2000);
  }

  stopSpotifyPolling() {
    this.spotifyPollingActive = false;
    if (this.spotifyPollTimer) {
      window.clearInterval(this.spotifyPollTimer);
      this.spotifyPollTimer = null;
    }
  }

  async _pollSpotify() {
    const seqAtStart = this.spotifyCommandSeq;
    try {
      const data = await apiFetch("/api/playback");
      if (this.source !== "spotify") return;
      if (data.status === "rate_limited") {
        const retrySec = Number(data.retry_after || 5);
        this.spotifyNextPollAt = performance.now() + retrySec * 1000;
        showStatus(data.message || `Spotify hız sınırı: ${retrySec} sn bekleniyor.`, "warning");
        this.lastSpotifyError = "rate_limited";
        return;
      }

      if (data.status !== "ok") {
        if (seqAtStart !== this.spotifyCommandSeq || performance.now() < this.spotifySuppressPollUntil) {
          return;
        }
        this.isPlaying = false;
        this.lastSpotifyError = data.status;
        showStatus(data.message || "Spotify durumu alınamadı.", data.status === "auth_expired" ? "error" : "info");
        if (this.callbacks.onSpotifyStatus) {
          this.callbacks.onSpotifyStatus(data);
        }
        return;
      }

      if (this.lastSpotifyError) {
        clearStatus();
        this.lastSpotifyError = null;
      }

      // Discard stale poll snapshots that started before a user play/pause/seek/stop command
      if (seqAtStart !== this.spotifyCommandSeq || performance.now() < this.spotifySuppressPollUntil) {
        return;
      }

      this.isPlaying = Boolean(data.is_playing);
      this.durationMs = Number(data.track?.duration_ms || 0);
      this.spotifyAnchor = {
        progressMs: Number(data.progress_ms || 0),
        at: performance.now(),
      };

      const track = data.track;
      const trackChanged = track && track.id !== this.spotifyTrackId;
      if (trackChanged) {
        this.spotifyTrackId = track.id;
      }
      if (this.callbacks.onSpotifyPlayback) {
        this.callbacks.onSpotifyPlayback(data, trackChanged);
      }
    } catch (err) {
      if (seqAtStart !== this.spotifyCommandSeq) return;
      this.isPlaying = false;
      this.lastSpotifyError = "offline";
      showStatus(err.message || "Spotify bağlantısı kurulamadı.", "error");
    }
  }

  /* ---------------- Shared Controls ---------------- */

  getPositionMs() {
    if (this.source === "youtube") {
      if (this.ytPlayer && this.ytReady && typeof this.ytPlayer.getCurrentTime === "function") {
        const rawMs = Math.max(0, Math.round(this.ytPlayer.getCurrentTime() * 1000));
        if (this.ytPendingSeek) {
          if (
            performance.now() > this.ytPendingSeek.expiresAt ||
            Math.abs(rawMs - this.ytPendingSeek.targetMs) <= 1500
          ) {
            this.ytPendingSeek = null;
          } else {
            return this.ytPendingSeek.targetMs;
          }
        }
        return rawMs;
      }
      return this.ytPendingSeek ? this.ytPendingSeek.targetMs : 0;
    }
    if (!this.isPlaying) {
      return this.spotifyAnchor.progressMs;
    }
    const elapsed = performance.now() - this.spotifyAnchor.at;
    const est = this.spotifyAnchor.progressMs + elapsed;
    return this.durationMs > 0 ? Math.min(this.durationMs, Math.round(est)) : Math.round(est);
  }

  getDurationMs() {
    if (this.source === "youtube" && this.ytPlayer && this.ytReady && typeof this.ytPlayer.getDuration === "function") {
      const d = Math.round(this.ytPlayer.getDuration() * 1000);
      if (d > 0) this.durationMs = d;
    }
    return this.durationMs;
  }

  async play({ trackUri = null, positionMs = null } = {}) {
    if (this.source === "youtube") {
      if (this.ytPlayer && this.ytReady) {
        try {
          if (positionMs !== null && positionMs >= 0) {
            this.ytPendingSeek = { targetMs: Math.round(positionMs), expiresAt: performance.now() + 1000 };
            this.ytPlayer.seekTo(positionMs / 1000, true);
          }
          this.ytPlayer.playVideo();
          this.isPlaying = true;
          if (this.callbacks.onStateChange) {
            this.callbacks.onStateChange({ isPlaying: true, ended: false });
          }
        } catch (_e) {}
      }
      return { status: "ok" };
    }
    if (!this.spotifyControlAllowed) {
      return {
        status: "control_forbidden",
        message: "Spotify hesabınız uzaktan oynatma kontrolünü desteklemiyor (Premium gerekir).",
      };
    }
    const prevPlaying = this.isPlaying;
    const prevAnchor = { ...this.spotifyAnchor };
    const seq = ++this.spotifyCommandSeq;
    const targetMs = positionMs !== null && positionMs >= 0 ? Math.round(positionMs) : prevAnchor.progressMs;
    this.spotifySuppressPollUntil = performance.now() + 1800;
    this.isPlaying = true;
    this.spotifyAnchor = { progressMs: targetMs, at: performance.now() };
    const body = trackUri
      ? { track_uri: trackUri, ...(positionMs !== null && positionMs >= 0 ? { position_ms: Math.round(positionMs) } : {}) }
      : undefined;
    try {
      const res = await apiFetch("/api/playback/play", {
        method: "POST",
        ...(body ? { body } : {}),
      });
      if (seq !== this.spotifyCommandSeq) return res;
      if (res.status === "control_forbidden") {
        this.spotifyControlAllowed = false;
        this.isPlaying = prevPlaying;
        this.spotifyAnchor = prevAnchor;
        showStatus(res.message, "warning");
      } else if (res.status === "ok") {
        this.isPlaying = true;
        this.spotifyAnchor = { progressMs: targetMs, at: performance.now() };
      } else {
        this.isPlaying = prevPlaying;
        this.spotifyAnchor = prevAnchor;
      }
      return res;
    } catch (err) {
      if (seq === this.spotifyCommandSeq) {
        this.isPlaying = prevPlaying;
        this.spotifyAnchor = prevAnchor;
      }
      return { status: "error", message: err?.message || "Spotify oynatma hatası." };
    }
  }

  async pause() {
    if (this.source === "youtube") {
      if (this.ytPlayer && this.ytReady) {
        try {
          this.ytPlayer.pauseVideo();
          this.isPlaying = false;
          if (this.callbacks.onStateChange) {
            this.callbacks.onStateChange({ isPlaying: false, ended: false });
          }
        } catch (_e) {}
      }
      return { status: "ok" };
    }
    if (!this.spotifyControlAllowed) {
      return {
        status: "control_forbidden",
        message: "Spotify hesabınız uzaktan oynatma kontrolünü desteklemiyor (Premium gerekir).",
      };
    }
    const prevPlaying = this.isPlaying;
    const prevAnchor = { ...this.spotifyAnchor };
    const frozenPos = this.getPositionMs();
    const seq = ++this.spotifyCommandSeq;
    this.spotifySuppressPollUntil = performance.now() + 1400;
    this.spotifyAnchor = { progressMs: frozenPos, at: performance.now() };
    this.isPlaying = false;
    try {
      const res = await apiFetch("/api/playback/pause", { method: "POST" });
      if (seq !== this.spotifyCommandSeq) return res;
      if (res.status === "control_forbidden") {
        this.spotifyControlAllowed = false;
        this.isPlaying = prevPlaying;
        this.spotifyAnchor = prevAnchor;
        showStatus(res.message, "warning");
      } else if (res.status !== "ok") {
        this.isPlaying = prevPlaying;
        this.spotifyAnchor = prevAnchor;
      }
      return res;
    } catch (err) {
      if (seq === this.spotifyCommandSeq) {
        this.isPlaying = prevPlaying;
        this.spotifyAnchor = prevAnchor;
      }
      return { status: "error", message: err?.message || "Spotify duraklatma hatası." };
    }
  }

  async seek(positionMs, { ensurePlaying = false } = {}) {
    const target = Math.max(0, Math.round(positionMs));
    if (this.source === "youtube") {
      if (this.ytPlayer && this.ytReady) {
        try {
          this.ytPendingSeek = { targetMs: target, expiresAt: performance.now() + 1000 };
          this.ytPlayer.seekTo(target / 1000, true);
          if (ensurePlaying) {
            this.ytPlayer.playVideo();
            this.isPlaying = true;
          }
        } catch (_e) {}
      }
      return { status: "ok" };
    }
    if (!this.spotifyControlAllowed) {
      return {
        status: "control_forbidden",
        message: "Spotify hesabınız uzaktan oynatma kontrolünü desteklemiyor (Premium gerekir).",
      };
    }
    const wasPlaying = this.isPlaying;
    const prevAnchor = { ...this.spotifyAnchor };
    const seq = ++this.spotifyCommandSeq;
    this.spotifySuppressPollUntil = performance.now() + 1800;
    this.spotifyAnchor = { progressMs: target, at: performance.now() };
    if (ensurePlaying) {
      this.isPlaying = true;
    }
    try {
      const res = await apiFetch("/api/playback/seek", {
        method: "POST",
        body: { position_ms: target },
      });
      if (seq !== this.spotifyCommandSeq) return res;
      if (res.status === "control_forbidden") {
        this.spotifyControlAllowed = false;
        this.spotifyAnchor = prevAnchor;
        this.isPlaying = wasPlaying;
        showStatus(res.message, "warning");
        return res;
      }
      if (res.status === "ok") {
        this.spotifyAnchor = { progressMs: target, at: performance.now() };
        if (ensurePlaying && !wasPlaying) {
          const playRes = await apiFetch("/api/playback/play", { method: "POST" });
          if (seq !== this.spotifyCommandSeq) return playRes;
          if (playRes.status === "ok") {
            this.isPlaying = true;
            this.spotifyAnchor = { progressMs: target, at: performance.now() };
          } else {
            this.isPlaying = false;
            return playRes;
          }
        }
        return res;
      }
      this.spotifyAnchor = prevAnchor;
      this.isPlaying = wasPlaying;
      return res;
    } catch (err) {
      if (seq === this.spotifyCommandSeq) {
        this.spotifyAnchor = prevAnchor;
        this.isPlaying = wasPlaying;
      }
      return { status: "error", message: err?.message || "Spotify konum değiştirme hatası." };
    }
  }

  async stop() {
    if (this.source === "youtube") {
      if (this.ytPlayer && this.ytReady) {
        try {
          this.ytPlayer.pauseVideo();
          this.ytPlayer.seekTo(0, true);
          this.ytPendingSeek = { targetMs: 0, expiresAt: performance.now() + 1000 };
          this.isPlaying = false;
          if (this.callbacks.onStateChange) {
            this.callbacks.onStateChange({ isPlaying: false, ended: false });
          }
        } catch (_e) {}
      }
      return { status: "ok" };
    }
    if (!this.spotifyControlAllowed) {
      return {
        status: "control_forbidden",
        message: "Spotify hesabınız uzaktan oynatma kontrolünü desteklemiyor (Premium gerekir).",
      };
    }
    const seq = ++this.spotifyCommandSeq;
    this.spotifySuppressPollUntil = performance.now() + 1800;
    this.isPlaying = false;
    this.spotifyAnchor = { progressMs: 0, at: performance.now() };
    try {
      const pauseRes = await apiFetch("/api/playback/pause", { method: "POST" });
      if (seq !== this.spotifyCommandSeq) return pauseRes;
      if (pauseRes.status === "control_forbidden") {
        this.spotifyControlAllowed = false;
        showStatus(pauseRes.message, "warning");
        return pauseRes;
      }
      const seekRes = await apiFetch("/api/playback/seek", {
        method: "POST",
        body: { position_ms: 0 },
      });
      if (seq === this.spotifyCommandSeq) {
        this.isPlaying = false;
        this.spotifyAnchor = { progressMs: 0, at: performance.now() };
      }
      return seekRes.status === "ok" ? seekRes : pauseRes;
    } catch (err) {
      return { status: "error", message: err?.message || "Spotify durdurma hatası." };
    }
  }
}
