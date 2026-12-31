/* TeleDriveWeb — panel logic (vanilla JS, no dependencies).
 * Bilingual (EN default / FA), glass UI, RTL-aware. */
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
  globe: '<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/>',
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
  filePlus: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M12 18v-6"/><path d="M9 15h6"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
  expand: '<path d="M8 3H5a2 2 0 0 0-2 2v3"/><path d="M21 8V5a2 2 0 0 0-2-2h-3"/><path d="M3 16v3a2 2 0 0 0 2 2h3"/><path d="M16 21h3a2 2 0 0 0 2-2v-3"/>',
};

function svg(name, cls) {
  return '<svg class="icon-svg' + (cls ? " " + cls : "") +
    '" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" ' +
    'aria-hidden="true">' + (ICONS[name] || ICONS.file) + "</svg>";
}

/* ------------------------------------------------------------ i18n */
const STR = {
  en: {
    login_subtitle: "Admin panel for your Telegram drive",
    f_token: "Bot token (TELEGRAM_BOT_TOKEN)",
    f_channel: "Channel id (TELEBOTDRIVE_CHANNEL_ID)",
    f_owner: "Owner id (TELEBOTDRIVE_OWNER_ID)",
    optional: "optional",
    login_btn: "Sign in to your drive",
    logging_in: "Connecting…",
    login_hint: "Your credentials are only used to connect to Telegram; nothing is ever posted to the channel.",
    logout: "Log out",
    upload: "Upload files",
    new_folder: "New folder",
    new_text: "New text file",
    search_ph: "Filter this folder…",
    sort_name: "Name ↑", sort_size: "Size ↓", sort_date: "Date ↓",
    empty_title: "This folder is empty",
    empty_hint: "Drag files here or use the upload button",
    loading: "Loading…",
    drop_here: "Drop files to upload",
    on_github: "on GitHub",
    welcome: "Welcome! Connected",
    drive_title: "Channel: {c}  ·  @{b}",
    files_stat: "{n} files · {size}",
    folder_created: "Folder created",
    renamed: "Renamed",
    moved: "Moved",
    deleted: "Deleted",
    deleted_with_share: "Deleted (its share link was removed too)",
    sent_to_me: "Sent to your Telegram",
    link_created: "Link created",
    copied: "Copied",
    link_revoked: "Link revoked",
    uploaded_ok: "«{name}» uploaded",
    upload_cancelled: "Cancelled",
    upload_failed: "Failed",
    upload_done: "Done",
    dl_file: "Download", dl_folder: "Open",
    share_link: "Share link", send_me: "Send to my Telegram",
    rename: "Rename", move_to: "Move to folder…", delete_act: "Delete",
    preview_act: "Preview", cancel_upload: "Cancel upload",
    del_file_title: "Delete file", del_dir_title: "Delete folder",
    del_msg: "«{name}»{sub} will be deleted permanently. Continue?",
    del_sub: " and everything inside it",
    delete_btn: "Delete", cancel_btn: "Cancel", confirm_btn: "Confirm",
    save_btn: "Save", create_btn: "Create", replace_btn: "Replace",
    mkdir_title: "New folder",
    mkdir_hint: "Path of the new folder (segments separated by /). Missing parent folders are created automatically.",
    rename_title: "Rename «{name}»",
    move_title: "Move «{name}»",
    move_hint: "Enter the destination folder path (it must exist).",
    shares_title: "Share links",
    create_link_for: "Create link for:",
    create_link: "Create link",
    no_links: "No links created yet.",
    views: "{n} views",
    revoke_title: "Revoke share link",
    revoke_msg: "The link to «{name}» will stop working. Continue?",
    copy_link: "Copy link", open_link: "Open link", revoke_link: "Revoke",
    no_preview: "No in-browser preview for this file type — download it instead.",
    empty_file: "This file is empty.",
    too_large_preview: "Too large to preview here (text preview limit is 2 MB).",
    encrypted_file: "Encrypted files are not supported in the web panel.",
    text_title: "New text file",
    text_name_ph: "notes.txt",
    text_content_ph: "Write your text here…",
    overwrite_confirm: "A file named «{name}» already exists. Replace it?",
    err_rate: "Too many attempts — try again in a few minutes.",
    err_token: "Invalid bot token (access denied).",
    err_channel: "Channel not found or the bot lacks access.",
    err_timeout: "Connection to Telegram timed out.",
    err_drive: "Drive is not ready — please sign in again.",
    err_network: "Network error — please try again.",
    theme_title: "Dark / light theme",
    lang_title: "Language",
    shares_btn: "Share links", refresh_btn: "Refresh",
    show_token: "Show token",
    fullscreen: "Fullscreen", fullscreen_exit: "Exit fullscreen",
  },
  fa: {
    login_subtitle: "پنل مدیریت درایو تلگرامی شما",
    f_token: "توکن ربات (TELEGRAM_BOT_TOKEN)",
    f_channel: "آیدی کانال (TELEBOTDRIVE_CHANNEL_ID)",
    f_owner: "آیدی مالک (TELEBOTDRIVE_OWNER_ID)",
    optional: "اختیاری",
    login_btn: "ورود به درایو",
    logging_in: "در حال اتصال…",
    login_hint: "اطلاعات شما فقط برای اتصال به تلگرام استفاده می‌شود؛ هیچ پیامی به کانال ارسال نمی‌شود.",
    logout: "خروج",
    upload: "آپلود فایل",
    new_folder: "پوشه جدید",
    new_text: "فایل متنی جدید",
    search_ph: "جستجو در این پوشه…",
    sort_name: "نام ↑", sort_size: "حجم ↓", sort_date: "تاریخ ↓",
    empty_title: "این پوشه خالی است",
    empty_hint: "فایل بکشید و اینجا رها کنید یا از دکمه آپلود استفاده کنید",
    loading: "در حال بارگذاری…",
    drop_here: "فایل‌ها را برای آپلود رها کنید",
    on_github: "در گیت‌هاب",
    welcome: "خوش آمدید! اتصال برقرار شد",
    drive_title: "کانال: {c}  ·  @{b}",
    files_stat: "{n} فایل · {size}",
    folder_created: "پوشه ساخته شد",
    renamed: "تغییر نام انجام شد",
    moved: "جابجا شد",
    deleted: "حذف شد",
    deleted_with_share: "حذف شد (لینک اشتراکی مرتبط هم حذف شد)",
    sent_to_me: "به تلگرام شما ارسال شد",
    link_created: "لینک ساخته شد",
    copied: "کپی شد",
    link_revoked: "لینک حذف شد",
    uploaded_ok: "«{name}» آپلود شد",
    upload_cancelled: "لغو شد",
    upload_failed: "ناموفق",
    upload_done: "کامل شد",
    dl_file: "دانلود", dl_folder: "باز کردن",
    share_link: "لینک اشتراکی", send_me: "ارسال به تلگرام من",
    rename: "تغییر نام", move_to: "جابجایی به پوشه…", delete_act: "حذف",
    preview_act: "پیش‌نمایش", cancel_upload: "لغو آپلود",
    del_file_title: "حذف فایل", del_dir_title: "حذف پوشه",
    del_msg: "«{name}»{sub} برای همیشه حذف می‌شود. مطمئنید؟",
    del_sub: " و همه محتوای آن",
    delete_btn: "حذف کن", cancel_btn: "انصراف", confirm_btn: "تأیید",
    save_btn: "ذخیره", create_btn: "ساخت", replace_btn: "جایگزین کن",
    mkdir_title: "پوشه جدید",
    mkdir_hint: "مسیر پوشه جدید (با / جدا می‌شود). زیرپوشه‌های موجود نیست خودکار ساخته می‌شوند.",
    rename_title: "تغییر نام «{name}»",
    move_title: "جابجایی «{name}»",
    move_hint: "مسیر پوشه مقصد را وارد کنید (مسیر باید وجود داشته باشد).",
    shares_title: "لینک‌های اشتراکی",
    create_link_for: "ساخت لینک برای:",
    create_link: "ساخت لینک",
    no_links: "هنوز لینکی نساخته‌اید.",
    views: "{n} بار",
    revoke_title: "حذف لینک اشتراکی",
    revoke_msg: "لینک «{name}» دیگر کار نخواهد کرد. ادامه؟",
    copy_link: "کپی لینک", open_link: "باز کردن لینک", revoke_link: "حذف لینک",
    no_preview: "برای این نوع فایل پیش‌نمایش مرورگری وجود ندارد؛ آن را دانلود کنید.",
    empty_file: "این فایل خالی است.",
    too_large_preview: "حجم فایل برای پیش‌نمایش زیاد است (متن حداکثر ۲ مگابایت).",
    encrypted_file: "فایل‌های رمزنگاری‌شده در وب پشتیبانی نمی‌شوند.",
    text_title: "فایل متنی جدید",
    text_name_ph: "notes.txt",
    text_content_ph: "متن را اینجا بنویسید…",
    overwrite_confirm: "«{name}» از قبل وجود دارد. جایگزین شود؟",
    err_rate: "تلاش‌های بیش از حد؛ چند دقیقه بعد دوباره امتحان کنید.",
    err_token: "توکن ربات نامعتبر است (دسترسی رد شد).",
    err_channel: "کانال پیدا نشد یا ربات دسترسی ندارد.",
    err_timeout: "اتصال به تلگرام زمان‌کشی خورد.",
    err_drive: "درایو آماده نیست؛ دوباره وارد شوید.",
    err_network: "خطای شبکه — دوباره تلاش کنید.",
    theme_title: "تم تاریک/روشن",
    lang_title: "زبان",
    shares_btn: "لینک‌های اشتراکی", refresh_btn: "به‌روزرسانی",
    show_token: "نمایش توکن",
    fullscreen: "تمام‌صفحه", fullscreen_exit: "خروج از تمام‌صفحه",
  },
};

let LANG = localStorage.getItem("tdw_lang") || "en";

function t(key, vars) {
  let s = (STR[LANG] && STR[LANG][key]) ?? STR.en[key] ?? key;
  if (vars) for (const k of Object.keys(vars))
    s = s.split("{" + k + "}").join(vars[k]);
  return s;
}

/* server error messages arrive in a fixed set — translate the known ones */
function trErr(msg) {
  msg = String(msg || "");
  if (msg.includes("بیش از حد")) return t("err_rate");
  if (msg.includes("توکن")) return t("err_token");
  if (msg.includes("کانال")) return t("err_channel");
  if (msg.includes("زمان‌کشی")) return t("err_timeout");
  if (msg.includes("درایو آماده نیست") || msg.includes("وارد شوید"))
    return t("err_drive");
  return msg;
}

function applyLang() {
  document.documentElement.lang = LANG;
  document.documentElement.dir = LANG === "fa" ? "rtl" : "ltr";
  document.title = "TeleDriveWeb";
  document.querySelectorAll("[data-i18n]").forEach((e) => {
    e.textContent = t(e.dataset.i18n);
  });
  document.querySelectorAll("[data-i18n-ph]").forEach((e) => {
    e.placeholder = t(e.dataset.i18nPh);
  });
  for (const id of ["#btn-lang", "#btn-lang-login"]) {
    const b = $(id);
    if (b) b.textContent = LANG === "en" ? "FA" : "EN";
  }
  const sh = $("#btn-shares"); if (sh) sh.title = t("shares_btn");
  const rf = $("#btn-refresh"); if (rf) rf.title = t("refresh_btn");
  const tt = $("#toggle-token"); if (tt) tt.title = t("show_token");
  if (!$("#view-panel").classList.contains("hidden")) {
    renderBreadcrumb(state.cwd);
    renderList();
    if (state.me) setDriveTitle(state.me);
  }
}

function toggleLang() {
  LANG = LANG === "en" ? "fa" : "en";
  localStorage.setItem("tdw_lang", LANG);
  applyLang();
}

/* ------------------------------------------------------------ helpers */
function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined && text !== null) n.textContent = text;
  return n;
}

function toast(msg, type) {
  const t2 = el("div", "toast " + (type || ""));
  if (type === "ok" || type === "err") {
    const wrap = el("span", "t-icon");
    wrap.innerHTML = svg(type === "ok" ? "check" : "x");
    t2.appendChild(wrap);
  }
  t2.appendChild(document.createTextNode(msg));
  $("#toasts").appendChild(t2);
  setTimeout(() => { t2.style.opacity = "0"; t2.style.transition = "opacity .3s"; }, 3600);
  setTimeout(() => t2.remove(), 4000);
}

function showErr(e) { toast(trErr(e && e.message), "err"); }

function fmtSize(bytes) {
  if (bytes === 0 || bytes == null) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0, n = bytes;
  while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
  return (i === 0 ? n : n.toFixed(1)) + " " + units[i];
}

const _dtCache = {};
function fmtDate(iso) {
  if (!iso) return "";
  const loc = LANG === "fa" ? "fa-IR" : "en-GB";
  if (!_dtCache[loc])
    _dtCache[loc] = new Intl.DateTimeFormat(loc, { dateStyle: "short", timeStyle: "short" });
  try { return _dtCache[loc].format(new Date(iso)); } catch { return iso; }
}

async function api(path, opts = {}) {
  const headers = Object.assign({}, opts.headers || {});
  if (CSRF.token) headers["X-CSRF-Token"] = CSRF.token;
  const res = await fetch(path, Object.assign({}, opts, { headers }));
  let data = null;
  try { data = await res.json(); } catch { /* non-json */ }
  if (!res.ok) {
    const msg = (data && data.error) ? data.error : ("HTTP " + res.status);
    throw new Error(msg);
  }
  return data;
}

/* ------------------------------------------------------------ theme */
function applyThemeIcon() {
  const btn = $("#btn-theme");
  if (!btn) return;
  btn.title = t("theme_title");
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
function openModal(title, buildBody, opts = {}) {
  const overlay = el("div", "modal-overlay");
  const box = el("div", "glass modal" + (opts.wide ? " wide" : ""));
  box.appendChild(el("h3", null, title));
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
    const cancel = el("button", "btn ghost", t("cancel_btn"));
    const ok = el("button", "btn primary", opts.okLabel || t("confirm_btn"));
    actions.append(cancel, ok);
    body.appendChild(actions);
    const submit = () => {
      const v = input.value.trim();
      if (!v) { input.focus(); return; }
      ok.disabled = true;
      Promise.resolve(opts.onSubmit(v)).then(() => close())
        .catch((e) => { showErr(e); ok.disabled = false; });
    };
    ok.addEventListener("click", submit);
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") submit(); });
    cancel.addEventListener("click", close);
    setTimeout(() => { input.focus(); input.select(); }, 30);
  });
}

/* promise-based confirm (resolves true/false) */
function confirmYesNo(opts) {
  return new Promise((resolve) => {
    const overlay = el("div", "modal-overlay");
    const box = el("div", "glass modal");
    box.appendChild(el("h3", null, opts.title));
    const body = el("div");
    const p = el("p", null, opts.message);
    p.style.wordBreak = "break-word";
    body.appendChild(p);
    const actions = el("div", "modal-actions");
    const cancel = el("button", "btn ghost", t("cancel_btn"));
    const ok = el("button", "btn danger", opts.okLabel || t("delete_btn"));
    actions.append(cancel, ok);
    body.appendChild(actions);
    box.appendChild(body);
    overlay.appendChild(box);
    $("#modal-root").appendChild(overlay);
    const done = (v) => { overlay.remove(); document.removeEventListener("keydown", esc); resolve(v); };
    const esc = (e) => { if (e.key === "Escape") done(false); };
    document.addEventListener("keydown", esc);
    overlay.addEventListener("click", (e) => { if (e.target === overlay) done(false); });
    cancel.addEventListener("click", () => done(false));
    ok.addEventListener("click", () => done(true));
  });
}

function confirmModal(opts) {
  confirmYesNo(opts).then((yes) => { if (yes) opts.onOk(); })
    .catch(() => { /* ignore */ });
}

/* ------------------------------------------------------------ state */
const state = {
  cwd: "/",
  entries: [],
  sort: "name",
  filter: "",
  me: null,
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
  $(".btn-label", btn).textContent = t("logging_in");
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
    toast(t("welcome"), "ok");
  } catch (ex) {
    err.textContent = trErr(ex.message);
    err.classList.remove("hidden");
  } finally {
    btn.disabled = false;
    $(".btn-label", btn).textContent = t("login_btn");
  }
});

/* ------------------------------------------------------------ panel */
function setDriveTitle(info) {
  $("#drive-title").textContent = t("drive_title",
    { c: info.channel || "—", b: info.bot || "" });
}

async function enterPanel(info) {
  $("#view-login").classList.add("hidden");
  $("#view-panel").classList.remove("hidden");
  state.me = info;
  setDriveTitle(info);
  await loadList("/", true);
}

async function waitForDrive() {
  for (let i = 0; i < 30; i++) {
    const me = await api("/api/me");
    if (me.drive_ready) return me;
    await new Promise((r) => setTimeout(r, 2000));
  }
  throw new Error(t("err_drive"));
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
    updateStatsChip();
  } catch (ex) {
    showErr(ex);
    if (/وارد شوید|unauthorized|HTTP 401/i.test(ex.message)) showLogin();
  } finally {
    $("#list-loading").classList.add("hidden");
  }
}

async function updateStatsChip() {
  try {
    const me = await api("/api/me");
    if (me.stats) {
      $("#drive-stats").textContent = t("files_stat", {
        n: me.stats.files, size: fmtSize(me.stats.total_bytes),
      }) + " · v" + (me.stats.index_version || "");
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
    if (entry.encrypted) {
      const eb = el("span", "badge");
      eb.innerHTML = svg("lock") + "<span></span>";
      $("span", eb).textContent = LANG === "fa" ? "رمز" : "encrypted";
      meta.appendChild(eb);
    }
    if (entry.chunked) meta.appendChild(el("span", "badge", entry.part_count + " parts"));
    if (entry.shared) {
      const sb = el("span", "badge shared");
      sb.innerHTML = svg("link") + "<span></span>";
      $("span", sb).textContent = LANG === "fa" ? "لینک فعال" : "shared";
      meta.appendChild(sb);
    }
    if (meta.childNodes.length) { mid.append(name, meta); } else { mid.append(name); }

    const size = el("div", "fsize", entry.is_dir ? "" : fmtSize(entry.size));

    const actions = el("div", "row-actions");
    if (!entry.is_dir) {
      if (previewKind(entry) && !entry.encrypted) {
        actions.appendChild(actBtn("eye", t("preview_act"), () => openPreview(entry)));
      }
      actions.appendChild(actBtn("download", t("dl_file"), () => {
        window.location.href = "/api/download?path=" + encodeURIComponent(entryPath(entry));
      }));
      actions.appendChild(actBtn("share", t("share_link"), () => openSharesModal(entryPath(entry), entry)));
      if (!entry.chunked) {
        actions.appendChild(actBtn("plane", t("send_me"), () => sendToMe(entryPath(entry))));
      }
    } else {
      actions.appendChild(actBtn("folderOpen", t("dl_folder"), () => loadList(entryPath(entry), true)));
    }
    actions.appendChild(actBtn("pencil", t("rename"), () => renameEntry(entry)));
    actions.appendChild(actBtn("move", t("move_to"), () => moveEntry(entry)));
    actions.appendChild(actBtn("trash", t("delete_act"), () => deleteEntry(entry)));

    if (entry.is_dir) {
      row.style.cursor = "pointer";
      row.addEventListener("click", (e) => {
        if (e.target.closest(".row-actions")) return;
        loadList(entryPath(entry), true);
      });
    } else if (previewKind(entry) && !entry.encrypted) {
      // double-click (or double-tap) opens the live preview
      row.addEventListener("dblclick", (e) => {
        if (e.target.closest(".row-actions")) return;
        openPreview(entry);
      });
      row.title = "";
      row.addEventListener("click", ((last) => (e) => {
        if (e.target.closest(".row-actions")) return;
        const now = Date.now();
        if (now - last < 350) { last = 0; openPreview(entry); }
        else last = now;
      })(0));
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
    title: t("mkdir_title"),
    placeholder: "documents/photos",
    value: state.cwd === "/" ? "" : state.cwd + "/",
    hint: t("mkdir_hint"),
    okLabel: t("create_btn"),
    onSubmit: async (v) => {
      const p = v.startsWith("/") ? v : (state.cwd === "/" ? "/" + v : state.cwd + "/" + v);
      await api("/api/mkdir", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path: p }) });
      toast(t("folder_created"), "ok");
      await loadList(state.cwd, true);
    },
  });
}

function renameEntry(entry) {
  promptModal({
    title: t("rename_title", { name: entry.name }),
    value: entry.name,
    okLabel: t("save_btn"),
    onSubmit: async (v) => {
      await api("/api/rename", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path: entryPath(entry), new_name: v }) });
      toast(t("renamed"), "ok");
      await loadList(state.cwd, true);
    },
  });
}

function moveEntry(entry) {
  promptModal({
    title: t("move_title", { name: entry.name }),
    value: state.cwd,
    placeholder: "/",
    hint: t("move_hint"),
    okLabel: t("confirm_btn"),
    onSubmit: async (v) => {
      await api("/api/move", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ src: entryPath(entry), dst_dir: v }) });
      toast(t("moved"), "ok");
      await loadList(state.cwd, true);
    },
  });
}

function deleteEntry(entry) {
  const isDir = !!entry.is_dir;
  confirmYesNo({
    title: isDir ? t("del_dir_title") : t("del_file_title"),
    message: t("del_msg", {
      name: entry.name,
      sub: isDir ? t("del_sub") : "",
    }),
    okLabel: t("delete_btn"),
  }).then(async (yes) => {
    if (!yes) return;
    try {
      const r = await api("/api/delete", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ paths: [entryPath(entry)] }),
      });
      toast(r.shares_removed ? t("deleted_with_share") : t("deleted"), "ok");
      await loadList(state.cwd, true);
    } catch (e) { showErr(e); }
  });
}

async function sendToMe(path) {
  try {
    await api("/api/send", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path }) });
    toast(t("sent_to_me"), "ok");
  } catch (e) { showErr(e); }
}

/* ------------------------------------------------------------ preview */
function previewKind(entry) {
  if (entry.is_dir || entry.encrypted) return null;
  if ((entry.size || 0) === 0) return "empty";
  const ext = (entry.name.split(".").pop() || "").toLowerCase();
  if (["png", "jpg", "jpeg", "gif", "webp", "svg", "bmp", "ico", "avif"].includes(ext)) return "image";
  // mkv included: Chromium plays Matroska with H.264/AAC; unsupported
  // codecs fall back to the download hint via the video error handler
  if (["mp4", "webm", "mov", "m4v", "mkv"].includes(ext)) return "video";
  if (["mp3", "ogg", "wav", "m4a", "flac", "opus"].includes(ext)) return "audio";
  if (ext === "pdf") return "pdf";
  if (["txt", "md", "json", "js", "py", "css", "html", "htm", "xml", "csv",
       "log", "ini", "yml", "yaml", "sh", "ts", "c", "cpp", "h", "java",
       "rs", "go", "conf", "toml", "srt"].includes(ext)) return "text";
  return null;
}

function rawUrl(path) {
  return "/api/raw?path=" + encodeURIComponent(path);
}

async function openPreview(entry) {
  const kind = previewKind(entry);
  const path = entryPath(entry);
  openModal(entry.name, (body, close) => {
    const actions = el("div", "modal-actions");
    const dl = el("a", "btn primary");
    dl.href = "/api/download?path=" + encodeURIComponent(path);
    dl.innerHTML = svg("download") + "<span></span>";
    $("span", dl).textContent = t("dl_file");
    actions.appendChild(dl);

    if (kind === null) {
      const box = el("div", "preview-area");
      const msg = el("div", "empty");
      msg.innerHTML = svg("info", "lg");
      msg.appendChild(el("p", null, t("no_preview")));
      box.appendChild(msg);
      body.appendChild(box);
      body.appendChild(actions);
      return;
    }
    if (kind === "empty") {
      const box = el("div", "preview-area");
      const msg = el("div", "empty");
      msg.innerHTML = svg("file", "lg");
      msg.appendChild(el("p", null, t("empty_file")));
      box.appendChild(msg);
      body.appendChild(actions);
      return;
    }

    const area = el("div", "preview-area");
    body.appendChild(area);
    body.appendChild(actions);

    // fullscreen button (video/pdf/images/text alike)
    const fs = el("button", "btn ghost");
    fs.innerHTML = svg("expand") + "<span></span>";
    $("span", fs).textContent = t("fullscreen");
    fs.addEventListener("click", async () => {
      const v = area.querySelector("video");
      try {
        if (document.fullscreenElement) {
          await document.exitFullscreen();
        } else if (v && v.webkitEnterFullscreen && !document.documentElement.requestFullscreen) {
          v.webkitEnterFullscreen();          // iOS Safari
        } else if (area.requestFullscreen) {
          await area.requestFullscreen();
        }
      } catch { /* fullscreen unsupported */ }
    });
    actions.appendChild(fs);
    document.addEventListener("fullscreenchange", () => {
      $("span", fs).textContent = document.fullscreenElement
        ? t("fullscreen_exit") : t("fullscreen");
    });

    if (kind === "text") {
      if ((entry.size || 0) > 2 * 1024 * 1024) {
        area.appendChild(el("p", "muted center", t("too_large_preview")));
        return;
      }
      fetch(rawUrl(path)).then(async (r) => {
        if (!r.ok) throw new Error("HTTP " + r.status);
        const txt = await r.text();
        const pre = el("pre");
        pre.textContent = txt;
        area.appendChild(pre);
      }).catch((e) => { area.innerHTML = ""; area.appendChild(el("p", "muted center", trErr(e))); });
      return;
    }
    if (kind === "image") {
      const img = el("img");
      img.alt = entry.name;
      img.src = rawUrl(path);
      area.appendChild(img);
      return;
    }
    if (kind === "video") {
      const v = el("video");
      v.controls = true;
      v.preload = "metadata";
      v.playsInline = true;
      v.src = rawUrl(path);
      v.addEventListener("error", () => {
        area.innerHTML = "";
        const msg = el("div", "empty");
        msg.innerHTML = svg("info", "lg");
        msg.appendChild(el("p", null, t("no_preview")));
        area.appendChild(msg);
      });
      area.appendChild(v);
      return;
    }
    if (kind === "audio") {
      const a = el("audio");
      a.controls = true;
      a.src = rawUrl(path);
      area.appendChild(a);
      return;
    }
    if (kind === "pdf") {
      const f = el("iframe");
      f.src = rawUrl(path);
      f.title = entry.name;
      area.appendChild(f);
    }
  }, { wide: true });
}

/* ------------------------------------------------------------ shares */
async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    toast(t("copied"), "ok");
  } catch {
    const ta = el("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
    toast(t("copied"), "ok");
  }
}

async function openSharesModal(preselectPath, entry) {
  openModal(t("shares_title"), async (body, close) => {
    const createBox = el("div");
    body.appendChild(createBox);

    if (preselectPath && entry && !entry.is_dir) {
      const row = el("div", "share-link-box");
      const info = el("div");
      info.style.flex = "1";
      info.appendChild(el("div", "tiny muted", t("create_link_for")));
      info.appendChild(el("div", "s-name", entry.name));
      const mk = el("button", "btn primary sm");
      mk.innerHTML = svg("plus") + "<span></span>";
      $("span", mk).textContent = t("create_link");
      mk.addEventListener("click", async () => {
        mk.disabled = true;
        try {
          const r = await api("/api/shares", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path: preselectPath }) });
          toast(t("link_created"), "ok");
          await refreshShareList();
          copyText(r.share.url);
        } catch (e) { showErr(e); mk.disabled = false; }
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
        listWrap.appendChild(el("p", "muted center", t("no_links")));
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
        meta.textContent = fmtSize(s.size) + " · " + t("views", { n: s.downloads });
        const actions = el("div");
        actions.style.display = "flex";
        const copy = actBtn("copy", t("copy_link"), () => copyText(s.url));
        const open = el("a", "icon-btn");
        open.innerHTML = svg("external");
        open.href = s.url; open.target = "_blank"; open.rel = "noopener noreferrer";
        open.title = t("open_link");
        const rev = actBtn("trash", t("revoke_link"), () => {
          confirmYesNo({
            title: t("revoke_title"),
            message: t("revoke_msg", { name: s.name }),
            okLabel: t("delete_btn"),
          }).then(async (yes) => {
            if (!yes) return;
            await api("/api/shares/" + encodeURIComponent(s.token), { method: "DELETE" });
            toast(t("link_revoked"), "ok");
            await refreshShareList();
            await loadList(state.cwd, true);
          }).catch(() => { /* ignore */ });
        });
        actions.append(copy, open, rev);
        item.append(info, meta, actions);
        listWrap.appendChild(item);
      }
    }
    try { await refreshShareList(); } catch (e) { showErr(e); }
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
    catch (e) { if (!e.cancelled) toast("«" + f.name + "» — " + trErr(e.message), "err"); }
  }
  uploadRunning = false;
  await loadList(state.cwd, true);
}

async function sendPart(init, partIndex, bytes, isLast, signal) {
  let attempt = 0;
  for (;;) {
    try {
      await api("/api/upload/part", {
        method: "POST",
        signal,
        headers: {
          "Content-Type": "application/octet-stream",
          "X-TDW-Upload": init.upload_id,
          "X-TDW-Part": String(partIndex),
          "X-TDW-Last": isLast ? "1" : "0",
        },
        body: bytes,
      });
      return;
    } catch (e) {
      if ((signal && signal.aborted) || attempt >= 2 ||
          /out of order|mismatch|not found|part too large/i.test(e.message)) throw e;
      attempt++;
      await new Promise((r) => setTimeout(r, 1500 * attempt));
    }
  }
}

async function uploadFile(file) {
  const dir = state.cwd;
  const init = await api("/api/upload/init", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ dir, name: file.name, size: file.size, mime: file.type || null }),
  });
  if (init.overwrite) {
    const yes = await confirmYesNo({
      title: file.name,
      message: t("overwrite_confirm", { name: file.name }),
      okLabel: t("replace_btn"),
    });
    if (!yes) {
      try { await api("/api/upload/abort", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ upload_id: init.upload_id }) }); } catch { /* ignore */ }
      const err = new Error(t("upload_cancelled"));
      err.cancelled = true;
      throw err;
    }
  }

  const card = el("div", "glass up-card");
  const top = el("div", "up-top");
  const nm = el("div", "up-name", file.name);
  nm.title = file.name;
  const cancel = el("button", "icon-btn");
  cancel.title = t("cancel_upload");
  top.append(nm, cancel);
  const bar = el("div", "up-bar");
  const fill = el("div", "up-fill");
  bar.appendChild(fill);
  const sub = el("div", "up-sub");
  const stat = el("span", null, "0%");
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
      if (aborted) throw new Error(t("upload_cancelled"));
      const slice = file.slice(off, off + partSize);
      const isLast = off + partSize >= file.size;
      const buf = await slice.arrayBuffer();
      await sendPart(init, partIndex, buf, isLast, abortController.signal);
      sentBytes += buf.byteLength;
      partIndex++;
      const pct = file.size ? Math.round((sentBytes / file.size) * 100) : 100;
      fill.style.width = pct + "%";
      stat.textContent = pct + "% · " + fmtSize(sentBytes) + " / " + fmtSize(file.size);
      const secs = (performance.now() - startedAt) / 1000;
      if (secs > 0.5) speed.textContent = fmtSize(sentBytes / secs) + "/s";
    }
    if (file.size === 0) {
      await sendPart(init, 0, new ArrayBuffer(0), true, abortController.signal);
    }
    fill.style.width = "100%";
    stat.textContent = t("upload_done");
    toast(t("uploaded_ok", { name: file.name }), "ok");
  } catch (e) {
    try { await api("/api/upload/abort", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ upload_id: init.upload_id }) }); } catch { /* ignore */ }
    stat.textContent = t("upload_failed");
    card.style.borderColor = "rgba(232,86,79,.5)";
    if (aborted) e.cancelled = true;
    throw e;
  } finally {
    setTimeout(() => card.remove(), 4000);
  }
}

/* ------------------------------------------------------------ text file */
$("#btn-newtext").addEventListener("click", () => {
  openModal(t("text_title"), (body, close) => {
    const nameIn = el("input");
    nameIn.dir = "ltr";
    nameIn.value = "";
    nameIn.placeholder = t("text_name_ph");
    nameIn.spellcheck = false;
    body.appendChild(nameIn);
    const ta = el("textarea", "text-editor");
    ta.placeholder = t("text_content_ph");
    ta.dir = "auto";
    body.appendChild(ta);
    const actions = el("div", "modal-actions");
    const cancel = el("button", "btn ghost", t("cancel_btn"));
    const ok = el("button", "btn primary", t("create_btn"));
    actions.append(cancel, ok);
    body.appendChild(actions);

    cancel.addEventListener("click", close);
    ok.addEventListener("click", async () => {
      let name = nameIn.value.trim();
      if (!name) { nameIn.focus(); return; }
      if (!name.includes(".")) name += ".txt";
      const content = ta.value;
      const bytes = new TextEncoder().encode(content);
      ok.disabled = true;
      try {
        const init = await api("/api/upload/init", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ dir: state.cwd, name, size: bytes.length, mime: "text/plain" }),
        });
        if (init.overwrite) {
          const yes = await confirmYesNo({
            title: name,
            message: t("overwrite_confirm", { name }),
            okLabel: t("replace_btn"),
          });
          if (!yes) {
            try { await api("/api/upload/abort", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ upload_id: init.upload_id }) }); } catch { /* ignore */ }
            ok.disabled = false;
            return;
          }
        }
        await sendPart(init, 0, bytes.buffer.slice(0), true, undefined);
        close();
        toast(t("uploaded_ok", { name }), "ok");
        await loadList(state.cwd, true);
      } catch (e) { showErr(e); ok.disabled = false; }
    });
    setTimeout(() => nameIn.focus(), 30);
  });
});

/* ------------------------------------------------------------ events */
$("#btn-upload").addEventListener("click", () => $("#file-input").click());
$("#file-input").addEventListener("change", (e) => {
  queueUploads([...e.target.files]);
  e.target.value = "";
});
$("#btn-mkdir").addEventListener("click", mkdirAction);
$("#btn-refresh").addEventListener("click", () => loadList(state.cwd, true));
$("#btn-theme").addEventListener("click", toggleTheme);
$("#btn-lang").addEventListener("click", toggleLang);
$("#btn-lang-login").addEventListener("click", toggleLang);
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
  applyLang();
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
          showErr(e);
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
