"""MCPServer entry point for qc-fav-vault (SEP-1865 MCP App + Web Fallback)."""

from __future__ import annotations

import sys
from typing import Any, Literal

from mcp import types as mcp_types
from pydantic import BaseModel, ConfigDict, Field

try:
    from mcp.server.mcpserver import MCPServer as _BaseMCPServer
except ImportError:  # pragma: no cover
    from mcp.server.fastmcp import FastMCP as _BaseMCPServer  # type: ignore[no-redef]

from .config import APP_MIME_TYPE, APP_NAME, APP_TITLE, APP_URI, get_static_html_path
from .qc_bridge import QcBridge
from .service import FavVaultService
from .storage import FavVaultStorage
from .web_fallback import LocalWebFallback

SERVER_INSTRUCTIONS = """
量化小论坛「收藏夹整理」（qc-fav-vault）官方合规 MCP App。
标准流程：
1. 先同步目录：调 `open_fav_vault` 或 `sync_favorite_catalog` 把本人的收藏夹目录和帖子列表拉到本地 SQLite。
2. 分批整理笔记：对选中的 3~10 篇帖子调 `fetch_archaeology_bundle(thread_ids=[...])` 一次性拉取正文、附件元信息和去水后的首尾楼层与楼中楼。
3. 写入笔记：严格按原文提炼结构化笔记（含评论区反馈 green=可参考 / yellow=有补充 / red=有坑 及具体楼层），调 `upsert_strategy_cards` 存入本地并更新面板。
4. 护栏：无权看正文的帖子直接跳过，绝不推测拼凑；线上归入收藏夹只走 `confirm_sync_to_bbs_folder`（只增不删，绝不 unfav）；投籽前展示 1/2/3 籽含义并经用户确认。
5. 若当前客户端不支持 MCP Apps 内嵌界面，可调 `open_web_workbench` 打开本地网页版。
""".strip()


class ErrataNoteInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    floor_ref: str = Field(description="楼层位置，例如 '12楼'、'楼层 #164350' 或 '最新回复'")
    author: str = Field(default="坛友", description="发言人昵称")
    kind: str = Field(default="补充", description="类型：如 参数补充 / 口径提醒 / 问题反馈 / 作者更新")
    summary: str = Field(description="一句话概括楼层或楼中楼里的关键补充或坑")


class StrategyCardInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    thread_id: str = Field(description="帖子 ID，例如 '51574'")
    title: str = Field(default="", description="帖子标题（可选，若本地已有目录可留空）")
    url: str = Field(default="", description="原帖链接（可选）")
    market: str = Field(
        default="其他",
        description="方向：加密选币 / 择时/仓位 / A股 / ETF / 实盘/工具 / 方法论 / 其他",
    )
    asset_type: str = Field(
        default="完整策略",
        description="类型：完整策略 / 单因子 / 风控/过滤 / 踩坑复盘 / 教程 / 脚本工具",
    )
    one_liner: str = Field(description="一句话概括这篇帖子的核心思路")
    core_logic: str = Field(default="", description="2-4 句讲清楚具体做法或实现要点")
    key_factors: list[str] = Field(default_factory=list, description="用到的因子、指标或工具名")
    key_params: str = Field(default="", description="关键参数（没有可留空）")
    backtest_scope: str = Field(default="", description="回测周期、手续费或适用范围（没有可留空）")
    health_status: Literal["green", "yellow", "red"] = Field(
        default="green",
        description="评论区反馈状态：green=可参考，yellow=有补充/注意口径，red=有坑/失效预警",
    )
    errata_notes: list[ErrataNoteInput] = Field(default_factory=list, description="评论区与楼中楼摘出的关键补充或提醒")
    tags: list[str] = Field(default_factory=list, description="2-4 个简短标签")
    recommended_folder: str = Field(default="", description="建议归入的专题收藏夹名")
    user_status: Literal["todo", "verified", "borrowed", "dropped"] = Field(default="todo", description="个人进度")
    user_note: str = Field(default="", description="个人备注")

PANE_META: dict[str, Any] = {
    "ui": {"resourceUri": APP_URI},
    "com.google.antigravity/ui": {
        "entrypoints": [
            {"type": "aux_pane", "title": "收藏夹整理"},
            {"type": "global", "title": "收藏夹整理"},
        ]
    },
}

INLINE_META: dict[str, Any] = {"ui": {"resourceUri": APP_URI}}
APP_ONLY_META: dict[str, Any] = {"ui": {"visibility": ["app"]}}


def _tool_result(summary: str, payload: dict[str, Any], *, is_error: bool = False) -> mcp_types.CallToolResult:
    return mcp_types.CallToolResult(
        content=[mcp_types.TextContent(type="text", text=summary)],
        structuredContent=payload,
        isError=is_error,
    )


def _format_vault_summary(dash: dict[str, Any]) -> str:
    st = dash.get("stats") or {}
    hc = st.get("healthCounts") or {}
    lines = [
        "## 收藏夹整理",
        f"- 已同步 **{st.get('totalFavorites', 0)}** 篇收藏（共 **{st.get('folderCount', 0)}** 个收藏夹）",
        f"- 整理进度：已整理 **{st.get('archivedCount', 0)}** 篇 ｜ 未整理 **{st.get('pendingCount', 0)}** 篇",
        f"- 评论区反馈：🟢可参考 {hc.get('green', 0)} ｜ 🟡有补充 {hc.get('yellow', 0)} ｜ 🔴有坑 {hc.get('red', 0)}",
    ]
    items = dash.get("items") or []
    archived = [i for i in items if i.get("archived")]
    if archived:
        lines.append("\n### 最近整理好的笔记")
        for it in archived[:6]:
            c = it["card"]
            lines.append(f"- **#{it['thread_id']}** [{c['market']}·{c['health_label']}] {it['title']} — {c['one_liner']}")
    elif items:
        lines.append("\n### 热门未整理收藏（可以先挑 5 篇看看）")
        for it in items[:6]:
            lines.append(f"- **#{it['thread_id']}** {it['title']}（{it['vote_count']} 籽，{it['post_count']} 回复）")
    return "\n".join(lines)


def create_server(
    *,
    service: FavVaultService | None = None,
    bridge: QcBridge | None = None,
    storage: FavVaultStorage | None = None,
) -> tuple[_BaseMCPServer, FavVaultService, LocalWebFallback]:
    svc = service or FavVaultService(bridge=bridge, storage=storage)

    web_handlers = {
        "app_get_dashboard": lambda a: svc.build_dashboard_state(
            active_tab=str(a.get("active_tab") or "vault"),
            auto_seed=bool(a.get("auto_seed", True)),
            folder_name=a.get("folder_name"),
            market=a.get("market"),
            health_status=a.get("health_status"),
            query=a.get("query"),
        ),
        "app_sync_catalog": lambda a: svc.sync_favorite_catalog(
            folder_id=a.get("folder_id"),
            max_pages=int(a.get("max_pages") or 15),
        ),
        "app_preview_thread": lambda a: svc.preview_thread_errata(str(a.get("thread_id") or "")),
        "app_update_card_state": lambda a: svc.update_user_card_state(
            thread_id=str(a.get("thread_id") or ""),
            user_status=a.get("user_status"),
            user_note=a.get("user_note"),
        ),
        "export_markdown_cards": lambda a: svc.export_markdown(
            thread_ids=a.get("thread_ids"),
            output_dir=a.get("output_dir"),
        ),
        "confirm_sync_to_bbs_folder": lambda a: svc.confirm_sync_to_bbs_folder(
            thread_ids=list(a.get("thread_ids") or []),
            folder_name=str(a.get("folder_name") or ""),
            confirmed=bool(a.get("confirmed", False)),
            confirm_create=bool(a.get("confirm_create", False)),
        ),
        "confirm_vote_thread": lambda a: svc.confirm_vote_thread(
            thread_id=str(a.get("thread_id") or ""),
            amount=int(a.get("amount") or 1),
            confirmed=bool(a.get("confirmed", False)),
        ),
    }
    web_fallback = LocalWebFallback(web_handlers)
    web_handlers["app_open_web"] = lambda a: web_fallback.open_in_browser(
        launch_browser=bool(a.get("launch_browser", True))
    )

    mcp = _BaseMCPServer(
        name=APP_NAME,
        title=APP_TITLE,
        instructions=SERVER_INSTRUCTIONS,
    )

    @mcp.resource(
        APP_URI,
        name="QC Fav Vault Workbench",
        title=APP_TITLE,
        mime_type=APP_MIME_TYPE,
        meta={"ui": {"prefersBorder": False}},
    )
    def app_html() -> str:
        html_path = get_static_html_path()
        if not html_path.is_file():
            return "<!doctype html><html><body><p>UI bundle missing. Please rebuild static/app.html.</p></body></html>"
        return html_path.read_text(encoding="utf-8")

    # ---------------- Model + UI Entrypoint Tools ----------------

    @mcp.tool(
        name="open_fav_vault",
        title="打开收藏夹整理",
        description="打开「收藏夹整理」面板（支持内嵌、Antigravity 侧边栏与全页视图）。首次打开自动同步收藏夹目录与前 90 篇收藏。",
        meta=PANE_META,
    )
    def open_fav_vault(
        active_tab: str = "vault",
        folder_name: str | None = None,
        market: str | None = None,
        health_status: str | None = None,
        query: str | None = None,
    ) -> mcp_types.CallToolResult:
        # Cap trajectory payload at 45 items (<42 KB, under ZCode 64 KB & Antigravity 1 MiB caps); UI auto-hydrates full set via app_get_dashboard
        dash = svc.build_dashboard_state(
            active_tab=active_tab,
            auto_seed=True,
            folder_name=folder_name,
            market=market,
            health_status=health_status,
            query=query,
            max_items=45,
        )
        return _tool_result(_format_vault_summary(dash), dash)

    @mcp.tool(
        name="open_web_workbench",
        title="在浏览器打开网页版",
        description="启动本机 127.0.0.1 同款收藏夹整理网页版并在浏览器打开（适合 WorkBuddy / Claude Code / Codex 或宽屏对照时使用）。",
    )
    def open_web_workbench(launch_browser: bool = True) -> mcp_types.CallToolResult:
        svc.build_dashboard_state(active_tab="vault", auto_seed=True)
        info = web_fallback.open_in_browser(launch_browser=launch_browser)
        url = info["url"]
        text = (
            f"收藏夹整理网页版已启动：{url}\n"
            f"- 浏览器自动打开：{'成功' if info['browser_opened'] else '请点击上方链接打开'}\n"
            "- 仅监听 `127.0.0.1` 并做口令校验，与 MCP 面板共用同一份本地数据库与 `qc` 登录态。"
        )
        return _tool_result(text, info)

    @mcp.tool(
        name="sync_favorite_catalog",
        title="同步收藏夹目录",
        description="拉取本人可见收藏夹列表与收藏帖概览写入本地 SQLite，不会覆盖已整理好的笔记。",
        meta=INLINE_META,
    )
    def sync_favorite_catalog(folder_id: str | None = None, max_pages: int = 15) -> mcp_types.CallToolResult:
        res = svc.sync_favorite_catalog(folder_id=folder_id, max_pages=max_pages, dashboard_max_items=45)
        dash = res.get("dashboard") or svc.build_dashboard_state(active_tab="vault", auto_seed=False, max_items=45)
        if not res.get("ok"):
            return _tool_result(f"同步收藏夹失败：{res.get('error')}", dash, is_error=True)
        text = (
            f"目录同步完成：共 **{res['folders_synced']}** 个收藏夹、**{res['favorites_synced']}** 篇收藏帖"
            f"（{res['pages_fetched']} 页{'，线上还有更多可增大 max_pages 续拉' if res.get('has_more') else '，已全部同步完'}）。\n\n"
            + _format_vault_summary(dash)
        )
        return _tool_result(text, dash)

    @mcp.tool(
        name="fetch_archaeology_bundle",
        title="读取帖子正文与评论区",
        description="针对选定的 1~10 篇收藏帖，一次性拉取正文、附件元信息、过滤水贴后的最早/最新回复与楼中楼，供整理结构化笔记。",
    )
    def fetch_archaeology_bundle(
        thread_ids: list[str],
        max_body_chars: int = 4500,
        include_comments: bool = True,
    ) -> mcp_types.CallToolResult:
        res = svc.fetch_archaeology_bundle(
            thread_ids=thread_ids,
            max_body_chars=max_body_chars,
            include_comments=include_comments,
        )
        if not res.get("ok"):
            return _tool_result(f"读取帖子内容失败：{res.get('error')}", res, is_error=True)
        bundles = res.get("bundles") or []
        lines = [
            f"## 帖子正文与评论区摘录（成功读取 {res['readable_count']} / {res['requested_count']} 篇）",
        ]
        for b in bundles:
            if not b.get("ok"):
                lines.append(f"\n### ❌ #{b['thread_id']}（无权查看，已跳过）\n- 原因：{b.get('error')}")
                continue
            lines.append(
                f"\n### 📄 #{b['thread_id']} {b['title']}\n"
                f"- 作者：{b['author']} ｜ 版块：{b['category']} ｜ {b['vote_count']} 籽 ｜ {b['post_count']} 回复（滤掉 {b['water_posts_filtered']} 条水贴）\n"
                f"- 附件：{len(b.get('attachments') or [])} 个 ｜ {b['url']}\n"
                f"#### 正文节选\n{b['body_markdown']}\n"
            )
            posts = b.get("substantive_posts") or []
            if posts:
                lines.append("#### 评论区与楼中楼摘录")
                for p in posts:
                    op_tag = " [楼主]" if p.get("is_op") else ""
                    lines.append(f"- **楼层 #{p['post_id']}**（{p['author']}{op_tag} · {p['window']} · {p['created_at'][:10]}）：{p['content']}")
                    for cm in p.get("comments") or []:
                        lines.append(f"  - ↳ 楼中楼（{cm['author']}）：{cm['content']}")
        lines.append("\n下一步：整理完每篇的核心思路、因子参数与评论区提醒（green/yellow/red）后，调 `upsert_strategy_cards` 写入本地。")
        compact_meta = {
            "ok": True,
            "requested_count": res["requested_count"],
            "readable_count": res["readable_count"],
            "denied_ids": res["denied_ids"],
            "thread_ids": [b["thread_id"] for b in bundles if b.get("ok")],
        }
        return _tool_result("\n".join(lines), compact_meta)

    @mcp.tool(
        name="upsert_strategy_cards",
        title="保存整理好的帖子笔记并刷新面板",
        description="将整理好的帖子结构化笔记（方向、核心思路、因子参数、评论区反馈与楼层提醒）写入本地 SQLite 并更新面板。",
        meta=INLINE_META,
    )
    def upsert_strategy_cards(cards: list[StrategyCardInput]) -> mcp_types.CallToolResult:
        res = svc.upsert_strategy_cards([c.model_dump() for c in cards])
        if not res.get("ok"):
            return _tool_result(f"保存失败：{res.get('error')}", res, is_error=True)
        dash = svc.build_dashboard_state(active_tab="vault", auto_seed=False, max_items=45)
        return _tool_result(
            f"已整理并保存 **{res['saved_count']}** 篇收藏笔记。\n\n" + _format_vault_summary(dash),
            dash,
        )

    @mcp.tool(
        name="export_markdown_cards",
        title="导出收藏笔记为 Markdown",
        description="将已整理好的收藏笔记（可按 thread_ids 筛选）导出为带目录索引 README_INDEX.md 的本地 Markdown 文件。",
    )
    def export_markdown_cards(
        thread_ids: list[str] | None = None,
        output_dir: str | None = None,
    ) -> mcp_types.CallToolResult:
        res = svc.export_markdown(thread_ids=thread_ids, output_dir=output_dir)
        if not res.get("ok"):
            return _tool_result(f"导出失败：{res.get('error')}", res, is_error=True)
        text = (
            f"已导出 **{res['exported_count']}** 篇收藏笔记。\n"
            f"- 目录：`{res['output_dir']}`\n"
            f"- 索引：`{res['index_file']}`"
        )
        return _tool_result(text, res)

    # ---------------- Confirmed Write Operations (Model + App) ----------------

    @mcp.tool(
        name="confirm_sync_to_bbs_folder",
        title="归入线上收藏夹（只增不删，需确认）",
        description="将选中的帖子加入指定名称的线上论坛收藏夹（仅调用 fav-by-name，绝不调用 unfav 删除原夹）。默认 confirmed=False 仅返回预览，必须经用户确认后才传 confirmed=True。",
    )
    def confirm_sync_to_bbs_folder(
        thread_ids: list[str],
        folder_name: str,
        confirmed: bool = False,
        confirm_create: bool = False,
    ) -> mcp_types.CallToolResult:
        res = svc.confirm_sync_to_bbs_folder(
            thread_ids=thread_ids,
            folder_name=folder_name,
            confirmed=confirmed,
            confirm_create=confirm_create,
        )
        if res.get("status") == "confirmation_required":
            return _tool_result(res.get("message", "请先确认后再归档。"), res)
        text = f"线上安全归档完成：成功 {res.get('succeeded', 0)} / {res.get('total', 0)} 篇 → 收藏夹「{folder_name}」（原收藏夹保持完整未删除）。"
        return _tool_result(text, res, is_error=not res.get("ok"))

    @mcp.tool(
        name="confirm_vote_thread",
        title="给帖子投籽（需确认）",
        description="给指定帖子投 1/2/3 籽（1=很有帮助，2=受益匪浅，3=醍醐灌顶）。默认 confirmed=False 仅返回状态与确认预览，必须经用户明确同意才传 confirmed=True。",
    )
    def confirm_vote_thread(
        thread_id: str,
        amount: int = 1,
        confirmed: bool = False,
    ) -> mcp_types.CallToolResult:
        res = svc.confirm_vote_thread(thread_id=thread_id, amount=amount, confirmed=confirmed)
        if res.get("status") == "confirmation_required":
            return _tool_result(res.get("message", "请先确认投籽数量。"), res)
        if not res.get("ok"):
            return _tool_result(
                f"投籽失败：{res.get('error')}（retryable={res.get('retryable')}, outcome={res.get('outcome')}）",
                res,
                is_error=True,
            )
        return _tool_result(f"已成功给帖子 #{thread_id} 投出 {res.get('meaning')}！", res)

    # ---------------- App-Only Zero-Token Tools ----------------

    @mcp.tool(name="app_get_dashboard", meta=APP_ONLY_META)
    def app_get_dashboard(
        active_tab: str = "vault",
        auto_seed: bool = True,
        folder_name: str | None = None,
        market: str | None = None,
        health_status: str | None = None,
        query: str | None = None,
    ) -> mcp_types.CallToolResult:
        dash = svc.build_dashboard_state(
            active_tab=active_tab,
            auto_seed=auto_seed,
            folder_name=folder_name,
            market=market,
            health_status=health_status,
            query=query,
        )
        return _tool_result("ok", dash)

    @mcp.tool(name="app_sync_catalog", meta=APP_ONLY_META)
    def app_sync_catalog(folder_id: str | None = None, max_pages: int = 15) -> mcp_types.CallToolResult:
        res = svc.sync_favorite_catalog(folder_id=folder_id, max_pages=max_pages)
        return _tool_result("ok" if res.get("ok") else str(res.get("error")), res, is_error=not res.get("ok"))

    @mcp.tool(name="app_preview_thread", meta=APP_ONLY_META)
    def app_preview_thread(thread_id: str) -> mcp_types.CallToolResult:
        res = svc.preview_thread_errata(thread_id)
        return _tool_result("ok" if res.get("ok") else str(res.get("error")), res, is_error=not res.get("ok"))

    @mcp.tool(name="app_update_card_state", meta=APP_ONLY_META)
    def app_update_card_state(
        thread_id: str,
        user_status: str | None = None,
        user_note: str | None = None,
    ) -> mcp_types.CallToolResult:
        res = svc.update_user_card_state(thread_id=thread_id, user_status=user_status, user_note=user_note)
        return _tool_result("ok" if res.get("ok") else str(res.get("error")), res, is_error=not res.get("ok"))

    @mcp.tool(name="app_open_web", meta=APP_ONLY_META)
    def app_open_web(launch_browser: bool = True) -> mcp_types.CallToolResult:
        info = web_fallback.open_in_browser(launch_browser=launch_browser)
        return _tool_result(info["url"], info)

    return mcp, svc, web_fallback


def main() -> None:
    if "--web-only" in sys.argv:
        _, svc, web = create_server()
        svc.build_dashboard_state(active_tab="vault", auto_seed=True)
        info = web.open_in_browser(launch_browser=True)
        print(f"QC Fav Vault Web Workbench running at: {info['url']} (Ctrl+C to exit)")
        try:
            import time

            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            web.shutdown()
        return

    mcp, _, _ = create_server()
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
