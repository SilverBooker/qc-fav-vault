# QC Fav Vault — 量化小论坛「收藏夹整理」

专治“收藏了三百篇再也没翻过”。基于量化小讲堂官方 `qc` 命令行（[quantclass.cn/mcp](https://www.quantclass.cn/mcp)）做的本地收藏夹整理工具，支持在 AI 客户端内嵌打开，也能一键切到本地浏览器大屏查看。

- **不用额外配大模型 API Key，不用装 Node.js**：有 **Python 3.10+** 和官方 **`qc`** 就能跑，读帖提炼直接复用你当前 AI 客户端
- **内嵌面板 + 本地网页双模**：原生支持 **ZCode / Antigravity / Claude / Cursor / VS Code / ChatGPT** 的 MCP App 内嵌面板；用 **WorkBuddy / Claude Code / Codex** 或想宽屏对比时，点右上角「网页打开」或调 `open_web_workbench` 即可
- **只增不删，绝不误伤原收藏夹**：把整理好的帖子归入线上新专题收藏夹时，只调用 `fav-by-name` 增量添加，源码里压根没有 `unfav`，绝对不会误清空你原本的收藏夹

---

## 主要功能

### 1. 同步收藏目录与去水贴快速预览
- 一键把你的收藏夹目录和收藏帖列表同步到本地 SQLite（清晰区分线上总收藏数与单收藏夹筛选，支持一篇帖子同时属于多个收藏夹），平时按夹、按方向、按关键词筛选完全在本地秒开。
- 点「快速预览」可直接看正文节选和评论区重点——工具会自动滤掉“感谢分享 / 666 / 学习了”这类纯水贴，保留早期的参数答疑楼层、最新的实盘反馈楼层以及楼中楼回复。

### 2. 分批整理笔记 + 评论区楼层提醒
- 每次挑 3~8 篇让 AI 一次性读完正文、附件清单和去水后的首尾楼层与楼中楼，整理成结构化笔记存在本地：
  - **方向与类型**：`加密选币` / `择时/仓位` / `A股` / `ETF` / `实盘/工具` / `方法论` × `完整策略` / `单因子` / `风控/过滤` / `踩坑复盘` / `教程` / `脚本工具`
  - **要点摘录**：一句话核心思路、具体做法、用到的因子指标、关键参数与回测范围
  - **评论区反馈标色**：🟢 **可参考** ｜ 🟡 **有补充**（评论区有参数修正、费率滑点前提或作者更新） ｜ 🔴 **有坑**（评论区指出未来函数、过拟合或样本外翻车，精确记录楼层号）
  - **个人进度备注**：可随时标记 `还没试` / `已复现` / `用了部分思路` / `先放着` 并写自己的备注

### 3. 并排对比、导出 Markdown 与线上归类
- **并排对比**：在「并排对比」页直接勾选 2~4 篇已整理笔记（自带独立选帖器，不用来回切页面），横向对照核心思路、因子参数和评论区坑点。
- **导出本地笔记库**：一键导出为带 `README_INDEX.md` 总目录表的 Markdown 文件，直接放进 Obsidian、Notion 或本地量化知识库。
- **线上专题归类 & 补投籽**：弹窗确认后把选中的帖子增量加进线上新专题夹；翻到以前收藏却忘投籽的好帖，也可以弹窗选 `1 / 2 / 3` 籽补投。

---

## 一句话让 AI 帮你装好

> 前提：已经按 [quantclass.cn/mcp](https://www.quantclass.cn/mcp) 装好并登录了 `qc`，电脑上有 Python 3.10+。

把下面这段话直接发给 **ZCode / WorkBuddy / Cursor / Claude / Codex / Antigravity**：

```text
帮我安装并配置 qc-fav-vault（量化小论坛收藏夹整理）：
1. 检查本机 `qc --version` 和 `python3 --version`（Windows 用 `python --version`）；
2. 进入 `qc-fav-vault` 目录（若从 Git 安装先 clone），用 `uv sync`（没装 uv 就建虚拟环境 `.venv` 并执行 `pip install -e .`）装好依赖；
3. 把它加进我当前客户端的 MCP 配置里，启动命令指向虚拟环境里的 `qc-fav-vault`（Windows 是 `.venv\Scripts\qc-fav-vault.exe`），并在 env 里填好本机 `QC_BIN` 绝对路径，别覆盖我原有的 quantclass 等配置；同时把 `skills/fav-vault-workflow.md` 装进客户端的 skills 目录（如支持）；
4. 配好后新开会话调一下 `open_fav_vault` 同步我的收藏目录；如果当前客户端不支持 MCP App 内嵌面板，顺手调 `open_web_workbench` 在浏览器打开网页版。
```

### 手动配置示例

**Claude / Cursor / Antigravity 等（`mcpServers` 格式）：**

```json
{
  "mcpServers": {
    "qc-fav-vault": {
      "command": "/你的路径/qc-fav-vault/.venv/bin/qc-fav-vault",
      "env": {
        "QC_BIN": "/你的路径/qc"
      }
    }
  }
}
```

**ZCode（`~/.zcode/cli/config.json` 的 `mcp.servers` 格式）：**

```json
{
  "mcp": {
    "servers": {
      "qc-fav-vault": {
        "type": "stdio",
        "command": "/你的路径/qc-fav-vault/.venv/bin/qc-fav-vault",
        "args": [],
        "env": {
          "QC_BIN": "/你的路径/qc",
          "PYTHONUTF8": "1"
        },
        "timeoutMs": 180000
      }
    }
  }
}
```

### 只想单独开网页版看看

```bash
cd qc-fav-vault
uv run qc-fav-vault --web-only
```

---

## 说明与边界

- 只读取你自己账号可见的收藏夹和手动选中的帖子；遇到无权查看的正文会立即跳过，绝不通过评论区或外部信息拼凑还原。
- 线上归类仅调用 `fav-by-name` 增量添加，源码不含 `unfav`；归类和投籽均需二次弹窗确认。
- 本地数据默认存放在 `~/.quantclass_mcp/fav_vault/`（Windows 在用户主目录 `.quantclass_mcp` 下），网页版仅监听 `127.0.0.1` 并带进程级随机令牌校验。

---

## 本地开发与测试

```bash
cd qc-fav-vault
uv sync --extra dev
uv run pytest -v

# 仅修改前端界面源码时才需要 Node.js 重新构建单文件 HTML
cd web && npm install && npm run build
```
