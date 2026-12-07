"""Unit tests for FavVaultStorage SQLite repository and Markdown exporter."""

from __future__ import annotations

from pathlib import Path

from qc_fav_vault.exporter import export_cards_to_markdown
from qc_fav_vault.storage import FavVaultStorage


def test_catalog_card_upsert_and_markdown_export(tmp_path: Path) -> None:
    store = FavVaultStorage(tmp_path / "vault.db")
    store.upsert_folders([{"id": 9126, "name": "因子库", "thread_count": 13, "is_default": False}])
    store.upsert_favorites(
        [
            {
                "id": "51574",
                "title": "选币收益分析小工具",
                "url": "https://bbs.quantclass.cn/thread/51574",
                "category": {"id": 1, "name": "策略分享会"},
                "author": {"id": 1, "username": "凯凯凯"},
                "is_essence": True,
                "vote_count": 290,
                "post_count": 14,
                "folders": [{"id": 9126, "name": "因子库"}],
            }
        ]
    )
    store.update_thread_attachments("51574", [{"id": "304085", "file_name": "select_analysis.py", "file_size": 23966}])

    saved = store.upsert_strategy_cards(
        [
            {
                "thread_id": "51574",
                "market": "加密选币",
                "asset_type": "工具脚本",
                "one_liner": "横向对比不同选币币种单利收益贡献",
                "core_logic": "按选币周期拆解个币收益归因并可视化",
                "key_factors": ["单利收益归因", "币种贡献度"],
                "key_params": "hold_period=24H",
                "backtest_scope": "2021-2024 币圈选币",
                "health_status": "yellow",
                "errata_notes": [
                    {"floor_ref": "楼层 #164350", "author": "凯凯凯", "kind": "口径提醒", "summary": "采用单利计算，与复利资金曲线存在差异"}
                ],
                "tags": ["归因工具", "选币"],
                "recommended_folder": "AI归档-选币工具",
            }
        ]
    )
    assert saved == 1

    items = store.list_vault_items(archived_only=True)
    assert len(items) == 1
    assert items[0]["card"]["health_status"] == "yellow"
    # Legacy '工具脚本' normalized to canonical '脚本工具'
    assert items[0]["card"]["asset_type"] == "脚本工具"

    # Folder-scoped upsert unions folder memberships rather than overwriting
    store.upsert_favorites(
        [
            {
                "id": "51574",
                "title": "选币收益分析小工具",
                "url": "https://bbs.quantclass.cn/thread/51574",
                "folders": [{"id": 9999, "name": "精选工具"}],
            }
        ]
    )
    folder_names = [f["name"] for f in store.list_vault_items(thread_ids=["51574"])[0]["folders"]]
    assert "因子库" in folder_names and "精选工具" in folder_names

    assert store.update_card_user_fields("51574", user_status="verified", user_note="已集成到工作流") is True
    updated = store.list_vault_items(thread_ids=["51574"])[0]
    assert updated["card"]["user_status"] == "verified"

    exp = export_cards_to_markdown(updated_list := [updated], output_dir=str(tmp_path / "md_out"))
    assert exp["ok"] is True
    assert exp["exported_count"] == 1
    assert Path(exp["index_file"]).is_file()
    assert "单利计算" in Path(exp["files"][0]).read_text(encoding="utf-8")
