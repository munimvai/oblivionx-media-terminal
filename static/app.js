/* OblivionX v3.0 — front-end */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const el = {
    nav: $("nav"), form: $("analyzeForm"), url: $("url"), field: $("field"), clear: $("clearUrl"), paste: $("pasteBtn"),
    analyze: $("analyzeBtn"), errorBox: $("errorBox"), errorTitle: $("errorTitle"), errorText: $("errorText"),
    skeleton: $("skeleton"), preview: $("previewSection"), thumb: $("thumb"), badge: $("platformBadge"),
    duration: $("duration"), title: $("title"), meta: $("metaLine"), multi: $("multiNote"),
    modes: { video: $("modeVideo"), audio: $("modeAudio"), messenger: $("modeMessenger") },
    quality: $("quality"), qualityLabel: $("qualityLabel"), sizeCap: $("sizeCap"), sizeControl: $("sizeControl"),
    download: $("downloadBtn"), note: $("formatNote"), box: $("progressBox"), bar: $("progressBar"),
    track: $("progressTrack"), pmsg: $("progressMessage"), pval: $("progressValue"), pmeta: $("progressMeta"),
    result: $("resultInfo"), cancel: $("cancelBtn"), save: $("saveLink"), steps: $("steps"), toast: $("toast"),
    grid: $("libraryGrid"), empty: $("emptyLibrary"), search: $("search"), chips: $("platformChips"),
    tiles: $("platformTiles"), count: $("platformCount"), engine: $("engine"), engineText: $("engineText"),
  };
  const ICONS = { youtube: "#i-yt", instagram: "#i-ig" };
  const MONO = { twitter: "X", okru: "OK", "9gag": "9G", vk: "VK", bilibili: "Bi", soundcloud: "SC", linkedin: "in" };
  const MODE_TAGS = { video: "Video", audio: "MP3", messenger: "Messenger" };
  const HISTORY_KEY = "oblivionx_history";
  const ACCENT_KEY = "oblivionx_accent";
  const THEME_COLORS = { crimson: "#0A0607", violet: "#08080D" };

  let platforms = {};
  let featured = ["youtube", "instagram", "tiktok", "facebook", "twitter", "reddit"];
  let anySite = false;
  let current = null;
  let mode = "video";
  let pollTimer = null;
  let activeJob = null;
  let toastTimer = null;
  let moreChip = null;

  /* ---------- helpers ---------- */
  const svgIcon = (href) => {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("class", "ico");
    const use = document.createElementNS(ns, "use");
    use.setAttribute("href", href);
    svg.appendChild(use);
    return svg;
  };
  function node(tag, props = {}, ...children) {
    const n = document.createElement(tag);
    Object.entries(props).forEach(([k, v]) => (k === "text" ? (n.textContent = v) : n.setAttribute(k, v)));
    children.forEach((c) => c && n.append(c));
    return n;
  }
  function toast(message) {
    el.toast.textContent = message;
    el.toast.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.toast.classList.remove("show"), 3200);
  }
  function showError(title, text) {
    el.errorTitle.textContent = title;
    el.errorText.textContent = text || "";
    el.errorBox.classList.remove("hidden");
    el.field.classList.add("invalid");
  }
  function clearError() { el.errorBox.classList.add("hidden"); el.field.classList.remove("invalid"); }
  const platformName = (key) => platforms[key]?.label || (key === "web" ? "Web" : "Media");
  function parseUrl(value) {
    try { const u = new URL(value.trim()); return /^https?:$/.test(u.protocol) ? u : null; } catch { return null; }
  }
  function detectPlatform(value) {
    const u = parseUrl(value);
    if (!u) return null;
    const host = u.hostname.toLowerCase().replace(/\.$/, "");
    for (const [key, p] of Object.entries(platforms)) {
      if (p.hosts.some((d) => host === d || host.endsWith("." + d))) return key;
    }
    return null;
  }
  function fmtDuration(sec) {
    if (!sec) return "—";
    sec = Math.round(sec);
    const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    const pad = (n) => String(n).padStart(2, "0");
    return h ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
  }
  function fmtViews(n) {
    if (n == null) return "";
    const f = (v, s) => `${v.toFixed(v >= 10 ? 0 : 1).replace(/\.0$/, "")}${s}`;
    if (n >= 1e9) return f(n / 1e9, "B views");
    if (n >= 1e6) return f(n / 1e6, "M views");
    if (n >= 1e3) return f(n / 1e3, "K views");
    return `${n} views`;
  }
  function fmtDate(d) {
    if (!/^\d{8}$/.test(d || "")) return "";
    return new Date(Date.UTC(+d.slice(0, 4), +d.slice(4, 6) - 1, +d.slice(6, 8)))
      .toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" });
  }
  function fmtSize(bytes) {
    if (!bytes) return "";
    const units = ["B", "KB", "MB", "GB"];
    let i = 0, v = bytes;
    while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
    return `${v.toFixed(v >= 100 || i === 0 ? 0 : 1)} ${units[i]}`;
  }
  function setBusy(btn, busy, label) {
    const span = btn.querySelector("span");
    if (span && !btn.dataset.label) btn.dataset.label = span.textContent;
    btn.disabled = busy;
    btn.classList.toggle("busy", busy);
    if (span) span.textContent = busy ? label : btn.dataset.label;
  }
  async function api(path, options) {
    const res = await fetch(path, options);
    let data = {};
    try { data = await res.json(); } catch { /* non-JSON */ }
    if (!res.ok) { const e = new Error(data.error || "Request failed."); e.code = data.code; throw e; }
    return data;
  }

  /* ---------- page chrome: nav, reveal, accent ---------- */
  const onScroll = () => el.nav.classList.toggle("scrolled", window.scrollY > 8);
  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();

  const io = "IntersectionObserver" in window
    ? new IntersectionObserver((entries) => entries.forEach((e) => {
      if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
    }), { threshold: 0.12, rootMargin: "0px 0px -40px 0px" })
    : null;
  function observeReveals(root = document) {
    root.querySelectorAll(".reveal:not(.in)").forEach((n, i) => {
      if (!io) return n.classList.add("in");
      if (!n.style.getPropertyValue("--i")) n.style.setProperty("--i", String(i % 4));
      io.observe(n);
    });
  }

  function applyAccent(name) {
    document.documentElement.setAttribute("data-accent", name);
    document.getElementById("themeColor").setAttribute("content", THEME_COLORS[name] || "#0A0607");
    document.querySelectorAll(".swatch").forEach((s) => s.setAttribute("aria-pressed", String(s.dataset.accent === name)));
  }
  document.querySelectorAll(".swatch").forEach((s) => s.addEventListener("click", () => {
    applyAccent(s.dataset.accent);
    try { localStorage.setItem(ACCENT_KEY, s.dataset.accent); } catch { /* ignore */ }
  }));
  applyAccent(document.documentElement.getAttribute("data-accent") || "crimson");

  /* ---------- engine status, platform chips and tiles ---------- */
  async function loadHealth() {
    try {
      const h = await api("/api/health");
      platforms = h.platforms || {};
      featured = h.featured || featured;
      anySite = !!h.any_site;
      el.engine.dataset.state = h.ffmpeg ? "ok" : "warn";
      el.engineText.textContent = h.ffmpeg ? "Engine ready" : "FFmpeg missing";
      el.engine.title = `yt-dlp ${h.yt_dlp} · FFmpeg ${h.ffmpeg ? "found" : "not found (MP3 and Messenger mode unavailable)"}`;
      renderChips();
      renderTiles();
      syncField();
    } catch {
      el.engine.dataset.state = "down";
      el.engineText.textContent = "Server offline";
    }
  }
  function renderChips() {
    el.chips.replaceChildren();
    featured.filter((k) => platforms[k]).forEach((key) => {
      const chip = node("span", { class: "chip", "data-platform": key });
      if (ICONS[key]) chip.append(svgIcon(ICONS[key]));
      chip.append(platformName(key));
      el.chips.append(chip);
    });
    const rest = Object.keys(platforms).filter((k) => !featured.includes(k));
    if (rest.length) {
      moreChip = node("a", { class: "chip more", href: "#platforms", text: `+${rest.length} more`,
        title: rest.map(platformName).join(", ") });
      moreChip.dataset.label = moreChip.textContent;
      el.chips.append(moreChip);
    }
  }
  function renderTiles() {
    const rest = Object.keys(platforms).filter((k) => !featured.includes(k))
      .sort((a, b) => platformName(a).localeCompare(platformName(b)));
    const keys = [...featured.filter((k) => platforms[k]), ...rest];
    el.count.textContent = String(keys.length);
    el.tiles.replaceChildren(...keys.map((key, i) => {
      const t = node("div", { class: "tile reveal", "data-platform": key },
        node("span", { class: "mono", text: MONO[key] || platformName(key).charAt(0).toUpperCase() }),
        node("span", { text: platformName(key) }));
      t.style.setProperty("--i", String(i % 6));
      return t;
    }));
    observeReveals(el.tiles);
  }

  /* ---------- URL field ---------- */
  function syncField() {
    const value = el.url.value;
    el.clear.classList.toggle("hidden", !value);
    const p = detectPlatform(value);
    el.chips.querySelectorAll(".chip[data-platform]").forEach((c) => c.classList.toggle("active", c.dataset.platform === p));
    if (moreChip) {
      const other = p && !featured.includes(p);
      moreChip.classList.toggle("active", !!other);
      moreChip.textContent = other ? platformName(p) : moreChip.dataset.label;
    }
    if (value) clearError();
  }
  el.url.addEventListener("input", syncField);
  el.clear.addEventListener("click", () => { el.url.value = ""; syncField(); el.url.focus(); });
  el.paste.addEventListener("click", async () => {
    try {
      if (!navigator.clipboard?.readText) throw new Error("unavailable");
      const text = (await navigator.clipboard.readText()).trim();
      if (!text) return toast("Clipboard is empty.");
      el.url.value = text;
      syncField();
      if (parseUrl(text) && (detectPlatform(text) || anySite)) el.form.requestSubmit();
    } catch {
      el.url.focus();
      toast("Clipboard access isn’t available here. Press Ctrl+V in the field instead.");
    }
  });

  /* ---------- analyze ---------- */
  el.form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const url = el.url.value.trim();
    clearError();
    if (!url) return showError("Add a link", "Paste a link from a supported platform to get started.");
    if (!parseUrl(url) || (!detectPlatform(url) && !anySite)) {
      return showError("Unsupported link", "That platform isn’t supported yet. Open “+ more” to see the full list.");
    }
    stopPolling();
    el.preview.classList.add("hidden");
    el.skeleton.classList.remove("hidden");
    setBusy(el.analyze, true, "Analyzing…");
    try {
      const data = await api("/api/preview", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url }),
      });
      current = { ...data, url };
      renderPreview(data);
    } catch (err) {
      showError("Couldn’t analyze this link", err.message);
    } finally {
      el.skeleton.classList.add("hidden");
      setBusy(el.analyze, false);
    }
  });

  function renderPreview(d) {
    el.thumb.onerror = () => { el.thumb.onerror = null; el.thumb.src = "/static/fallback.svg"; };
    el.thumb.src = d.thumbnail || "/static/fallback.svg";
    el.badge.textContent = d.platform_label || platformName(d.platform);
    el.duration.textContent = fmtDuration(d.duration);
    el.duration.classList.toggle("hidden", !d.duration);
    el.title.textContent = d.title || "Untitled media";
    const top = (d.formats || [])[0]?.res;
    el.meta.textContent = [d.uploader, fmtViews(d.view_count), fmtDate(d.upload_date), top ? `up to ${top}p` : ""]
      .filter(Boolean).join("  ·  ");
    el.multi.textContent = d.multi_item ? `This link holds ${d.multi_item} items. Only the first will be downloaded.` : "";
    el.multi.classList.toggle("hidden", !d.multi_item);

    el.modes.audio.disabled = !(d.audio && d.ffmpeg);
    el.modes.audio.title = d.audio ? (d.ffmpeg ? "" : "FFmpeg is needed for MP3") : "No audio track found";
    el.modes.messenger.disabled = !d.ffmpeg;
    el.modes.messenger.title = d.ffmpeg ? "" : "FFmpeg is needed for Messenger mode";
    setMode("video");
    el.box.classList.add("hidden");
    el.preview.classList.remove("hidden");
    el.preview.style.animation = "none"; void el.preview.offsetWidth; el.preview.style.animation = "";
    el.preview.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  /* ---------- modes ---------- */
  function setMode(next) {
    mode = next;
    Object.entries(el.modes).forEach(([k, b]) => b.setAttribute("aria-checked", String(k === next)));
    el.quality.innerHTML = "";
    const add = (v, l) => el.quality.append(new Option(l, v));
    el.sizeControl.classList.toggle("hidden", next !== "messenger");
    el.steps.querySelector('[data-step="convert"]').classList.toggle("hidden", next === "video");
    if (next === "video") {
      el.qualityLabel.textContent = "Resolution";
      add("best", "Best available");
      (current?.formats || []).forEach((f) => add(String(f.res), `${f.res}p`));
      el.note.textContent = current?.ffmpeg
        ? "Original streams, saved as MP4. Some apps (Messenger included) can’t play VP9 or AV1. Use Messenger mode for chats."
        : "FFmpeg wasn’t found, so only single-file formats are available. Install FFmpeg for full quality.";
    } else if (next === "audio") {
      el.qualityLabel.textContent = "Bitrate";
      [["320", "320 kbps (best)"], ["256", "256 kbps"], ["192", "192 kbps"], ["128", "128 kbps"]].forEach(([v, l]) => add(v, l));
      el.quality.value = "192";
      el.note.textContent = "Saved as MP3.";
    } else {
      el.qualityLabel.textContent = "Max resolution";
      add("best", "Best available (slowest)");
      [["1080", "1080p"], ["720", "720p"], ["480", "480p"]].forEach(([v, l]) => add(v, l));
      el.quality.value = "1080";
      el.sizeCap.value = "0";
      el.note.textContent = "Converted to H.264 + AAC MP4 and verified. Messenger’s size limit can change, so pick a smaller size if sending fails.";
    }
    el.note.classList.remove("fade"); void el.note.offsetWidth; el.note.classList.add("fade");
  }
  Object.values(el.modes).forEach((b) => b.addEventListener("click", () => !b.disabled && setMode(b.dataset.mode)));

  /* ---------- download ---------- */
  el.download.addEventListener("click", async () => {
    if (!current) return;
    setBusy(el.download, true, "Starting…");
    resetProgress("Preparing…");
    try {
      const body = { url: current.url, mode };
      if (mode === "audio") body.bitrate = el.quality.value;
      else body.quality = el.quality.value;
      if (mode === "messenger") body.size_cap = el.sizeCap.value;
      const data = await api("/api/download", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      activeJob = { id: data.job_id, mode, preview: current };
      poll();
    } catch (err) {
      failProgress(err.message);
      setBusy(el.download, false);
    }
  });
  el.cancel.addEventListener("click", async () => {
    if (!activeJob) return;
    el.cancel.disabled = true;
    try { await api(`/api/jobs/${activeJob.id}/cancel`, { method: "POST" }); } catch { /* poll reports */ }
  });

  function setSteps(stage) {
    const order = ["download", "convert", "done"];
    const idx = order.indexOf(stage);
    el.steps.querySelectorAll("li").forEach((li) => {
      const i = order.indexOf(li.dataset.step);
      li.classList.toggle("done", i < idx || stage === "done");
      li.classList.toggle("active", i === idx && stage !== "done");
    });
  }
  function resetProgress(msg) {
    el.box.classList.remove("hidden", "error");
    el.save.classList.add("hidden");
    el.result.classList.add("hidden", "warn");
    el.cancel.classList.remove("hidden");
    el.cancel.disabled = false;
    setSteps("download");
    setProgress(0, msg, "");
  }
  function setProgress(pct, msg, meta, indeterminate = false) {
    const p = Math.max(0, Math.min(100, pct || 0));
    el.bar.style.width = `${p}%`;
    el.track.classList.toggle("indeterminate", indeterminate);
    el.track.setAttribute("aria-valuenow", String(Math.round(p)));
    el.pval.textContent = indeterminate ? "" : `${Math.round(p)}%`;
    el.pmsg.textContent = msg;
    el.pmeta.textContent = meta || "";
  }
  function failProgress(msg) {
    el.box.classList.remove("hidden");
    el.box.classList.add("error");
    el.cancel.classList.add("hidden");
    el.steps.querySelectorAll("li").forEach((li) => li.classList.remove("active"));
    setProgress(0, msg, "");
  }
  function stopPolling() { clearInterval(pollTimer); pollTimer = null; }

  function poll() {
    stopPolling();
    const { id } = activeJob;
    let misses = 0;
    const tick = async () => {
      try {
        const job = await api(`/api/jobs/${id}`);
        misses = 0;
        setSteps(job.status === "converting" ? "convert" : (job.stage || "download"));
        setProgress(job.progress, job.message || "Working…",
          [job.speed, job.eta ? `ETA ${job.eta}` : ""].filter(Boolean).join("  ·  "), !!job.indeterminate);
        if (job.status === "complete") return onComplete(id, job);
        if (job.status === "error") { stopPolling(); failProgress(job.message || "The download failed."); setBusy(el.download, false); toast("Download failed."); }
        if (job.status === "cancelled") { stopPolling(); failProgress("Download cancelled."); setBusy(el.download, false); }
      } catch (err) {
        if (++misses >= 3) {
          stopPolling();
          failProgress(err.code === "not_found" ? "This job is no longer available." : "Lost connection to the terminal.");
          setBusy(el.download, false);
        }
      }
    };
    tick();
    pollTimer = setInterval(tick, 900);
  }

  function onComplete(id, job) {
    stopPolling();
    const href = `/api/jobs/${id}/file`;
    const d = job.details || {};
    const spec = [d.video, d.audio, d.resolution].filter(Boolean).join(" · ");
    setSteps("done");
    setProgress(100, `Ready · ${job.download_name || "file"}${job.size ? " (" + fmtSize(job.size) + ")" : ""}`, "");
    const lines = [spec, job.warning].filter(Boolean);
    if (lines.length) {
      el.result.textContent = lines.join("  —  ");
      el.result.classList.toggle("warn", !!job.warning);
      el.result.classList.remove("hidden");
    }
    el.cancel.classList.add("hidden");
    el.save.href = href;
    el.save.setAttribute("download", job.download_name || "");
    el.save.classList.remove("hidden");
    const a = document.createElement("a");
    a.href = href; a.download = job.download_name || "";
    document.body.appendChild(a); a.click(); a.remove();
    setBusy(el.download, false);
    const p = activeJob.preview;
    saveHistory({
      jobId: id, url: p.url, title: job.title || p.title, thumbnail: p.thumbnail || "", platform: p.platform,
      platformLabel: p.platform_label || "", mode: activeJob.mode, name: job.download_name || "",
      size: job.size || 0, spec, date: new Date().toISOString(),
    });
    renderLibrary();
    toast(job.warning ? "Saved, with a warning." : "Download ready.");
  }

  /* ---------- library ---------- */
  function getHistory() {
    try { const v = JSON.parse(localStorage.getItem(HISTORY_KEY) || "[]"); return Array.isArray(v) ? v : []; } catch { return []; }
  }
  function saveHistory(item) {
    try { localStorage.setItem(HISTORY_KEY, JSON.stringify([item, ...getHistory()].slice(0, 50))); }
    catch { toast("Couldn’t save to browser history."); }
  }
  function renderLibrary() {
    const q = el.search.value.trim().toLowerCase();
    const all = getHistory();
    const list = all.filter((x) => (x.title || "").toLowerCase().includes(q));
    el.grid.replaceChildren();
    el.empty.classList.toggle("hidden", list.length > 0);
    el.empty.querySelector("h3").textContent = all.length ? "No matches" : "Nothing saved yet";
    el.empty.querySelector("p").textContent = all.length
      ? "Try a different search term." : "Analyze a link above. Finished downloads will be listed here.";
    list.forEach((item) => {
      const img = node("img", { alt: "", loading: "lazy", referrerpolicy: "no-referrer" });
      img.onerror = () => { img.onerror = null; img.src = "/static/fallback.svg"; };
      img.src = typeof item.thumbnail === "string" && /^https?:\/\//.test(item.thumbnail) ? item.thumbnail : "/static/fallback.svg";
      const badge = node("span", { class: "badge", text: `${item.platformLabel || platformName(item.platform)} · ${MODE_TAGS[item.mode] || "Video"}` });
      const again = node("button", { type: "button", text: "Save again" });
      again.addEventListener("click", () => saveAgain(item));
      const refetch = node("button", { type: "button", text: "Analyze again" });
      refetch.addEventListener("click", () => {
        el.url.value = item.url || ""; syncField();
        document.getElementById("terminal").scrollIntoView({ behavior: "smooth" });
        if (parseUrl(el.url.value)) el.form.requestSubmit();
      });
      el.grid.append(node("article", { class: "library-item" },
        node("div", { class: "library-thumb" }, img, badge),
        node("div", { class: "library-copy" },
          node("strong", { text: item.title || "Untitled", title: item.title || "" }),
          node("small", { text: [new Date(item.date).toLocaleString(), fmtSize(item.size), item.spec].filter(Boolean).join("  ·  ") }),
          node("div", { class: "library-buttons" }, again, refetch))));
    });
  }
  async function saveAgain(item) {
    const href = `/api/jobs/${item.jobId}/file`;
    try {
      const res = await fetch(href, { method: "HEAD" });
      if (!res.ok) throw new Error();
      const a = document.createElement("a");
      a.href = href; a.download = item.name || "";
      document.body.appendChild(a); a.click(); a.remove();
    } catch {
      toast("That file has expired on the server. Use Analyze again to fetch it anew.");
    }
  }
  el.search.addEventListener("input", renderLibrary);
  $("clearHistory").addEventListener("click", () => {
    if (!getHistory().length || !confirm("Clear this browser’s OblivionX history?")) return;
    try { localStorage.removeItem(HISTORY_KEY); } catch { /* ignore */ }
    renderLibrary();
  });

  /* ---------- boot ---------- */
  syncField();
  renderLibrary();
  observeReveals();
  loadHealth();
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
  }
})();
