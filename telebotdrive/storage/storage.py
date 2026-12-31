"""Chunked file storage on top of Telegram Bot API messages.

Files are stored as documents in the bound private channel:

* a file that fits into one chunk  -> a single document message
* a bigger file                    -> ``name.tbdpart0000 .. name.tbdpartNNNN``
  messages, one per chunk (default part size 16 MiB so every part stays
  under the 20 MB Bot API download cap on public servers)

Each upload's caption carries compact JSON metadata (virtual path, part
number, size, sha256) so the channel remains human-inspectable and the
index can be rebuilt. Optional AES-256-GCM encryption wraps every part.
"""

import asyncio
import hashlib
import logging
from typing import AsyncIterator, Optional

import aiohttp

from ..bot.client import TelegramClient, TelegramAPIError, FloodWait
from ..index.db import IndexDB, NotFoundError, IsDirectoryError
from ..utils.crypto import CryptoBox

__all__ = ["TelegramStorage", "StorageError"]

log = logging.getLogger("telebotdrive.storage")

PART_SUFFIX = ".tbdpart"
ENC_SUFFIX = ".tbdenc"


class StorageError(Exception):
    pass


async def _aiter_bytes(data, chunk: int = 1024 * 1024) -> AsyncIterator[bytes]:
    """Normalize ``data`` (bytes / bytearray / async iterator / sync
    iterator / awaitable of bytes) into an async iterator of <= chunk bytes."""
    if isinstance(data, (bytes, bytearray, memoryview)):
        view = memoryview(data)
        for i in range(0, len(view), chunk):
            yield bytes(view[i:i + chunk])
        return
    if hasattr(data, "__await__"):
        data = await data
    if isinstance(data, (bytes, bytearray, memoryview)):
        view = memoryview(data)
        for i in range(0, len(view), chunk):
            yield bytes(view[i:i + chunk])
        return
    if hasattr(data, "__aiter__"):
        async for piece in data:
            while piece:
                yield piece[:chunk]
                piece = piece[chunk:]
        return
    for piece in data:
        while piece:
            yield piece[:chunk]
            piece = piece[chunk:]


async def _iter_one(data: bytes) -> AsyncIterator[bytes]:
    yield data


class TelegramStorage:
    def __init__(self, client: TelegramClient, index: IndexDB,
                 chat_id: Optional[int], chunk_size: int,
                 crypto: Optional[CryptoBox] = None):
        self.client = client
        self.index = index
        self.chat_id = chat_id
        self.chunk_size = max(64 * 1024, int(chunk_size))
        self.crypto = crypto or CryptoBox("")

    # -------------------------------------------------------------- upload
    async def upload(self, vpath: str, data, size: int = None,
                     mime: str = None, parents: bool = False):
        """Store ``data`` at virtual path ``vpath``. Returns the node row.

        ``data`` may be bytes or an (a)sync iterator of bytes. Larger files
        are split into <part_size> parts, uploaded part by part, then
        registered in the index.
        """
        if not self.chat_id:
            raise StorageError("no channel bound yet (use /bind first)")
        vpath = self.index.normalize(vpath)
        name = vpath.rstrip("/").rsplit("/", 1)[-1]
        if not name:
            raise StorageError("cannot upload to /")

        # fail fast on conflicts
        existing = self.index.resolve(vpath)
        if existing is not None and existing["is_dir"]:
            raise IsDirectoryError(f"directory exists at {vpath}")
        old_message_ids = []
        if existing is not None and not existing["is_dir"]:
            # the file is being replaced: remember its channel messages so
            # they can be removed after the new upload succeeds
            old_message_ids = [r["message_id"]
                               for r in self.index.message_refs(existing)
                               if r.get("message_id")]

        sha = hashlib.sha256()
        total = 0
        refs = []          # (part, message_id, file_id, part_size)
        buffer = bytearray()
        part_idx = 0
        failed_msgs = []   # for best-effort rollback

        try:
            async for piece in _aiter_bytes(data, 1024 * 1024):
                sha.update(piece)
                buffer.extend(piece)
                total += len(piece)
                while len(buffer) >= self.chunk_size:
                    chunk = bytes(buffer[:self.chunk_size])
                    del buffer[:self.chunk_size]
                    ref = await self._send_part(vpath, name, part_idx, chunk)
                    refs.append(ref)
                    failed_msgs.append(ref[1])
                    part_idx += 1
            if buffer:
                chunk = bytes(buffer)
                ref = await self._send_part(vpath, name, part_idx, chunk)
                refs.append(ref)
                failed_msgs.append(ref[1])
                part_idx += 1
            if total == 0:
                # zero-byte file: metadata-only index node, nothing is sent
                # to Telegram (the Bot API rejects empty documents). GET /
                # PUT of empty files works purely through the index.
                refs = []
        except Exception:
            for msg_id in failed_msgs:
                try:
                    await self.client.delete_message(self.chat_id, msg_id)
                except Exception:
                    pass
            raise

        encrypted = self.crypto.enabled
        node = self.index.create_file(
            vpath, size=total, mime=mime, parents=parents,
            message_id=(refs[0][1] if refs else None),
            file_id=(refs[0][2] if refs else None))
        try:
            if not refs:
                pass  # empty file: nothing else to record
            elif len(refs) == 1:
                # single-part file: keep original filename, one message
                self.index.set_file_meta(node["id"], sha256=sha.hexdigest())
                if encrypted:
                    # stored as a (single) chunk so part-indexed decryption
                    # and message_refs stay consistent
                    self.index.add_chunk(node["id"], 0, refs[0][1],
                                         refs[0][2], refs[0][3])
                    self.index.finalize_file(node["id"], total, 1,
                                             refs[0][3], sha.hexdigest(),
                                             encrypted=True)
            else:
                for part, mid, fid, psize in refs:
                    self.index.add_chunk(node["id"], part, mid, fid, psize)
                self.index.finalize_file(node["id"], total, len(refs),
                                         self.chunk_size, sha.hexdigest(),
                                         encrypted=encrypted)
        except Exception:
            for msg_id in failed_msgs:
                try:
                    await self.client.delete_message(self.chat_id, msg_id)
                except Exception:
                    pass
            raise
        # the upload succeeded — clean up the replaced file's old messages
        for mid in old_message_ids:
            try:
                await self.client.delete_message(self.chat_id, mid)
            except Exception:
                pass
        log.info("uploaded %s (%d bytes, %d part(s)%s)", vpath, total,
                 len(refs), ", encrypted" if encrypted else "")
        return self.index.resolve(vpath)

    async def append(self, vpath: str, data, start_offset: int):
        """Append content at ``start_offset`` (used for WebDAV
        Content-Range PUTs from the Windows redirector).

        ``start_offset == 0`` is a fresh upload (replace). Any other offset
        must match the current file size (sequential append): since
        Telegram messages are immutable, the existing content is streamed
        back through a full re-upload.
        """
        vpath = self.index.normalize(vpath)
        if start_offset == 0:
            return await self.upload(vpath, data)
        existing = self.index.resolve(vpath)
        if existing is None or existing["is_dir"]:
            raise StorageError(
                f"cannot write at offset {start_offset}: {vpath} does not "
                "exist yet")
        if start_offset != existing["size"]:
            raise StorageError(
                f"non-sequential write rejected: offset {start_offset} != "
                f"file size {existing['size']} for {vpath}")

        async def combined():
            async for chunk in self.download_stream_by_node(existing):
                yield chunk
            async for chunk in _aiter_bytes(data, 1024 * 1024):
                yield chunk

        return await self.upload(vpath, combined())

    async def _send_part(self, vpath: str, name: str, part_idx: int,
                         chunk: bytes):
        encrypted_blob = self.crypto.encrypt(chunk, part_idx)
        encrypted = self.crypto.enabled
        if len(encrypted_blob) > self.chunk_size and not encrypted:
            # plain parts must respect the configured part size exactly
            raise StorageError(
                f"chunk of {len(encrypted_blob)} bytes exceeds configured "
                "part size; lower TELEBOTDRIVE_CHUNK_SIZE")
        if encrypted:
            stored_name = f"{name}{ENC_SUFFIX}"
        elif part_idx == 0:
            stored_name = name
        else:
            stored_name = f"{name}{PART_SUFFIX}{part_idx:04d}"
        meta = {
            "tbd": 1, "path": vpath, "part": part_idx, "size": len(chunk),
            "enc": 1 if encrypted else 0,
        }
        caption = self.client.caption_json(meta)
        for attempt in range(4):
            try:
                msg = await self.client.send_document(
                    self.chat_id, _iter_one(encrypted_blob), stored_name,
                    caption)
                break
            except FloodWait as fw:
                log.warning("flood wait %ds while uploading part %d",
                            fw.retry_after, part_idx)
                await asyncio.sleep(min(fw.retry_after, 60) + 1)
            except TelegramAPIError as exc:
                # transient: network errors arrive as code 0, server-side
                # hiccups as 5xx; 4xx (bad request, ...) is fatal
                transient = exc.code == 0 or exc.code >= 500
                if transient and attempt < 3:
                    wait = min(2 ** attempt, 5)
                    log.warning("transient error %s on part %d, retry %d in "
                                "%ds", exc, part_idx, attempt + 1, wait)
                    await asyncio.sleep(wait)
                    continue
                raise StorageError(f"upload of part {part_idx} failed: "
                                   f"{exc}") from exc
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                if attempt < 3:
                    wait = min(2 ** attempt, 5)
                    log.warning("network error %s on part %d, retry %d in "
                                "%ds", exc, part_idx, attempt + 1, wait)
                    await asyncio.sleep(wait)
                    continue
                raise StorageError(f"upload of part {part_idx} failed: "
                                   f"{exc}") from exc
        else:
            raise StorageError(f"upload of part {part_idx} failed "
                               "after retries")
        doc = msg.get("document") or {}
        file_id = doc.get("file_id")
        message_id = msg.get("message_id")
        if not file_id or message_id is None:
            raise StorageError("sendDocument returned no document")
        return part_idx, message_id, file_id, len(chunk)

    # ------------------------------------------------------------- download
    async def download_stream(self, vpath: str) -> AsyncIterator[bytes]:
        """Stream file content (reassembling parts, decrypting as needed)."""
        node = self.index.resolve_or_fail(vpath)
        if node["is_dir"]:
            raise IsDirectoryError(f"{vpath} is a directory")
        async for blob in self._iter_node(node, vpath):
            yield blob

    async def download_stream_by_node(self, node) -> AsyncIterator[bytes]:
        async for blob in self._iter_node(node, node["name"] or "/"):
            yield blob

    async def download_range_by_node(self, node, start: int,
                                     end: int) -> AsyncIterator[bytes]:
        """Stream only bytes ``start..end`` (inclusive) of a file node.

        Used by WebDAV HTTP Range requests (rclone needs them to read large
        files). Only parts that overlap the range are fetched; the bytes
        before the range inside the first part are skipped. Encrypted parts
        are decrypted whole and then sliced.
        """
        refs = self.index.message_refs(node)
        if not refs:
            if node["size"] == 0 and not node["chunked"]:
                return
            raise StorageError(
                f"{node['name'] or '/'} has no stored messages (part deleted "
                "from the channel?)")
        encrypted_flag = bool(node["encrypted"])
        pos = 0
        for ref in refs:
            psize = ref["size"] or 0
            p_start = pos
            p_end = pos + psize - 1
            pos += psize
            if p_end < start:
                continue
            if p_start > end:
                break
            lo = max(start, p_start) - p_start
            hi = min(end, p_end) - p_start
            async for piece in self._iter_part_range(
                    ref, encrypted_flag, lo, hi - lo + 1):
                yield piece

    async def _iter_part_range(self, ref, encrypted_flag: bool,
                               skip: int, want: int):
        fid = ref["file_id"]
        part_idx = ref["part"]
        if not fid:
            raise StorageError(
                "missing file_id for a stored part (was it deleted from "
                "the channel?)")
        if want <= 0:
            return
        if not encrypted_flag and not self.crypto.enabled:
            stream = self.client.download_file(fid)
            remaining_skip = skip
            remaining = want
            try:
                async for chunk in stream:
                    if remaining_skip:
                        if len(chunk) <= remaining_skip:
                            remaining_skip -= len(chunk)
                            continue
                        chunk = chunk[remaining_skip:]
                        remaining_skip = 0
                    if len(chunk) > remaining:
                        chunk = chunk[:remaining]
                    remaining -= len(chunk)
                    yield chunk
                    if remaining <= 0:
                        break
            finally:
                await stream.aclose()
            return
        buf = bytearray()
        async for chunk in self.client.download_file(fid):
            buf.extend(chunk)
        blob = bytes(buf)
        if CryptoBox.is_encrypted(blob) or self.crypto.enabled:
            blob = self.crypto.decrypt(blob, part_idx)
        piece = blob[skip:skip + want]
        if piece:
            yield piece

    async def _iter_node(self, node, label: str):
        refs = self.index.message_refs(node)
        if not refs:
            if node["size"] == 0 and not node["chunked"]:
                return  # empty file stored as a metadata-only node
            raise StorageError(
                f"{label} has no stored messages (part deleted from the "
                "channel?)")
        async for blob in self._iter_refs(refs, node["encrypted"]):
            yield blob

    async def _iter_refs(self, refs, encrypted_flag: bool):
        for ref in refs:
            fid = ref["file_id"]
            part_idx = ref["part"]
            if not fid:
                raise StorageError(
                    "missing file_id for a stored part (was it deleted from "
                    "the channel?)")
            if not encrypted_flag and not self.crypto.enabled:
                async for chunk in self.client.download_file(fid):
                    yield chunk
                continue
            # encrypted (or key now configured): buffer part, decrypt
            buf = bytearray()
            async for chunk in self.client.download_file(fid):
                buf.extend(chunk)
            if CryptoBox.is_encrypted(bytes(buf)) or self.crypto.enabled:
                try:
                    yield self.crypto.decrypt(bytes(buf), part_idx)
                except ValueError:
                    raise
            else:
                async for piece in _aiter_bytes(bytes(buf)):
                    yield piece

    # ------------------------------------------------------------ operations
    async def delete_path(self, vpath: str) -> int:
        """Delete file(s) at vpath from the index and best-effort from the
        channel. Returns number of files removed."""
        if not self.chat_id:
            raise StorageError("no channel bound yet")
        removed = self.index.delete(vpath)
        for f in removed:
            # collect the message ids of all parts + the main message;
            # for single-part files the chunk 0 and the main message share
            # the same id, so de-duplicate
            mids, seen = [], set()
            for ref in list(f.get("_chunks") or []):
                mid = ref.get("message_id")
                if mid and mid not in seen:
                    seen.add(mid)
                    mids.append(mid)
            if f.get("message_id") and f["message_id"] not in seen:
                mids.append(f["message_id"])
            # the index rows are already gone - deleting the channel
            # messages is best-effort: an old message or a temporary API
            # error must never turn a successful DELETE into a 500
            for mid in mids:
                try:
                    await self.client.delete_message(self.chat_id, mid)
                except Exception as exc:  # noqa: BLE001
                    log.debug("deleteMessage %s failed (ignored): %s",
                              mid, exc)
        return len(removed)

    async def copy_path(self, src: str, dst: str):
        """Copy file/dir: new channel messages via file_id re-send (fast,
        no download), then index-level clone."""
        node = self.index.resolve_or_fail(src)
        if node["is_dir"]:
            new = self.index.copy(src, dst)
            await self._copy_dir_contents(src, dst)
            return self.index.resolve(dst)
        return await self._copy_file(node, dst)

    async def _copy_file(self, node, dst: str):
        refs = self.index.message_refs(node)
        if not self.chat_id:
            raise StorageError("no channel bound yet")
        dst = self.index.normalize(dst)
        name = dst.rstrip("/").rsplit("/", 1)[-1]
        if not refs:
            # zero-byte file: metadata-only copy, nothing to re-send
            created = self.index.create_file(dst, size=0, mime=node["mime"])
            self.index.set_file_meta(created["id"], sha256=node["sha256"])
            return self.index.resolve(dst)
        new_refs = []
        for ref in refs:
            if len(refs) == 1:
                stored_name = name
            else:
                stored_name = f"{name}{PART_SUFFIX}{ref['part']:04d}"
            msg = await self.client.send_document_by_id(
                self.chat_id, ref["file_id"], stored_name)
            doc = msg.get("document") or {}
            new_refs.append({"part": ref["part"],
                             "message_id": msg.get("message_id"),
                             "file_id": doc.get("file_id") or ref["file_id"],
                             "size": ref["size"]})
        created = self.index.create_file(dst, size=node["size"],
                                         mime=node["mime"])
        if len(new_refs) == 1:
            self.index.set_file_meta(created["id"],
                                     message_id=new_refs[0]["message_id"],
                                     file_id=new_refs[0]["file_id"],
                                     sha256=node["sha256"])
            if node["chunked"] or node["encrypted"]:
                self.index.add_chunk(created["id"], 0,
                                     new_refs[0]["message_id"],
                                     new_refs[0]["file_id"],
                                     new_refs[0]["size"])
                self.index.finalize_file(created["id"], node["size"], 1,
                                         node["part_size"] or node["size"],
                                         node["sha256"],
                                         bool(node["encrypted"]))
        else:
            for ref in new_refs:
                self.index.add_chunk(created["id"], ref["part"],
                                     ref["message_id"], ref["file_id"],
                                     ref["size"])
            self.index.finalize_file(created["id"], node["size"],
                                     len(new_refs),
                                     node["part_size"] or self.chunk_size,
                                     node["sha256"], bool(node["encrypted"]))
        log.info("copied %s -> %s", node["name"], dst)
        return self.index.resolve(dst)

    async def _copy_dir_contents(self, src: str, dst: str):
        for child in self.index.list_dir(src):
            csrc = (src.rstrip("/") + "/" + child["name"])
            cdst = (dst.rstrip("/") + "/" + child["name"])
            if child["is_dir"]:
                self.index.copy(csrc, cdst)
                await self._copy_dir_contents(csrc, cdst)
            else:
                await self._copy_file(child, cdst)

    async def move_path(self, src: str, dst: str):
        return self.index.move(src, dst)
