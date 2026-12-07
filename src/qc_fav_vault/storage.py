"""SQLite persistence layer for qc-fav-vault (folders, favorites catalog, strategy cards)."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import (
    HEALTH_STATUS_META,
    LEGACY_ASSET_TYPE_MAP,
    LEGACY_MARKET_MAP,
    USER_STATUS_META,
    get_db_path,
    normalize_asset_type,
    normalize_market,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


class FavVaultStorage:
    """Persistent SQLite repository for L1 catalog and L2 strategy asset cards."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or get_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS folders (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    thread_count INTEGER NOT NULL DEFAULT 0,
                    is_default INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS favorite_threads (
                    thread_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    url TEXT NOT NULL,
                    category_name TEXT NOT NULL DEFAULT '',
                    author_name TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    last_posted_at TEXT NOT NULL DEFAULT '',
                    favorited_at TEXT NOT NULL DEFAULT '',
                    is_essence INTEGER NOT NULL DEFAULT 0,
                    vote_count INTEGER NOT NULL DEFAULT 0,
                    hulu_count INTEGER NOT NULL DEFAULT 0,
                    view_count INTEGER NOT NULL DEFAULT 0,
                    post_count INTEGER NOT NULL DEFAULT 0,
                    can_view_content INTEGER NOT NULL DEFAULT 1,
                    content_denied_reason TEXT NOT NULL DEFAULT '',
                    folders_json TEXT NOT NULL DEFAULT '[]',
                    topics_json TEXT NOT NULL DEFAULT '[]',
                    attachments_json TEXT NOT NULL DEFAULT '[]',
                    synced_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS strategy_cards (
                    thread_id TEXT PRIMARY KEY,
                    market TEXT NOT NULL DEFAULT '其他',
                    asset_type TEXT NOT NULL DEFAULT '完整策略',
                    one_liner TEXT NOT NULL DEFAULT '',
                    core_logic TEXT NOT NULL DEFAULT '',
                    key_factors_json TEXT NOT NULL DEFAULT '[]',
                    key_params TEXT NOT NULL DEFAULT '',
                    backtest_scope TEXT NOT NULL DEFAULT '',
                    health_status TEXT NOT NULL DEFAULT 'green',
                    errata_notes_json TEXT NOT NULL DEFAULT '[]',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    recommended_folder TEXT NOT NULL DEFAULT '',
                    user_status TEXT NOT NULL DEFAULT 'todo',
                    user_note TEXT NOT NULL DEFAULT '',
                    archaeologized_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS kv_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            # Normalize any legacy taxonomy strings in existing SQLite databases
            for old_m, new_m in LEGACY_MARKET_MAP.items():
                conn.execute("UPDATE strategy_cards SET market = ? WHERE market = ?", (new_m, old_m))
            for old_a, new_a in LEGACY_ASSET_TYPE_MAP.items():
                conn.execute("UPDATE strategy_cards SET asset_type = ? WHERE asset_type = ?", (new_a, old_a))

    def set_meta(self, key: str, value: Any) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO kv_meta (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (key, json.dumps(value, ensure_ascii=False), _now_iso()),
            )

    def get_meta(self, key: str, default: Any = None) -> Any:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM kv_meta WHERE key = ?", (key,)).fetchone()
        if not row:
            return default
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return default

    def upsert_folders(self, items: list[dict[str, Any]]) -> int:
        now = _now_iso()
        count = 0
        with self._connect() as conn:
            for f in items:
                fid = str(f.get("id") or "").strip()
                if not fid:
                    continue
                conn.execute(
                    """
                    INSERT INTO folders (id, name, description, thread_count, is_default, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        name = excluded.name,
                        description = excluded.description,
                        thread_count = excluded.thread_count,
                        is_default = excluded.is_default,
                        updated_at = excluded.updated_at
                    """,
                    (
                        fid,
                        str(f.get("name") or f"收藏夹 {fid}"),
                        str(f.get("description") or ""),
                        int(f.get("thread_count") or 0),
                        1 if f.get("is_default") else 0,
                        now,
                    ),
                )
                count += 1
        return count

    def list_folders(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM folders ORDER BY is_default DESC, thread_count DESC, name ASC"
            ).fetchall()
        return [
            {
                "id": r["id"],
                "name": r["name"],
                "description": r["description"],
                "thread_count": r["thread_count"],
                "is_default": bool(r["is_default"]),
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]

    def upsert_favorites(self, items: list[dict[str, Any]]) -> int:
        now = _now_iso()
        count = 0
        with self._connect() as conn:
            for item in items:
                tid = str(item.get("id") or item.get("thread_id") or "").strip()
                if not tid:
                    continue
                cat = item.get("category") if isinstance(item.get("category"), dict) else {}
                author = item.get("author") if isinstance(item.get("author"), dict) else {}
                folders = item.get("folders") if isinstance(item.get("folders"), list) else []
                topics = item.get("topics") if isinstance(item.get("topics"), list) else []

                # Union-merge folders so folder-scoped sync or thread() upsert never drops existing folder tags
                existing_row = conn.execute(
                    "SELECT folders_json FROM favorite_threads WHERE thread_id = ?",
                    (tid,),
                ).fetchone()
                merged_folders: list[dict[str, Any]] = []
                by_name: dict[str, dict[str, Any]] = {}
                prev_folders = json.loads(existing_row["folders_json"] or "[]") if existing_row else []
                for f_entry in [*prev_folders, *folders]:
                    if not isinstance(f_entry, dict):
                        continue
                    fname = str(f_entry.get("name") or "").strip()
                    if not fname:
                        continue
                    if fname not in by_name or (by_name[fname].get("id") is None and f_entry.get("id") is not None):
                        by_name[fname] = {"id": f_entry.get("id"), "name": fname}
                merged_folders = list(by_name.values())

                conn.execute(
                    """
                    INSERT INTO favorite_threads
                        (thread_id, title, url, category_name, author_name,
                         created_at, last_posted_at, favorited_at, is_essence,
                         vote_count, hulu_count, view_count, post_count,
                         can_view_content, content_denied_reason,
                         folders_json, topics_json, synced_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(thread_id) DO UPDATE SET
                        title = excluded.title,
                        url = excluded.url,
                        category_name = CASE WHEN excluded.category_name != '' THEN excluded.category_name ELSE favorite_threads.category_name END,
                        author_name = CASE WHEN excluded.author_name != '' THEN excluded.author_name ELSE favorite_threads.author_name END,
                        last_posted_at = CASE WHEN excluded.last_posted_at != '' THEN excluded.last_posted_at ELSE favorite_threads.last_posted_at END,
                        favorited_at = CASE WHEN excluded.favorited_at != '' THEN excluded.favorited_at ELSE favorite_threads.favorited_at END,
                        is_essence = excluded.is_essence,
                        vote_count = excluded.vote_count,
                        hulu_count = excluded.hulu_count,
                        view_count = excluded.view_count,
                        post_count = excluded.post_count,
                        can_view_content = excluded.can_view_content,
                        content_denied_reason = excluded.content_denied_reason,
                        folders_json = excluded.folders_json,
                        topics_json = CASE WHEN excluded.topics_json != '[]' THEN excluded.topics_json ELSE favorite_threads.topics_json END,
                        synced_at = excluded.synced_at
                    """,
                    (
                        tid,
                        str(item.get("title") or ""),
                        str(item.get("url") or f"https://bbs.quantclass.cn/thread/{tid}"),
                        str(cat.get("name") or item.get("category_name") or ""),
                        str(author.get("username") or item.get("author_name") or ""),
                        str(item.get("created_at") or ""),
                        str(item.get("last_posted_at") or ""),
                        str(item.get("favorited_at") or ""),
                        1 if item.get("is_essence") else 0,
                        int(item.get("vote_count") or 0),
                        int(item.get("hulu_count") or 0),
                        int(item.get("view_count") or 0),
                        int(item.get("post_count") or 0),
                        1 if item.get("can_view_content", True) else 0,
                        str(item.get("content_denied_reason") or ""),
                        json.dumps(merged_folders, ensure_ascii=False),
                        json.dumps([t.get("name") if isinstance(t, dict) else str(t) for t in topics], ensure_ascii=False),
                        now,
                    ),
                )
                count += 1
        return count

    def update_thread_attachments(self, thread_id: str, attachments: list[dict[str, Any]]) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE favorite_threads SET attachments_json = ? WHERE thread_id = ?",
                (json.dumps(attachments, ensure_ascii=False), str(thread_id)),
            )

    def append_folder_to_thread(self, thread_id: str, folder_name: str) -> None:
        with self._connect() as conn:
            row = conn.execute("SELECT folders_json FROM favorite_threads WHERE thread_id = ?", (str(thread_id),)).fetchone()
            if not row:
                return
            folders = json.loads(row["folders_json"] or "[]")
            if not any(str(f.get("name")) == folder_name for f in folders if isinstance(f, dict)):
                folders.append({"id": None, "name": folder_name})
                conn.execute(
                    "UPDATE favorite_threads SET folders_json = ? WHERE thread_id = ?",
                    (json.dumps(folders, ensure_ascii=False), str(thread_id)),
                )

    def upsert_strategy_cards(self, cards: list[dict[str, Any]]) -> int:
        now = _now_iso()
        count = 0
        with self._connect() as conn:
            for c in cards:
                tid = str(c.get("thread_id") or "").strip()
                if not tid:
                    continue
                health = str(c.get("health_status") or "green").lower()
                if health not in HEALTH_STATUS_META:
                    health = "green"
                u_status = str(c.get("user_status") or "todo").lower()
                if u_status not in USER_STATUS_META:
                    u_status = "todo"

                # Ensure thread row exists even if user archaeologized an arbitrary thread
                exists = conn.execute("SELECT 1 FROM favorite_threads WHERE thread_id = ?", (tid,)).fetchone()
                if not exists:
                    conn.execute(
                        """
                        INSERT INTO favorite_threads (thread_id, title, url, synced_at)
                        VALUES (?, ?, ?, ?)
                        """,
                        (tid, str(c.get("title") or f"帖子 #{tid}"), str(c.get("url") or f"https://bbs.quantclass.cn/thread/{tid}"), now),
                    )

                conn.execute(
                    """
                    INSERT INTO strategy_cards
                        (thread_id, market, asset_type, one_liner, core_logic,
                         key_factors_json, key_params, backtest_scope, health_status,
                         errata_notes_json, tags_json, recommended_folder,
                         user_status, user_note, archaeologized_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(thread_id) DO UPDATE SET
                        market = excluded.market,
                        asset_type = excluded.asset_type,
                        one_liner = excluded.one_liner,
                        core_logic = excluded.core_logic,
                        key_factors_json = excluded.key_factors_json,
                        key_params = excluded.key_params,
                        backtest_scope = excluded.backtest_scope,
                        health_status = excluded.health_status,
                        errata_notes_json = excluded.errata_notes_json,
                        tags_json = excluded.tags_json,
                        recommended_folder = excluded.recommended_folder,
                        user_status = CASE WHEN excluded.user_status != 'todo' THEN excluded.user_status ELSE strategy_cards.user_status END,
                        user_note = CASE WHEN excluded.user_note != '' THEN excluded.user_note ELSE strategy_cards.user_note END,
                        updated_at = excluded.updated_at
                    """,
                    (
                        tid,
                        normalize_market(c.get("market")),
                        normalize_asset_type(c.get("asset_type")),
                        str(c.get("one_liner") or ""),
                        str(c.get("core_logic") or ""),
                        json.dumps(c.get("key_factors") or [], ensure_ascii=False),
                        str(c.get("key_params") or ""),
                        str(c.get("backtest_scope") or ""),
                        health,
                        json.dumps(c.get("errata_notes") or [], ensure_ascii=False),
                        json.dumps(c.get("tags") or [], ensure_ascii=False),
                        str(c.get("recommended_folder") or ""),
                        u_status,
                        str(c.get("user_note") or ""),
                        now,
                        now,
                    ),
                )
                count += 1
        return count

    def update_card_user_fields(self, thread_id: str, *, user_status: str | None = None, user_note: str | None = None) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT user_status, user_note FROM strategy_cards WHERE thread_id = ?", (str(thread_id),)).fetchone()
            if not row:
                return False
            new_status = user_status if (user_status in USER_STATUS_META) else row["user_status"]
            new_note = user_note if user_note is not None else row["user_note"]
            conn.execute(
                "UPDATE strategy_cards SET user_status = ?, user_note = ?, updated_at = ? WHERE thread_id = ?",
                (new_status, new_note, _now_iso(), str(thread_id)),
            )
            return True

    def list_vault_items(
        self,
        *,
        folder_name: str | None = None,
        market: str | None = None,
        health_status: str | None = None,
        archived_only: bool = False,
        unarchived_only: bool = False,
        query: str | None = None,
        thread_ids: list[str] | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    ft.*,
                    sc.market,
                    sc.asset_type,
                    sc.one_liner,
                    sc.core_logic,
                    sc.key_factors_json,
                    sc.key_params,
                    sc.backtest_scope,
                    sc.health_status,
                    sc.errata_notes_json,
                    sc.tags_json,
                    sc.recommended_folder,
                    sc.user_status,
                    sc.user_note,
                    sc.archaeologized_at
                FROM favorite_threads ft
                LEFT JOIN strategy_cards sc ON ft.thread_id = sc.thread_id
                ORDER BY
                    CASE WHEN sc.archaeologized_at IS NOT NULL THEN 0 ELSE 1 END,
                    ft.vote_count DESC,
                    ft.favorited_at DESC
                LIMIT ?
                """,
                (max(1, min(1000, int(limit))),),
            ).fetchall()

        id_set = {str(t).strip() for t in thread_ids} if thread_ids else None
        q = query.strip().lower() if query and query.strip() else None

        items: list[dict[str, Any]] = []
        for r in rows:
            tid = r["thread_id"]
            if id_set is not None and tid not in id_set:
                continue
            has_card = r["archaeologized_at"] is not None
            if archived_only and not has_card:
                continue
            if unarchived_only and has_card:
                continue

            folders = json.loads(r["folders_json"] or "[]")
            folder_names = [str(f.get("name") or "") for f in folders if isinstance(f, dict)]
            if folder_name and folder_name not in folder_names:
                continue
            norm_m = normalize_market(r["market"]) if has_card else None
            if market and norm_m != market:
                continue
            if health_status and r["health_status"] != health_status:
                continue

            card = None
            if has_card:
                h_code = r["health_status"] or "green"
                card = {
                    "market": norm_m or "其他",
                    "asset_type": normalize_asset_type(r["asset_type"]),
                    "one_liner": r["one_liner"],
                    "core_logic": r["core_logic"],
                    "key_factors": json.loads(r["key_factors_json"] or "[]"),
                    "key_params": r["key_params"],
                    "backtest_scope": r["backtest_scope"],
                    "health_status": h_code,
                    "health_label": HEALTH_STATUS_META.get(h_code, HEALTH_STATUS_META["green"])["label"],
                    "errata_notes": json.loads(r["errata_notes_json"] or "[]"),
                    "tags": json.loads(r["tags_json"] or "[]"),
                    "recommended_folder": r["recommended_folder"],
                    "user_status": r["user_status"] or "todo",
                    "user_status_label": USER_STATUS_META.get(r["user_status"] or "todo", "待验证"),
                    "user_note": r["user_note"] or "",
                    "archaeologized_at": r["archaeologized_at"],
                }

            if q:
                haystack = " ".join(
                    [
                        tid,
                        r["title"],
                        r["author_name"],
                        " ".join(folder_names),
                        card["one_liner"] if card else "",
                        card["core_logic"] if card else "",
                        " ".join(card["key_factors"]) if card else "",
                        " ".join(card["tags"]) if card else "",
                    ]
                ).lower()
                if q not in haystack:
                    continue

            items.append(
                {
                    "thread_id": tid,
                    "title": r["title"],
                    "url": r["url"],
                    "category_name": r["category_name"],
                    "author_name": r["author_name"],
                    "created_at": r["created_at"],
                    "last_posted_at": r["last_posted_at"],
                    "favorited_at": r["favorited_at"],
                    "is_essence": bool(r["is_essence"]),
                    "vote_count": r["vote_count"],
                    "hulu_count": r["hulu_count"],
                    "view_count": r["view_count"],
                    "post_count": r["post_count"],
                    "can_view_content": bool(r["can_view_content"]),
                    "content_denied_reason": r["content_denied_reason"],
                    "folders": folders,
                    "topics": json.loads(r["topics_json"] or "[]"),
                    "attachments": json.loads(r["attachments_json"] or "[]"),
                    "archived": has_card,
                    "card": card,
                }
            )
        return items
