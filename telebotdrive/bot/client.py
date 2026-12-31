"""Minimal async Telegram **Bot API** client (no MTProto, no user account).

Only what TeleBotDrive needs: long polling, documents upload/download,
message delete/pin, chat info and command registration. Works with the
public api.telegram.org or a local telegram-bot-api server.
"""

import asyncio
import json
import logging
from typing import AsyncIterator, Dict, Optional

import aiohttp
from aiohttp.payload import AsyncIterablePayload

__all__ = ["TelegramClient", "TelegramAPIError", "FloodWait"]

log = logging.getLogger("telebotdrive.bot")


class TelegramAPIError(Exception):
    def __init__(self, description: str, code: int = 0, method: str = ""):
        super().__init__(f"{method}: {description} (code={code})")
        self.description = description
        self.code = code
        self.method = method


class FloodWait(TelegramAPIError):
    def __init__(self, retry_after: int, method: str = ""):
        super().__init__(f"flood control, retry after {retry_after}s",
                         code=429, method=method)
        self.retry_after = retry_after


class TelegramClient:
    def __init__(self, token: str, api_base: str = "https://api.telegram.org",
                 download_base: str = None, proxy: str = None):
        self.token = token
        self.api_base = api_base.rstrip("/")
        self.download_base = (download_base or
                              f"{self.api_base}/file/bot{token}").rstrip("/")
        # aiohttp ignores system/env proxies by default, so an explicit
        # option is required for VPN/proxy setups (TELEBOTDRIVE_PROXY).
        self.proxy = (proxy or "").strip() or None
        self._session: Optional[aiohttp.ClientSession] = None

    # ------------------------------------------------------------- plumbing
    @property
    def bot_id(self) -> int:
        try:
            return int(self.token.split(":", 1)[0])
        except (ValueError, IndexError):
            return 0

    async def session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=None, sock_connect=30,
                                              sock_read=75))
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    async def api(self, method: str, params: Optional[Dict] = None,
                  *, _attempt: int = 0) -> Dict:
        """Call a Bot API method (POST JSON) and return ``result``."""
        sess = await self.session()
        url = f"{self.api_base}/bot{self.token}/{method}"
        try:
            async with sess.post(url, json=params or {}, proxy=self.proxy,
                                 timeout=aiohttp.ClientTimeout(
                                     total=None, sock_connect=30, sock_read=75)
                                 ) as resp:
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            if _attempt < 2:
                wait = 2 ** _attempt
                log.warning("network error on %s (%s), retry %d in %ds",
                            method, exc, _attempt + 1, wait)
                await asyncio.sleep(wait)
                return await self.api(method, params, _attempt=_attempt + 1)
            raise TelegramAPIError(str(exc), code=0, method=method) from exc

        if not data.get("ok"):
            desc = data.get("description", "unknown error")
            code = data.get("error_code", 0)
            params = data.get("parameters") or {}
            if code == 429 or "retry_after" in params:
                raise FloodWait(int(params.get("retry_after", 5)), method)
            raise TelegramAPIError(desc, code=code, method=method)
        return data.get("result")

    # ------------------------------------------------------------- polling
    async def get_updates(self, offset: int = 0, poll_timeout: int = 25,
                          allowed_updates=None) -> list:
        sess = await self.session()
        url = f"{self.api_base}/bot{self.token}/getUpdates"
        payload = {
            "offset": offset,
            "timeout": poll_timeout,
            "allowed_updates": allowed_updates or ["message", "channel_post"],
        }
        try:
            async with sess.post(
                    url, json=payload, proxy=self.proxy,
                    timeout=aiohttp.ClientTimeout(
                        total=None, sock_connect=30,
                        sock_read=poll_timeout + 30)) as resp:
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            log.warning("getUpdates network error: %s", exc)
            await asyncio.sleep(3)
            return []
        if not data.get("ok"):
            log.warning("getUpdates failed: %s", data.get("description"))
            await asyncio.sleep(3)
            return []
        return data.get("result", [])

    # ------------------------------------------------------------ messaging
    async def send_message(self, chat_id, text: str, reply_to: int = None,
                           parse_mode: str = None) -> Dict:
        params = {"chat_id": chat_id, "text": text[:4096]}
        if reply_to:
            params["reply_to_message_id"] = reply_to
        if parse_mode:
            params["parse_mode"] = parse_mode
        return await self.api("sendMessage", params)

    async def send_document(self, chat_id, data, filename: str,
                            caption: str = None) -> Dict:
        """Upload a document. ``data`` must be an async iterator of bytes."""
        sess = await self.session()
        url = f"{self.api_base}/bot{self.token}/sendDocument"
        form = aiohttp.FormData()
        form.add_field("chat_id", str(chat_id))
        if caption:
            form.add_field("caption", caption[:1024])
        form.add_field("document", AsyncIterablePayload(data),
                       filename=filename)
        try:
            async with sess.post(url, data=form, proxy=self.proxy,
                                 timeout=aiohttp.ClientTimeout(
                                     total=None, sock_connect=30,
                                     sock_read=3600)) as resp:
                result = await resp.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            raise TelegramAPIError(str(exc), code=0,
                                   method="sendDocument") from exc
        if not result.get("ok"):
            desc = result.get("description", "unknown error")
            params_ = result.get("parameters") or {}
            if result.get("error_code") == 429 or "retry_after" in params_:
                raise FloodWait(int(params_.get("retry_after", 5)),
                                "sendDocument")
            raise TelegramAPIError(desc,
                                   code=result.get("error_code", 0),
                                   method="sendDocument")
        return result.get("result")

    async def send_document_by_id(self, chat_id, file_id: str,
                                  filename: str = None,
                                  caption: str = None) -> Dict:
        """Re-send a previously uploaded document by file_id (no download)."""
        params = {"chat_id": chat_id, "document": file_id}
        if filename:
            params["caption"] = (caption or "")[:1024]
            # file_name cannot be set via sendDocument by id; the index keeps
            # the virtual name, so caption only notes it.
        else:
            params["caption"] = (caption or "")[:1024]
        return await self.api("sendDocument", params)

    async def delete_message(self, chat_id, message_id: int) -> bool:
        try:
            await self.api("deleteMessage",
                           {"chat_id": chat_id, "message_id": message_id})
            return True
        except TelegramAPIError as exc:
            log.info("could not delete message %s in %s: %s",
                     message_id, chat_id, exc)
            return False

    async def pin_chat_message(self, chat_id, message_id: int) -> None:
        await self.api("pinChatMessage",
                       {"chat_id": chat_id, "message_id": message_id,
                        "disable_notification": True})

    async def unpin_chat_message(self, chat_id, message_id: int = None) -> None:
        params = {"chat_id": chat_id}
        if message_id:
            params["message_id"] = message_id
        try:
            await self.api("unpinChatMessage", params)
        except TelegramAPIError as exc:
            log.debug("unpinChatMessage failed: %s", exc)

    async def get_chat(self, chat_id) -> Dict:
        return await self.api("getChat", {"chat_id": chat_id})

    async def get_chat_member(self, chat_id, user_id) -> Dict:
        return await self.api("getChatMember",
                              {"chat_id": chat_id, "user_id": user_id})

    async def set_my_commands(self, commands) -> Dict:
        return await self.api("setMyCommands", {"commands": commands})

    async def get_me(self) -> Dict:
        return await self.api("getMe")

    # ------------------------------------------------------------- download
    async def get_file(self, file_id: str) -> Dict:
        return await self.api("getFile", {"file_id": file_id})

    async def download_file(self, file_id: str,
                            chunk_size: int = 1024 * 1024) -> AsyncIterator[bytes]:
        """Stream a stored file by file_id.

        Note: the public Bot API serves files up to 20 MB through getFile;
        keep parts below that or use a local Bot API server.
        """
        info = await self.get_file(file_id)
        file_path = info.get("file_path")
        if not file_path:
            raise TelegramAPIError(
                "file_path missing (file too large for this Bot API server?)",
                code=0, method="getFile")
        url = f"{self.download_base}/{file_path}"
        sess = await self.session()
        try:
            async with sess.get(url, proxy=self.proxy,
                                timeout=aiohttp.ClientTimeout(
                    total=None, sock_connect=30, sock_read=3600)) as resp:
                if resp.status != 200:
                    raise TelegramAPIError(
                        f"download failed: HTTP {resp.status}", code=resp.status,
                        method="download")
                async for chunk in resp.content.iter_chunked(chunk_size):
                    yield chunk
        except aiohttp.ClientError as exc:
            raise TelegramAPIError(str(exc), code=0, method="download") from exc

    # ------------------------------------------------------------- helpers
    @staticmethod
    def caption_json(meta: Dict) -> str:
        return json.dumps(meta, ensure_ascii=False, separators=(",", ":"))

    @staticmethod
    def parse_caption_json(text: str) -> Optional[Dict]:
        if not text:
            return None
        try:
            data = json.loads(text)
            return data if isinstance(data, dict) else None
        except (ValueError, TypeError):
            return None
