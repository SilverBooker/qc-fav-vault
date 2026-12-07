---
name: qc-fav-vault
description: >-
  量化小论坛「收藏夹整理」工作流。当用户想打开收藏夹整理面板、同步个人论坛收藏夹目录、分批读取收藏帖正文与评论区生成结构化笔记、并排对比思路参数、导出本地 Markdown 笔记或增量归入线上收藏夹时使用。
---

# `qc-fav-vault` 工作流指引（Skill）

当用户要求「打开收藏夹整理」「整理我的量化小论坛收藏夹」「看看收藏帖评论区有没有补充或坑」「导出收藏笔记」时，按以下流程调用 `qc-fav-vault` MCP 工具：

## 1. 同步收藏目录
- 调用 `open_fav_vault()` 或 `sync_favorite_catalog(max_pages=15)`，将用户本人的收藏夹目录与帖子列表同步到本地 SQLite（不会覆盖已有笔记）。
- 若用户使用纯文本客户端（如 WorkBuddy / Claude Code / Codex）或希望在宽屏浏览器对比，调用 `open_web_workbench()`（或在面板右上角点「网页打开」）。

## 2. 分批读取正文与评论区
- 对用户选定的 3~10 篇帖子调用 `fetch_archaeology_bundle(thread_ids=[...])`，一次性拉取首帖正文、附件清单，以及过滤纯水贴后的首屏最早楼层、尾屏最新楼层与关键楼中楼。
- 遇到无权查看正文的帖子立即停止并跳过，绝不通过评论、引用或外部猜测拼凑受保护内容。

## 3. 提炼结构化笔记并入库
- 严格依据原文与评论区讨论提炼字段：
  - `market`：`加密选币` / `择时/仓位` / `A股` / `ETF` / `实盘/工具` / `方法论` / `其他`
  - `asset_type`：`完整策略` / `单因子` / `风控/过滤` / `踩坑复盘` / `教程` / `脚本工具`
  - `one_liner`、`core_logic`、`key_factors`、`key_params`、`backtest_scope`
  - `health_status`：`green`（可参考）/ `yellow`（有补充，如参数调整或滑点口径）/ `red`（有坑，如评论区指出未来函数、过拟合或实盘翻车）
  - `errata_notes`：逐条写明 `floor_ref`（具体楼层）、`author`、`kind`、`summary`
  - `tags` 与 `recommended_folder`
- 调用 `upsert_strategy_cards(cards=[...])` 存入本地 SQLite 并刷新面板。

## 4. 导出、线上归类与投籽
- 导出带目录索引 `README_INDEX.md` 的本地 Markdown 笔记：调用 `export_markdown_cards(...)`。
- 线上归入新专题收藏夹：先以 `confirmed=False` 预览，经用户明确确认后再传 `confirmed=True` 调用 `confirm_sync_to_bbs_folder`（仅走 `fav-by-name` 只增不删，源码绝不调用 `unfav`）。
- 给漏投籽的老帖补投籽：先展示 `1/2/3` 籽含义并经用户明确同意后再调用 `confirm_vote_thread(..., confirmed=True)`。
