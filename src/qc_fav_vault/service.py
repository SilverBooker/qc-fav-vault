"""Core business orchestration for qc-fav-vault (L1 catalog sync + L2 smart archaeology)."""

from __future__ import annotations

import re
from typing import Any

from .config import (
    ASSET_TYPE_OPTIONS,
    HEALTH_STATUS_META,
    MARKET_OPTIONS,
    MAX_BATCH_ARCHAEOLOGY,
    MAX_COMMENT_FLOORS,
    MAX_FAVORITES_SYNC_PAGES,
    USER_STATUS_META,
    VOTE_MEANINGS,
)
from .exporter import export_cards_to_markdown
from .qc_bridge import QcBridge
from .storage import FavVaultStorage, _now_iso

# Signals that a reply floor is high-value technical feedback rather than generic applause
SIGNAL_KEYWORDS = (
    "未来函数", "过拟合", "滑点", "费率", "资金费率", "失效", "回撤", "实盘", "报错",
    "bug", "BUG", "修复", "修正", "补丁", "更新", "参数", "代码", "公式", "逻辑",
    "样本外", "复现", "收益", "夏普", "分箱", "IC", "持仓", "仓位", "过滤", "偏移",
    "问题", "建议", "注意", "坑", "改进", "优化", "测试", "对比", "为什么", "请教",
)

WATER_PATTERNS = re.compile(
    r"^[\s\d!！。.~～?？,，]*(?:感谢|谢谢|学习了|太强了|牛逼|牛|厉害|赞|支持|mark|收藏|前排|打卡|666|nb|顶|好帖|拜读|受益匪浅|醍醐灌顶|大佬|神|围观|蹲|来学|冲|\+1)+[\s\d!！。.~～?？,，]*$",
    re.IGNORECASE,
)


EMOJI_MD_RE = re.compile(r"!?\[[^\]]*\]\(https?://bbs\.quantclass\.cn/emoji/[^)]+\)")
IMG_MD_RE = re.compile(r"!\[[^\]]*\]\(https?://bbs\.quantclass\.cn/api/v3/threads/[^)]+\)")


def _strip_emoji_and_whitespace(text: str) -> str:
    cleaned = EMOJI_MD_RE.sub("", text)
    cleaned = re.sub(r"\\([\-*#`\[\]()_>])", r"\1", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _is_substantive_post(post: dict[str, Any], author_username: str) -> bool:
    """Filter low-signal applause replies (including emoji-padded ones) to save ~80% context tokens."""
    raw = str(post.get("content_markdown") or "").strip()
    if not raw:
        return False
    text = _strip_emoji_and_whitespace(raw)
    if not text:
        return False
    p_author = post.get("author") if isinstance(post.get("author"), dict) else {}
    if author_username and str(p_author.get("username") or "") == author_username:
        return True
    if any(kw in text for kw in SIGNAL_KEYWORDS):
        return True
    if len(text) <= 22 and WATER_PATTERNS.match(text):
        return False
    if int(post.get("comment_count") or 0) > 0 and len(text) >= 12:
        return True
    return len(text) >= 26


class FavVaultService:
    """Orchestrates L1 zero-token favorite catalog sync and L2 structured archaeology."""

    def __init__(self, bridge: QcBridge | None = None, storage: FavVaultStorage | None = None) -> None:
        self.bridge = bridge or QcBridge()
        self.storage = storage or FavVaultStorage()

    def build_dashboard_state(
        self,
        *,
        active_tab: str = "vault",
        auto_seed: bool = True,
        folder_name: str | None = None,
        market: str | None = None,
        health_status: str | None = None,
        query: str | None = None,
        max_items: int | None = None,
    ) -> dict[str, Any]:
        qc_info = self.bridge.check_installed()
        all_items = self.storage.list_vault_items(limit=600)
        seed_warning: str | None = None

        if auto_seed and not all_items and qc_info["installed"]:
            # Fast initial L1 sync: folders + first 3 pages (90 favorites) so first launch feels instant
            sync_res = self.sync_favorite_catalog(max_pages=3)
            if not sync_res.get("ok"):
                seed_warning = sync_res.get("error")
            all_items = self.storage.list_vault_items(limit=600)

        filtered = self.storage.list_vault_items(
            folder_name=folder_name,
            market=market,
            health_status=health_status,
            query=query,
            limit=600,
        )
        items_truncated = False
        returned_items = filtered
        if max_items is not None and len(filtered) > max_items:
            returned_items = filtered[:max_items]
            items_truncated = True

        archived_count = sum(1 for i in all_items if i["archived"])
        health_counts = {"green": 0, "yellow": 0, "red": 0}
        market_counts: dict[str, int] = {}
        for i in all_items:
            c = i.get("card")
            if c:
                h = c.get("health_status") or "green"
                if h in health_counts:
                    health_counts[h] += 1
                m = c.get("market") or "其他"
                market_counts[m] = market_counts.get(m, 0) + 1

        sync_meta = self.storage.get_meta("sync_meta", {}) or {}
        online_total = sync_meta.get("online_total")
        online_total_int = int(online_total) if isinstance(online_total, int) and online_total > 0 else None
        has_more_online = bool(
            sync_meta.get("has_more", False)
            or (online_total_int is not None and len(all_items) < online_total_int)
        )
        folders = self.storage.list_folders()

        return {
            "app": "qc-fav-vault",
            "activeTab": active_tab if active_tab in ("vault", "archaeology", "compare") else "vault",
            "qcStatus": {
                "installed": qc_info["installed"],
                "path": qc_info["path"],
                "warning": seed_warning,
            },
            "stats": {
                "totalFavorites": len(all_items),
                "onlineTotal": online_total_int,
                "filteredCount": len(filtered),
                "returnedCount": len(returned_items),
                "itemsTruncated": items_truncated,
                "archivedCount": archived_count,
                "pendingCount": max(0, len(all_items) - archived_count),
                "folderCount": len(folders),
                "healthCounts": health_counts,
                "marketCounts": market_counts,
                "hasMoreOnline": has_more_online,
                "lastSyncedAt": sync_meta.get("synced_at"),
            },
            "taxonomy": {
                "markets": MARKET_OPTIONS,
                "assetTypes": ASSET_TYPE_OPTIONS,
                "healthMeta": HEALTH_STATUS_META,
                "userStatusMeta": USER_STATUS_META,
                "voteMeanings": VOTE_MEANINGS,
            },
            "folders": folders,
            "items": returned_items,
        }

    def preview_thread_errata(self, thread_id: str) -> dict[str, Any]:
        """0-token UI preview of a single thread's body excerpt, attachments, and filtered comments."""
        res = self.fetch_archaeology_bundle(thread_ids=[thread_id], max_body_chars=2400, include_comments=True)
        if not res.get("ok") or not res.get("bundles"):
            return {"ok": False, "error": res.get("error") or "预览失败"}
        bundle = res["bundles"][0]
        return {"ok": bool(bundle.get("ok")), "bundle": bundle, "error": bundle.get("error")}

    def sync_favorite_catalog(
        self,
        *,
        folder_id: str | int | None = None,
        max_pages: int = 15,
        dashboard_max_items: int | None = None,
    ) -> dict[str, Any]:
        """L1 zero-token sync: pulls user's own favorite folders and visible favorite thread summaries."""
        safe_pages = max(1, min(MAX_FAVORITES_SYNC_PAGES, int(max_pages)))

        # 1. Sync folders
        folders_collected: list[dict[str, Any]] = []
        f_offset: int | None = None
        for _ in range(5):
            f_res = self.bridge.favorite_folders(limit=30, offset=f_offset)
            if not f_res.ok:
                return {
                    "ok": False,
                    "error": f_res.error or "获取收藏夹列表失败",
                    "error_code": f_res.error_code,
                    "retryable": f_res.retryable,
                    "notice": f_res.notice,
                    "dashboard": self.build_dashboard_state(active_tab="vault", auto_seed=False),
                }
            batch = f_res.data if isinstance(f_res.data, list) else []
            folders_collected.extend(batch)
            lm = f_res.meta.get("list") if isinstance(f_res.meta.get("list"), dict) else {}
            if not lm.get("has_more") or lm.get("next_offset") is None:
                break
            f_offset = int(lm["next_offset"])
        self.storage.upsert_folders(folders_collected)

        # 2. Sync favorites pages strictly via server next_offset
        favs_collected: list[dict[str, Any]] = []
        next_offset: int | None = None
        has_more = False
        pages_fetched = 0
        online_total_reported: int | None = None
        for _ in range(safe_pages):
            res = self.bridge.favorites(folder_id=folder_id, limit=30, offset=next_offset)
            if not res.ok:
                return {
                    "ok": False,
                    "error": res.error or "拉取收藏帖列表失败",
                    "error_code": res.error_code,
                    "retryable": res.retryable,
                    "notice": res.notice,
                    "synced_so_far": len(favs_collected),
                    "dashboard": self.build_dashboard_state(active_tab="vault", auto_seed=False),
                }
            pages_fetched += 1
            batch = res.data if isinstance(res.data, list) else []
            favs_collected.extend(batch)
            lm = res.meta.get("list") if isinstance(res.meta.get("list"), dict) else {}
            if folder_id is None and isinstance(lm.get("total"), int):
                online_total_reported = int(lm["total"])
            has_more = bool(lm.get("has_more", False))
            raw_next = lm.get("next_offset")
            if not has_more or raw_next is None:
                break
            next_offset = int(raw_next)

        saved = self.storage.upsert_favorites(favs_collected)
        now_str = _now_iso()
        prev_meta = self.storage.get_meta("sync_meta", {}) or {}
        if folder_id is None:
            self.storage.set_meta(
                "sync_meta",
                {
                    "synced_at": now_str,
                    "pages_fetched": pages_fetched,
                    "synced_count": saved,
                    "has_more": has_more,
                    "online_total": online_total_reported if online_total_reported is not None else prev_meta.get("online_total"),
                    "folder_id": None,
                },
            )
        else:
            # Folder-scoped sync MUST NOT clobber global `has_more` or `online_total`
            folder_meta = self.storage.get_meta("folder_sync_meta", {}) or {}
            folder_meta[str(folder_id)] = {
                "synced_at": now_str,
                "synced_count": saved,
                "has_more": has_more,
            }
            self.storage.set_meta("folder_sync_meta", folder_meta)
            total_local = len(self.storage.list_vault_items(limit=1000))
            known_online = prev_meta.get("online_total")
            global_has_more = (
                bool(total_local < int(known_online))
                if isinstance(known_online, int) and known_online > 0
                else bool(prev_meta.get("has_more", False))
            )
            self.storage.set_meta(
                "sync_meta",
                {
                    **prev_meta,
                    "synced_at": now_str,
                    "has_more": global_has_more,
                },
            )
        return {
            "ok": True,
            "folders_synced": len(folders_collected),
            "favorites_synced": saved,
            "pages_fetched": pages_fetched,
            "has_more": has_more,
            "dashboard": self.build_dashboard_state(active_tab="vault", auto_seed=False, max_items=dashboard_max_items),
        }

    def fetch_archaeology_bundle(
        self,
        *,
        thread_ids: list[str],
        max_body_chars: int = 4500,
        include_comments: bool = True,
    ) -> dict[str, Any]:
        """L2 smart archaeology bundle: reads OP markdown + attachments + oldest/latest substantive posts & comments."""
        clean_ids: list[str] = []
        for tid in thread_ids:
            s = str(tid).strip()
            if s and s not in clean_ids:
                clean_ids.append(s)
        if not clean_ids:
            return {"ok": False, "error": "请提供至少 1 个帖子 ID（建议每批 3~10 篇）。"}
        if len(clean_ids) > MAX_BATCH_ARCHAEOLOGY:
            clean_ids = clean_ids[:MAX_BATCH_ARCHAEOLOGY]

        bundles: list[dict[str, Any]] = []
        denied_ids: list[str] = []

        for tid in clean_ids:
            t_res = self.bridge.thread(tid)
            if not t_res.ok or not isinstance(t_res.data, dict):
                denied_ids.append(tid)
                bundles.append(
                    {
                        "thread_id": tid,
                        "ok": False,
                        "access_denied": True,
                        "error": t_res.error or "无权读取该帖正文或读取失败（已按官方护栏立即停止）",
                    }
                )
                continue

            td = t_res.data
            if td.get("can_view_content") is False:
                denied_ids.append(tid)
                self.storage.upsert_favorites([td])
                bundles.append(
                    {
                        "thread_id": tid,
                        "ok": False,
                        "access_denied": True,
                        "title": td.get("title"),
                        "error": td.get("content_denied_reason") or "当前账号无权查看该帖正文，已立即停止读取。",
                    }
                )
                continue

            self.storage.upsert_favorites([td])
            author = td.get("author") if isinstance(td.get("author"), dict) else {}
            author_name = str(author.get("username") or "")
            post_count = int(td.get("post_count") or 0)

            # Attachments metadata only (never bulk-download)
            att_res = self.bridge.attachments(tid)
            attachments = att_res.data if (att_res.ok and isinstance(att_res.data, list)) else []
            if attachments:
                self.storage.update_thread_attachments(tid, attachments)

            # Fetch oldest + latest posts for errata & out-of-sample feedback
            raw_posts: dict[str, dict[str, Any]] = {}
            oldest_res = self.bridge.posts(tid, order="oldest", limit=15)
            if oldest_res.ok and isinstance(oldest_res.data, list):
                for p in oldest_res.data:
                    pid = str(p.get("id") or "")
                    if pid:
                        raw_posts[pid] = {**p, "_window": "oldest"}

            if post_count > 15:
                latest_res = self.bridge.posts(tid, order="latest", limit=15)
                if latest_res.ok and isinstance(latest_res.data, list):
                    for p in latest_res.data:
                        pid = str(p.get("id") or "")
                        if pid and pid not in raw_posts:
                            raw_posts[pid] = {**p, "_window": "latest"}

            substantive_posts: list[dict[str, Any]] = []
            filtered_out = 0
            comment_floors_expanded = 0

            for pid, p in raw_posts.items():
                if not _is_substantive_post(p, author_name):
                    filtered_out += 1
                    continue
                p_author = p.get("author") if isinstance(p.get("author"), dict) else {}
                p_author_name = str(p_author.get("username") or "")
                nested_comments: list[dict[str, Any]] = []
                if include_comments and int(p.get("comment_count") or 0) > 0 and comment_floors_expanded < MAX_COMMENT_FLOORS:
                    c_res = self.bridge.comments(pid, order="oldest", limit=12)
                    comment_floors_expanded += 1
                    if c_res.ok and isinstance(c_res.data, list):
                        for cm in c_res.data:
                            cm_author = cm.get("author") if isinstance(cm.get("author"), dict) else {}
                            nested_comments.append(
                                {
                                    "id": str(cm.get("id") or ""),
                                    "author": str(cm_author.get("username") or ""),
                                    "created_at": str(cm.get("created_at") or ""),
                                    "content": _strip_emoji_and_whitespace(str(cm.get("content_markdown") or cm.get("content") or ""))[:360],
                                }
                            )

                substantive_posts.append(
                    {
                        "post_id": pid,
                        "window": p.get("_window"),
                        "author": p_author_name,
                        "is_op": bool(author_name and p_author_name == author_name),
                        "created_at": str(p.get("created_at") or ""),
                        "content": _strip_emoji_and_whitespace(str(p.get("content_markdown") or ""))[:700],
                        "comments": nested_comments,
                    }
                )

            raw_body = str(td.get("content_markdown") or "")
            body_md = _strip_emoji_and_whitespace(IMG_MD_RE.sub("[图片]", raw_body))
            bundles.append(
                {
                    "thread_id": tid,
                    "ok": True,
                    "title": str(td.get("title") or ""),
                    "url": str(td.get("url") or f"https://bbs.quantclass.cn/thread/{tid}"),
                    "author": author_name,
                    "category": (td.get("category") or {}).get("name") if isinstance(td.get("category"), dict) else "",
                    "is_essence": bool(td.get("is_essence")),
                    "essence_reasons": td.get("essence_reasons") or [],
                    "vote_count": int(td.get("vote_count") or 0),
                    "post_count": post_count,
                    "image_count": int(td.get("image_count") or 0),
                    "body_markdown": body_md[: max(1000, min(12000, int(max_body_chars)))],
                    "body_truncated": len(body_md) > max_body_chars,
                    "attachments": attachments,
                    "substantive_posts": substantive_posts[:16],
                    "water_posts_filtered": filtered_out,
                }
            )

        return {
            "ok": True,
            "requested_count": len(clean_ids),
            "readable_count": sum(1 for b in bundles if b.get("ok")),
            "denied_ids": denied_ids,
            "bundles": bundles,
            "taxonomy": {
                "markets": MARKET_OPTIONS,
                "assetTypes": ASSET_TYPE_OPTIONS,
                "healthMeta": HEALTH_STATUS_META,
            },
        }

    def upsert_strategy_cards(self, cards: list[dict[str, Any]]) -> dict[str, Any]:
        if not cards:
            return {"ok": False, "error": "cards 列表不能为空"}
        saved = self.storage.upsert_strategy_cards(cards)
        return {
            "ok": True,
            "saved_count": saved,
            "dashboard": self.build_dashboard_state(active_tab="vault", auto_seed=False),
        }

    def update_user_card_state(
        self,
        *,
        thread_id: str,
        user_status: str | None = None,
        user_note: str | None = None,
    ) -> dict[str, Any]:
        ok = self.storage.update_card_user_fields(thread_id, user_status=user_status, user_note=user_note)
        if not ok:
            return {"ok": False, "error": f"帖子 #{thread_id} 尚未整理笔记，请先整理后再更新进度。"}
        return {
            "ok": True,
            "thread_id": str(thread_id),
            "dashboard": self.build_dashboard_state(active_tab="vault", auto_seed=False),
        }

    def export_markdown(self, *, thread_ids: list[str] | None = None, output_dir: str | None = None) -> dict[str, Any]:
        items = self.storage.list_vault_items(thread_ids=thread_ids, archived_only=True, limit=500)
        return export_cards_to_markdown(items, output_dir=output_dir)

    def confirm_sync_to_bbs_folder(
        self,
        *,
        thread_ids: list[str],
        folder_name: str,
        confirmed: bool = False,
        confirm_create: bool = False,
    ) -> dict[str, Any]:
        """Additive-only online folder sync via `fav-by-name`. NEVER calls `unfav`."""
        clean_folder = folder_name.strip()
        clean_ids = [str(t).strip() for t in thread_ids if str(t).strip()]
        if not clean_folder or not clean_ids:
            return {"ok": False, "error": "请提供目标收藏夹名称（folder_name）和至少 1 个帖子 ID。"}

        existing_names = {f["name"] for f in self.storage.list_folders()}
        will_create_folder = clean_folder not in existing_names

        if not confirmed:
            return {
                "ok": False,
                "status": "confirmation_required",
                "action": "sync_to_bbs_folder",
                "preview": {
                    "folder_name": clean_folder,
                    "will_create_folder": will_create_folder,
                    "thread_ids": clean_ids,
                    "count": len(clean_ids),
                    "safety_note": "只会新增到目标收藏夹，不会动你原来收藏夹里的内容（不调用 unfav）。",
                },
                "message": (
                    f"确认把这 {len(clean_ids)} 篇加入线上收藏夹「{clean_folder}」吗？"
                    + ("（没有这个夹，确认后会自动新建）" if will_create_folder else "")
                ),
            }

        results: list[dict[str, Any]] = []
        succeeded = 0
        for tid in clean_ids:
            res = self.bridge.fav_by_name(
                tid,
                clean_folder,
                confirmed=True,
                confirm_create=bool(confirm_create or will_create_folder),
            )
            if res.ok:
                succeeded += 1
                self.storage.append_folder_to_thread(tid, clean_folder)
                will_create_folder = False  # created on first success
            results.append(
                {
                    "thread_id": tid,
                    "ok": res.ok,
                    "error": res.error,
                    "notice": res.notice,
                }
            )
        return {
            "ok": succeeded == len(clean_ids),
            "succeeded": succeeded,
            "total": len(clean_ids),
            "folder_name": clean_folder,
            "results": results,
            "dashboard": self.build_dashboard_state(active_tab="vault", auto_seed=False),
        }

    def confirm_vote_thread(
        self,
        *,
        thread_id: str,
        amount: int,
        confirmed: bool = False,
    ) -> dict[str, Any]:
        tid = str(thread_id).strip()
        if amount not in (1, 2, 3):
            return {"ok": False, "error": "投籽数必须为 1、2 或 3。", "vote_meanings": VOTE_MEANINGS}

        if not confirmed:
            status_res = self.bridge.vote_status(tid)
            voted = bool((status_res.data or {}).get("voted")) if (status_res.ok and isinstance(status_res.data, dict)) else None
            return {
                "ok": False,
                "status": "confirmation_required",
                "action": "vote",
                "preview": {
                    "thread_id": tid,
                    "amount": amount,
                    "meaning": VOTE_MEANINGS[amount],
                    "all_meanings": VOTE_MEANINGS,
                    "already_voted": voted,
                },
                "message": (
                    f"请确认是否给帖子 #{tid} 投出 **{VOTE_MEANINGS[amount]}**？"
                    "（1=很有帮助，2=受益匪浅，3=醍醐灌顶）"
                ),
            }

        res = self.bridge.vote(tid, amount, confirmed=True)
        return {
            "ok": res.ok,
            "thread_id": tid,
            "amount": amount,
            "meaning": VOTE_MEANINGS[amount],
            "data": res.data,
            "error": res.error,
            "retryable": res.retryable,
            "outcome": res.outcome,
            "notice": res.notice,
        }
