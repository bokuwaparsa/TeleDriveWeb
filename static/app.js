/* TeleDriveWeb — panel logic (vanilla JS, no dependencies) */
"use strict";

const $ = (sel, root) => (root || document).querySelector(sel);
const CSRF = { token: null };

/* ------------------------------------------------------------ icons
 * Professional stroke icons (Lucide/Feather style, inline SVG — no
 * external font or icon library, CSP-safe). */
const ICONS = {
  plane: '<path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4Z"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/>',
  link: '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
  share: '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="m8.59 13.51 6.83 3.98"/><path d="m15.41 6.51-6.82 3.98"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>',
  moon: '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79Z"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5"/><path d="M12 3v12"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/>',
  plus: '<path d="M12 5v14"/><path d="M5 12h14"/>',
  folder: '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
  folderOpen: '<path d="m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2"/>',
  file: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/>',
  fileText: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>',
  image: '<rect width="18" height="18" x="3" y="3" rx="2" ry="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21"/>',
  film: '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M7 3v18"/><path d="M3 7.5h4"/><path d="M3 12h18"/><path d="M3 16.5h4"/><path d="M17 3v18"/><path d="M17 7.5h4"/><path d="M17 16.5h4"/>',
  music: '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
  archive: '<rect width="20" height="5" x="2" y="3" rx="1"/><path d="M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8"/><path d="M10 12h4"/>',
  code: '<path d="m16 18 6-6-6-6"/><path d="m8 6-6 6 6 6"/>',
  paperclip: '<path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48"/>',
  trash: '<path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><path d="M10 11v6"/><path d="M14 11v6"/>',
  pencil: '<path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/><path d="m15 5 4 4"/>',
  move: '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
  x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  copy: '<rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
  external: '<path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
  home: '<path d="M3 10a2 2 0 0 1 .7-1.5l7-6a2 2 0 0 1 2.6 0l7 6A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/><path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8"/>',
  inbox: '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
  logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5"/><path d="M21 12H9"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>',
  eyeOff: '<path d="M9.88 9.88a3 3 0 1 0 4.24 4.24"/><path d="M10.73 5.08A10.4 10.4 0 0 1 12 5c6.5 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68"/><path d="M6.61 6.61A13.5 13.5 0 0 0 2 12s3.5 7 10 7a9.74 9.74 0 0 0 5.39-1.61"/><path d="m2 2 20 20"/>',
  lock: '<rect width="18" height="11" x="3" y="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
  search: '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
};

function svg(name, cls) {
  return '<svg class="icon-svg' + (cls ? " " + cls : "") +
    '" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" ' +
    'aria-hidden="true">' + (ICONS[name] || ICONS.file) + "</svg>";
}

/* ------------------------------------------------------------ helpers */
function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined && text !== null) n.textContent = text;
  return n;
}

function toast(msg, type) {
  const t = el("div", "toast " + (type || ""));
  if (type === "ok" || type === "err") {
    const wrap = el("span", "t-icon");
    wrap.innerHTML = svg(type === "ok" ? "check" : "x");
    t.appendChild(wrap);
  }
  t.appendChild(document.createTextNode(msg));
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
function applyThemeIcon() {
  const btn = $("#btn-theme");
  if (!btn) return;
  // dark theme active -> offer the sun (switch to light)
  btn.innerHTML = svg(document.documentElement.dataset.theme === "dark" ? "sun" : "moon");
}
function initTheme() {
  const saved = localStorage.getItem("tdw_theme");
  const prefersLight = window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches;
  document.documentElement.dataset.theme = saved || (prefersLight ? "light" : "dark");
  applyThemeIcon();
}
function toggleTheme() {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  localStorage.setItem("tdw_theme", next);
  applyThemeIcon();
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
  const show = f.type === "password";
  f.type = show ? "text" : "password";
  $("#toggle-token").innerHTML = svg(show ? "eyeOff" : "eye");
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
    toast("خوش آمدید! اتصال برقرار شد", "ok");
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
  const mk = (label, target, isLast, iconName) => {
    const b = el("button", "crumb" + (isLast ? " last" : ""));
    b.dir = "ltr";
    if (iconName) {
      b.innerHTML = svg(iconName, "crumb-icon") + "<span></span>";
      $("span", b).textContent = label;
    } else {
      b.textContent = label;
    }
    if (!isLast) b.addEventListener("click", () => loadList(target, true));
    else b.classList.add("last");
    return b;
  };
  nav.appendChild(mk("Drive", "/", parts.length === 0, "home"));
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
  if (entry.is_dir) return { icon: "folder", cls: "folder" };
  const ext = (entry.name.split(".").pop() || "").toLowerCase();
  if (["png", "jpg", "jpeg", "gif", "webp", "svg", "bmp", "psd"].includes(ext)) return { icon: "image", cls: "media" };
  if (["mp4", "mkv", "mov", "avi", "webm"].includes(ext)) return { icon: "film", cls: "media" };
  if (["mp3", "ogg", "wav", "flac", "m4a"].includes(ext)) return { icon: "music", cls: "media" };
  if (["pdf", "doc", "docx", "txt", "ppt", "pptx"].includes(ext)) return { icon: "fileText", cls: "doc" };
  if (["zip", "rar", "7z", "tar", "gz"].includes(ext)) return { icon: "archive", cls: "archive" };
  if (["js", "py", "html", "css", "json", "ts", "svg", "xml"].includes(ext)) return { icon: "code", cls: "code" };
  return { icon: "paperclip", cls: "" };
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
    const icon = el("div", "ficon " + ic.cls);
    icon.innerHTML = svg(ic.icon);

    const mid = el("div");
    mid.style.minWidth = "0";
    const name = el("div", "fname", entry.name);
    name.title = fmtDate(entry.modified) + " · " + entry.name;
    const meta = el("div", "fmeta");
    if (entry.encrypted) meta.appendChild(el("span", "badge", "🔒 رمز"));
    if (entry.chunked) meta.appendChild(el("span", "badge", entry.part_count + " parts"));
    if (entry.shared) {
      const sb = el("span", "badge shared");
      sb.innerHTML = svg("link") + "<span></span>";
      $("span", sb).textContent = "لینک فعال";
      meta.appendChild(sb);
    }
    if (meta.childNodes.length) { mid.append(name, meta); } else { mid.append(name); }

    const size = el("div", "fsize", entry.is_dir ? "" : fmtSize(entry.size));

    const actions = el("div", "row-actions");
    if (!entry.is_dir) {
      actions.appendChild(actBtn("download", "دانلود", () => {
        window.location.href = "/api/download?path=" + encodeURIComponent(entryPath(entry));
      }));
      actions.appendChild(actBtn("share", "لینک اشتراکی", () => openSharesModal(entryPath(entry), entry)));
      if (!entry.chunked) {
        actions.appendChild(actBtn("plane", "ارسال به تلگرام من", () => sendToMe(entryPath(entry))));
      }
    } else {
      actions.appendChild(actBtn("folderOpen", "باز کردن", () => loadList(entryPath(entry), true)));
    }
    actions.appendChild(actBtn("pencil", "تغییر نام", () => renameEntry(entry)));
    actions.appendChild(actBtn("move", "جابجایی به پوشه…", () => moveEntry(entry)));
    actions.appendChild(actBtn("trash", "حذف", () => deleteEntry(entry)));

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

function actBtn(name, title, fn) {
  const b = el("button", "icon-btn");
  b.innerHTML = svg(name);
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
      toast("پوشه ساخته شد", "ok");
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
      toast("تغییر نام انجام شد", "ok");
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
      toast("جابجا شد", "ok");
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
      toast("حذف شد" + (r.shares_removed ? " (لینک اشتراکی مرتبط هم حذف شد)" : ""), "ok");
      await loadList(state.cwd, true);
    },
  });
}

async function sendToMe(path) {
  try {
    await api("/api/send", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path }) });
    toast("به تلگرام شما ارسال شد", "ok");
  } catch (e) { toast(e.message, "err"); }
}

/* ------------------------------------------------------------ shares */
async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    toast("کپی شد", "ok");
  } catch {
    const ta = el("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
    toast("کپی شد", "ok");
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
      const mk = el("button", "btn primary sm");
      mk.innerHTML = svg("plus") + "<span></span>";
      $("span", mk).textContent = "ساخت لینک";
      mk.addEventListener("click", async () => {
        mk.disabled = true;
        try {
          const r = await api("/api/shares", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path: preselectPath }) });
          toast("لینک ساخته شد", "ok");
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
        const copy = actBtn("copy", "کپی لینک", () => copyText(s.url));
        const open = el("a", "icon-btn");
        open.innerHTML = svg("external");
        open.href = s.url; open.target = "_blank"; open.rel = "noopener noreferrer";
        open.title = "باز کردن لینک";
        const rev = actBtn("trash", "حذف لینک", () => {
          confirmModal({
            title: "حذف لینک اشتراکی",
            message: "لینک «" + s.name + "» دیگر کار نخواهد کرد. ادامه؟",
            onOk: async () => {
              await api("/api/shares/" + encodeURIComponent(s.token), { method: "DELETE" });
              toast("لینک حذف شد", "ok");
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
  const cancel = el("button", "icon-btn");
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
  cancel.innerHTML = svg("x");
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
    stat.textContent = "کامل شد";
    toast("«" + file.name + "» آپلود شد", "ok");
  } catch (e) {
    try { await api("/api/upload/abort", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ upload_id: init.upload_id }) }); } catch { /* ignore */ }
    stat.textContent = "ناموفق";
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
