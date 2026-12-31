"""TeleDriveWeb — secure multi-user web panel for TeleBotDrive channels.

Security model
--------------
* Every login creates a session cookie whose encrypted payload carries that
  user's own credentials; every request resolves the drive FROM the session,
  so two users logged in at the same time each see only their own drive.
* Drives are keyed by credentials in a registry (one bot connection per
  user), never global. Idle drives are reaped; credentials persist
  (encrypted at rest) so public share links keep working after restarts.
* Sessions are AES-256-GCM encrypted, HttpOnly, SameSite=Lax, Secure cookies
  (30 days, sliding) with per-session jti revocation on logout.
* All mutating API calls require a CSRF token bound to the session and pass
  an Origin check. Login is rate-limited per IP.
* Share links are created and listed per user; public /s/<token> URLs work
  for anyone with the link, resolved against the owning user's drive.
* Strict security headers (CSP without inline scripts, nosniff, DENY
  framing, no referrer). Tokens are scrubbed from logs.
"""

import asyncio
import base64
import hashlib
import json
import logging
import os
import secrets
import sys
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import quote, urlsplit

from aiohttp import web
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from telebotdrive.bot.client import TelegramAPIError

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from drive import DriveService, DriveError, PART_SIZE  # noqa: E402
from telebotdrive.index.db import (  # noqa: E402
    IndexBaseError, NotFoundError, AlreadyExistsError, IsDirectoryError,
    NotDirectoryError, BadPathError)

log = logging.getLogger("teledriveweb")

DATA_DIR = Path(os.environ.get("TDW_DATA_DIR",
                               str(BASE_DIR / "data"))).expanduser()
COOKIE_NAME = "tdw_session"
SESSION_TTL = 30 * 24 * 3600          # 30 days
LOGIN_MAX_ATTEMPTS = 8
LOGIN_WINDOW = 600                    # 10 minutes
STATIC_DIR = BASE_DIR / "static"
MAX_BODY = 32 * 1024 * 1024           # upload parts are 8 MiB
MAX_LIVE_DRIVES = 12                  # concurrent bot connections
MAX_AUTO_LOADED = 8                   # drives restored at boot for shares
DRIVE_IDLE_TTL = 30 * 60              # reap idle drives after 30 min
DRIVE_START_TIMEOUT = 120
SHARED_MIME = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml",
    ".mp4": "video/mp4", ".mkv": "video/x-matroska", ".mov": "video/quicktime",
    ".webm": "video/webm", ".mp3": "audio/mpeg", ".ogg": "audio/ogg",
    ".wav": "audio/wav", ".pdf": "application/pdf",
    ".txt": "text/plain; charset=utf-8", ".json": "application/json",
}

# ------------------------------------------------------------------ logging
class _TokenScrub(logging.Filter):
    """Never let a bot token reach the logs."""

    def __init__(self):
        super().__init__()
        self._secrets = set()

    def add(self, token: str):
        if token:
            self._secrets.add(token)

    def filter(self, record):
        msg = record.getMessage()
        for s in self._secrets:
            if s in msg:
                record.msg = msg.replace(s, "***TOKEN***")
                record.args = None
                break
        return True


SCRUB = _TokenScrub()


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for name in ("teledriveweb", "teledriveweb.drive", "aiohttp.server",
                 "telebotdrive.mirror"):
        logging.getLogger(name).addFilter(SCRUB)


# ------------------------------------------------------------------ crypto
def load_or_create_key(data_dir: Path) -> bytes:
    data_dir.mkdir(parents=True, exist_ok=True)
    key_file = data_dir / "secret.key"
    if key_file.exists():
        key = key_file.read_bytes().strip()
        if len(key) >= 32:
            return key[:32]
    key = secrets.token_bytes(32)
    tmp = key_file.with_suffix(".tmp")
    tmp.write_bytes(key)
    tmp.replace(key_file)
    try:
        os.chmod(key_file, 0o600)
    except OSError:
        pass
    return key


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(txt: str) -> bytes:
    return base64.urlsafe_b64decode(txt + "=" * (-len(txt) % 4))


def creds_key(creds: dict) -> str:
    """Stable per-user key derived from the bot token + channel."""
    return hashlib.sha256(
        f"{creds.get('t')}|{creds.get('c')}".encode()).hexdigest()[:16]


class SessionCodec:
    """AES-256-GCM encrypted cookie payload."""

    def __init__(self, key: bytes):
        self.aead = AESGCM(key)

    def encode(self, payload: dict) -> str:
        nonce = secrets.token_bytes(12)
        ct = self.aead.encrypt(nonce,
                               json.dumps(payload, separators=(",", ":"))
                               .encode(), b"tdw-session")
        return _b64e(nonce + ct)

    def decode(self, value: str):
        try:
            raw = _b64d(value)
            plain = self.aead.decrypt(raw[:12], raw[12:], b"tdw-session")
            payload = json.loads(plain.decode())
            if not isinstance(payload, dict):
                return None
            if payload.get("exp", 0) < time.time():
                return None
            return payload
        except (InvalidTag, ValueError, KeyError, UnicodeDecodeError):
            return None


# ------------------------------------------------------------------ users
class UserStore:
    """Per-user credentials, encrypted at rest, so drives can be re-created
    after restarts (public share links depend on a live drive)."""

    def __init__(self, data_dir: Path, key: bytes):
        self.path = data_dir / "users.json"
        self.aead = AESGCM(key)
        self._users: Dict[str, dict] = {}
        self._load()

    def _decrypt_file(self, path: Path, aad: bytes):
        raw = path.read_bytes()
        nonce, ct = raw[:12], raw[12:]
        plain = self.aead.decrypt(nonce, ct, aad)
        return json.loads(plain.decode())

    def _load(self):
        if self.path.exists():
            try:
                d = self._decrypt_file(self.path, b"tdw-users")
                if isinstance(d, dict):
                    self._users = d.get("users", {})
                return
            except (InvalidTag, ValueError, OSError, KeyError,
                    UnicodeDecodeError):
                log.warning("users.json unreadable — starting fresh")
        # migrate the legacy single-user credentials.bin
        legacy = self.path.parent / "credentials.bin"
        if legacy.exists():
            try:
                creds = self._decrypt_file(legacy, b"tdw-creds")
                k = creds_key(creds)
                self._users[k] = {"creds": creds, "added": int(time.time()),
                                  "seen": int(time.time())}
                self.save()
                legacy.rename(legacy.with_suffix(".bin.imported"))
                log.info("migrated legacy credentials for one user")
            except (InvalidTag, ValueError, OSError, KeyError,
                    UnicodeDecodeError):
                pass

    def save(self):
        blob = json.dumps({"users": self._users}, separators=(",", ":"))
        nonce = secrets.token_bytes(12)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_bytes(nonce + self.aead.encrypt(nonce, blob.encode(),
                                                  b"tdw-users"))
        tmp.replace(self.path)

    def upsert(self, creds: dict) -> str:
        k = creds_key(creds)
        now = int(time.time())
        entry = self._users.get(k) or {"added": now}
        entry["creds"] = creds
        entry["seen"] = now
        self._users[k] = entry
        # cap the store (LRU by seen)
        if len(self._users) > 50:
            for old in sorted(self._users,
                              key=lambda x: -self._users[x].get("seen", 0)
                              )[50:]:
                self._users.pop(old, None)
        self.save()
        return k

    def get(self, key: str) -> Optional[dict]:
        e = self._users.get(key)
        return e.get("creds") if e else None

    def recent(self, n: int) -> List[tuple]:
        ranked = sorted(self._users.items(),
                        key=lambda kv: -kv[1].get("seen", 0))
        return [(k, v["creds"]) for k, v in ranked[:n] if v.get("creds")]

    def find_by_channel(self, channel_id) -> Optional[dict]:
        for v in self._users.values():
            c = v.get("creds") or {}
            try:
                if int(c.get("c")) == int(channel_id):
                    return c
            except (TypeError, ValueError):
                continue
        return None


# ------------------------------------------------------------------ shares
class ShareStore:
    """Revocable public share links, persisted as JSON in the data dir.

    Each share snapshots the channel message refs of the file at creation
    time, is tagged with its owner (a credentials key), and is removed when
    its file is deleted. Public downloads resolve the owning user's drive
    from the persisted user store.
    """

    def __init__(self, data_dir: Path):
        self.path = data_dir / "shares.json"
        self._items = {}
        self._load()

    def _load(self):
        if self.path.exists():
            try:
                self._items = json.loads(self.path.read_text()) or {}
            except (ValueError, OSError):
                self._items = {}

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._items, ensure_ascii=False, indent=1))
        tmp.replace(self.path)

    def create(self, vpath: str, node, refs: List[dict], owner: str,
               channel_id) -> dict:
        token = secrets.token_urlsafe(20)
        item = {
            "token": token,
            "owner": owner,
            "vpath": vpath,
            "name": node["name"],
            "size": int(node["size"] or 0),
            "mime": node["mime"] or _guess_mime(node["name"]),
            "encrypted": bool(node["encrypted"]),
            "channel_id": channel_id,
            "created": int(time.time()),
            "downloads": 0,
            "refs": [{"p": r["part"], "mid": r.get("message_id"),
                      "fid": r["file_id"], "s": r["size"]} for r in refs],
        }
        self._items[token] = item
        self.save()
        return item

    def get(self, token: str):
        return self._items.get(token)

    def list_all(self, owner: str) -> list:
        out = []
        for it in self._items.values():
            if it.get("owner") != owner:
                continue
            it = dict(it)
            it.pop("refs", None)
            out.append(it)
        out.sort(key=lambda x: -x.get("created", 0))
        return out

    def revoke(self, token: str, owner: str) -> bool:
        it = self._items.get(token)
        if not it or it.get("owner") != owner:
            return False
        del self._items[token]
        self.save()
        return True

    def rename_path(self, owner: str, old: str, new: str) -> int:
        """Keep share links alive across rename/move (dirs included)."""
        old = old.rstrip("/")
        new = new.rstrip("/")
        if old == new:
            return 0
        changed = 0
        for it in self._items.values():
            if it.get("owner") != owner:
                continue
            vp = (it.get("vpath") or "").rstrip("/")
            if vp == old:
                it["vpath"] = new or "/"
                changed += 1
            elif vp.startswith(old + "/"):
                it["vpath"] = new + vp[len(old):]
                changed += 1
        if changed:
            self.save()
        return changed

    def remove_for_paths(self, owner: str, removed: list) -> int:
        """Drop the owner's shares whose file lived inside a deleted subtree."""
        gone = []
        for token, it in self._items.items():
            if it.get("owner") != owner:
                continue
            for r in removed:
                rp = r["path"].rstrip("/") + "/"
                vp = it.get("vpath", "").rstrip("/") + "/"
                if it.get("vpath") == r["path"] or vp.startswith(rp):
                    gone.append(token)
                    break
        for token in gone:
            del self._items[token]
        if gone:
            self.save()
        return len(gone)

    def adopt_legacy(self, owner: str, channel_id) -> int:
        """Old single-tenant shares (no owner) belong to whoever logs in
        with the matching channel."""
        changed = 0
        for it in self._items.values():
            if not it.get("owner") and it.get("channel_id") == channel_id:
                it["owner"] = owner
                changed += 1
        if changed:
            self.save()
        return changed

    def bump_download(self, token: str):
        it = self._items.get(token)
        if it:
            it["downloads"] = int(it.get("downloads", 0)) + 1
            self.save()


def _guess_mime(name: str) -> str:
    return SHARED_MIME.get(Path(name).suffix.lower(),
                           "application/octet-stream")


# ------------------------------------------------------------------ registry
class DriveRegistry:
    """One isolated DriveService per distinct credentials (per user).

    Sessions never share state: each request resolves its drive strictly
    from its own session's credentials. Idle drives are closed by the
    reaper and transparently re-created on demand.
    """

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self._drives: Dict[str, DriveService] = {}
        self._seen: Dict[str, float] = {}
        self._locks: Dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def get(self, creds: dict) -> DriveService:
        k = creds_key(creds)
        async with self._locks[k]:
            d = self._drives.get(k)
            if d is not None and d.index is not None:
                self._seen[k] = time.time()
                return d
            if d is not None:
                try:
                    await d.close()
                except Exception:  # noqa: BLE001
                    pass
                self._drives.pop(k, None)
            nd = DriveService(self.data_dir, creds.get("t"), creds.get("c"),
                              creds.get("o") or None,
                              db_name=f"index-{k}")
            SCRUB.add(creds.get("t") or "")
            try:
                await asyncio.wait_for(nd.start(),
                                       timeout=DRIVE_START_TIMEOUT)
            except Exception:
                try:
                    await nd.close()
                except Exception:  # noqa: BLE001
                    pass
                raise
            self._drives[k] = nd
            self._seen[k] = time.time()
            log.info("drive ready for user %s (@%s)", k[:6], nd.bot_username)
            return nd

    def has(self, k: str) -> bool:
        d = self._drives.get(k)
        return bool(d and d.index is not None)

    def count(self) -> int:
        return sum(1 for d in self._drives.values() if d.index is not None)

    async def get_by_key(self, k: str, users: "UserStore") -> DriveService:
        creds = users.get(k)
        if not creds:
            raise DriveError("no stored credentials for this link", 410)
        return await self.get(creds)

    async def reap(self, idle_ttl: float) -> int:
        """Close drives idle beyond the TTL (active uploads block reaping)."""
        now = time.time()
        closed = 0
        for k, d in list(self._drives.items()):
            if now - self._seen.get(k, 0) < idle_ttl:
                continue
            if getattr(d, "busy", False):
                continue
            async with self._locks[k]:
                if self._drives.get(k) is not d:
                    continue
                self._drives.pop(k, None)
                closed += 1
                try:
                    await d.close()
                    log.info("reaped idle drive %s", k[:6])
                except Exception:  # noqa: BLE001
                    pass
        return closed

    async def close_all(self):
        for k, d in list(self._drives.items()):
            self._drives.pop(k, None)
            try:
                await d.close()
            except Exception:  # noqa: BLE001
                pass


class Auth:
    def __init__(self, codec: SessionCodec, data_dir: Path):
        self.codec = codec
        self.revoked_path = data_dir / "revoked.json"
        self.revoked = {}
        if self.revoked_path.exists():
            try:
                self.revoked = json.loads(self.revoked_path.read_text()) or {}
            except (ValueError, OSError):
                self.revoked = {}

    def new_payload(self, creds: dict) -> dict:
        now = int(time.time())
        return {"jti": secrets.token_urlsafe(16), "creds": creds,
                "csrf": secrets.token_urlsafe(24), "iat": now,
                "exp": now + SESSION_TTL}

    def issue(self, response: web.Response, payload: dict,
              secure: bool) -> web.Response:
        response.set_cookie(
            COOKIE_NAME, self.codec.encode(payload), max_age=SESSION_TTL,
            path="/", httponly=True, secure=secure, samesite="Lax")
        return response

    def clear(self, response: web.Response, secure: bool) -> web.Response:
        response.set_cookie(COOKIE_NAME, "", max_age=0, path="/",
                            httponly=True, secure=secure, samesite="Lax")
        return response

    def session(self, request: web.Request):
        raw = request.cookies.get(COOKIE_NAME)
        if not raw:
            return None
        payload = self.codec.decode(raw)
        if not payload:
            return None
        jti = payload.get("jti")
        if jti and jti in self.revoked:
            return None
        return payload

    def revoke(self, payload: dict):
        jti = payload.get("jti")
        if not jti:
            return
        self.revoked[jti] = payload.get("exp", int(time.time()))
        now = time.time()
        self.revoked = {k: v for k, v in self.revoked.items() if v > now}
        self.revoked_path.write_text(json.dumps(self.revoked))

    def is_secure(self, request: web.Request) -> bool:
        if request.secure:
            return True
        proto = (request.headers.get("X-Forwarded-Proto") or "").lower()
        return proto == "https"


SECURITY_HEADERS = {
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self' data:; media-src 'self'; connect-src 'self'; "
        "font-src 'self'; object-src 'none'; base-uri 'none'; "
        "frame-ancestors 'none'; form-action 'self'"),
    "Cross-Origin-Opener-Policy": "same-origin",
    "X-DNS-Prefetch-Control": "off",
}


def json_error(status: int, message: str) -> web.Response:
    return web.json_response({"error": message}, status=status)


@web.middleware
async def security_middleware(request: web.Request, handler):
    resp = await handler(request)
    for k, v in SECURITY_HEADERS.items():
        resp.headers.setdefault(k, v)
    if request.path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    return resp


@web.middleware
async def error_middleware(request: web.Request, handler):
    try:
        return await handler(request)
    except DriveError as exc:
        log.info("drive error on %s: %s", request.path, exc)
        return json_error(exc.status, str(exc))
    except TelegramAPIError as exc:
        log.info("telegram error on %s: %s", request.path, exc)
        return json_error(502, f"Telegram error: {exc}")
    except NotFoundError as exc:
        return json_error(404, f"not found: {exc}")
    except (AlreadyExistsError,) as exc:
        return json_error(409, str(exc))
    except IsDirectoryError as exc:
        return json_error(409, str(exc))
    except NotDirectoryError as exc:
        return json_error(400, str(exc))
    except BadPathError as exc:
        return json_error(400, f"bad path: {exc}")
    except IndexBaseError as exc:
        return json_error(400, str(exc))
    except web.HTTPException as exc:
        if exc.status >= 400 and request.path.startswith("/api/"):
            return json_error(exc.status, exc.reason or "error")
        raise
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        log.exception("unhandled error on %s", request.path)
        return json_error(500, f"internal error: {exc}")


def require_auth(request: web.Request) -> dict:
    payload = request.app["auth"].session(request)
    if not payload:
        raise web.HTTPUnauthorized(text="unauthorized")
    return payload


def require_csrf(request: web.Request, payload: dict) -> None:
    # origin check (defense in depth against cross-site form posts)
    origin = request.headers.get("Origin")
    if origin:
        host = request.headers.get("Host", "")
        try:
            ohost = urlsplit(origin).netloc
        except ValueError:
            ohost = ""
        if ohost and ohost != host:
            raise web.HTTPForbidden(text="origin mismatch")
    if request.method in ("POST", "PUT", "DELETE", "PATCH"):
        token = request.headers.get("X-CSRF-Token", "")
        if not token or not secrets.compare_digest(token,
                                                   payload.get("csrf", "")):
            raise web.HTTPForbidden(text="csrf token missing or invalid")


async def read_json(request: web.Request, limit: int = 64 * 1024) -> dict:
    raw = await request.content.read(limit + 1)
    if len(raw) > limit:
        raise DriveError("payload too large", 413)
    try:
        data = json.loads(raw.decode())
        return data if isinstance(data, dict) else {}
    except (ValueError, UnicodeDecodeError):
        raise DriveError("invalid JSON body", 400)


def _disposition(name: str, attachment: bool) -> str:
    kind = "attachment" if attachment else "inline"
    try:
        name.encode("ascii")
        return f'{kind}; filename="{name.replace(chr(34), "")}"'
    except UnicodeEncodeError:
        return (f"{kind}; filename*=UTF-8''{quote(name)};"
                f' filename="{name.encode("ascii", "replace").decode()}"')


def parse_range(header: str, size: int):
    """Return (start, end) or None. Only a single range is honoured."""
    if not header or not header.startswith("bytes="):
        return None
    spec = header[6:].split(",")[0].strip()
    if "-" not in spec:
        return None
    first, _, last = spec.partition("-")
    first, last = first.strip(), last.strip()
    try:
        if first == "":
            if last == "":
                return None
            n = int(last)                      # suffix: last N bytes
            if n == 0:
                raise DriveError("unsatisfiable range", 416)
            start = max(0, size - n)
            return (start, size - 1)
        start = int(first)
        if start >= size:
            raise DriveError("unsatisfiable range", 416)
        end = int(last) if last != "" else size - 1
        return (start, min(end, size - 1))
    except ValueError:
        return None


async def stream_file_response(request, refs, total, mime, name,
                               attachment):
    """Shared streaming logic for /api/download, /api/raw and shares."""
    drive = request.app.get("_stream_drive")
    if request.method == "HEAD":
        return web.Response(status=200, headers={
            "Content-Length": str(total),
            "Accept-Ranges": "bytes",
            "Content-Type": mime or "application/octet-stream",
            "Content-Disposition": _disposition(name, attachment),
        })

    rng = parse_range(request.headers.get("Range"), total)
    if rng:
        start, end = rng
        headers = {
            "Content-Range": f"bytes {start}-{end}/{total}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(end - start + 1),
            "Content-Type": mime or "application/octet-stream",
            "Content-Disposition": _disposition(name, attachment),
            "Cache-Control": "no-store",
        }
        resp = web.StreamResponse(status=206, headers=headers)
        await resp.prepare(request)
        try:
            async for chunk in drive.iter_range(refs, start, end):
                await resp.write(chunk)
        except DriveError as exc:
            log.warning("stream aborted: %s", exc)
        await resp.write_eof()
        return resp

    headers = {
        "Content-Length": str(total),
        "Accept-Ranges": "bytes",
        "Content-Type": mime or "application/octet-stream",
        "Content-Disposition": _disposition(name, attachment),
        "Cache-Control": "no-store",
    }
    resp = web.StreamResponse(status=200, headers=headers)
    await resp.prepare(request)
    if total > 0:
        try:
            async for chunk in drive.iter_range(refs, 0, total - 1):
                await resp.write(chunk)
        except DriveError as exc:
            log.warning("stream aborted: %s", exc)
    await resp.write_eof()
    return resp


# ------------------------------------------------------------------ routes
async def h_index(request: web.Request) -> web.Response:
    return web.FileResponse(STATIC_DIR / "index.html",
                            headers={"Cache-Control": "no-store"})


async def h_healthz(request: web.Request) -> web.Response:
    return web.json_response(
        {"ok": True, "drives": request.app["registry"].count()})


async def h_login(request: web.Request) -> web.Response:
    ip = request.remote or "?"
    bucket = request.app["login_attempts"]
    now = time.time()
    q = bucket[ip]
    while q and q[0] < now - LOGIN_WINDOW:
        q.popleft()
    if len(q) >= LOGIN_MAX_ATTEMPTS:
        return json_error(429, "تلاش‌های بیش از حد؛ چند دقیقه بعد دوباره "
                               "امتحان کنید")
    q.append(now)

    body = await read_json(request)
    token = (body.get("token") or "").strip()
    channel_raw = str(body.get("channel_id") or "").strip()
    owner_raw = str(body.get("owner_id") or "").strip()
    if not token or ":" not in token or len(token) < 30:
        return json_error(400, "توکن ربات نامعتبر است")
    try:
        channel_id = int(channel_raw)
    except ValueError:
        return json_error(400, "آیدی کانال باید عدد باشد")
    owner_id = None
    if owner_raw:
        try:
            owner_id = int(owner_raw)
        except ValueError:
            return json_error(400, "آیدی مالک باید عدد باشد")
    if channel_id > 0:
        channel_id = int(f"-100{channel_id}")

    SCRUB.add(token)
    creds = {"t": token, "c": channel_id, "o": owner_id or 0}
    registry: DriveRegistry = request.app["registry"]
    try:
        drive = await registry.get(creds)
    except TelegramAPIError as exc:
        if exc.code == 401:
            return json_error(401, "توکن ربات نامعتبر است (دسترسی رد شد)")
        if exc.code in (400, 403, 404):
            return json_error(400, "کانال پیدا نشد یا ربات دسترسی ندارد: "
                                   f"{exc}")
        return json_error(502, f"خطای تلگرام: {exc}")
    except asyncio.TimeoutError:
        return json_error(504, "اتصال به تلگرام زمان‌کشی خورد")
    except Exception as exc:  # noqa: BLE001
        return json_error(502, f"اتصال ناموفق: {exc}")

    request.app["users"].upsert(creds)
    request.app["shares"].adopt_legacy(creds_key(creds), drive.channel_id)

    auth: Auth = request.app["auth"]
    payload = auth.new_payload(creds)
    resp = web.json_response({
        "ok": True,
        "bot": drive.bot_username,
        "channel": drive.channel_title,
        "csrf": payload["csrf"],
    })
    return auth.issue(resp, payload, auth.is_secure(request))


async def h_logout(request: web.Request) -> web.Response:
    payload = request.app["auth"].session(request)
    if payload:
        request.app["auth"].revoke(payload)
    resp = request.app["auth"].clear(web.json_response({"ok": True}),
                                     request.app["auth"].is_secure(request))
    return resp


async def h_me(request: web.Request) -> web.Response:
    payload = request.app["auth"].session(request)
    if not payload:
        return web.json_response({"authenticated": False})
    creds = payload.get("creds") or {}
    out = {"authenticated": True, "csrf": payload["csrf"],
           "owner_id": creds.get("o") or None,
           "drive_ready": False}
    try:
        drive = await request.app["registry"].get(creds)
        out["drive_ready"] = True
        out.update({
            "bot": drive.bot_username,
            "channel": drive.channel_title,
            "channel_id": drive.channel_id,
            "stats": drive.stats(),
        })
    except Exception as exc:  # noqa: BLE001
        log.info("drive not ready for %s: %s", creds_key(creds)[:6], exc)
    return web.json_response(out)


async def _drive_for(request: web.Request, payload: dict) -> DriveService:
    """Resolve the drive strictly from THIS session's credentials."""
    registry: DriveRegistry = request.app["registry"]
    drive = await registry.get(payload.get("creds") or {})
    request.app["_stream_drive"] = drive   # consumed by streaming helpers
    return drive


async def h_list(request: web.Request) -> web.Response:
    payload = require_auth(request)
    drive = await _drive_for(request, payload)
    force = request.query.get("force") in ("1", "true")
    await drive.refresh(force=force)
    path = drive.index.normalize(request.query.get("path") or "/")
    data = drive.list_dir(path)
    owner = creds_key(payload.get("creds") or {})
    shared = {s["vpath"] for s in request.app["shares"].list_all(owner)
              if s.get("vpath")}
    for e in data["entries"]:
        p = (path.rstrip("/") + "/" + e["name"]).replace("//", "/")
        e["shared"] = bool(e["name"]) and (p in shared)
    return web.json_response(data)


async def h_mkdir(request: web.Request) -> web.Response:
    payload = require_auth(request)
    require_csrf(request, payload)
    drive = await _drive_for(request, payload)
    body = await read_json(request)
    path = drive.index.normalize(body.get("path") or "")
    if path == "/":
        return json_error(400, "نام پوشه لازم است")
    full = await drive.mkdir(path)
    return web.json_response({"ok": True, "path": full})


async def h_rename(request: web.Request) -> web.Response:
    payload = require_auth(request)
    require_csrf(request, payload)
    drive = await _drive_for(request, payload)
    body = await read_json(request)
    path = drive.index.normalize(body.get("path") or "")
    new_name = (body.get("new_name") or "").strip()
    if not new_name:
        return json_error(400, "نام جدید لازم است")
    full = await drive.rename(path, new_name)
    request.app["shares"].rename_path(creds_key(payload["creds"]), path,
                                      full)
    return web.json_response({"ok": True, "path": full})


async def h_move(request: web.Request) -> web.Response:
    payload = require_auth(request)
    require_csrf(request, payload)
    drive = await _drive_for(request, payload)
    body = await read_json(request)
    src = drive.index.normalize(body.get("src") or "")
    dst_dir = drive.index.normalize(body.get("dst_dir") or "/")
    target = await drive.move(src, dst_dir)
    request.app["shares"].rename_path(creds_key(payload["creds"]), src,
                                      target)
    return web.json_response({"ok": True, "path": target})


async def h_delete(request: web.Request) -> web.Response:
    payload = require_auth(request)
    require_csrf(request, payload)
    drive = await _drive_for(request, payload)
    body = await read_json(request)
    paths = body.get("paths") or []
    if isinstance(paths, str):
        paths = [paths]
    owner = creds_key(payload["creds"])
    removed, total = [], 0
    for p in paths:
        path = drive.index.normalize(p or "")
        if path == "/":
            return json_error(400, "حذف ریشه مجاز نیست")
        removed.extend(await drive.delete(path))
        total += 1
    n_shares = request.app["shares"].remove_for_paths(owner, removed)
    return web.json_response({"ok": True, "deleted": total,
                              "shares_removed": n_shares})


async def h_download(request: web.Request) -> web.Response:
    payload = require_auth(request)
    drive = await _drive_for(request, payload)
    path = drive.index.normalize(request.query.get("path") or "")
    node = drive.resolve_file(path)
    if node["encrypted"]:
        return json_error(400, "فایل رمزنگاری‌شده در وب پشتیبانی نمی‌شود")
    refs = drive.message_refs(node)
    return await stream_file_response(
        request, refs, int(node["size"] or 0),
        node["mime"] or _guess_mime(node["name"]), node["name"],
        attachment=True)


async def h_raw(request: web.Request) -> web.Response:
    """Authenticated inline streaming — powers in-site previews (images,
    video/audio seeking, PDF embeds). Same engine as downloads, just
    served inline."""
    payload = require_auth(request)
    drive = await _drive_for(request, payload)
    path = drive.index.normalize(request.query.get("path") or "")
    node = drive.resolve_file(path)
    if node["encrypted"]:
        return json_error(400, "فایل رمزنگاری‌شده در وب پشتیبانی نمی‌شود")
    refs = drive.message_refs(node)
    return await stream_file_response(
        request, refs, int(node["size"] or 0),
        node["mime"] or _guess_mime(node["name"]), node["name"],
        attachment=False)


async def h_send(request: web.Request) -> web.Response:
    payload = require_auth(request)
    require_csrf(request, payload)
    drive = await _drive_for(request, payload)
    body = await read_json(request)
    path = drive.index.normalize(body.get("path") or "")
    return web.json_response(await drive.send_to_owner(path))


# ------------------------------------------------------------- upload APIs
async def h_upload_init(request: web.Request) -> web.Response:
    payload = require_auth(request)
    require_csrf(request, payload)
    drive = await _drive_for(request, payload)
    body = await read_json(request)
    name = (body.get("name") or "").strip()
    size = int(body.get("size") or 0)
    if size < 0 or size > 4 * 1024 * 1024 * 1024:
        return json_error(400, "حجم فایل نامعتبر است")
    mime = (body.get("mime") or "").strip() or None
    dir_path = drive.index.normalize(body.get("dir") or "/")
    return web.json_response(await drive.upload_init(dir_path, name, size,
                                                     mime))


async def h_upload_part(request: web.Request) -> web.Response:
    payload = require_auth(request)
    require_csrf(request, payload)
    drive = await _drive_for(request, payload)
    sid = request.headers.get("X-TDW-Upload", "")
    try:
        idx = int(request.headers.get("X-TDW-Part", "-1"))
    except ValueError:
        return json_error(400, "X-TDW-Part invalid")
    last = request.headers.get("X-TDW-Last") == "1"
    # request.read() drains the whole body (content.read(n) may return
    # whatever is currently buffered, which breaks 8 MiB parts)
    data = await request.read()
    if len(data) > MAX_BODY or len(data) > PART_SIZE:
        return json_error(413, "part larger than negotiated part size")
    return web.json_response(await drive.upload_part(sid, idx, data, last))


async def h_upload_abort(request: web.Request) -> web.Response:
    payload = require_auth(request)
    require_csrf(request, payload)
    drive = await _drive_for(request, payload)
    body = await read_json(request)
    await drive.upload_abort(body.get("upload_id") or "")
    return web.json_response({"ok": True})


# ------------------------------------------------------------- share APIs
async def h_shares_list(request: web.Request) -> web.Response:
    payload = require_auth(request)
    owner = creds_key(payload["creds"])
    items = request.app["shares"].list_all(owner)
    for it in items:
        it["url"] = share_url(request, it["token"])
    return web.json_response({"shares": items})


def share_url(request: web.Request, token: str) -> str:
    scheme = "https" if request.app["auth"].is_secure(request) else \
        request.scheme
    host = request.headers.get("Host") or request.host
    return f"{scheme}://{host}/s/{token}"


async def h_shares_create(request: web.Request) -> web.Response:
    payload = require_auth(request)
    require_csrf(request, payload)
    drive = await _drive_for(request, payload)
    body = await read_json(request)
    path = drive.index.normalize(body.get("path") or "")
    node = drive.resolve_file(path)
    if node["encrypted"]:
        return json_error(400, "برای فایل رمزنگاری‌شده لینک ساخته نمی‌شود")
    refs = drive.message_refs(node)
    if not refs:
        return json_error(400, "فایل خالی است")
    owner = creds_key(payload["creds"])
    share_internal = request.app["shares"].create(path, node, refs, owner,
                                                  drive.channel_id)
    # return a copy WITHOUT the internal refs snapshot (create() returns
    # the stored dict — popping refs from it would break public downloads)
    share_out = {k: v for k, v in share_internal.items() if k != "refs"}
    share_out["url"] = share_url(request, share_internal["token"])
    return web.json_response({"ok": True, "share": share_out})


async def h_shares_revoke(request: web.Request) -> web.Response:
    payload = require_auth(request)
    require_csrf(request, payload)
    token = request.match_info["token"]
    owner = creds_key(payload["creds"])
    if not request.app["shares"].revoke(token, owner):
        return json_error(404, "لینک پیدا نشد")
    return web.json_response({"ok": True})


# ------------------------------------------------------------- public share
async def h_share_file(request: web.Request) -> web.Response:
    token = request.match_info["token"]
    shares: ShareStore = request.app["shares"]
    share = shares.get(token)
    if not share:
        return json_error(404, "لینک اشتراکی پیدا نشد (حذف شده؟)")
    if share.get("encrypted"):
        return json_error(400, "این فایل رمزنگاری‌شده است")
    owner = share.get("owner")
    users: UserStore = request.app["users"]
    creds = users.get(owner) if owner else users.find_by_channel(
        share.get("channel_id"))
    if not creds:
        return json_error(410, "این لینک دیگر معتبر نیست")
    registry: DriveRegistry = request.app["registry"]
    try:
        drive = await registry.get(creds)
    except Exception as exc:  # noqa: BLE001
        return json_error(503, f"درایو در دسترس نیست: {exc}")
    request.app["_stream_drive"] = drive
    refs = [{"part": r["p"], "message_id": r.get("mid"),
             "file_id": r["fid"], "size": r["s"]} for r in share["refs"]]
    attachment = request.match_info.get("mode") == "dl" or \
        request.path.endswith("/download") or \
        request.query.get("dl") in ("1", "true")
    resp = await stream_file_response(
        request, refs, int(share.get("size") or 0), share.get("mime"),
        share.get("name") or "file", attachment=attachment)
    if request.method == "GET":
        shares.bump_download(token)
    return resp


# ------------------------------------------------------------------ keeper
async def _drive_keeper(app: web.Application):
    """Keeps the most recent users' drives alive (public share links depend
    on a live drive) and reaps idle ones to stay within resource limits."""
    registry: DriveRegistry = app["registry"]
    users: UserStore = app["users"]
    fails: Dict[str, float] = {}
    while True:
        try:
            for k, creds in users.recent(MAX_AUTO_LOADED):
                if registry.has(k):
                    continue
                if time.time() - fails.get(k, 0) < 60:
                    continue
                try:
                    await registry.get(creds)
                    fails.pop(k, None)
                except TelegramAPIError as exc:
                    if exc.code == 401:
                        log.warning("stored credentials for %s are invalid; "
                                    "dropping from the auto-load list",
                                    k[:6])
                        fails[k] = time.time() + 10 * 3600
                    else:
                        fails[k] = time.time()
                except Exception:  # noqa: BLE001
                    fails[k] = time.time()
            await registry.reap(DRIVE_IDLE_TTL)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("keeper iteration failed")
        await asyncio.sleep(60)


# --------------------------------------------------------------------- app
def build_app() -> web.Application:
    setup_logging()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    key = load_or_create_key(DATA_DIR)

    app = web.Application(
        middlewares=[error_middleware, security_middleware],
        client_max_size=MAX_BODY)
    app["key"] = key
    app["auth"] = Auth(SessionCodec(key), DATA_DIR)
    app["shares"] = ShareStore(DATA_DIR)
    app["users"] = UserStore(DATA_DIR, key)
    app["registry"] = DriveRegistry(DATA_DIR)
    app["login_attempts"] = defaultdict(deque)
    app["_stream_drive"] = None

    # routes — static / public
    app.router.add_get("/", h_index)
    app.router.add_get("/healthz", h_healthz)
    app.router.add_get("/s/{token}", h_share_file)
    app.router.add_get("/s/{token}/download", h_share_file,
                       name="share-dl")
    app.router.add_static("/static/", STATIC_DIR, show_index=False)

    # auth
    app.router.add_post("/api/login", h_login)
    app.router.add_post("/api/logout", h_logout)
    app.router.add_get("/api/me", h_me)

    # drive
    app.router.add_get("/api/list", h_list)
    app.router.add_post("/api/mkdir", h_mkdir)
    app.router.add_post("/api/rename", h_rename)
    app.router.add_post("/api/move", h_move)
    app.router.add_post("/api/delete", h_delete)
    app.router.add_get("/api/download", h_download)
    app.router.add_get("/api/raw", h_raw)
    app.router.add_post("/api/send", h_send)

    # upload
    app.router.add_post("/api/upload/init", h_upload_init)
    app.router.add_post("/api/upload/part", h_upload_part)
    app.router.add_post("/api/upload/abort", h_upload_abort)

    # shares
    app.router.add_get("/api/shares", h_shares_list)
    app.router.add_post("/api/shares", h_shares_create)
    app.router.add_delete("/api/shares/{token}", h_shares_revoke)

    async def on_startup(app):
        app["keeper"] = asyncio.ensure_future(_drive_keeper(app))

    async def on_cleanup(app):
        task = app.get("keeper")
        if task:
            task.cancel()
        registry: DriveRegistry = app.get("registry")
        if registry:
            await registry.close_all()

    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app


def main() -> None:
    port = int(os.environ.get("PORT", "8080"))
    web.run_app(build_app(), host="0.0.0.0", port=port, print=None,
                access_log_format='%r %s %b "%{Referer}i"')


if __name__ == "__main__":
    main()
