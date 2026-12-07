"""Configuration, taxonomy enums, and guardrail limits for qc-fav-vault."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

APP_NAME = "qc-fav-vault"
APP_TITLE = "收藏夹整理"
APP_URI = "ui://fav-vault/app.html"
APP_MIME_TYPE = "text/html;profile=mcp-app"

MARKET_OPTIONS = [
    "加密选币",
    "择时/仓位",
    "A股",
    "ETF",
    "实盘/工具",
    "方法论",
    "其他",
]

ASSET_TYPE_OPTIONS = [
    "完整策略",
    "单因子",
    "风控/过滤",
    "踩坑复盘",
    "教程",
    "脚本工具",
]

LEGACY_MARKET_MAP: dict[str, str] = {
    "加密择时/仓管": "择时/仓位",
    "实盘工程/工具": "实盘/工具",
    "研究方法论": "方法论",
    "ETF轮动": "ETF",
    "A股量化": "A股",
}

LEGACY_ASSET_TYPE_MAP: dict[str, str] = {
    "工具脚本": "脚本工具",
    "单因子/指标": "单因子",
    "过滤器/风控": "风控/过滤",
    "教程攻略": "教程",
}


def normalize_market(value: str | None) -> str:
    raw = (value or "").strip()
    if not raw:
        return "其他"
    mapped = LEGACY_MARKET_MAP.get(raw, raw)
    return mapped if mapped in MARKET_OPTIONS else "其他"


def normalize_asset_type(value: str | None) -> str:
    raw = (value or "").strip()
    if not raw:
        return "完整策略"
    mapped = LEGACY_ASSET_TYPE_MAP.get(raw, raw)
    return mapped if mapped in ASSET_TYPE_OPTIONS else raw

HEALTH_STATUS_META: dict[str, dict[str, str]] = {
    "green": {"code": "green", "label": "可参考", "desc": "评论区反馈正常，思路清晰"},
    "yellow": {"code": "yellow", "label": "有补充", "desc": "评论区有参数修改、口径说明或小补丁"},
    "red": {"code": "red", "label": "有坑", "desc": "评论区提到未来函数、过拟合或实盘问题"},
}

USER_STATUS_META: dict[str, str] = {
    "todo": "还没试",
    "verified": "已复现",
    "borrowed": "用了部分思路",
    "dropped": "先放着",
}

VOTE_MEANINGS: dict[int, str] = {
    1: "1 籽（很有帮助）",
    2: "2 籽（受益匪浅）",
    3: "3 籽（醍醐灌顶）",
}

MAX_PAGE_LIMIT = 30
MAX_FAVORITES_SYNC_PAGES = 20  # up to 600 of user's own favorites
MAX_BATCH_ARCHAEOLOGY = 10     # bounded batch size to protect context budget
MAX_COMMENT_FLOORS = 5         # max floors to expand nested comments per thread
QC_SUBPROCESS_TIMEOUT_SEC = 25


def get_data_dir() -> Path:
    env_dir = os.environ.get("QC_FAV_VAULT_DATA_DIR")
    if env_dir:
        path = Path(env_dir).expanduser().resolve()
    else:
        path = Path.home() / ".quantclass_mcp" / "fav_vault"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_db_path() -> Path:
    return get_data_dir() / "fav_vault.db"


def get_default_export_dir() -> Path:
    path = get_data_dir() / "exports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_static_html_path() -> Path:
    override = os.environ.get("QC_FAV_VAULT_APP_HTML")
    if override:
        return Path(override).expanduser().resolve()
    return Path(__file__).resolve().parent / "static" / "app.html"


def get_qc_executable() -> str:
    env_qc = os.environ.get("QC_BIN")
    if env_qc:
        return env_qc
    which_qc = shutil.which("qc")
    if which_qc:
        return which_qc
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        Path.home() / ".local" / "bin" / "qc",
        Path.home() / ".local" / "bin" / "qc.exe",
        Path.home() / ".quantclass" / "bin" / "qc",
        Path.home() / ".quantclass" / "bin" / "qc.exe",
        Path("/opt/homebrew/bin/qc"),
        Path("/usr/local/bin/qc"),
    ]
    if local_app_data:
        candidates.extend([
            Path(local_app_data) / "Programs" / "quantclass" / "qc.exe",
            Path(local_app_data) / "quantclass" / "bin" / "qc.exe",
        ])
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return "qc"
