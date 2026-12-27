/**
 * Discovery Hub & Song Library:
 * - Live YouTube Search & direct URL paste
 * - Curated multi-language songs & user custom exercises
 * - Language, Favorites, Custom, and text filtering
 */

import { apiFetch, escapeHtml, showToast } from "./api.js";

const YT_DOMAIN_RE = /(?:youtube\.com|youtu\.be)/i;
const YT_ID_RE = /^[A-Za-z0-9_-]{11}$/;

/**
 * Distinguish real YouTube URLs / video IDs from ordinary 11-letter search words
 * like "starburster", "radioactive", "unstoppable", "evanescence".
 */
function isDirectYouTubeInput(raw) {
  const s = (raw || "").trim();
  if (!s) return false;
  if (YT_DOMAIN_RE.test(s)) return true;
  if (!YT_ID_RE.test(s)) return false;
  // Pure all-lowercase or all-uppercase alphabetic 11-char words are search terms, not video IDs.
  if (/^[a-z]{11}$/.test(s) || /^[A-Z]{11}$/.test(s)) return false;
  return true;
}

export class LibraryView {
  constructor({ onPlayYouTube, onPlayExercise, onPlaySpotify, onEditInStudio, onStartSpotify }) {
    this.onPlayYouTube = onPlayYouTube;
    this.onPlayExercise = onPlayExercise;
    this.onPlaySpotify = onPlaySpotify;
    this.onEditInStudio = onEditInStudio;
    this.onStartSpotify = onStartSpotify;

    this.languages = [];
    this.exercises = [];
    this.selectedLang = "all";
    this.onlyFavorites = false;
    this.onlyCustom = false;
    this.filterText = "";

    this._bindEvents();
  }

  _bindEvents() {
    document.getElementById("yt-search-form")?.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const val = document.getElementById("yt-search-input")?.value.trim() || "";
      if (!val) return;
      if (isDirectYouTubeInput(val)) {
        this.onPlayYouTube({ url: val });
      } else {
        this.searchYouTube(val);
      }
    });

    document.getElementById("yt-open-url-btn")?.addEventListener("click", () => {
      const val = document.getElementById("yt-search-input")?.value.trim() || "";
      if (!val) {
        showToast("Önce bir YouTube bağlantısı veya video kimliği yapıştırın.", "info");
        return;
      }
      this.onPlayYouTube({ url: val });
    });

    document.getElementById("start-spotify-live-btn")?.addEventListener("click", () => {
      this.onStartSpotify();
    });

    document.getElementById("new-exercise-quick-btn")?.addEventListener("click", () => {
      this.onEditInStudio(null);
    });

    document.getElementById("yt-results-close")?.addEventListener("click", () => {
      document.getElementById("yt-results-panel")?.classList.add("hidden");
    });

    document.getElementById("filter-favorites-btn")?.addEventListener("click", (ev) => {
      this.onlyFavorites = !this.onlyFavorites;
      ev.currentTarget.classList.toggle("active", this.onlyFavorites);
      this.refreshExercises();
    });

    document.getElementById("filter-custom-btn")?.addEventListener("click", (ev) => {
      this.onlyCustom = !this.onlyCustom;
      ev.currentTarget.classList.toggle("active", this.onlyCustom);
      this.refreshExercises();
    });

    document.getElementById("library-filter-input")?.addEventListener("input", (ev) => {
      this.filterText = ev.target.value.trim();
      this.refreshExercises();
    });
  }

  async init() {
    try {
      const data = await apiFetch("/api/languages");
      this.languages = data.languages || [];
      this._renderLanguageChips();
    } catch (_e) {}
    await this.refreshExercises();
  }

  _renderLanguageChips() {
    const wrap = document.getElementById("lang-filter-chips");
    if (!wrap) return;
    const all = [{ code: "all", name: "Tümü", native: "Tümü" }, ...this.languages];
    wrap.innerHTML = all
      .map(
        (l) =>
          `<button type="button" class="chip ${this.selectedLang === l.code ? "active" : ""}" data-lang="${escapeHtml(
            l.code
          )}">${escapeHtml(l.native || l.name)}</button>`
      )
      .join("");

    wrap.querySelectorAll(".chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.selectedLang = btn.dataset.lang || "all";
        wrap.querySelectorAll(".chip").forEach((b) => b.classList.toggle("active", b === btn));
        this.refreshExercises();
      });
    });
  }

  async refreshExercises() {
    const params = new URLSearchParams();
    if (this.selectedLang !== "all") params.set("language", this.selectedLang);
    if (this.onlyFavorites) params.set("favorites", "true");
    if (this.onlyCustom) params.set("custom", "true");
    if (this.filterText) params.set("q", this.filterText);

    try {
      const data = await apiFetch(`/api/exercises?${params.toString()}`);
      this.exercises = data.exercises || [];
      this._renderLibraryGrid();
    } catch (err) {
      showToast(err.message || "Kütüphane yüklenemedi.", "error");
    }
  }

  _renderLibraryGrid() {
    const grid = document.getElementById("library-grid");
    const count = document.getElementById("library-count");
    if (!grid) return;

    if (count) count.textContent = `${this.exercises.length} şarkı`;

    if (!this.exercises.length) {
      grid.innerHTML = `<div class="empty-stage" style="grid-column:1/-1;"><h3>Eşleşen şarkı bulunamadı</h3><p>Filtreleri temizleyin, yukarıdan YouTube’da yeni bir şarkı arayın ya da Stüdyo’da kendi alıştırmanızı oluşturun.</p></div>`;
      return;
    }

    grid.innerHTML = this.exercises
      .map(
        (ex) => `
      <article class="song-card" data-ex-id="${ex.id}">
        <div class="song-thumb-wrap" data-play-ex="${ex.id}">
          <img class="song-thumb" src="${escapeHtml(ex.thumbnail_url || "")}" alt="${escapeHtml(ex.title)}" loading="lazy" decoding="async" />
          <div class="song-thumb-overlay">
            <span class="play-circle" aria-hidden="true">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor"><polygon points="6 4 20 12 6 20 6 4"/></svg>
            </span>
          </div>
          <span class="song-lang-tag">${escapeHtml((ex.language || "en").toUpperCase())}</span>
          ${ex.best_grade ? `<span class="song-grade-tag">${escapeHtml(ex.best_grade)}</span>` : ""}
        </div>
        <div class="song-body">
          <h3 class="song-title" title="${escapeHtml(ex.title)}">${escapeHtml(ex.title)}</h3>
          <p class="song-artist" title="${escapeHtml(ex.artist)}">${escapeHtml(ex.artist)}</p>
          <div class="song-footer">
            <span class="song-genre">${escapeHtml(ex.genre || "Pop")}${ex.is_curated ? "" : " · Özel"}</span>
            <div class="song-card-actions">
              <button type="button" class="btn btn-primary btn-sm" data-spotify-ex="${ex.id}" title="Doğrudan Spotify'da çal" style="padding:3px 8px;font-size:11.5px;">Spotify</button>
              <button type="button" class="fav-btn ${ex.is_favorite ? "active" : ""}" data-fav-ex="${ex.id}" title="Favorilere ekle">
                <svg width="15" height="15" viewBox="0 0 24 24" fill="${ex.is_favorite ? "currentColor" : "none"}" stroke="currentColor" stroke-width="2"><path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/></svg>
              </button>
              <button type="button" class="fav-btn" data-edit-ex="${ex.id}" title="Stüdyoda düzenle">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>
              </button>
              ${
                !ex.is_curated
                  ? `<button type="button" class="fav-btn" data-del-ex="${ex.id}" title="Alıştırmayı sil">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>
                    </button>`
                  : ""
              }
            </div>
          </div>
        </div>
      </article>
    `
      )
      .join("");

    grid.querySelectorAll("[data-play-ex]").forEach((el) => {
      el.addEventListener("click", () => {
        const id = Number(el.dataset.playEx);
        const ex = this.exercises.find((e) => e.id === id);
        if (ex) this.onPlayExercise(ex);
      });
    });

    grid.querySelectorAll("[data-spotify-ex]").forEach((el) => {
      el.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const id = Number(el.dataset.spotifyEx);
        const ex = this.exercises.find((e) => e.id === id);
        if (ex && this.onPlaySpotify) {
          this.onPlaySpotify({
            artist: ex.artist,
            title: ex.title,
            spotifyTrackId: ex.spotify_track_id || "",
            durationMs: ex.duration_ms || 0,
            exerciseId: ex.id,
            language: ex.language || "en",
            genre: ex.genre || "Pop",
          });
        }
      });
    });

    grid.querySelectorAll("[data-fav-ex]").forEach((el) => {
      el.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        const id = Number(el.dataset.favEx);
        try {
          await apiFetch(`/api/exercises/${id}/favorite`, { method: "POST" });
          await this.refreshExercises();
        } catch (err) {
          showToast(err.message || "Favori güncellenemedi.", "error");
        }
      });
    });

    grid.querySelectorAll("[data-edit-ex]").forEach((el) => {
      el.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        const id = Number(el.dataset.editEx);
        try {
          const full = await apiFetch(`/api/exercises/${id}`);
          this.onEditInStudio(full);
        } catch (err) {
          showToast(err.message || "Alıştırma açılamadı.", "error");
        }
      });
    });

    grid.querySelectorAll("[data-del-ex]").forEach((el) => {
      el.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        const id = Number(el.dataset.delEx);
        if (!window.confirm("Bu özel alıştırmayı silmek istiyor musunuz?")) return;
        try {
          await apiFetch(`/api/exercises/${id}`, { method: "DELETE" });
          showToast("Alıştırma silindi.", "success");
          await this.refreshExercises();
        } catch (err) {
          showToast(err.message || "Silinemedi.", "error");
        }
      });
    });
  }

  async searchYouTube(query) {
    const panel = document.getElementById("yt-results-panel");
    const grid = document.getElementById("yt-results-grid");
    const heading = document.getElementById("yt-results-title");
    if (!panel || !grid) return;

    panel.classList.remove("hidden");
    if (heading) heading.textContent = `YouTube araması: "${query}"`;
    grid.innerHTML = `<div class="deck-sub" style="padding:12px;">YouTube’da aranıyor...</div>`;

    try {
      const data = await apiFetch(`/api/youtube/search?q=${encodeURIComponent(query)}&limit=12`);
      const items = data.results || [];
      if (data.status === "offline") {
        grid.innerHTML = `<div class="deck-sub" style="padding:12px;">${escapeHtml(data.message || "Çevrimdışı.")}</div>`;
        return;
      }
      if (!items.length) {
        grid.innerHTML = `<div class="deck-sub" style="padding:12px;">Sonuç bulunamadı. Farklı bir arama deneyin.</div>`;
        return;
      }

      grid.innerHTML = items
        .map(
          (item, i) => `
        <article class="song-card">
          <div class="song-thumb-wrap" data-yt-play="${i}">
            <img class="song-thumb" src="${escapeHtml(item.thumbnail_url)}" alt="${escapeHtml(item.title)}" loading="lazy" decoding="async" />
            <div class="song-thumb-overlay">
              <span class="play-circle" aria-hidden="true">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor"><polygon points="6 4 20 12 6 20 6 4"/></svg>
              </span>
            </div>
            <span class="song-lang-tag">${escapeHtml(item.duration_text || "")}</span>
            ${
              item.sync_label
                ? `<span class="song-sync-tag tier-${escapeHtml(item.sync_tier || "standard")}">${escapeHtml(item.sync_label)}</span>`
                : ""
            }
          </div>
          <div class="song-body">
            <h3 class="song-title" title="${escapeHtml(item.raw_title)}">${escapeHtml(item.title)}</h3>
            <p class="song-artist" title="${escapeHtml(item.artist)}">${escapeHtml(item.artist)}</p>
            <div class="song-channel" title="${escapeHtml(item.channel || "YouTube")}">${escapeHtml(item.channel || "YouTube")}</div>
            <div class="song-footer yt-song-footer">
              <div class="yt-card-actions">
                <button type="button" class="btn btn-primary btn-sm" data-yt-spotify="${i}" title="Doğrudan Spotify'da çal">Spotify</button>
                <button type="button" class="btn btn-sm" data-yt-play="${i}" title="YouTube videosuyla dikte oyna">YouTube</button>
                <button type="button" class="btn btn-sm" data-yt-studio="${i}" title="Stüdyoda sözleri düzenle">Stüdyo</button>
              </div>
            </div>
          </div>
        </article>
      `
        )
        .join("");

      grid.querySelectorAll("[data-yt-play]").forEach((el) => {
        el.addEventListener("click", () => {
          const item = items[Number(el.dataset.ytPlay)];
          if (!item) return;
          this.onPlayYouTube({
            url: item.youtube_id,
            artist: item.artist,
            title: item.title,
            durationMs: item.duration_ms,
          });
        });
      });

      grid.querySelectorAll("[data-yt-spotify]").forEach((el) => {
        el.addEventListener("click", (ev) => {
          ev.stopPropagation();
          const item = items[Number(el.dataset.ytSpotify)];
          if (!item || !this.onPlaySpotify) return;
          this.onPlaySpotify({
            artist: item.artist,
            title: item.title,
            durationMs: item.duration_ms || 0,
            language: this.selectedLang !== "all" ? this.selectedLang : "en",
            genre: "Pop",
          });
        });
      });

      grid.querySelectorAll("[data-yt-studio]").forEach((el) => {
        el.addEventListener("click", () => {
          const item = items[Number(el.dataset.ytStudio)];
          if (!item) return;
          this.onEditInStudio({
            youtube_id: item.youtube_id,
            artist: item.artist,
            title: item.title,
            duration_ms: item.duration_ms,
            language: this.selectedLang !== "all" ? this.selectedLang : "en",
            genre: "Pop",
            synced_lrc: "",
          });
        });
      });
    } catch (err) {
      grid.innerHTML = `<div class="deck-sub" style="padding:12px;">${escapeHtml(err.message || "YouTube araması başarısız.")}</div>`;
    }
  }
}
