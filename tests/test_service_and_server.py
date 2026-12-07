"""End-to-end tests for FavVaultService, water-post filter, MCPServer metadata, and Web Fallback."""

from __future__ import annotations

import asyncio
import json
import urllib.request
from pathlib import Path
from typing import Any

from qc_fav_vault.config import APP_MIME_TYPE, APP_URI
from qc_fav_vault.qc_bridge import QcBridge, QcResult
from qc_fav_vault.server import create_server
from qc_fav_vault.service import FavVaultService
from qc_fav_vault.storage import FavVaultStorage


class FakeFavQcBridge(QcBridge):
    def __init__(self) -> None:
        super().__init__(qc_bin="/fake/qc")
        self.calls: list[tuple[str, Any]] = []

    def check_installed(self) -> dict[str, Any]:
        return {"installed": True, "path": "/fake/qc"}

    def favorite_folders(self, limit: int = 30, offset: int | None = None) -> QcResult:
        return QcResult(
            ok=True,
            data=[{"id": 9126, "name": "因子库", "thread_count": 2, "is_default": False}],
            meta={"list": {"has_more": False}},
        )

    def favorites(self, *, folder_id: str | int | None = None, limit: int = 30, offset: int | None = None) -> QcResult:
        meta = (
            {"list": {"has_more": False, "total": 10}}
            if folder_id is None
            else {"list": {"has_more": False, "total": 2}}
        )
        return QcResult(
            ok=True,
            data=[
                {
                    "id": "51574",
                    "title": "选币收益分析小工具",
                    "url": "https://bbs.quantclass.cn/thread/51574",
                    "category": {"id": 1, "name": "策略分享会"},
                    "author": {"id": 1, "username": "凯凯凯"},
                    "is_essence": True,
                    "vote_count": 290,
                    "post_count": 20,
                    "can_view_content": True,
                    "folders": [{"id": 9126, "name": "因子库"}],
                },
                {
                    "id": "99999",
                    "title": "无权访问的专享帖",
                    "url": "https://bbs.quantclass.cn/thread/99999",
                    "can_view_content": False,
                    "content_denied_reason": "需要对应专享权限",
                    "folders": [{"id": 9126, "name": "因子库"}],
                },
            ],
            meta=meta,
        )

    def thread(self, thread_id: str) -> QcResult:
        self.calls.append(("thread", thread_id))
        if thread_id == "99999":
            return QcResult(
                ok=True,
                data={"id": "99999", "title": "无权访问的专享帖", "can_view_content": False, "content_denied_reason": "无权限"},
                meta={},
            )
        return QcResult(
            ok=True,
            data={
                "id": thread_id,
                "title": "选币收益分析小工具",
                "url": f"https://bbs.quantclass.cn/thread/{thread_id}",
                "author": {"id": 1, "username": "凯凯凯"},
                "category": {"id": 1, "name": "策略分享会"},
                "is_essence": True,
                "vote_count": 290,
                "post_count": 20,
                "can_view_content": True,
                "content_markdown": "# 选币收益分析\n核心逻辑：单利归因对比。",
                "image_count": 2,
                "essence_reasons": ["实用工具"],
            },
            meta={},
        )

    def attachments(self, thread_id: str) -> QcResult:
        self.calls.append(("attachments", thread_id))
        return QcResult(ok=True, data=[{"id": "304085", "file_name": "select_analysis.py", "file_size": 23966}], meta={})

    def posts(self, thread_id: str, *, order: str = "oldest", limit: int = 15, offset: int | None = None) -> QcResult:
        self.calls.append(("posts", (thread_id, order)))
        if order == "oldest":
            return QcResult(
                ok=True,
                data=[
                    {"id": "p1", "author": {"username": "路人A"}, "content_markdown": "感谢分享666", "created_at": "2025-01-01", "comment_count": 0},
                    {"id": "p2", "author": {"username": "硬核B"}, "content_markdown": "注意：回测里如果未扣资金费率，空头收益会被明显高估，建议加参数补丁。", "created_at": "2025-01-02", "comment_count": 1},
                ],
                meta={},
            )
        return QcResult(
            ok=True,
            data=[
                {"id": "p3", "author": {"username": "凯凯凯"}, "content_markdown": "更新：已修复单利与复利统计口径 bug", "created_at": "2025-06-01", "comment_count": 0},
            ],
            meta={},
        )

    def comments(self, post_id: str, *, order: str = "oldest", limit: int = 15) -> QcResult:
        self.calls.append(("comments", post_id))
        return QcResult(
            ok=True,
            data=[{"id": "c1", "author": {"username": "凯凯凯"}, "content_markdown": "感谢指正，v2 已补上费率开关", "created_at": "2025-01-03"}],
            meta={},
        )

    def fav_by_name(self, thread_id: str, folder_name: str, *, confirmed: bool = False, confirm_create: bool = False) -> QcResult:
        if not confirmed:
            return super().fav_by_name(thread_id, folder_name, confirmed=False)
        self.calls.append(("fav_by_name", (thread_id, folder_name, confirm_create)))
        return QcResult(ok=True, data={"folder": folder_name}, meta={})

    def vote_status(self, thread_id: str) -> QcResult:
        return QcResult(ok=True, data={"voted": False}, meta={})

    def vote(self, thread_id: str, amount: int, *, confirmed: bool = False) -> QcResult:
        if not confirmed:
            return super().vote(thread_id, amount, confirmed=False)
        self.calls.append(("vote", (thread_id, amount)))
        return QcResult(ok=True, data={"voted": True, "amount": amount}, meta={})


def test_archaeology_bundle_filters_water_and_stops_on_denied(tmp_path: Path) -> None:
    bridge = FakeFavQcBridge()
    store = FavVaultStorage(tmp_path / "svc.db")
    svc = FavVaultService(bridge=bridge, storage=store)

    sync = svc.sync_favorite_catalog(max_pages=2)
    assert sync["ok"] is True and sync["favorites_synced"] == 2
    assert sync["dashboard"]["stats"]["onlineTotal"] == 10
    assert sync["dashboard"]["stats"]["hasMoreOnline"] is True

    # Folder-scoped sync MUST preserve global onlineTotal=10 and hasMoreOnline=True!
    folder_sync = svc.sync_favorite_catalog(folder_id=9126, max_pages=1)
    assert folder_sync["ok"] is True
    assert folder_sync["dashboard"]["stats"]["onlineTotal"] == 10
    assert folder_sync["dashboard"]["stats"]["hasMoreOnline"] is True

    bundle = svc.fetch_archaeology_bundle(thread_ids=["51574", "99999"])
    assert bundle["ok"] is True
    assert bundle["readable_count"] == 1
    assert bundle["denied_ids"] == ["99999"]
    # Must NOT have called posts/attachments/comments on denied thread 99999
    assert ("posts", ("99999", "oldest")) not in bridge.calls
    assert ("attachments", "99999") not in bridge.calls

    good = bundle["bundles"][0]
    assert good["water_posts_filtered"] == 1  # "感谢分享666" filtered out!
    assert len(good["substantive_posts"]) == 2  # p2 (substantive + nested comment) + p3 (OP update)
    assert good["substantive_posts"][0]["comments"][0]["author"] == "凯凯凯"

    # Preview 0-token single-thread errata + trajectory max_items truncation flag
    preview = svc.preview_thread_errata("51574")
    assert preview["ok"] is True
    assert preview["bundle"]["water_posts_filtered"] == 1
    slim = svc.build_dashboard_state(auto_seed=False, max_items=1)
    assert slim["stats"]["itemsTruncated"] is True
    assert len(slim["items"]) == 1

    # Safe sync requires explicit confirmation
    prev = svc.confirm_sync_to_bbs_folder(thread_ids=["51574"], folder_name="AI归档-工具", confirmed=False)
    assert prev["status"] == "confirmation_required"
    assert prev["preview"]["will_create_folder"] is True
    done = svc.confirm_sync_to_bbs_folder(thread_ids=["51574"], folder_name="AI归档-工具", confirmed=True, confirm_create=True)
    assert done["ok"] is True and done["succeeded"] == 1

    # Vote requires confirmation
    v_prev = svc.confirm_vote_thread(thread_id="51574", amount=3, confirmed=False)
    assert v_prev["status"] == "confirmation_required"
    assert "醍醐灌顶" in v_prev["message"]
    v_done = svc.confirm_vote_thread(thread_id="51574", amount=3, confirmed=True)
    assert v_done["ok"] is True


def test_mcp_server_and_web_fallback(tmp_path: Path) -> None:
    bridge = FakeFavQcBridge()
    store = FavVaultStorage(tmp_path / "mcp.db")
    mcp, _, web = create_server(bridge=bridge, storage=store)

    async def _inspect() -> None:
        tools = await mcp.list_tools()
        tmap = {t.name: t for t in tools}
        assert "open_fav_vault" in tmap
        assert "fetch_archaeology_bundle" in tmap
        assert "app_open_web" in tmap
        open_meta = tmap["open_fav_vault"].model_dump(by_alias=True, exclude_none=True).get("_meta") or {}
        assert open_meta["ui"]["resourceUri"] == APP_URI
        assert len(open_meta["com.google.antigravity/ui"]["entrypoints"]) == 2
        entrypoint_tools = [
            t.name
            for t in tools
            if ((t.model_dump(by_alias=True, exclude_none=True).get("_meta") or {}).get("com.google.antigravity/ui") or {}).get("entrypoints")
        ]
        assert entrypoint_tools == ["open_fav_vault"]

        resources = await mcp.list_resources()
        rmap = {str(r.uri): r for r in resources}
        assert APP_URI in rmap
        assert rmap[APP_URI].model_dump(by_alias=True)["mimeType"] == APP_MIME_TYPE

    asyncio.run(_inspect())

    url = web.ensure_started()
    try:
        with urllib.request.urlopen(url) as resp:
            html = resp.read().decode("utf-8")
            token = json.loads(html.split("window.__QC_WEB_BRIDGE__=")[1].split(";</script>")[0])["token"]
        req = urllib.request.Request(
            f"{url}api/tool/app_get_dashboard",
            data=b'{"active_tab":"vault"}',
            headers={"Content-Type": "application/json", "X-Workbench-Token": token},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            assert body["isError"] is False
            assert body["structuredContent"]["app"] == "qc-fav-vault"
            assert body["structuredContent"]["stats"]["totalFavorites"] == 2
    finally:
        web.shutdown()
