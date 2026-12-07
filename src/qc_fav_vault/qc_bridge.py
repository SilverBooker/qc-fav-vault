"""Safe subprocess bridge to the official `qc` CLI for favorites & thread notes.

Compliance guarantees:
- Only reads user's own favorite folders/items and explicitly selected threads.
- Stops immediately on permission denial (`can_view_content=False`); never scrapes or bypasses auth.
- NEVER exposes or calls `qc bbs unfav` (which clears a thread from ALL folders).
- Write operations (`fav-by-name`, `vote`) require explicit `confirmed=True`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any

from .config import MAX_PAGE_LIMIT, QC_SUBPROCESS_TIMEOUT_SEC, get_qc_executable


@dataclass
class QcResult:
    ok: bool
    data: Any
    meta: dict[str, Any]
    error: str | None = None
    error_code: str | None = None
    retryable: bool = False
    outcome: str | None = None
    notice: str | None = None
    exit_code: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "data": self.data,
            "meta": self.meta,
            "error": self.error,
            "error_code": self.error_code,
            "retryable": self.retryable,
            "outcome": self.outcome,
            "notice": self.notice,
            "exit_code": self.exit_code,
        }


class QcBridge:
    """Thin wrapper over official `qc bbs --json` subcommands."""

    def __init__(self, qc_bin: str | None = None, timeout_sec: int = QC_SUBPROCESS_TIMEOUT_SEC) -> None:
        self.qc_bin = qc_bin or get_qc_executable()
        self.timeout_sec = timeout_sec

    def check_installed(self) -> dict[str, Any]:
        resolved = self.qc_bin if os.path.isfile(self.qc_bin) else shutil.which(self.qc_bin)
        return {"installed": bool(resolved), "path": resolved or self.qc_bin}

    def _run(self, args: list[str]) -> QcResult:
        cmd = [self.qc_bin, *args]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_sec,
                check=False,
            )
        except FileNotFoundError:
            return QcResult(
                ok=False,
                data=None,
                meta={},
                error=f"未找到官方命令行 `{self.qc_bin}`。请先按 https://www.quantclass.cn/mcp 安装并登录 qc。",
                error_code="qc_not_found",
                retryable=False,
                exit_code=127,
            )
        except subprocess.TimeoutExpired:
            return QcResult(
                ok=False,
                data=None,
                meta={},
                error=f"调用 `qc` 超时（>{self.timeout_sec}s），结果未知，请勿盲目重试写操作。",
                error_code="timeout",
                retryable=False,
                outcome="unknown",
                exit_code=124,
            )

        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()
        parsed: dict[str, Any] | None = None
        if stdout:
            try:
                parsed = json.loads(stdout)
            except json.JSONDecodeError:
                for line in reversed(stdout.splitlines()):
                    line = line.strip()
                    if line.startswith("{") and line.endswith("}"):
                        try:
                            parsed = json.loads(line)
                            break
                        except json.JSONDecodeError:
                            continue

        if parsed is None:
            return QcResult(
                ok=False,
                data=None,
                meta={},
                error=stderr or stdout or f"qc 返回非 JSON 输出（exit={proc.returncode}）",
                error_code="invalid_json",
                retryable=False,
                exit_code=proc.returncode,
            )

        ok = bool(parsed.get("ok"))
        meta = parsed.get("meta") if isinstance(parsed.get("meta"), dict) else {}
        err_obj = parsed.get("error")
        err_msg: str | None = None
        err_code: str | None = None
        retryable = bool(parsed.get("retryable", False))
        outcome = parsed.get("outcome")
        notice = parsed.get("notice") or meta.get("notice")

        if isinstance(err_obj, dict):
            err_msg = err_obj.get("message") or err_obj.get("detail") or json.dumps(err_obj, ensure_ascii=False)
            err_code = err_obj.get("code") or err_obj.get("type")
            if "retryable" in err_obj:
                retryable = bool(err_obj["retryable"])
            if "outcome" in err_obj:
                outcome = err_obj["outcome"]
        elif isinstance(err_obj, str):
            err_msg = err_obj

        if not ok and not err_msg:
            err_msg = stderr or f"qc 命令执行失败（exit={proc.returncode}）"

        return QcResult(
            ok=ok,
            data=parsed.get("data"),
            meta=meta,
            error=err_msg,
            error_code=err_code,
            retryable=retryable,
            outcome=outcome,
            notice=notice,
            exit_code=proc.returncode,
        )

    def favorite_folders(self, limit: int = 30, offset: int | None = None) -> QcResult:
        bounded = max(1, min(MAX_PAGE_LIMIT, int(limit)))
        args = ["bbs", "--json", "favorite-folders", "--limit", str(bounded)]
        if offset is not None and offset >= 0:
            args.extend(["--offset", str(int(offset))])
        return self._run(args)

    def favorites(self, *, folder_id: str | int | None = None, limit: int = 30, offset: int | None = None) -> QcResult:
        bounded = max(1, min(MAX_PAGE_LIMIT, int(limit)))
        args = ["bbs", "--json", "favorites", "--limit", str(bounded)]
        if folder_id is not None and str(folder_id).strip():
            args.extend(["--folder-id", str(folder_id).strip()])
        if offset is not None and offset >= 0:
            args.extend(["--offset", str(int(offset))])
        return self._run(args)

    def thread(self, thread_id: str) -> QcResult:
        return self._run(["bbs", "--json", "thread", str(thread_id).strip()])

    def attachments(self, thread_id: str) -> QcResult:
        return self._run(["bbs", "--json", "attachments", str(thread_id).strip()])

    def posts(self, thread_id: str, *, order: str = "oldest", limit: int = 15, offset: int | None = None) -> QcResult:
        safe_order = "latest" if order == "latest" else "oldest"
        bounded = max(1, min(MAX_PAGE_LIMIT, int(limit)))
        args = ["bbs", "--json", "posts", str(thread_id).strip(), "--order", safe_order, "--limit", str(bounded)]
        if offset is not None and offset >= 0:
            args.extend(["--offset", str(int(offset))])
        return self._run(args)

    def comments(self, post_id: str, *, order: str = "oldest", limit: int = 15) -> QcResult:
        safe_order = "latest" if order == "latest" else "oldest"
        bounded = max(1, min(MAX_PAGE_LIMIT, int(limit)))
        return self._run(["bbs", "--json", "comments", str(post_id).strip(), "--order", safe_order, "--limit", str(bounded)])

    def fav_by_name(
        self,
        thread_id: str,
        folder_name: str,
        *,
        confirmed: bool = False,
        confirm_create: bool = False,
    ) -> QcResult:
        """Add thread to a named folder (additive only; never calls unfav)."""
        if not confirmed:
            return QcResult(
                ok=False,
                data=None,
                meta={},
                error="写操作已拦截：同步归档回论坛收藏夹前必须经用户预览并确认。",
                error_code="confirmation_required",
            )
        args = ["bbs", "--json", "fav-by-name", str(thread_id).strip(), "--name", folder_name.strip()]
        if confirm_create:
            args.append("--create-confirmed")
        return self._run(args)

    def vote_status(self, thread_id: str) -> QcResult:
        return self._run(["bbs", "--json", "vote-status", str(thread_id).strip()])

    def vote(self, thread_id: str, amount: int, *, confirmed: bool = False) -> QcResult:
        if not confirmed:
            return QcResult(
                ok=False,
                data=None,
                meta={},
                error="写操作已拦截：投籽前必须展示 1/2/3 籽含义并取得用户明确同意。",
                error_code="confirmation_required",
            )
        if amount not in (1, 2, 3):
            return QcResult(ok=False, data=None, meta={}, error="投籽数量必须为 1、2 或 3。", error_code="invalid_amount")
        return self._run(["bbs", "--json", "vote", str(thread_id).strip(), "-n", str(amount), "--yes"])
