/**
 * Lyrics Sync Studio ("Make a New Exercise" — LyricsTraining editor):
 * - Embedded YouTube preview player
 * - Paste plain lyrics or LRC, fetch from LRCLIB, or import .lrc file
 * - Live Spacebar Tap-to-Sync timestamping + +/-200ms nudge + click-to-seek preview
 * - Save custom exercise to SQLite, export .lrc, or Save & Play immediately
 */

import { apiFetch, escapeHtml, formatLrcTime, showToast } from "./api.js";
import { whenYouTubeReady } from "./player.js";

const LRC_LINE_RE = /^\[(\d{1,3}):(\d{2})(?:\.(\d{1,3}))?\]\s*(.*)$/;

export class StudioEditor {
  constructor({ onSaved, onSaveAndPlay }) {
    this.onSaved = onSaved;
    this.onSaveAndPlay = onSaveAndPlay;

    this.editingId = null;
    this.videoId = null;
    this.durationMs = 0;
    this.rows = []; // [{ start_ms: number|null, text: string }]
    this.cursorIdx = 0;

    this.ytPlayer = null;
    this.ytReady = false;
    this.saving = false;

    this._bindEvents();
    this._startClockLoop();
  }

  setLanguages(languages) {
    const sel = document.getElementById("studio-language");
    if (!sel) return;
    sel.innerHTML = (languages || [])
      .map((l) => `<option value="${escapeHtml(l.code)}">${escapeHtml(l.native)} (${escapeHtml(l.code.toUpperCase())})</option>`)
      .join("");
  }

  _bindEvents() {
    document.getElementById("studio-load-yt-btn")?.addEventListener("click", () => this.loadFromUrl());
    document.getElementById("studio-parse-btn")?.addEventListener("click", () => this.parseRawTextarea());
    document.getElementById("studio-fetch-lrc-btn")?.addEventListener("click", () => this.fetchFromLrclib());
    document.getElementById("studio-stamp-btn")?.addEventListener("click", () => this.stampCurrentRow());
    document.getElementById("studio-play-toggle-btn")?.addEventListener("click", () => this.togglePlay());
    document.getElementById("studio-save-btn")?.addEventListener("click", () => this.saveExercise(false));
    document.getElementById("studio-save-play-btn")?.addEventListener("click", () => this.saveExercise(true));
    document.getElementById("studio-export-lrc-btn")?.addEventListener("click", () => this.exportLrc());
    document.getElementById("studio-reset-btn")?.addEventListener("click", () => this.reset());

    document.querySelectorAll("[data-studio-shift]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const delta = Number(btn.dataset.studioShift || 0);
        this.shiftAllTimestamps(delta);
      });
    });

    document.getElementById("studio-import-lrc")?.addEventListener("change", async (ev) => {
      const file = ev.target.files?.[0];
      if (!file) return;
      const text = await file.text();
      document.getElementById("studio-raw-lyrics").value = text;
      this.parseRawTextarea();
      showToast(`"${file.name}" içe aktarıldı.`, "success");
      ev.target.value = "";
    });

    // Spacebar tap-to-sync when Studio view is active and not typing in a field
    document.addEventListener("keydown", (ev) => {
      const view = document.getElementById("view-studio");
      if (!view || !view.classList.contains("active")) return;
      const tag = (ev.target?.tagName || "").toUpperCase();
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (ev.code === "Space") {
        ev.preventDefault();
        this.stampCurrentRow();
      }
    });
  }

  pausePreview() {
    if (this.ytPlayer && this.ytReady) {
      try {
        this.ytPlayer.pauseVideo();
      } catch (_e) {}
    }
    const btn = document.getElementById("studio-play-toggle-btn");
    if (btn) btn.textContent = "Oynat";
  }

  reset() {
    this.pausePreview();
    this.editingId = null;
    this.videoId = null;
    this.durationMs = 0;
    this.rows = [];
    this.cursorIdx = 0;
    document.getElementById("studio-yt-url").value = "";
    document.getElementById("studio-title").value = "";
    document.getElementById("studio-artist").value = "";
    document.getElementById("studio-genre").value = "Pop";
    document.getElementById("studio-raw-lyrics").value = "";
    this._renderSyncList();
  }

  openWithExercise(ex) {
    this.reset();
    if (!ex) return;
    const rawId = ex.id ?? ex.exerciseId ?? null;
    this.editingId = rawId && !ex.is_curated ? rawId : null;
    document.getElementById("studio-title").value = ex.title || "";
    document.getElementById("studio-artist").value = ex.artist || "";
    document.getElementById("studio-genre").value = ex.genre || "Pop";
    if (ex.language) {
      document.getElementById("studio-language").value = ex.language;
    }
    this.durationMs = Number(ex.duration_ms || ex.durationMs || 0);
    const vid = ex.youtube_id || ex.youtubeId || "";
    if (vid) {
      document.getElementById("studio-yt-url").value = `https://www.youtube.com/watch?v=${vid}`;
      this._loadPreviewVideo(vid);
    }
    const rawLrc = ex.synced_lrc || ex.syncedLrc || "";
    if (rawLrc) {
      document.getElementById("studio-raw-lyrics").value = rawLrc;
      this.parseRawTextarea();
    }
  }

  async loadFromUrl() {
    const raw = document.getElementById("studio-yt-url")?.value.trim() || "";
    if (!raw) {
      showToast("Bir YouTube bağlantısı veya ID girin.", "info");
      return;
    }
    const prevVideoId = this.videoId;
    try {
      const data = await apiFetch(`/api/youtube/resolve?url=${encodeURIComponent(raw)}`);
      if (data.status !== "ok") {
        showToast(data.message || "YouTube videosu yüklenemedi.", "error");
        return;
      }
      const changedVideo = prevVideoId && prevVideoId !== data.youtube_id;
      this.videoId = data.youtube_id;
      this.durationMs = Number(data.duration_ms || 0);
      if (changedVideo || !document.getElementById("studio-title").value.trim()) {
        document.getElementById("studio-title").value = data.title || "";
      }
      if (changedVideo || !document.getElementById("studio-artist").value.trim()) {
        document.getElementById("studio-artist").value = data.artist || "";
      }
      this._loadPreviewVideo(data.youtube_id);
      if (data.synced_lrc && (changedVideo || !this.rows.length)) {
        document.getElementById("studio-raw-lyrics").value = data.synced_lrc;
        this.parseRawTextarea();
        showToast("Video ve LRCLIB sözleri yüklendi!", "success");
      } else if (data.plain_lyrics && (changedVideo || !this.rows.length)) {
        document.getElementById("studio-raw-lyrics").value = data.plain_lyrics;
        this.parseRawTextarea();
        showToast("Video ve düz sözler yüklendi. Şimdi Space ile senkronlayın!", "info");
      } else {
        showToast("YouTube videosu yüklendi.", "success");
      }
    } catch (err) {
      showToast(err.message || "Video yüklenemedi.", "error");
    }
  }

  _loadPreviewVideo(videoId) {
    this.videoId = videoId;
    if (this.ytPlayer && this.ytReady) {
      this.ytPlayer.cueVideoById(videoId);
      return;
    }
    whenYouTubeReady(() => {
      if (this.ytPlayer) return;
      const host = document.getElementById("studio-yt-host");
      if (!host) return;
      const initialId = this.videoId || videoId;
      this.ytPlayer = new window.YT.Player(host, {
        width: "100%",
        height: "100%",
        videoId: initialId,
        playerVars: { enablejsapi: 1, rel: 0, modestbranding: 1, origin: window.location.origin },
        events: {
          onReady: (ev) => {
            this.ytReady = true;
            try {
              const iframe = ev.target.getIframe?.();
              if (iframe) iframe.setAttribute("referrerpolicy", "strict-origin-when-cross-origin");
            } catch (_e) {}
            const d = Math.round((ev.target.getDuration?.() || 0) * 1000);
            if (d > 0) this.durationMs = d;
            if (this.videoId && this.videoId !== initialId) {
              ev.target.cueVideoById(this.videoId);
            }
          },
          onStateChange: (ev) => {
            const btn = document.getElementById("studio-play-toggle-btn");
            if (btn) btn.textContent = ev.data === 1 ? "Duraklat" : "Oynat";
          },
        },
      });
    });
  }

  togglePlay() {
    if (!this.ytPlayer || !this.ytReady) return;
    const state = this.ytPlayer.getPlayerState?.();
    if (state === 1) {
      this.ytPlayer.pauseVideo();
    } else {
      this.ytPlayer.playVideo();
    }
  }

  _getCurrentMs() {
    if (this.ytPlayer && this.ytReady && typeof this.ytPlayer.getCurrentTime === "function") {
      return Math.max(0, Math.round(this.ytPlayer.getCurrentTime() * 1000));
    }
    return 0;
  }

  _startClockLoop() {
    window.setInterval(() => {
      const view = document.getElementById("view-studio");
      if (!view || !view.classList.contains("active")) return;
      const el = document.getElementById("studio-clock");
      if (el) el.textContent = formatLrcTime(this._getCurrentMs());
    }, 80);
  }

  parseRawTextarea() {
    const raw = document.getElementById("studio-raw-lyrics")?.value || "";
    const parsed = [];
    for (const line of raw.split(/\r?\n/)) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      if (/^\[[a-z]{1,10}:.*\]$/i.test(trimmed)) continue;
      const m = trimmed.match(LRC_LINE_RE);
      if (m) {
        const min = Number(m[1]);
        const sec = Number(m[2]);
        const frac = m[3] || "0";
        const ms = frac.length === 1 ? Number(frac) * 100 : frac.length === 2 ? Number(frac) * 10 : Number(frac.slice(0, 3));
        const text = (m[4] || "").trim();
        if (text) parsed.push({ start_ms: (min * 60 + sec) * 1000 + ms, text });
      } else {
        parsed.push({ start_ms: null, text: trimmed });
      }
    }
    this.rows = parsed;
    this.cursorIdx = Math.max(
      0,
      this.rows.findIndex((r) => r.start_ms === null)
    );
    this._renderSyncList();
  }

  async fetchFromLrclib() {
    const artist = document.getElementById("studio-artist")?.value.trim() || "";
    const title = document.getElementById("studio-title")?.value.trim() || "";
    if (!artist && !title) {
      showToast("Önce sanatçı veya şarkı adını girin.", "info");
      return;
    }
    try {
      const qs = new URLSearchParams({ artist, title, q: `${artist} ${title}`.trim() });
      const res = await apiFetch(`/api/lyrics/search?${qs.toString()}`);
      if (res.status === "ok" && res.synced_lrc) {
        document.getElementById("studio-raw-lyrics").value = res.synced_lrc;
        this.parseRawTextarea();
        showToast("LRCLIB senkron sözleri çekildi!", "success");
      } else {
        showToast(res.message || "LRCLIB’de söz bulunamadı.", "error");
      }
    } catch (err) {
      showToast(err.message || "LRCLIB araması başarısız.", "error");
    }
  }

  shiftAllTimestamps(deltaMs) {
    if (!deltaMs || !this.rows.length) return;
    let shifted = 0;
    for (const r of this.rows) {
      if (r.start_ms !== null) {
        r.start_ms = Math.max(0, r.start_ms + deltaMs);
        shifted += 1;
      }
    }
    if (!shifted) {
      showToast("Önce zaman damgalı satırlar ekleyin.", "info");
      return;
    }
    this._renderSyncList();
    const sec = (deltaMs / 1000).toFixed(1);
    showToast(`Tüm satırlar ${deltaMs > 0 ? `+${sec}` : sec} sn kaydırıldı.`, "success");
  }

  stampCurrentRow() {
    if (!this.rows.length) {
      showToast("Önce sol taraftan şarkı sözlerini satırlara aktarın.", "info");
      return;
    }
    const idx = Math.min(this.cursorIdx, this.rows.length - 1);
    this.rows[idx].start_ms = this._getCurrentMs();
    if (this.cursorIdx < this.rows.length - 1) {
      this.cursorIdx += 1;
    }
    this._renderSyncList();
    const activeRow = document.querySelector(`#studio-sync-list [data-sync-idx="${this.cursorIdx}"]`);
    activeRow?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  _buildLrcString() {
    const stamped = this.rows.filter((r) => r.start_ms !== null && r.text.trim());
    stamped.sort((a, b) => a.start_ms - b.start_ms);
    return stamped.map((r) => `[${formatLrcTime(r.start_ms)}]${r.text.trim()}`).join("\n");
  }

  _renderSyncList() {
    const list = document.getElementById("studio-sync-list");
    if (!list) return;
    if (!this.rows.length) {
      list.innerHTML = `<div class="empty-stage" style="padding:36px 12px;"><p>Sol taraftan şarkı sözlerini yapıştırıp “Satırlara Aktar”a tıklayın veya LRCLIB’den otomatik çekin.</p></div>`;
      return;
    }

    list.innerHTML = this.rows
      .map(
        (r, i) => `
      <div class="sync-row ${i === this.cursorIdx ? "current-sync" : ""}" data-sync-idx="${i}">
        <button type="button" class="sync-time-btn" data-seek-row="${i}" title="Bu zamana atla / satırı seç">
          ${r.start_ms !== null ? formatLrcTime(r.start_ms) : "--:--.--"}
        </button>
        <div class="nudge-group">
          <button type="button" class="btn btn-sm" data-nudge="-200" data-row="${i}" style="padding:3px 6px;">-</button>
          <button type="button" class="btn btn-sm" data-nudge="200" data-row="${i}" style="padding:3px 6px;">+</button>
        </div>
        <input type="text" class="input" data-edit-text="${i}" value="${escapeHtml(r.text)}" style="padding:5px 8px;font-size:13.5px;" />
        <button type="button" class="icon-btn" data-del-row="${i}" title="Satırı sil" style="width:28px;height:28px;">×</button>
      </div>
    `
      )
      .join("");

    list.querySelectorAll("[data-seek-row]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.dataset.seekRow);
        this.cursorIdx = idx;
        const ms = this.rows[idx]?.start_ms;
        if (ms !== null && this.ytPlayer && this.ytReady) {
          this.ytPlayer.seekTo(ms / 1000, true);
        }
        this._renderSyncList();
      });
    });

    list.querySelectorAll("[data-nudge]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.dataset.row);
        const delta = Number(btn.dataset.nudge);
        const cur = this.rows[idx].start_ms ?? this._getCurrentMs();
        this.rows[idx].start_ms = Math.max(0, cur + delta);
        this._renderSyncList();
      });
    });

    list.querySelectorAll("[data-edit-text]").forEach((inp) => {
      inp.addEventListener("input", () => {
        const idx = Number(inp.dataset.editText);
        this.rows[idx].text = inp.value;
      });
    });

    list.querySelectorAll("[data-del-row]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.dataset.delRow);
        this.rows.splice(idx, 1);
        this.cursorIdx = Math.max(0, Math.min(this.cursorIdx, this.rows.length - 1));
        this._renderSyncList();
      });
    });
  }

  exportLrc() {
    const lrc = this._buildLrcString();
    if (!lrc) {
      showToast("Dışa aktarılacak zaman damgalı satır yok.", "info");
      return;
    }
    const title = document.getElementById("studio-title")?.value.trim() || "lyrics";
    const blob = new Blob([lrc], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${title.replace(/[^\w\- ]+/g, "") || "lyrics"}.lrc`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async saveExercise(andPlay = false) {
    if (this.saving) return;
    const title = document.getElementById("studio-title")?.value.trim() || "";
    const artist = document.getElementById("studio-artist")?.value.trim() || "";
    const youtubeUrl = document.getElementById("studio-yt-url")?.value.trim() || this.videoId || "";
    const language = document.getElementById("studio-language")?.value || "en";
    const genre = document.getElementById("studio-genre")?.value.trim() || "Pop";
    const syncedLrc = this._buildLrcString();

    if (!title || !artist) {
      showToast("Şarkı adı ve sanatçı gereklidir.", "error");
      return;
    }
    if (!syncedLrc) {
      showToast("En az bir satıra zaman damgası (Space) ekleyin.", "error");
      return;
    }

    const dur =
      (this.ytPlayer && this.ytReady && Math.round((this.ytPlayer.getDuration?.() || 0) * 1000)) ||
      this.durationMs ||
      0;

    this.saving = true;
    const saveBtn = document.getElementById("studio-save-btn");
    const savePlayBtn = document.getElementById("studio-save-play-btn");
    if (saveBtn) saveBtn.disabled = true;
    if (savePlayBtn) savePlayBtn.disabled = true;

    try {
      const payload = {
        title,
        artist,
        synced_lrc: syncedLrc,
        youtube_url: youtubeUrl || null,
        language,
        genre,
        duration_ms: dur,
      };
      const saved = this.editingId
        ? await apiFetch(`/api/exercises/${this.editingId}`, { method: "PUT", body: payload })
        : await apiFetch("/api/exercises", { method: "POST", body: payload });

      this.editingId = saved.id;
      showToast("Alıştırma kaydedildi!", "success");
      if (this.onSaved) await this.onSaved(saved);
      if (andPlay && this.onSaveAndPlay) {
        this.pausePreview();
        this.onSaveAndPlay(saved);
      }
    } catch (err) {
      showToast(err.message || "Alıştırma kaydedilemedi.", "error");
    } finally {
      this.saving = false;
      if (saveBtn) saveBtn.disabled = false;
      if (savePlayBtn) savePlayBtn.disabled = false;
    }
  }
}
