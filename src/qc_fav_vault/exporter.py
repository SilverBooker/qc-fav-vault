"""Markdown exporter for turning organized favorite thread notes into local knowledge docs."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .config import get_default_export_dir


def _safe_filename(text: str, max_len: int = 48) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", text).strip("_")
    return (cleaned or "card")[:max_len]


def render_card_markdown(item: dict[str, Any]) -> str:
    card = item.get("card") or {}
    health_emoji = {"green": "🟢", "yellow": "🟡", "red": "🔴"}.get(card.get("health_status", "green"), "🟢")
    market_str = card.get("market", "其他")
    asset_str = card.get("asset_type", "完整策略")
    type_display = market_str if market_str == asset_str else f"{market_str} · {asset_str}"
    lines = [
        f"# {item['title']}",
        "",
        f"- **原帖**：{item['url']}（`#{item['thread_id']}`）",
        f"- **作者 / 版块**：{item.get('author_name') or '未知'} / {item.get('category_name') or '未知'}",
        f"- **方向 / 类型**：{type_display}",
        f"- **评论区反馈**：{health_emoji} {card.get('health_label', '可参考')}",
        f"- **我的进度**：{card.get('user_status_label', '还没试')}",
        f"- **数据**：{item.get('vote_count', 0)} 籽 · {item.get('post_count', 0)} 回复{' · 精华' if item.get('is_essence') else ''}",
    ]
    if card.get("tags"):
        lines.append(f"- **标签**：{', '.join(f'`{t}`' for t in card['tags'])}")
    lines.extend(["", "## 一句话总结", card.get("one_liner") or "（未填写）"])

    if card.get("core_logic"):
        lines.extend(["", "## 具体思路", card["core_logic"]])

    if card.get("key_factors"):
        lines.extend(["", "## 用到的因子 / 指标"])
        for f in card["key_factors"]:
            lines.append(f"- `{f}`")

    if card.get("key_params") or card.get("backtest_scope"):
        lines.extend(["", "## 参数与回测范围"])
        if card.get("key_params"):
            lines.append(f"- **参数**：{card['key_params']}")
        if card.get("backtest_scope"):
            lines.append(f"- **回测范围**：{card['backtest_scope']}")

    errata = card.get("errata_notes") or []
    lines.extend(["", "## 评论区补充与提醒"])
    if errata:
        for e in errata:
            lines.append(
                f"- **[{e.get('kind', '补充')} · {e.get('floor_ref', '楼层')}]**（{e.get('author', '坛友')}）：{e.get('summary', '')}"
            )
    else:
        lines.append("- 评论区暂未看到明显问题。")

    attachments = item.get("attachments") or []
    if attachments:
        lines.extend(["", "## 附件"])
        for a in attachments:
            size_kb = round(int(a.get("file_size") or 0) / 1024, 1)
            lines.append(f"- `{a.get('file_name')}`（{size_kb} KB）")

    if card.get("user_note"):
        lines.extend(["", "## 我的备注", card["user_note"]])

    lines.append("")
    return "\n".join(lines)


def export_cards_to_markdown(items: list[dict[str, Any]], output_dir: str | None = None) -> dict[str, Any]:
    target_dir = Path(output_dir).expanduser().resolve() if output_dir else get_default_export_dir()
    target_dir.mkdir(parents=True, exist_ok=True)

    archived_items = [i for i in items if i.get("archived") and i.get("card")]
    if not archived_items:
        return {"ok": False, "error": "选中的帖子还没整理过，先整理出笔记再导出。"}

    written_files: list[str] = []
    index_lines = [
        "# 量化小论坛收藏笔记目录",
        "",
        "| 帖子 | 方向 | 类型 | 评论区反馈 | 核心思路 | 我的进度 |",
        "| :--- | :--- | :--- | :---: | :--- | :--- |",
    ]
    emoji_map = {"green": "🟢", "yellow": "🟡", "red": "🔴"}

    for item in archived_items:
        fname = f"thread_{item['thread_id']}_{_safe_filename(item['title'])}.md"
        fpath = target_dir / fname
        fpath.write_text(render_card_markdown(item), encoding="utf-8")
        written_files.append(str(fpath))
        c = item["card"]
        index_lines.append(
            f"| [{item['title']}](./{fname}) | {c.get('market', '')} | {c.get('asset_type', '')} | "
            f"{emoji_map.get(c.get('health_status', 'green'), '🟢')} {c.get('health_label', '')} | "
            f"{str(c.get('one_liner', '')).replace('|', '/')} | {c.get('user_status_label', '')} |"
        )

    index_path = target_dir / "README_INDEX.md"
    index_path.write_text("\n".join(index_lines) + "\n", encoding="utf-8")
    return {
        "ok": True,
        "exported_count": len(archived_items),
        "output_dir": str(target_dir),
        "index_file": str(index_path),
        "files": written_files,
    }
