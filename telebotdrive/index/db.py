"""SQLite-backed virtual filesystem index.

Maps virtual paths (/docs/photo.jpg) to Telegram message ids / file ids,
tracks folders, chunked files and per-part message metadata, and can
serialize/restore itself as JSON (used for the pinned index mirror).
"""

import json
import shutil
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

__all__ = [
    "IndexDB", "IndexBaseError", "NotFoundError", "AlreadyExistsError",
    "NotDirectoryError", "IsDirectoryError", "BadPathError", "now_iso",
]


class IndexBaseError(Exception):
    pass


class NotFoundError(IndexBaseError):
    pass


class AlreadyExistsError(IndexBaseError):
    pass


class NotDirectoryError(IndexBaseError):
    pass


class IsDirectoryError(IndexBaseError):
    pass


class BadPathError(IndexBaseError):
    pass


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS nodes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    parent_id   INTEGER REFERENCES nodes(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    is_dir      INTEGER NOT NULL DEFAULT 0,
    size        INTEGER NOT NULL DEFAULT 0,
    mime        TEXT,
    created_at  TEXT NOT NULL,
    modified_at TEXT NOT NULL,
    message_id  INTEGER,
    file_id     TEXT,
    chunked     INTEGER NOT NULL DEFAULT 0,
    part_count  INTEGER NOT NULL DEFAULT 0,
    part_size   INTEGER,
    sha256      TEXT,
    encrypted   INTEGER NOT NULL DEFAULT 0,
    UNIQUE(parent_id, name)
);
CREATE TABLE IF NOT EXISTS chunks (
    node_id    INTEGER NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
    part       INTEGER NOT NULL,
    message_id INTEGER,
    file_id    TEXT,
    size       INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (node_id, part)
);
CREATE INDEX IF NOT EXISTS idx_nodes_parent ON nodes(parent_id);
"""

INDEX_FORMAT = "telebotdrive-index"
INDEX_VERSION_FORMAT = 1


def _clean_name(name: str) -> str:
    if name in ("", ".", "..") or "/" in name or "\\" in name or "\0" in name:
        raise BadPathError(f"illegal path segment: {name!r}")
    return name


def _split_path(path: str) -> List[str]:
    if path is None:
        raise BadPathError("path is None")
    if "\0" in path:
        raise BadPathError("path contains NUL")
    parts = [p for p in str(path).split("/") if p not in ("", ".")]
    for p in parts:
        if p == "..":
            raise BadPathError("'..' is not supported in virtual paths")
        _clean_name(p)
    return parts


class IndexDB:
    """Thread-safe SQLite index over a virtual POSIX-like tree."""

    ROOT_ID = 1

    def __init__(self, path, channel_id: Optional[int] = None):
        self.path = str(path)
        self._lock = threading.RLock()
        new_db = not Path(self.path).exists() or Path(self.path).stat().st_size == 0
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            self.path, check_same_thread=False, timeout=30)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()
            self._seed(channel_id if new_db else None)
            if new_db:
                self.set_meta("channel_id",
                              str(channel_id) if channel_id else "")

    # ------------------------------------------------------------------ utils
    def _seed(self, channel_id) -> None:
        cur = self._conn.execute("SELECT id FROM nodes WHERE id=1")
        if cur.fetchone() is None:
            ts = now_iso()
            self._conn.execute(
                "INSERT INTO nodes(id, parent_id, name, is_dir, created_at, "
                "modified_at) VALUES (1, NULL, '', 1, ?, ?)", (ts, ts))
        cur = self._conn.execute("SELECT value FROM meta WHERE key='index_version'")
        if cur.fetchone() is None:
            self._conn.execute(
                "INSERT INTO meta(key, value) VALUES ('index_version', '1')")
        self._conn.commit()
        if channel_id:
            self.set_meta("channel_id", str(channel_id))

    def _bump(self) -> None:
        self._conn.execute(
            "UPDATE meta SET value = CAST(CAST(value AS INTEGER) + 1 AS TEXT) "
            "WHERE key='index_version'")

    def close(self) -> None:
        with self._lock:
            self._conn.commit()
            self._conn.close()

    # ------------------------------------------------------------------- meta
    def set_meta(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO meta(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)))
            self._conn.commit()

    def get_meta(self, key: str, default: str = "") -> str:
        cur = self._conn.execute("SELECT value FROM meta WHERE key=?", (key,))
        row = cur.fetchone()
        return row["value"] if row else default

    @property
    def index_version(self) -> int:
        return int(self.get_meta("index_version", "1"))

    @property
    def channel_id(self) -> Optional[int]:
        raw = self.get_meta("channel_id", "")
        return int(raw) if raw else None

    def set_channel_id(self, channel_id: int) -> None:
        self.set_meta("channel_id", str(channel_id))

    # ------------------------------------------------------------------ paths
    @staticmethod
    def normalize(path: str) -> str:
        parts = _split_path(path)
        return "/" + "/".join(parts) if parts else "/"

    def _parent_id_and_name(self, path: str):
        parts = _split_path(path)
        if not parts:
            return None, None  # root
        parent_row = self._walk_rows(parts[:-1])
        return parent_row["id"], parts[-1]

    def _walk_rows(self, parts: List[str]) -> sqlite3.Row:
        row = self._get_node(self.ROOT_ID)
        for part in parts:
            row = self._child(row["id"], part)
            if row is None:
                raise NotFoundError("path not found: /" + "/".join(parts))
        return row

    def _child(self, parent_id: int, name: str) -> Optional[sqlite3.Row]:
        cur = self._conn.execute(
            "SELECT * FROM nodes WHERE parent_id=? AND name=?",
            (parent_id, name))
        return cur.fetchone()

    def resolve(self, path: str) -> Optional[sqlite3.Row]:
        with self._lock:
            parts = _split_path(path)
            if not parts:
                return self._get_node(self.ROOT_ID)
            try:
                return self._walk_rows(parts)
            except NotFoundError:
                return None

    def resolve_or_fail(self, path: str) -> sqlite3.Row:
        row = self.resolve(path)
        if row is None:
            raise NotFoundError(f"path not found: {self.normalize(path)}")
        return row

    def _get_node(self, node_id: int) -> Optional[sqlite3.Row]:
        cur = self._conn.execute("SELECT * FROM nodes WHERE id=?", (node_id,))
        return cur.fetchone()

    def get_node(self, node_id: int) -> Optional[sqlite3.Row]:
        with self._lock:
            return self._get_node(node_id)

    def child(self, parent_path: str, name: str) -> Optional[sqlite3.Row]:
        with self._lock:
            parent = self.resolve_or_fail(parent_path)
            if not parent["is_dir"]:
                raise NotDirectoryError(f"not a directory: {parent_path}")
            return self._child(parent["id"], name)

    # ---------------------------------------------------------------- listing
    def list_dir(self, path: str) -> List[sqlite3.Row]:
        with self._lock:
            node = self.resolve_or_fail(path)
            if not node["is_dir"]:
                raise NotDirectoryError(f"not a directory: {path}")
            cur = self._conn.execute(
                "SELECT * FROM nodes WHERE parent_id=? "
                "ORDER BY is_dir DESC, name COLLATE NOCASE ASC", (node["id"],))
            return cur.fetchall()

    def chunks(self, node_id: int) -> List[sqlite3.Row]:
        with self._lock:
            cur = self._conn.execute(
                "SELECT * FROM chunks WHERE node_id=? ORDER BY part ASC",
                (node_id,))
            return cur.fetchall()

    # ------------------------------------------------------------ create/mutate
    def mkdir(self, path: str, parents: bool = True) -> sqlite3.Row:
        with self._lock:
            parts = _split_path(path)
            if not parts:
                raise AlreadyExistsError("/ is the root directory")
            existing = self._try_walk(parts)
            if existing is not None:
                if existing["is_dir"]:
                    raise AlreadyExistsError(
                        f"directory already exists: {self.normalize(path)}")
                raise IsDirectoryError(
                    f"a file exists at that path: {self.normalize(path)}")
            if parents:
                self._mkdir_parents(parts[:-1])
            else:
                self._walk_rows(parts[:-1])  # raises NotFoundError
            ts = now_iso()
            parent = self._walk_rows(parts[:-1])
            try:
                cur = self._conn.execute(
                    "INSERT INTO nodes(parent_id, name, is_dir, created_at, "
                    "modified_at) VALUES (?, ?, 1, ?, ?)",
                    (parent["id"], parts[-1], ts, ts))
            except sqlite3.IntegrityError:
                raise AlreadyExistsError(
                    f"directory already exists: {self.normalize(path)}")
            node_id = cur.lastrowid
            self._bump()
            self._conn.commit()
            return self._get_node(node_id)

    def _mkdir_parents(self, parts: List[str]) -> None:
        for i in range(len(parts)):
            sub = parts[:i + 1]
            existing = self._try_walk(sub)
            if existing is not None:
                if not existing["is_dir"]:
                    raise IsDirectoryError(
                        f"a file exists at /" + "/".join(sub))
                continue
            parent = self._walk_rows(sub[:-1])
            ts = now_iso()
            try:
                self._conn.execute(
                    "INSERT INTO nodes(parent_id, name, is_dir, created_at, "
                    "modified_at) VALUES (?, ?, 1, ?, ?)",
                    (parent["id"], sub[-1], ts, ts))
            except sqlite3.IntegrityError:
                raise AlreadyExistsError("/" + "/".join(sub))

    def _try_walk(self, parts: List[str]) -> Optional[sqlite3.Row]:
        row = self._get_node(self.ROOT_ID)
        for part in parts:
            row = self._child(row["id"], part)
            if row is None:
                return None
        return row

    def create_file(self, path: str, size: int = 0, mime: str = None,
                    message_id: int = None, file_id: str = None,
                    parents: bool = False) -> sqlite3.Row:
        """Insert (or replace) a file node. Existing file at path is replaced."""
        with self._lock:
            parts = _split_path(path)
            if not parts:
                raise BadPathError("cannot create a file at /")
            if parents:
                self._mkdir_parents(parts[:-1])
            parent = self._walk_rows(parts[:-1])
            existing = self._child(parent["id"], parts[-1])
            ts = now_iso()
            if existing is not None:
                if existing["is_dir"]:
                    raise IsDirectoryError(
                        f"directory exists at that path: {self.normalize(path)}")
                self._conn.execute("DELETE FROM chunks WHERE node_id=?",
                                   (existing["id"],))
                self._conn.execute(
                    "UPDATE nodes SET size=?, mime=?, modified_at=?, "
                    "message_id=?, file_id=?, chunked=0, part_count=0, "
                    "part_size=NULL, sha256=NULL, encrypted=0 WHERE id=?",
                    (size, mime, ts, message_id, file_id, existing["id"]))
                self._bump()
                self._conn.commit()
                return self._get_node(existing["id"])
            try:
                cur = self._conn.execute(
                    "INSERT INTO nodes(parent_id, name, is_dir, size, mime, "
                    "created_at, modified_at, message_id, file_id) "
                    "VALUES (?, ?, 0, ?, ?, ?, ?, ?, ?)",
                    (parent["id"], parts[-1], size, mime, ts, ts,
                     message_id, file_id))
            except sqlite3.IntegrityError:
                raise AlreadyExistsError(self.normalize(path))
            node_id = cur.lastrowid
            self._bump()
            self._conn.commit()
            return self._get_node(node_id)

    def add_chunk(self, node_id: int, part: int, message_id: int,
                  file_id: str, size: int) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO chunks(node_id, part, message_id, file_id, size) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(node_id, part) DO UPDATE SET message_id=?, "
                "file_id=?, size=?",
                (node_id, part, message_id, file_id, size,
                 message_id, file_id, size))
            self._conn.commit()

    def finalize_file(self, node_id: int, size: int, part_count: int,
                      part_size: int, sha256: str = None,
                      encrypted: bool = False) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE nodes SET size=?, chunked=1, part_count=?, "
                "part_size=?, sha256=?, encrypted=?, modified_at=? "
                "WHERE id=? AND is_dir=0",
                (size, part_count, part_size, sha256,
                 1 if encrypted else 0, now_iso(), node_id))
            self._bump()
            self._conn.commit()

    def set_file_meta(self, node_id: int, message_id: int = None,
                      file_id: str = None, size: int = None,
                      sha256: str = None) -> None:
        with self._lock:
            for col, val in (("message_id", message_id), ("file_id", file_id),
                             ("size", size), ("sha256", sha256)):
                if val is not None:
                    self._conn.execute(
                        f"UPDATE nodes SET {col}=? WHERE id=?",
                        (val, node_id))
            self._conn.execute(
                "UPDATE nodes SET modified_at=? WHERE id=?",
                (now_iso(), node_id))
            self._bump()
            self._conn.commit()

    # ------------------------------------------------------------ delete/move
    def delete(self, path: str) -> List[sqlite3.Row]:
        """Delete a file or a directory subtree. Returns removed file rows
        (with their chunk messages attached as ``_chunks``) so the caller
        can delete the underlying Telegram messages."""
        with self._lock:
            parts = _split_path(path)
            if not parts:
                raise BadPathError("cannot delete the root directory")
            node = self._walk_rows(parts)
            removed_files = []

            def _collect(row):
                if row["is_dir"]:
                    for ch in self._conn.execute(
                            "SELECT * FROM nodes WHERE parent_id=?",
                            (row["id"],)).fetchall():
                        _collect(ch)
                else:
                    chs = self._conn.execute(
                        "SELECT * FROM chunks WHERE node_id=? ORDER BY part",
                        (row["id"],)).fetchall()
                    d = dict(row)
                    d["_chunks"] = [dict(c) for c in chs]
                    removed_files.append(d)

            _collect(node)
            self._conn.execute("DELETE FROM nodes WHERE id=?", (node["id"],))
            self._bump()
            self._conn.commit()
            return removed_files

    def move(self, src: str, dst: str) -> sqlite3.Row:
        with self._lock:
            parts = _split_path(src)
            if not parts:
                raise BadPathError("cannot move the root directory")
            node = self._walk_rows(parts)
            dst_parent_id, dst_name = self._resolve_dst(src, dst)
            if node["is_dir"] and self.is_descendant_of(dst_parent_id,
                                                        node["id"]):
                raise BadPathError("cannot move a directory into itself")
            ts = now_iso()
            try:
                self._conn.execute(
                    "UPDATE nodes SET parent_id=?, name=?, modified_at=? "
                    "WHERE id=?", (dst_parent_id, dst_name, ts, node["id"]))
            except sqlite3.IntegrityError:
                raise AlreadyExistsError(
                    f"target already exists: {dst}")
            self._bump()
            self._conn.commit()
            return self._get_node(node["id"])

    def _resolve_dst(self, src: str, dst: str):
        """Return (dst_parent_id, dst_name) honouring 'into directory' moves."""
        dst_parts = _split_path(dst)
        if not dst_parts:
            raise BadPathError("destination cannot be /")
        target = self._try_walk(dst_parts)
        if target is not None and target["is_dir"]:
            src_name = _split_path(src)[-1]
            existing = self._child(target["id"], src_name)
            if existing is not None:
                raise AlreadyExistsError(
                    f"target already exists: {self.normalize(dst)}/{src_name}")
            return target["id"], src_name
        parent = self._walk_rows(dst_parts[:-1])
        if not parent["is_dir"]:
            raise NotDirectoryError(
                f"destination parent is not a directory: {dst}")
        return parent["id"], dst_parts[-1]

    def is_descendant_of(self, node_id: int, ancestor_id: int) -> bool:
        with self._lock:
            cur = node_id
            while cur is not None:
                if cur == ancestor_id:
                    return True
                row = self._get_node(cur)
                cur = row["parent_id"] if row else None
            return False

    def copy(self, src: str, dst: str) -> sqlite3.Row:
        """Index-level copy (messages are cloned by the storage layer)."""
        with self._lock:
            parts = _split_path(src)
            if not parts:
                raise BadPathError("cannot copy the root directory")
            node = self._walk_rows(parts)
            dst_parent_id, dst_name = self._resolve_dst(src, dst)
            if node["is_dir"]:
                if self.is_descendant_of(dst_parent_id, node["id"]):
                    raise BadPathError("cannot copy a directory into itself")
            new_id = self._clone(node, dst_parent_id, dst_name)
            self._bump()
            self._conn.commit()
            return self._get_node(new_id)

    def _clone(self, row: sqlite3.Row, parent_id: int, name: str) -> int:
        ts = now_iso()
        try:
            cur = self._conn.execute(
                "INSERT INTO nodes(parent_id, name, is_dir, size, mime, "
                "created_at, modified_at, message_id, file_id, chunked, "
                "part_count, part_size, sha256, encrypted) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (parent_id, name, row["is_dir"], row["size"], row["mime"],
                 row["created_at"], ts, row["message_id"], row["file_id"],
                 row["chunked"], row["part_count"], row["part_size"],
                 row["sha256"], row["encrypted"]))
        except sqlite3.IntegrityError:
            raise AlreadyExistsError(f"{parent_id}/{name}")
        new_id = cur.lastrowid
        if row["is_dir"]:
            for ch in self._conn.execute(
                    "SELECT * FROM nodes WHERE parent_id=?",
                    (row["id"],)).fetchall():
                self._clone(ch, new_id, ch["name"])
        else:
            for c in self._conn.execute(
                    "SELECT * FROM chunks WHERE node_id=? ORDER BY part",
                    (row["id"],)).fetchall():
                self._conn.execute(
                    "INSERT INTO chunks(node_id, part, message_id, file_id, "
                    "size) VALUES (?, ?, ?, ?, ?)",
                    (new_id, c["part"], c["message_id"], c["file_id"],
                     c["size"]))
        return new_id

    # ----------------------------------------------------------------- stats
    def stats(self) -> Dict:
        with self._lock:
            files = self._conn.execute(
                "SELECT COUNT(*) c FROM nodes WHERE is_dir=0").fetchone()["c"]
            dirs = self._conn.execute(
                "SELECT COUNT(*) c FROM nodes WHERE is_dir=1 AND id != 1"
            ).fetchone()["c"]
            total = self._conn.execute(
                "SELECT COALESCE(SUM(size),0) s FROM nodes WHERE is_dir=0"
            ).fetchone()["s"]
            chunked = self._conn.execute(
                "SELECT COUNT(*) c FROM nodes WHERE is_dir=0 AND chunked=1"
            ).fetchone()["c"]
            parts = self._conn.execute(
                "SELECT COUNT(*) c, COALESCE(SUM(size),0) s FROM chunks"
            ).fetchone()
            largest = self._conn.execute(
                "SELECT name, size FROM nodes WHERE is_dir=0 "
                "ORDER BY size DESC LIMIT 1").fetchone()
            return {
                "files": files,
                "directories": dirs,
                "total_bytes": total,
                "chunked_files": chunked,
                "stored_parts": parts["c"],
                "parts_bytes": parts["s"],
                "largest_file": dict(largest) if largest else None,
                "index_version": self.index_version,
                "channel_id": self.channel_id,
            }

    # ------------------------------------------------------- serialize/restore
    def serialize(self) -> Dict:
        with self._lock:
            root = self._get_node(self.ROOT_ID)
            return {
                "format": INDEX_FORMAT,
                "version": INDEX_VERSION_FORMAT,
                "generated_at": now_iso(),
                "channel_id": self.channel_id,
                "index_version": self.index_version,
                "tree": self._serialize_node(root),
            }

    def _serialize_node(self, row: sqlite3.Row) -> Dict:
        out = {
            "n": row["name"],
            "d": 1 if row["is_dir"] else 0,
            "c": row["created_at"],
            "t": row["modified_at"],
        }
        if not row["is_dir"]:
            out.update({
                "s": row["size"],
                "m": row["mime"],
                "mid": row["message_id"],
                "fid": row["file_id"],
                "ch": row["chunked"],
                "pc": row["part_count"],
                "ps": row["part_size"],
                "sha": row["sha256"],
                "enc": row["encrypted"],
            })
            if row["chunked"]:
                chs = self._conn.execute(
                    "SELECT part, message_id, file_id, size FROM chunks "
                    "WHERE node_id=? ORDER BY part", (row["id"],)).fetchall()
                out["parts"] = [
                    {"p": c["part"], "mid": c["message_id"],
                     "fid": c["file_id"], "s": c["size"]} for c in chs]
        else:
            kids = self._conn.execute(
                "SELECT * FROM nodes WHERE parent_id=? ORDER BY is_dir DESC, "
                "name COLLATE NOCASE", (row["id"],)).fetchall()
            out["k"] = [self._serialize_node(k) for k in kids]
        return out

    def restore(self, data: Dict, backup: bool = True) -> int:
        """Rebuild the whole index from a serialized dict. Returns restored
        file count. With ``backup`` the current db file is copied next to
        itself as ``index.db.pre-restore.bak`` first."""
        if data.get("format") != INDEX_FORMAT:
            raise BadPathError("not a TeleBotDrive index dump")
        if int(data.get("version", 0)) != INDEX_VERSION_FORMAT:
            raise BadPathError("unsupported index dump version")

        def _restore_node(d: Dict, parent_id: Optional[int]) -> int:
            is_dir = bool(d.get("d"))
            name = _clean_name(d["n"]) if parent_id is not None else ""
            ts = d.get("t") or now_iso()
            created = d.get("c") or ts
            cur = self._conn.execute(
                "INSERT INTO nodes(parent_id, name, is_dir, size, mime, "
                "created_at, modified_at, message_id, file_id, chunked, "
                "part_count, part_size, sha256, encrypted) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (parent_id, name, 1 if is_dir else 0, d.get("s", 0) or 0,
                 d.get("m"), created, ts, d.get("mid"), d.get("fid"),
                 1 if d.get("ch") else 0, d.get("pc", 0) or 0,
                 d.get("ps"), d.get("sha"), 1 if d.get("enc") else 0))
            node_id = cur.lastrowid
            if not is_dir:
                for p in d.get("parts") or []:
                    self._conn.execute(
                        "INSERT INTO chunks(node_id, part, message_id, "
                        "file_id, size) VALUES (?, ?, ?, ?, ?)",
                        (node_id, p["p"], p.get("mid"), p.get("fid"),
                         p.get("s", 0) or 0))
            else:
                for kid in d.get("k") or []:
                    _restore_node(kid, node_id)
            return node_id

        with self._lock:
            if backup and Path(self.path).exists():
                shutil.copy2(self.path, self.path + ".pre-restore.bak")
            self._conn.execute("DELETE FROM chunks")
            self._conn.execute("DELETE FROM nodes")
            self._conn.execute(
                "DELETE FROM sqlite_sequence WHERE name='nodes'")
            self._conn.execute(
                "INSERT INTO nodes(id, parent_id, name, is_dir, created_at, "
                "modified_at) VALUES (1, NULL, '', 1, ?, ?)",
                (now_iso(), now_iso()))
            root = data.get("tree") or {}
            count = 0

            def _count_files(d):
                nonlocal count
                if not d.get("d"):
                    count += 1
                else:
                    for k in d.get("k") or []:
                        _count_files(k)

            _count_files(root)
            for kid in root.get("k") or []:
                _restore_node(kid, self.ROOT_ID)
            if data.get("channel_id"):
                self.set_meta("channel_id", str(data["channel_id"]))
            self.set_meta("index_version",
                          str(int(data.get("index_version", 1)) + 1))
            self._conn.commit()
            return count

    # ------------------------------------------------------------- iterators
    def walk_files(self):
        """Yield every file row in the tree (for debugging/verify)."""
        with self._lock:
            cur = self._conn.execute(
                "SELECT * FROM nodes WHERE is_dir=0 ORDER BY id")
            for row in cur.fetchall():
                yield row

    def message_refs(self, file_row) -> List[dict]:
        """All (part, message_id, file_id) refs for a file node."""
        refs = []
        if file_row["chunked"]:
            for c in self.chunks(file_row["id"]):
                refs.append({"part": c["part"], "message_id": c["message_id"],
                             "file_id": c["file_id"], "size": c["size"]})
        elif file_row["message_id"] or file_row["file_id"]:
            refs.append({"part": 0, "message_id": file_row["message_id"],
                         "file_id": file_row["file_id"],
                         "size": file_row["size"]})
        return refs
