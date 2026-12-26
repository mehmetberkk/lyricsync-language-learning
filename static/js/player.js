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
    this.currentVideoId = null;
    this.playbackRate = 1.0;

    // Spotify state
    this.spotifyAnchor = { progressMs: 0, at: performance.now() };
    this.spotifyTrackId = null;
    this.spotifyControlAllowed = true;
    this.spotifyPollTimer = null;
    this.spotifyNextPollAt = 0;
    this.spotifyPollingActive = false;
    this.lastSpotifyError = null;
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

    const ytStage = document.getElementById("youtube-stage");
    const spStage = document.getElementById("spotify-stage");
    const speedSel = document.getElementById("playback-speed-select");
    if (ytStage) ytStage.classList.toggle("hidden", source !== "youtube");
    if (spStage) spStage.classList.toggle("hidden", source !== "spotify");
    if (speedSel) speedSel.classList.toggle("hidden", source !== "youtube");

    if (source === "spotify") {
      this.startSpotifyPolling();
    } else {
      this.stopSpotifyPolling();
    }
  }

  /* ---------------- YouTube ---------------- */

  loadYouTube(videoId, { autoplay = true } = {}) {
    this.setSource("youtube");
    this.currentVideoId = videoId;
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

    this.pendingVideoId = videoId;
    whenYouTubeReady(() => {
      if (this.ytPlayer) return;
      const host = document.getElementById("yt-player-host");
      if (!host) return;
      this.ytPlayer = new window.YT.Player(host, {
        width: "100%",
        height: "100%",
        videoId: this.pendingVideoId || videoId,
        playerVars: {
          autoplay: autoplay ? 1 : 0,
          rel: 0,
          modestbranding: 1,
          playsinline: 1,
          origin: window.location.origin,
        },
        events: {
          onReady: (ev) => {
            this.ytReady = true;
            try {
              ev.target.setPlaybackRate(this.playbackRate);
            } catch (_e) {}
            const dur = Math.round((ev.target.getDuration?.() || 0) * 1000);
            if (dur > 0) this.durationMs = dur;
            if (this.pendingVideoId && this.pendingVideoId !== videoId) {
              ev.target.loadVideoById(this.pendingVideoId);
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
    if (!overlay) return;
    if (desc) {
      desc.textContent =
        code === 101 || code === 150
          ? "Bu YouTube videosu kanal sahibi tarafından gömülü oynatmaya kapatılmış."
          : `YouTube oynatma hatası (kod ${code}). Alternatif bir video deneyebilirsiniz.`;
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
      if (performance.now() < this.spotifyNextPollAt) return;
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
    try {
      const data = await apiFetch("/api/playback");
      if (data.status === "rate_limited") {
        const retrySec = Number(data.retry_after || 5);
        this.spotifyNextPollAt = performance.now() + retrySec * 1000;
        showStatus(data.message || `Spotify hız sınırı: ${retrySec} sn bekleniyor.`, "warning");
        this.lastSpotifyError = "rate_limited";
        return;
      }

      if (data.status !== "ok") {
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
      this.isPlaying = false;
      this.lastSpotifyError = "offline";
      showStatus(err.message || "Spotify bağlantısı kurulamadı.", "error");
    }
  }

  /* ---------------- Shared Controls ---------------- */

  getPositionMs() {
    if (this.source === "youtube") {
      if (this.ytPlayer && this.ytReady && typeof this.ytPlayer.getCurrentTime === "function") {
        return Math.max(0, Math.round(this.ytPlayer.getCurrentTime() * 1000));
      }
      return 0;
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

  async play() {
    if (this.source === "youtube") {
      if (this.ytPlayer && this.ytReady) {
        this.ytPlayer.playVideo();
        this.isPlaying = true;
      }
      return { status: "ok" };
    }
    if (!this.spotifyControlAllowed) return { status: "control_forbidden" };
    const res = await apiFetch("/api/playback/play", { method: "POST" });
    if (res.status === "control_forbidden") {
      this.spotifyControlAllowed = false;
      showStatus(res.message, "warning");
    } else if (res.status === "ok") {
      this.isPlaying = true;
      this.spotifyAnchor.at = performance.now();
    }
    return res;
  }

  async pause() {
    if (this.source === "youtube") {
      if (this.ytPlayer && this.ytReady) {
        this.ytPlayer.pauseVideo();
        this.isPlaying = false;
      }
      return { status: "ok" };
    }
    if (!this.spotifyControlAllowed) return { status: "control_forbidden" };
    const res = await apiFetch("/api/playback/pause", { method: "POST" });
    if (res.status === "control_forbidden") {
      this.spotifyControlAllowed = false;
      showStatus(res.message, "warning");
    } else if (res.status === "ok") {
      this.spotifyAnchor.progressMs = this.getPositionMs();
      this.spotifyAnchor.at = performance.now();
      this.isPlaying = false;
    }
    return res;
  }

  async seek(positionMs, { ensurePlaying = false } = {}) {
    const target = Math.max(0, Math.round(positionMs));
    if (this.source === "youtube") {
      if (this.ytPlayer && this.ytReady) {
        this.ytPlayer.seekTo(target / 1000, true);
        if (ensurePlaying) {
          this.ytPlayer.playVideo();
          this.isPlaying = true;
        }
      }
      return { status: "ok" };
    }
    if (!this.spotifyControlAllowed) return { status: "control_forbidden" };
    const res = await apiFetch("/api/playback/seek", {
      method: "POST",
      body: { position_ms: target },
    });
    if (res.status === "control_forbidden") {
      this.spotifyControlAllowed = false;
      showStatus(res.message, "warning");
      return res;
    }
    if (res.status === "ok") {
      this.spotifyAnchor = { progressMs: target, at: performance.now() };
      if (ensurePlaying && !this.isPlaying) {
        await this.play();
      }
    }
    return res;
  }
}
