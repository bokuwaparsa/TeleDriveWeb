"""Mirror the SQLite index to a pinned message in the storage channel.

Purpose:
  * recovery — rebuild the local index if the machine dies
  * multi-machine sync — another machine (or the same machine after a wipe)
    can pull the pinned dump and continue

The mirror is a single document ``index.tbd.json`` pinned in the channel.
On every index change we debounce (default 10 s), upload a fresh dump,
unpin the previous one and pin the new one.
"""

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Optional

from ..bot.client import TelegramClient
from ..index.db import IndexDB

__all__ = ["IndexMirror", "MirrorError"]

log = logging.getLogger("telebotdrive.mirror")

MIRROR_FILENAME = "index.tbd.json"


class MirrorError(Exception):
    pass


class IndexMirror:
    def __init__(self, client: TelegramClient, index: IndexDB,
                 chat_id: Optional[int], debounce_s: float = 10.0):
        self.client = client
        self.index = index
        self.chat_id = chat_id
        self.debounce_s = debounce_s
        self._pushed_version = -1
        self._dirty = asyncio.Event()
        self._task: Optional[asyncio.Task] = None

    # ------------------------------------------------------------- lifecycle
    def start(self) -> None:
        # start unconditionally: the channel may be bound later at runtime
        # (/bind); the loop skips pushes until chat_id exists
        if self._task is None:
            self._task = asyncio.ensure_future(self._run())

    async def close(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None

    def mark_dirty(self) -> None:
        """Notify the mirror that the index changed."""
        self._dirty.set()

    async def _run(self) -> None:
        tick = max(self.debounce_s, 0.5)  # also guards debounce_s=0 in tests
        while True:
            try:
                await asyncio.wait_for(self._dirty.wait(), timeout=tick)
            except asyncio.TimeoutError:
                continue
            if not self.chat_id:
                self._dirty.clear()
                continue
            try:
                await asyncio.sleep(self.debounce_s)
            except asyncio.CancelledError:
                raise
            self._dirty.clear()
            try:
                await self.push()
            except Exception as exc:
                log.warning("index mirror push failed: %s", exc)

    # ------------------------------------------------------------ sync state
    @staticmethod
    def _dump_stamp(data: dict) -> str:
        """Identity of a pinned dump. New dumps carry a unique saved_at;
        old dumps without it fall back to their version number."""
        return str(data.get("saved_at") or
                   f"legacy-v{data.get('index_version', 0)}")

    def has_local_changes(self) -> bool:
        """True when the local index changed since the last push/adopt."""
        base = self.index.get_meta("mirror_local_version")
        if not base:
            return False  # no baseline yet (upgraded db)
        return base != str(self.index.index_version)

    def mark_adopted(self, data: dict) -> None:
        """Baseline the local index as equal to the pinned dump ``data``."""
        self._pushed_version = self.index.index_version
        self.index.set_meta("mirror_local_version",
                            str(self.index.index_version))
        self.index.set_meta("mirror_saved_at", self._dump_stamp(data))

    # ------------------------------------------------------------------ push
    async def push(self) -> Optional[int]:
        """Upload the current index as a pinned message. Returns message id."""
        if not self.chat_id:
            raise MirrorError("no channel bound")
        version = self.index.index_version
        if version == self._pushed_version:
            return self.index.get_meta("mirror_message_id") or None
        obj = self.index.serialize()
        saved_at = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S.%fZ")
        obj["saved_at"] = saved_at
        dump = json.dumps(obj, ensure_ascii=False,
                          separators=(",", ":")).encode("utf-8")

        async def _iter():
            yield dump

        msg = await self.client.send_document(self.chat_id, _iter(),
                                              MIRROR_FILENAME)
        old_mid = self.index.get_meta("mirror_message_id")
        if old_mid:
            await self.client.unpin_chat_message(self.chat_id, int(old_mid))
        await self.client.pin_chat_message(self.chat_id,
                                           msg["message_id"])
        self.index.set_meta("mirror_message_id", str(msg["message_id"]))
        self.index.set_meta("mirror_local_version", str(version))
        self.index.set_meta("mirror_saved_at", saved_at)
        self._pushed_version = version
        log.info("index mirror pinned (message %s, %d bytes, v%d)",
                 msg["message_id"], len(dump), version)
        return msg["message_id"]

    # ------------------------------------------------------------------ pull
    async def pull(self) -> Optional[dict]:
        """Fetch the pinned index dump from the channel (returns parsed dict
        or None when nothing is pinned)."""
        if not self.chat_id:
            raise MirrorError("no channel bound")
        chat = await self.client.get_chat(self.chat_id)
        pinned = chat.get("pinned_message")
        if not pinned:
            return None
        doc = pinned.get("document")
        if not doc:
            return None
        file_id = doc.get("file_id")
        buf = bytearray()
        async for chunk in self.client.download_file(file_id):
            buf.extend(chunk)
        try:
            data = json.loads(bytes(buf).decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise MirrorError(f"pinned index is not valid JSON: {exc}")
        return data

    async def restore(self, backup: bool = True) -> int:
        """Rebuild the local index from the pinned dump. Returns file count."""
        data = await self.pull()
        if not data:
            raise MirrorError("no pinned index dump found in the channel")
        count = self.index.restore(data, backup=backup)
        self.mark_adopted(data)
        log.info("index restored from mirror: %d files", count)
        return count
