"""Drive service for TeleDriveWeb.

Wraps the vendored TeleBotDrive core (Bot API client + SQLite index +
pinned-mirror sync) behind the operations the web panel needs:

* login-time bootstrap: pull the pinned index mirror (read-only — nothing
  is ever posted to the channel on connect)
* listing / mkdir / rename / move / delete
* chunked uploads that produce byte-identical ``.tbdpart`` messages so the
  desktop client stays compatible
* ranged streaming downloads (panel + public share links) that reassemble
  parts on the fly — heavy files are never buffered whole
"""

import asyncio
import hashlib
import logging
import secrets
import time
from pathlib import Path
from typing import AsyncIterator, Dict, List, Optional, Tuple

import aiohttp

from telebotdrive.bot.client import (TelegramClient, TelegramAPIError,
                                     FloodWait)
from telebotdrive.index.db import (IndexDB, IndexBaseError, NotFoundError,
                                   AlreadyExistsError, IsDirectoryError,
                                   NotDirectoryError, BadPathError)
from telebotdrive.storage.mirror import IndexMirror, MirrorError
from telebotdrive.utils.crypto import CryptoBox

log = logging.getLogger("teledriveweb.drive")

# One channel message per part. 8 MiB keeps every part comfortably under
# the 20 MB Bot API download cap and under typical reverse-proxy body
# limits, while matching the TeleBotDrive .tbdpart format.
PART_SIZE = 8 * 1024 * 1024
MIRROR_TTL = 30.0                 # seconds a pulled index is trusted
UPLOAD_SESSION_TTL = 2 * 3600     # abandoned uploads are rolled back
MAX_UPLOAD_SESSIONS = 4
FILE_PATH_TTL = 45 * 60           # Telegram file_path validity ~1h


class DriveError(Exception):
    """Error carrying an HTTP status for the API layer."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class UploadSession:
    def __init__(self, vpath: str, name: str, size: int, mime: Optional[str]):
        self.vpath = vpath
        self.name = name
        self.size = size
        self.mime = mime
        self.created = time.time()
        self.lock = asyncio.Lock()
        self.sha = hashlib.sha256()
        self.buffer = bytearray()
        self.refs: List[dict] = []       # {part, message_id, file_id, size}
        self.next_part = 0               # next expected part index
        self.part_idx = 0                # next part to SEND to Telegram
        self.received = 0
        self.last_part_size = -1         # for idempotent part retries


class DriveService:
    """One live drive = one bot token bound to one storage channel."""

    def __init__(self, data_dir: Path, token: str, channel_id: int,
                 owner_id: Optional[int], db_name: str = "index"):
        self.data_dir = Path(data_dir)
        self.token = token
        self.channel_id = int(channel_id)
        self.owner_id = int(owner_id) if owner_id else None
        self.db_name = db_name  # per-user index file (multi-user registry)
        self.client = TelegramClient(token)
        self.bot_username: Optional[str] = None
        self.channel_title: Optional[str] = None
        self.index: Optional[IndexDB] = None
        self.mirror: Optional[IndexMirror] = None
        self.last_pull = 0.0
        self._pull_lock = asyncio.Lock()
        self._uploads: Dict[str, UploadSession] = {}
        self._file_paths: Dict[str, Tuple[str, float]] = {}
        self._cleaner: Optional[asyncio.Task] = None
        self.closed = False

    @property
    def busy(self) -> bool:
        """True while uploads are in flight (blocks idle reaping)."""
        return bool(self._uploads)

    # ------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        """Verify credentials and pull the pinned index (read-only)."""
        me = await self.client.get_me()
        self.bot_username = me.get("username")
        chat = await self.client.get_chat(self.channel_id)
        self.channel_title = chat.get("title") or str(self.channel_id)

        db_path = self.data_dir / f"{self.db_name}.db"
        for suffix in ("", "-wal", "-shm"):
            stale = Path(str(db_path) + suffix)
            if stale.exists():
                stale.unlink()
        self.index = IndexDB(db_path, self.channel_id)

        mirror = IndexMirror(self.client, self.index, self.channel_id,
                             debounce_s=3.0)
        try:
            count = await mirror.restore(backup=False)
            log.info("index restored from pinned mirror: %d file(s)", count)
        except MirrorError as exc:
            log.info("no usable pinned mirror (%s) — empty index", exc)
            # nothing was restored; keep the pin untouched until the first
            # real change (no channel writes happen on login)
        self.mirror = mirror
        mirror.start()
        self._sync_pushed_version()
        self.last_pull = time.time()
        self._cleaner = asyncio.ensure_future(self._cleanup_loop())

    def _sync_pushed_version(self) -> None:
        """After a restore the local index_version is dump+1; treat the
        pulled state as already-pushed so refresh() never re-uploads an
        identical mirror on its own."""
        if self.mirror is not None and self.index is not None:
            self.mirror._pushed_version = self.index.index_version

    async def close(self) -> None:
        self.closed = True
        if self._cleaner:
            self._cleaner.cancel()
            try:
                await self._cleaner
            except (asyncio.CancelledError, Exception):
                pass
            self._cleaner = None
        for sid in list(self._uploads):
            try:
                await self.upload_abort(sid)
            except Exception:  # noqa: BLE001
                pass
        if self.mirror:
            await self.mirror.close()
            self.mirror = None
        if self.index:
            try:
                self.index.close()
            except Exception:  # noqa: BLE001
                pass
            self.index = None
        await self.client.close()

    async def _cleanup_loop(self) -> None:
        while not self.closed:
            await asyncio.sleep(300)
            now = time.time()
            for sid, sess in list(self._uploads.items()):
                if now - sess.created > UPLOAD_SESSION_TTL:
                    log.info("rolling back abandoned upload %s (%s)",
                             sid[:6], sess.vpath)
                    try:
                        await self.upload_abort(sid)
                    except Exception:  # noqa: BLE001
                        del self._uploads[sid]

    # --------------------------------------------------------------- mirror
    async def refresh(self, force: bool = False) -> None:
        """Pull the pinned mirror; push any pending local changes first so
        we never restore stale data over newer local edits."""
        async with self._pull_lock:
            if self.closed or self.index is None or self.mirror is None:
                return
            if not force and time.time() - self.last_pull < MIRROR_TTL:
                return
            try:
                if self.mirror._pushed_version != self.index.index_version:
                    await self.mirror.push()          # flush pending edits
                data = await self.mirror.pull()
                if data:
                    self.index.restore(data, backup=False)
                    self._sync_pushed_version()
                self.last_pull = time.time()
            except MirrorError as exc:
                log.warning("mirror refresh failed: %s", exc)
                self.last_pull = time.time()

    def _dirty(self) -> None:
        if self.mirror:
            self.mirror.mark_dirty()

    # --------------------------------------------------------------- listing
    def list_dir(self, path: str) -> dict:
        assert self.index is not None
        node = self.index.resolve_or_fail(path)
        if not node["is_dir"]:
            raise NotDirectoryError(f"not a directory: {path}")
        entries = []
        for r in self.index.list_dir(path):
            entries.append({
                "name": r["name"],
                "is_dir": bool(r["is_dir"]),
                "size": int(r["size"] or 0),
                "mime": r["mime"],
                "modified": r["modified_at"],
                "chunked": bool(r["chunked"]),
                "part_count": int(r["part_count"] or 0),
                "encrypted": bool(r["encrypted"]),
            })
        return {"path": self.index.normalize(path), "entries": entries,
                "index_version": self.index.index_version}

    def resolve_file(self, path: str):
        node = self.index.resolve_or_fail(path)
        if node["is_dir"]:
            raise IsDirectoryError(f"{path} is a directory")
        return node

    def message_refs(self, node) -> List[dict]:
        return self.index.message_refs(node)

    def stats(self) -> dict:
        st = self.index.stats()
        return {"files": st.get("files", 0), "directories": st.get("directories", 0),
                "total_bytes": st.get("total_bytes", 0),
                "index_version": st.get("index_version")}

    # -------------------------------------------------------------- mutations
    async def mkdir(self, path: str) -> str:
        node = self.index.mkdir(path, parents=True)
        self._dirty()
        return self.index.normalize(path)

    async def rename(self, path: str, new_name: str) -> str:
        parts = [p for p in path.strip("/").split("/") if p]
        if not parts:
            raise BadPathError("cannot rename the root")
        dst = "/" + "/".join(parts[:-1] + [new_name.strip("/")])
        dst = IndexDB.normalize(dst)
        existing = self.index.resolve(dst)
        if existing is not None:
            raise AlreadyExistsError(f"target already exists: {dst}")
        node = self.index.move(path, dst)
        self._dirty()
        return self.index.normalize(path.rstrip("/").rsplit("/", 1)[0]
                                    + "/" + node["name"])

    async def move(self, src: str, dst_dir: str) -> str:
        name = src.rstrip("/").rsplit("/", 1)[-1]
        target = IndexDB.normalize((dst_dir or "/").rstrip("/") + "/" + name)
        if target == IndexDB.normalize(src):
            raise AlreadyExistsError("source and target are the same")
        existing = self.index.resolve(target)
        if existing is not None:
            raise AlreadyExistsError(f"target already exists: {target}")
        self.index.move(src, target)
        self._dirty()
        return target

    async def delete(self, path: str) -> List[dict]:
        """Delete a file or directory subtree. Returns the removed files'
        full paths so share links can be cleaned up."""
        prefix = self.index.normalize(path)
        if prefix == "/":
            raise BadPathError("cannot delete the root directory")
        node = self.index.resolve(prefix)
        if node is None:
            raise NotFoundError(f"not found: {prefix}")
        # collect victims (id -> full path) BEFORE the db delete removes
        # them; index.delete() returns rows keyed by node id. Works for
        # single files AND directory subtrees.
        victims: List[tuple] = []

        def collect_dir(p: str) -> None:
            for r in self.index.list_dir(p):
                cp = p.rstrip("/") + "/" + r["name"]
                if r["is_dir"]:
                    collect_dir(cp)
                else:
                    victims.append((r["id"], cp))

        if node["is_dir"]:
            collect_dir(prefix)
        else:
            victims.append((node["id"], prefix))
        removed = self.index.delete(prefix)
        by_id = {r["id"]: r for r in removed}
        out: List[dict] = []
        for node_id, cp in victims:
            f = by_id.get(node_id)
            if not f:
                continue
            mids, seen = [], set()
            for ref in f.get("_chunks") or []:
                mid = ref.get("message_id")
                if mid and mid not in seen:
                    seen.add(mid)
                    mids.append(mid)
            if f.get("message_id") and f["message_id"] not in seen:
                mids.append(f["message_id"])
            for mid in mids:
                try:
                    await self.client.delete_message(self.channel_id, mid)
                except Exception:  # noqa: BLE001
                    pass
            out.append({"path": cp, "name": f["name"]})
        self._dirty()
        return out

    # ---------------------------------------------------------------- upload
    async def upload_init(self, dir_path: str, name: str, size: int,
                          mime: Optional[str]) -> dict:
        assert self.index is not None
        name = (name or "").strip()
        if not name:
            raise BadPathError("empty file name")
        vpath = IndexDB.normalize(
            (dir_path or "/").rstrip("/") + "/" + name)
        existing = self.index.resolve(vpath)
        if existing is not None and existing["is_dir"]:
            raise IsDirectoryError(f"directory exists at {vpath}")
        now = time.time()
        expired = [sid for sid, s in self._uploads.items()
                   if now - s.created > UPLOAD_SESSION_TTL]
        for sid in expired:
            self._uploads.pop(sid, None)
        if len(self._uploads) >= MAX_UPLOAD_SESSIONS:
            raise DriveError("تعداد آپلودهای همزمان به حداکثر رسیده است", 429)
        sid = secrets.token_urlsafe(16)
        self._uploads[sid] = UploadSession(vpath, name, int(size), mime)
        return {"upload_id": sid, "part_size": PART_SIZE,
                "path": vpath, "chunked": size > PART_SIZE,
                "overwrite": existing is not None}

    async def upload_part(self, sid: str, idx: int, data: bytes,
                          last: bool) -> dict:
        sess = self._uploads.get(sid)
        if sess is None:
            raise DriveError("upload session not found (expired?)", 404)
        async with sess.lock:
            if idx == sess.next_part - 1 and idx >= 0:
                # idempotent retry of the previous part (ambiguous network
                # failure on the client) — acknowledge without re-sending
                if len(data) == sess.last_part_size or sess.size == 0:
                    return {"ok": True, "retry_ok": True,
                            "received": sess.received}
                raise DriveError("part size mismatch on retry", 409)
            if idx != sess.next_part:
                raise DriveError(
                    f"part out of order: expected {sess.next_part}, "
                    f"got {idx}", 409)
            sess.sha.update(data)
            sess.buffer.extend(data)
            sess.received += len(data)
            sess.next_part += 1
            sess.last_part_size = len(data)
            sent = 0
            try:
                while len(sess.buffer) >= PART_SIZE:
                    chunk = bytes(sess.buffer[:PART_SIZE])
                    del sess.buffer[:PART_SIZE]
                    ref = await self._send_part(sess.vpath, sess.name,
                                                sess.part_idx, chunk)
                    sess.refs.append(ref)
                    sess.part_idx += 1
                    sent += 1
                if last:
                    if sess.received != sess.size:
                        raise DriveError(
                            f"size mismatch: expected {sess.size}, "
                            f"got {sess.received}", 400)
                    if sess.buffer:
                        chunk = bytes(sess.buffer)
                        sess.buffer.clear()
                        ref = await self._send_part(sess.vpath, sess.name,
                                                    sess.part_idx, chunk)
                        sess.refs.append(ref)
                        sess.part_idx += 1
                    await self._commit_upload(sess)
                    return {"ok": True, "committed": True, "path": sess.vpath,
                            "size": sess.size,
                            "sha256": sess.sha.hexdigest(),
                            "parts": len(sess.refs)}
            except Exception:
                if last:
                    # failed final part: roll the whole upload back
                    await self._rollback(sess)
                    self._uploads.pop(sid, None)
                raise
            return {"ok": True, "sent": sent, "received": sess.received}

    async def _rollback(self, sess: UploadSession) -> None:
        for ref in sess.refs:
            try:
                await self.client.delete_message(self.channel_id,
                                                 ref["message_id"])
            except Exception:  # noqa: BLE001
                pass
        sess.refs.clear()

    async def _commit_upload(self, sess: UploadSession) -> None:
        sha_hex = sess.sha.hexdigest()
        refs = sess.refs
        # replacing an existing file: remember its channel messages so the
        # old copies don't linger in the channel after the new upload lands
        old_mids, seen = [], set()
        existing = self.index.resolve(sess.vpath)
        if existing is not None and not existing["is_dir"]:
            for ref in self.index.message_refs(existing):
                mid = ref.get("message_id")
                if mid and mid not in seen:
                    seen.add(mid)
                    old_mids.append(mid)
        if not refs:
            node = self.index.create_file(sess.vpath, size=0,
                                          mime=sess.mime, parents=True)
            self.index.set_file_meta(node["id"], sha256=sha_hex)
        else:
            node = self.index.create_file(
                sess.vpath, size=sess.size, mime=sess.mime, parents=True,
                message_id=refs[0]["message_id"],
                file_id=refs[0]["file_id"])
            if len(refs) == 1:
                self.index.set_file_meta(node["id"], sha256=sha_hex)
            else:
                for ref in refs:
                    self.index.add_chunk(node["id"], ref["part"],
                                         ref["message_id"], ref["file_id"],
                                         ref["size"])
                self.index.finalize_file(node["id"], sess.size, len(refs),
                                         PART_SIZE, sha_hex, False)
        # the new upload is committed — remove the replaced file's messages
        for mid in old_mids:
            try:
                await self.client.delete_message(self.channel_id, mid)
            except Exception:  # noqa: BLE001
                pass
        self._dirty()
        log.info("uploaded %s (%d bytes, %d part(s)) via web",
                 sess.vpath, sess.size, len(refs))

    async def _send_part(self, vpath: str, name: str, part_idx: int,
                         chunk: bytes) -> dict:
        """Send one chunk as a channel document (TeleBotDrive format)."""
        if part_idx == 0:
            stored_name = name
        else:
            stored_name = f"{name}.tbdpart{part_idx:04d}"
        meta = {"tbd": 1, "path": vpath, "part": part_idx,
                "size": len(chunk), "enc": 0}
        caption = TelegramClient.caption_json(meta)
        blob = memoryview(chunk)

        async def _iter():
            yield blob

        for attempt in range(4):
            try:
                msg = await self.client.send_document(
                    self.channel_id, _iter(), stored_name, caption)
                break
            except FloodWait as fw:
                log.warning("flood wait %ds on part %d", fw.retry_after,
                            part_idx)
                await asyncio.sleep(min(fw.retry_after, 60) + 1)
            except TelegramAPIError as exc:
                transient = exc.code == 0 or exc.code >= 500
                if transient and attempt < 3:
                    await asyncio.sleep(min(2 ** attempt, 5))
                    continue
                raise DriveError(f"upload of part {part_idx} failed: "
                                 f"{exc}", 502) from exc
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                if attempt < 3:
                    await asyncio.sleep(min(2 ** attempt, 5))
                    continue
                raise DriveError(f"upload of part {part_idx} failed: "
                                 f"{exc}", 502) from exc
        else:
            raise DriveError(f"upload of part {part_idx} failed after "
                             "retries", 502)
        doc = msg.get("document") or {}
        file_id = doc.get("file_id")
        message_id = msg.get("message_id")
        if not file_id or message_id is None:
            raise DriveError("sendDocument returned no document", 502)
        return {"part": part_idx, "message_id": message_id,
                "file_id": file_id, "size": len(chunk)}

    async def upload_abort(self, sid: str) -> None:
        sess = self._uploads.pop(sid, None)
        if sess is None:
            return
        async with sess.lock:
            await self._rollback(sess)

    # -------------------------------------------------------------- download
    async def _get_file_url(self, file_id: str) -> str:
        cached = self._file_paths.get(file_id)
        now = time.time()
        if not cached or cached[1] <= now:
            info = await self.client.get_file(file_id)
            fpath = info.get("file_path")
            if not fpath:
                raise DriveError("getFile returned no file_path", 502)
            self._file_paths[file_id] = (fpath, now + FILE_PATH_TTL)
            if len(self._file_paths) > 512:
                for k in [k for k, (_, exp) in self._file_paths.items()
                          if exp <= now][:256]:
                    self._file_paths.pop(k, None)
            cached = self._file_paths[file_id]
        return f"{self.client.download_base}/{cached[0]}"

    async def iter_range(self, refs: List[dict], start: int,
                         end: int) -> AsyncIterator[bytes]:
        """Stream bytes [start..end] (inclusive) by reassembling parts.

        Only the parts overlapping the range are fetched; each part is
        piped through without buffering the whole part or file.
        """
        pos = 0
        for ref in refs:
            psize = int(ref.get("size") or 0)
            p_start, p_end = pos, pos + psize - 1
            pos += psize
            if p_end < start:
                continue
            if p_start > end:
                break
            fid = ref.get("file_id")
            if not fid:
                raise DriveError("a stored part is missing its file_id "
                                 "(deleted from the channel?)", 410)
            skip = max(start, p_start) - p_start
            want = min(end, p_end) - max(start, p_start) + 1
            if want <= 0:
                continue
            url = await self._get_file_url(fid)
            sess = await self.client.session()
            try:
                resp = await sess.get(url, proxy=self.client.proxy)
            except Exception as exc:  # noqa: BLE001
                raise DriveError(f"download failed: {exc}", 502) from exc
            if resp.status != 200:
                resp.release()
                raise DriveError(
                    f"download failed for a part (HTTP {resp.status}). "
                    "Parts larger than 20 MB cannot be fetched via the "
                    "standard Bot API.", 502)
            try:
                remaining_skip = skip
                remaining = want
                async for chunk in resp.content.iter_chunked(1024 * 1024):
                    if remaining_skip:
                        if len(chunk) <= remaining_skip:
                            remaining_skip -= len(chunk)
                            continue
                        chunk = chunk[remaining_skip:]
                        remaining_skip = 0
                    if len(chunk) > remaining:
                        chunk = chunk[:remaining]
                    remaining -= len(chunk)
                    if chunk:
                        yield chunk
                    if remaining <= 0:
                        break
            finally:
                resp.release()

    async def iter_whole(self, refs: List[dict]) -> AsyncIterator[bytes]:
        pos = 0
        total = sum(int(r.get("size") or 0) for r in refs)
        if total == 0:
            return
        async for blob in self.iter_range(refs, 0, total - 1):
            yield blob

    # ------------------------------------------------------------ send to me
    async def send_to_owner(self, path: str) -> dict:
        if not self.owner_id:
            raise DriveError("owner id is not configured", 400)
        node = self.resolve_file(path)
        refs = self.index.message_refs(node)
        if not refs:
            raise DriveError("فایل خالی است و چیزی برای ارسال ندارد", 400)
        if node["chunked"]:
            raise DriveError(
                "این فایل چندبخشی است؛ برای دریافت آن از دکمه دانلود یا "
                "لینک اشتراکی استفاده کنید", 400)
        await self.client.send_document_by_id(
            self.owner_id, refs[0]["file_id"], node["name"])
        return {"sent": True}
