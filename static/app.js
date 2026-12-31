/* TeleDriveWeb — panel logic (vanilla JS, no dependencies) */
"use strict";

const $ = (sel, root) => (root || document).querySelector(sel);
const CSRF = { token: null };

/* ------------------------------------------------------------ helpers */
function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined && text !== null) n.textContent = text;
  return n;
}

function toast(msg, type) {
  const t = el("div", "toast " + (type || ""));
  t.textContent = msg;
  $("#toasts").appendChild(t);
  setTimeout(() => { t.style.opacity = "0"; t.style.transition = "opacity .3s"; }, 3600);
  setTimeout(() => t.remove(), 4000);
}

function fmtSize(bytes) {
  if (bytes === 0 || bytes == null) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0, n = bytes;
  while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
  return (i === 0 ? n : n.toFixed(1)) + " " + units[i];
}

const _dt = new Intl.DateTimeFormat("fa-IR", { dateStyle: "short", timeStyle: "short" });
function fmtDate(iso) {
  if (!iso) return "";
  try { return _dt.format(new Date(iso)); } catch { return iso; }
}

function humanBytesRate(bytesPerSec) {
  return fmtSize(bytesPerSec) + "/s";
}

async function api(path, opts = {}) {
  const headers = Object.assign({}, opts.headers || {});
  if (CSRF.token) headers["X-CSRF-Token"] = CSRF.token;
  const res = await fetch(path, Object.assign({}, opts, { headers }));
  let data = null;
  try { data = await res.json(); } catch { /* non-json */ }
  if (!res.ok) {
    const msg = (data && data.error) ? data.error : ("خطای سرور (" + res.status + ")");
    throw new Error(msg);
  }
  return data;
}

/* ------------------------------------------------------------ theme */
function initTheme() {
  const saved = localStorage.getItem("tdw_theme");
  const prefersLight = window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches;
  document.documentElement.dataset.theme = saved || (prefersLight ? "light" : "dark");
}
function toggleTheme() {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  localStorage.setItem("tdw_theme", next);
}

/* ------------------------------------------------------------ modals */
function openModal(title, buildBody) {
  const overlay = el("div", "modal-overlay");
  const box = el("div", "glass modal");
  const h = el("h3", null, title);
  box.appendChild(h);
  const body = el("div");
  box.appendChild(body);
  overlay.appendChild(box);
  $("#modal-root").appendChild(overlay);
  const close = () => overlay.remove();
  overlay.addEventListener("click", (e) => { if (e.target === overlay) close(); });
  document.addEventListener("keydown", function esc(e) {
    if (e.key === "Escape") { close(); document.removeEventListener("keydown", esc); }
  });
  buildBody(body, close);
  return close;
}

function promptModal(opts) {
  openModal(opts.title, (body, close) => {
    const input = el("input");
    input.dir = "ltr";
    input.value = opts.value || "";
    input.placeholder = opts.placeholder || "";
    input.spellcheck = false;
    body.appendChild(input);
    if (opts.hint) body.appendChild(el("p", "tiny muted", opts.hint));
    const actions = el("div", "modal-actions");
    const cancel = el("button", "btn ghost", "انصراف");
    const ok = el("button", "btn primary", opts.okLabel || "تأیید");
    actions.append(cancel, ok);
    body.appendChild(actions);
    const submit = () => {
      const v = input.value.trim();
      if (!v) { input.focus(); return; }
      ok.disabled = true;
      Promise.resolve(opts.onSubmit(v)).then(() => close())
        .catch((e) => { toast(e.message, "err"); ok.disabled = false; });
    };
    ok.addEventListener("click", submit);
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") submit(); });
    cancel.addEventListener("click", close);
    setTimeout(() => { input.focus(); input.select(); }, 30);
  });
}

function confirmModal(opts) {
  openModal(opts.title, (body, close) => {
    const p = el("p", null, opts.message);
    p.style.wordBreak = "break-word";
    body.appendChild(p);
    const actions = el("div", "modal-actions");
    const cancel = el("button", "btn ghost", "انصراف");
    const ok = el("button", "btn danger", opts.okLabel || "حذف");
    actions.append(cancel, ok);
    body.appendChild(actions);
    cancel.addEventListener("click", close);
    ok.addEventListener("click", () => {
      ok.disabled = true;
      Promise.resolve(opts.onOk()).then(() => close())
        .catch((e) => { toast(e.message, "err"); ok.disabled = false; });
    });
  });
}

/* ------------------------------------------------------------ state */
const state = {
  cwd: "/",
  entries: [],
  sort: "name",
  filter: "",
  me: null,
  uploading: 0,
};

/* ------------------------------------------------------------ login */
function showLogin() {
  $("#view-login").classList.remove("hidden");
  $("#view-panel").classList.add("hidden");
}

$("#toggle-token").addEventListener("click", () => {
  const f = $("#f-token");
  f.type = f.type === "password" ? "text" : "password";
});

$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = $("#login-btn");
  const err = $("#login-error");
  err.classList.add("hidden");
  btn.disabled = true;
  $(".btn-label", btn).textContent = "در حال اتصال…";
  try {
    const body = {
      token: $("#f-token").value.trim(),
      channel_id: $("#f-channel").value.trim(),
      owner_id: $("#f-owner").value.trim(),
    };
    const resp = await api("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    CSRF.token = resp.csrf;
    $("#f-token").value = "";
    enterPanel({ bot: resp.bot, channel: resp.channel });
    toast("خوش آمدید! اتصال برقرار شد ✅", "ok");
  } catch (ex) {
    err.textContent = ex.message;
    err.classList.remove("hidden");
  } finally {
    btn.disabled = false;
    $(".btn-label", btn).textContent = "ورود به درایو";
  }
});

/* ------------------------------------------------------------ panel */
async function enterPanel(info) {
  $("#view-login").classList.add("hidden");
  $("#view-panel").classList.remove("hidden");
  state.me = info;
  $("#drive-title").textContent =
    "کانال: " + (info.channel || "—") +
    (info.bot ? "  ·  @" + info.bot : "");
  await loadList("/", true);
}

async function waitForDrive() {
  for (let i = 0; i < 30; i++) {
    const me = await api("/api/me");
    if (me.drive_ready) return me;
    await new Promise((r) => setTimeout(r, 2000));
  }
  throw new Error("درایو آماده نشد؛ دوباره وارد شوید");
}

async function loadList(path, force) {
  state.cwd = path || "/";
  $("#list-loading").classList.remove("hidden");
  $("#empty-state").classList.add("hidden");
  $("#file-list").innerHTML = "";
  try {
    const qs = "path=" + encodeURIComponent(state.cwd) + (force ? "&force=1" : "");
    const data = await api("/api/list?" + qs);
    state.entries = data.entries || [];
    renderList();
    renderBreadcrumb(data.path);
    const me = state.me;
    if (me && me.stats) {
      $("#drive-stats").textContent =
        me.stats.files + " files · " + fmtSize(me.stats.total_bytes);
    }
  } catch (ex) {
    toast(ex.message, "err");
    if (/وارد شوید|unauthorized/i.test(ex.message)) showLogin();
  } finally {
    $("#list-loading").classList.add("hidden");
  }
  updateStatsChip();
}

async function updateStatsChip() {
  try {
    const me = await api("/api/me");
    if (me.stats) {
      $("#drive-stats").textContent =
        me.stats.files + " files · " + fmtSize(me.stats.total_bytes) +
        " · v" + (me.stats.index_version || "");
    }
  } catch { /* ignore */ }
}

function renderBreadcrumb(path) {
  const nav = $("#breadcrumb");
  nav.innerHTML = "";
  const parts = path.split("/").filter(Boolean);
  const mk = (label, target, isLast) => {
    const b = el("button", "crumb" + (isLast ? " last" : ""), label);
    b.dir = "ltr";
    if (!isLast) b.addEventListener("click", () => loadList(target, true));
    else b.classList.add("last");
    return b;
  };
  nav.appendChild(mk("🏠 Drive", "/", parts.length === 0));
  let acc = "";
  parts.forEach((p, i) => {
    acc += "/" + p;
    nav.appendChild(el("span", "crumb-sep", "›"));
    nav.appendChild(mk(p, acc, i === parts.length - 1));
  });
}

function sortEntries(list) {
  const s = state.sort;
  const arr = list.slice();
  arr.sort((a, b) => {
    if (a.is_dir !== b.is_dir) return a.is_dir ? -1 : 1;
    if (s === "size") return (b.size || 0) - (a.size || 0);
    if (s === "date") return String(b.modified || "").localeCompare(String(a.modified || ""));
    return String(a.name).localeCompare(String(b.name), undefined, { numeric: true });
  });
  return arr;
}

function iconFor(entry) {
  if (entry.is_dir) return { ch: "📁", cls: "folder" };
  const ext = (entry.name.split(".").pop() || "").toLowerCase();
  if (["png", "jpg", "jpeg", "gif", "webp", "svg", "bmp", "psd"].includes(ext)) return { ch: "🖼️", cls: "media" };
  if (["mp4", "mkv", "mov", "avi", "webm"].includes(ext)) return { ch: "🎬", cls: "media" };
  if (["mp3", "ogg", "wav", "flac", "m4a"].includes(ext)) return { ch: "🎵", cls: "media" };
  if (["pdf", "doc", "docx", "txt", "ppt", "pptx"].includes(ext)) return { ch: "📄", cls: "doc" };
  if (["zip", "rar", "7z", "tar", "gz"].includes(ext)) return { ch: "🗜️", cls: "archive" };
  if (["js", "py", "html", "css", "json", "ts"].includes(ext)) return { ch: "📜", cls: "code" };
  return { ch: "📎", cls: "" };
}

function entryPath(entry) {
  return (state.cwd === "/" ? "" : state.cwd) + "/" + entry.name;
}

function renderList() {
  const listEl = $("#file-list");
  listEl.innerHTML = "";
  const filter = state.filter.trim().toLowerCase();
  let items = state.entries;
  if (filter) items = items.filter((e) => e.name.toLowerCase().includes(filter));
  state.filteredCount = items.length;
  items = sortEntries(items);
  $("#empty-state").classList.toggle("hidden", items.length > 0);

  for (const entry of items) {
    const row = el("div", "row");
    row.setAttribute("role", "listitem");
    const ic = iconFor(entry);
    const icon = el("div", "ficon " + ic.cls, ic.ch);

    const mid = el("div");
    mid.style.minWidth = "0";
    const name = el("div", "fname", entry.name);
    name.title = fmtDate(entry.modified) + " · " + entry.name;
    const meta = el("div", "fmeta");
    if (entry.encrypted) meta.appendChild(el("span", "badge", "🔒 رمز"));
    if (entry.chunked) meta.appendChild(el("span", "badge", entry.part_count + " parts"));
    if (entry.shared) meta.appendChild(el("span", "badge shared", "🔗 لینک فعال"));
    if (meta.childNodes.length) { mid.append(name, meta); } else { mid.append(name); }

    const size = el("div", "fsize", entry.is_dir ? "" : fmtSize(entry.size));

    const actions = el("div", "row-actions");
    if (!entry.is_dir) {
      actions.appendChild(actBtn("⬇", "دانلود", () => {
        window.location.href = "/api/download?path=" + encodeURIComponent(entryPath(entry));
      }));
      actions.appendChild(actBtn("🔗", "لینک اشتراکی", () => openSharesModal(entryPath(entry), entry)));
      if (!entry.chunked) {
        actions.appendChild(actBtn("📨", "ارسال به تلگرام من", () => sendToMe(entryPath(entry))));
      }
    } else {
      actions.appendChild(actBtn("📂", "باز کردن", () => loadList(entryPath(entry), true)));
    }
    actions.appendChild(actBtn("✏️", "تغییر نام", () => renameEntry(entry)));
    actions.appendChild(actBtn("➡️", "جابجایی به پوشه…", () => moveEntry(entry)));
    actions.appendChild(actBtn("🗑️", "حذف", () => deleteEntry(entry)));

    if (entry.is_dir) {
      row.style.cursor = "pointer";
      row.addEventListener("click", (e) => {
        if (e.target.closest(".row-actions")) return;
        loadList(entryPath(entry), true);
      });
    }
    row.append(icon, mid, size, actions);
    listEl.appendChild(row);
  }
}

function actBtn(ch, title, fn) {
  const b = el("button", "icon-btn", ch);
  b.title = title;
  b.setAttribute("aria-label", title);
  b.addEventListener("click", (e) => { e.stopPropagation(); fn(); });
  return b;
}

/* ------------------------------------------------------------ actions */
async function mkdirAction() {
  promptModal({
    title: "پوشه جدید",
    placeholder: "documents/photos",
    value: state.cwd === "/" ? "" : state.cwd + "/",
    hint: "مسیر پوشه جدید (با / جدا می‌شود). زیرپوشه‌ها خودکار ساخته می‌شوند.",
    okLabel: "ساخت",
    onSubmit: async (v) => {
      const p = v.startsWith("/") ? v : (state.cwd === "/" ? "/" + v : state.cwd + "/" + v);
      await api("/api/mkdir", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path: p }) });
      toast("پوشه ساخته شد ✅", "ok");
      await loadList(state.cwd, true);
    },
  });
}

function renameEntry(entry) {
  promptModal({
    title: "تغییر نام «" + entry.name + "»",
    value: entry.name,
    okLabel: "ذخیره",
    onSubmit: async (v) => {
      await api("/api/rename", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path: entryPath(entry), new_name: v }) });
      toast("تغییر نام انجام شد ✅", "ok");
      await loadList(state.cwd, true);
    },
  });
}

function moveEntry(entry) {
  promptModal({
    title: "جابجایی «" + entry.name + "»",
    value: state.cwd,
    placeholder: "/",
    hint: "مسیر پوشه مقصد را وارد کنید (مسیر باید وجود داشته باشد).",
    okLabel: "جابجایی",
    onSubmit: async (v) => {
      await api("/api/move", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ src: entryPath(entry), dst_dir: v }) });
      toast("جابجا شد ✅", "ok");
      await loadList(state.cwd, true);
    },
  });
}

function deleteEntry(entry) {
  const what = entry.is_dir ? "پوشه" : "فایل";
  confirmModal({
    title: "حذف " + what,
    message: "«" + entry.name + (entry.is_dir ? "/ و همه محتوای آن" : "") + "» برای همیشه حذف می‌شود. مطمئنید؟",
    okLabel: "حذف کن",
    onOk: async () => {
      const r = await api("/api/delete", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ paths: [entryPath(entry)] }) });
      toast("حذف شد" + (r.shares_removed ? " (+لینک اشتراکی مرتبط حذف شد)" : "") + " ✅", "ok");
      await loadList(state.cwd, true);
    },
  });
}

async function sendToMe(path) {
  try {
    await api("/api/send", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path }) });
    toast("به تلگرام شما ارسال شد 📨", "ok");
  } catch (e) { toast(e.message, "err"); }
}

/* ------------------------------------------------------------ shares */
async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    toast("کپی شد 📋", "ok");
  } catch {
    const ta = el("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
    toast("کپی شد 📋", "ok");
  }
}

async function openSharesModal(preselectPath, entry) {
  openModal("لینک‌های اشتراکی", async (body, close) => {
    const createBox = el("div");
    body.appendChild(createBox);

    if (preselectPath && entry && !entry.is_dir) {
      const row = el("div", "share-link-box");
      const info = el("div");
      info.style.flex = "1";
      const lbl = el("div", "tiny muted", "ساخت لینک برای:");
      const nm = el("div", "s-name", entry.name);
      info.append(lbl, nm);
      const mk = el("button", "btn primary sm", "＋ ساخت لینک");
      mk.addEventListener("click", async () => {
        mk.disabled = true;
        try {
          const r = await api("/api/shares", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path: preselectPath }) });
          toast("لینک ساخته شد ✅", "ok");
          await refreshShareList();
          copyText(r.share.url);
        } catch (e) { toast(e.message, "err"); mk.disabled = false; }
      });
      row.append(info, mk);
      createBox.appendChild(row);
      createBox.appendChild(el("hr"));
    }

    const listWrap = el("div");
    body.appendChild(listWrap);

    async function refreshShareList() {
      const data = await api("/api/shares");
      listWrap.innerHTML = "";
      if (!data.shares.length) {
        listWrap.appendChild(el("p", "muted center", "هنوز لینکی نساخته‌اید."));
        return;
      }
      for (const s of data.shares) {
        const item = el("div", "share-item");
        const info = el("div", "s-info");
        const nm = el("div", "s-name", s.vpath);
        nm.title = s.vpath;
        const sub = el("div", "s-url", s.url);
        sub.title = s.url;
        info.append(nm, sub);
        const meta = el("div", "tiny muted");
        meta.style.whiteSpace = "nowrap";
        meta.textContent = fmtSize(s.size) + " · " + s.downloads + " بار";
        const actions = el("div");
        actions.style.display = "flex";
        const copy = actBtn("📋", "کپی لینک", () => copyText(s.url));
        const open = el("a", "icon-btn", "↗");
        open.href = s.url; open.target = "_blank"; open.rel = "noopener noreferrer";
        open.title = "باز کردن لینک";
        const rev = actBtn("🗑️", "حذف لینک", () => {
          confirmModal({
            title: "حذف لینک اشتراکی",
            message: "لینک «" + s.name + "» دیگر کار نخواهد کرد. ادامه؟",
            onOk: async () => {
              await api("/api/shares/" + encodeURIComponent(s.token), { method: "DELETE" });
              toast("لینک حذف شد ✅", "ok");
              await refreshShareList();
              await loadList(state.cwd, true);
            },
          });
        });
        actions.append(copy, open, rev);
        item.append(info, meta, actions);
        listWrap.appendChild(item);
      }
    }
    try { await refreshShareList(); } catch (e) { toast(e.message, "err"); }
  });
}

/* ------------------------------------------------------------ upload */
const uploadQueue = [];
let uploadRunning = false;

function queueUploads(files) {
  for (const f of files) uploadQueue.push(f);
  pumpUploads();
}

async function pumpUploads() {
  if (uploadRunning) return;
  uploadRunning = true;
  while (uploadQueue.length) {
    const f = uploadQueue.shift();
    try { await uploadFile(f); }
    catch (e) { toast("آپلود «" + f.name + "» ناموفق: " + e.message, "err"); }
  }
  uploadRunning = false;
  await loadList(state.cwd, true);
}

async function uploadFile(file) {
  const dir = state.cwd;
  let init;
  try {
    init = await api("/api/upload/init", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dir, name: file.name, size: file.size, mime: file.type || null }),
    });
  } catch (e) { throw e; }

  const card = el("div", "glass up-card");
  const top = el("div", "up-top");
  const nm = el("div", "up-name", file.name);
  nm.title = file.name;
  const cancel = el("button", "icon-btn", "✕");
  cancel.title = "لغو آپلود";
  top.append(nm, cancel);
  const bar = el("div", "up-bar");
  const fill = el("div", "up-fill");
  bar.appendChild(fill);
  const sub = el("div", "up-sub");
  const stat = el("span", null, "0٪");
  const speed = el("span", null, "");
  sub.append(stat, speed);
  card.append(top, bar, sub);
  $("#uploads").appendChild(card);

  let aborted = false;
  const abortController = new AbortController();
  cancel.addEventListener("click", () => { aborted = true; abortController.abort(); });

  const partSize = init.part_size;
  const startedAt = performance.now();
  let sentBytes = 0;

  try {
    let partIndex = 0;
    for (let off = 0; off < file.size; off += partSize) {
      if (aborted) throw new Error("لغو شد");
      const slice = file.slice(off, off + partSize);
      const isLast = off + partSize >= file.size;
      const buf = await slice.arrayBuffer();
      let attempt = 0;
      for (;;) {
        try {
          await api("/api/upload/part", {
            method: "POST",
            signal: abortController.signal,
            headers: {
              "Content-Type": "application/octet-stream",
              "X-TDW-Upload": init.upload_id,
              "X-TDW-Part": String(partIndex),
              "X-TDW-Last": isLast ? "1" : "0",
            },
            body: buf,
          });
          break;
        } catch (e) {
          if (aborted || attempt >= 2 || /out of order|mismatch|not found|بزرگ|large/i.test(e.message)) throw e;
          attempt++;
          await new Promise((r) => setTimeout(r, 1500 * attempt));
        }
      }
      sentBytes += buf.byteLength;
      partIndex++;
      const pct = file.size ? Math.round((sentBytes / file.size) * 100) : 100;
      fill.style.width = pct + "%";
      stat.textContent = pct + "٪ · " + fmtSize(sentBytes) + " / " + fmtSize(file.size);
      const secs = (performance.now() - startedAt) / 1000;
      if (secs > 0.5) speed.textContent = humanBytesRate(sentBytes / secs);
    }
    if (file.size === 0) {
      // zero-byte file: no parts; commit via a single empty last part
      await api("/api/upload/part", {
        method: "POST",
        headers: {
          "Content-Type": "application/octet-stream",
          "X-TDW-Upload": init.upload_id,
          "X-TDW-Part": "0",
          "X-TDW-Last": "1",
        },
        body: new ArrayBuffer(0),
      });
    }
    fill.style.width = "100%";
    stat.textContent = "کامل شد ✅";
    toast("«" + file.name + "» آپلود شد ✅", "ok");
  } catch (e) {
    try { await api("/api/upload/abort", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ upload_id: init.upload_id }) }); } catch { /* ignore */ }
    stat.textContent = "ناموفق ✕";
    card.style.borderColor = "rgba(232,86,79,.5)";
    throw e;
  } finally {
    setTimeout(() => card.remove(), 4000);
  }
}

/* ------------------------------------------------------------ events */
$("#btn-upload").addEventListener("click", () => $("#file-input").click());
$("#file-input").addEventListener("change", (e) => {
  queueUploads([...e.target.files]);
  e.target.value = "";
});
$("#btn-mkdir").addEventListener("click", mkdirAction);
$("#btn-refresh").addEventListener("click", () => loadList(state.cwd, true));
$("#btn-theme").addEventListener("click", toggleTheme);
$("#btn-shares").addEventListener("click", () => openSharesModal());
$("#btn-logout").addEventListener("click", async () => {
  try { await api("/api/logout", { method: "POST" }); } catch { /* ignore */ }
  location.reload();
});
$("#search").addEventListener("input", (e) => { state.filter = e.target.value; renderList(); });
$("#sort").addEventListener("change", (e) => { state.sort = e.target.value; renderList(); });

/* drag & drop */
let dragDepth = 0;
window.addEventListener("dragenter", (e) => {
  if (!$("#view-panel").classList.contains("hidden") && e.dataTransfer && [...e.dataTransfer.types].includes("Files")) {
    dragDepth++;
    $("#drop-overlay").classList.remove("hidden");
  }
});
window.addEventListener("dragleave", () => {
  dragDepth = Math.max(0, dragDepth - 1);
  if (!dragDepth) $("#drop-overlay").classList.add("hidden");
});
window.addEventListener("dragover", (e) => e.preventDefault());
window.addEventListener("drop", (e) => {
  e.preventDefault();
  dragDepth = 0;
  $("#drop-overlay").classList.add("hidden");
  if (e.dataTransfer && e.dataTransfer.files.length) queueUploads([...e.dataTransfer.files]);
});

/* ------------------------------------------------------------ boot */
(async function boot() {
  initTheme();
  try {
    const me = await api("/api/me");
    if (me.authenticated) {
      CSRF.token = me.csrf;
      if (me.drive_ready) {
        await enterPanel({ bot: me.bot, channel: me.channel });
      } else {
        try {
          const ready = await waitForDrive();
          await enterPanel({ bot: ready.bot, channel: ready.channel });
        } catch (e) {
          toast(e.message, "err");
          showLogin();
        }
      }
    } else {
      showLogin();
    }
  } catch {
    showLogin();
  }
})();
