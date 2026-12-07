import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  Award,
  BookOpen,
  Check,
  CheckSquare,
  Copy,
  Download,
  ExternalLink,
  Eye,
  FolderKanban,
  FolderPlus,
  Loader2,
  MonitorUp,
  Moon,
  Paperclip,
  RefreshCw,
  Scale,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Square,
  Sun,
  X,
} from 'lucide-react';
import { initTransport, type HostAdapter } from './transport';
import type { VaultDashboardState, VaultItem } from './types';

const HEALTH_STYLE: Record<string, { bg: string; color: string; dot: string; label: string }> = {
  green: { bg: 'var(--qc-success-soft)', color: 'var(--qc-success)', dot: '#10b981', label: '可参考' },
  yellow: { bg: 'var(--qc-warn-soft)', color: 'var(--qc-warn)', dot: '#f59e0b', label: '有补充' },
  red: { bg: 'var(--qc-danger-soft)', color: 'var(--qc-danger)', dot: '#ef4444', label: '有坑' },
};

const USER_STATUS_OPTIONS = [
  { id: 'todo', label: '还没试' },
  { id: 'verified', label: '已复现' },
  { id: 'borrowed', label: '用了部分思路' },
  { id: 'dropped', label: '先放着' },
];

const VOTE_OPTIONS = [
  { n: 1, label: '1 籽（很有帮助）' },
  { n: 2, label: '2 籽（受益匪浅）' },
  { n: 3, label: '3 籽（醍醐灌顶）' },
];

interface PreviewBundle {
  thread_id: string;
  title?: string;
  body_markdown?: string;
  water_posts_filtered?: number;
  attachments?: Array<{ file_name: string; file_size?: number }>;
  substantive_posts?: Array<{
    post_id: string;
    window?: string;
    author: string;
    is_op?: boolean;
    created_at?: string;
    content: string;
    comments?: Array<{ author: string; content: string }>;
  }>;
}

type ModalState =
  | null
  | { kind: 'sync_folder'; threadIds: string[]; folderName: string }
  | { kind: 'vote'; item: VaultItem; amount: number };

function cleanPreviewMarkdown(md?: string): string {
  if (!md) return '（无正文内容）';
  return md
    .replace(/\\([\-*#`\[\]()_>])/g, '$1')
    .replace(/\r\n/g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

function formatMarketAndType(market?: string, assetType?: string): string {
  const m = (market || '').trim();
  const a = (assetType || '').trim();
  if (!m) return a || '其他';
  if (!a || m === a) return m;
  return `${m} · ${a}`;
}

export default function App() {
  const [adapter, setAdapter] = useState<HostAdapter | null>(null);
  const [dashboard, setDashboard] = useState<VaultDashboardState | null>(null);
  const [activeTab, setActiveTab] = useState<'vault' | 'archaeology' | 'compare'>('vault');
  const [theme, setTheme] = useState<'light' | 'dark'>('light');
  const [busy, setBusy] = useState<string | null>(null);
  const [toast, setToast] = useState<{ type: 'ok' | 'err' | 'info'; text: string } | null>(null);

  const [query, setQuery] = useState('');
  const [folderFilter, setFolderFilter] = useState<string>('ALL');
  const [marketFilter, setMarketFilter] = useState<string>('ALL');
  const [statusFilter, setStatusFilter] = useState<'all' | 'archived' | 'pending'>('all');
  const [healthFilter, setHealthFilter] = useState<'all' | 'green' | 'yellow' | 'red'>('all');

  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [compareIds, setCompareIds] = useState<string[]>([]);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [visibleCount, setVisibleCount] = useState<number>(30);
  const [previewMap, setPreviewMap] = useState<Record<string, PreviewBundle>>({});
  const [noteDrafts, setNoteDrafts] = useState<Record<string, string>>({});
  const [modal, setModal] = useState<ModalState>(null);
  const [toolLoadingText, setToolLoadingText] = useState<string | null>(null);
  const [promptFallback, setPromptFallback] = useState<string | null>(null);
  const [lastExport, setLastExport] = useState<{ count: number; dir: string; indexFile: string } | null>(null);
  const hydratedFullRef = React.useRef<boolean>(false);

  const showToast = useCallback((type: 'ok' | 'err' | 'info', text: string) => {
    setToast({ type, text });
    window.setTimeout(() => {
      setToast((prev) => (prev?.text === text ? null : prev));
    }, 4800);
  }, []);

  useEffect(() => {
    let mounted = true;
    initTransport({
      onDashboard: (data, fromToolResult) => {
        if (!mounted) return;
        setDashboard(data);
        if (fromToolResult && data.activeTab) setActiveTab(data.activeTab);
      },
      onTheme: (t) => {
        if (mounted) setTheme(t);
      },
      onToolLoading: (loading, label) => {
        if (mounted) setToolLoadingText(loading ? label || '正在同步最新收藏与笔记...' : null);
      },
    })
      .then((a) => {
        if (mounted) setAdapter(a);
      })
      .catch((err) => {
        if (mounted) showToast('err', `连接初始化失败：${String(err)}`);
      });
    return () => {
      mounted = false;
    };
  }, [showToast]);

  // Race-free full-catalog hydration when initial MCP trajectory payload was trimmed at 120 items
  useEffect(() => {
    const isTruncated = Boolean(dashboard?.stats?.itemsTruncated);
    if (!adapter || !isTruncated || hydratedFullRef.current) return;
    hydratedFullRef.current = true;
    adapter
      .callTool('app_get_dashboard', { active_tab: activeTab, auto_seed: false })
      .then((full) => {
        if (full.app === 'qc-fav-vault') {
          setDashboard(full as unknown as VaultDashboardState);
        }
      })
      .catch(() => {
        hydratedFullRef.current = false;
      });
  }, [adapter, dashboard, activeTab]);

  const handlePreviewThread = async (tid: string) => {
    if (expandedId === tid && previewMap[tid]) {
      setExpandedId(null);
      return;
    }
    setExpandedId(tid);
    if (previewMap[tid] || !adapter) return;
    setBusy(`preview-${tid}`);
    try {
      const res = await adapter.callTool('app_preview_thread', { thread_id: tid });
      if (res.ok && res.bundle) {
        setPreviewMap((prev) => ({ ...prev, [tid]: res.bundle as PreviewBundle }));
      } else {
        showToast('err', String(res.error || '预览帖子失败'));
      }
    } catch (e) {
      showToast('err', `预览异常：${String(e)}`);
    } finally {
      setBusy(null);
    }
  };

  const toggleThemeWeb = () => {
    const next = theme === 'dark' ? 'light' : 'dark';
    setTheme(next);
    document.documentElement.setAttribute('data-theme', next);
    try {
      window.localStorage.setItem('qc_fav_vault_theme', next);
    } catch {
      // Ignore storage errors
    }
  };

  const handleOpenWeb = async () => {
    if (!adapter) return;
    setBusy('open-web');
    try {
      const res = await adapter.openWebWorkbench();
      if (res.ok && res.url) {
        showToast('ok', res.browserOpened ? '已在浏览器打开同款网页版' : `网页版已启动：${res.url}`);
      } else {
        showToast('err', '启动网页版失败');
      }
    } finally {
      setBusy(null);
    }
  };

  const filteredItems = useMemo(() => {
    const items = dashboard?.items || [];
    const q = query.trim().toLowerCase();
    return items.filter((item) => {
      if (statusFilter === 'archived' && !item.archived) return false;
      if (statusFilter === 'pending' && item.archived) return false;
      if (folderFilter !== 'ALL') {
        const names = item.folders.map((f) => f.name);
        if (!names.includes(folderFilter)) return false;
      }
      if (marketFilter !== 'ALL' && item.card?.market !== marketFilter) return false;
      if (healthFilter !== 'all' && item.card?.health_status !== healthFilter) return false;
      if (!q) return true;
      const hay = [
        item.thread_id,
        item.title,
        item.author_name,
        item.folders.map((f) => f.name).join(' '),
        item.card?.one_liner || '',
        item.card?.core_logic || '',
        (item.card?.key_factors || []).join(' '),
        (item.card?.tags || []).join(' '),
      ]
        .join(' ')
        .toLowerCase();
      return hay.includes(q);
    });
  }, [dashboard, query, folderFilter, marketFilter, statusFilter, healthFilter]);

  const archivedItems = useMemo(
    () => (dashboard?.items || []).filter((i) => i.archived && i.card),
    [dashboard],
  );

  const selectedItems = useMemo(() => {
    const set = new Set(selectedIds);
    return (dashboard?.items || []).filter((i) => set.has(i.thread_id));
  }, [dashboard, selectedIds]);

  const compareItems = useMemo(() => {
    if (compareIds.length > 0) {
      const set = new Set(compareIds);
      const picked = archivedItems.filter((i) => set.has(i.thread_id)).slice(0, 4);
      if (picked.length > 0) return picked;
    }
    const chosenArchived = selectedItems.filter((i) => i.archived && i.card).slice(0, 4);
    if (chosenArchived.length >= 2) return chosenArchived;
    return archivedItems.slice(0, 3);
  }, [archivedItems, compareIds, selectedItems]);

  const toggleSelect = (tid: string) => {
    setSelectedIds((prev) => (prev.includes(tid) ? prev.filter((x) => x !== tid) : [...prev, tid]));
  };

  const handleSyncCatalog = async (maxPages: number, folderId?: string, folderLabel?: string) => {
    if (!adapter) return;
    setBusy(folderId ? `sync-folder-${folderId}` : `sync-${maxPages}`);
    try {
      const res = await adapter.callTool('app_sync_catalog', {
        max_pages: maxPages,
        folder_id: folderId ?? null,
      });
      if (res.dashboard) setDashboard(res.dashboard as VaultDashboardState);
      if (res.ok) {
        showToast(
          'ok',
          folderLabel
            ? `「${folderLabel}」同步好了，拉取 ${res.favorites_synced} 篇`
            : `同步完成：${res.folders_synced} 个收藏夹、${res.favorites_synced} 篇帖子`,
        );
      } else {
        showToast('err', String(res.error || '同步失败'));
      }
    } catch (e) {
      showToast('err', `同步异常：${String(e)}`);
    } finally {
      setBusy(null);
    }
  };

  const handleDispatchArchaeology = async (threadIds: string[], label?: string) => {
    if (!adapter || threadIds.length === 0) return;
    const batch = threadIds.slice(0, 8);
    const prompt = [
      `帮我用 qc-fav-vault 整理一下这 ${batch.length} 篇收藏帖${label ? `（${label}）` : ''}：`,
      `thread_ids = ${JSON.stringify(batch)}`,
      '1. 先调 `fetch_archaeology_bundle(thread_ids=...)` 读一下正文、附件，还有过滤掉水贴后的首尾楼层和楼中楼；',
      '2. 帮每篇理成笔记（方向、类型、一句话核心思路、用到的因子和参数、评论区有没有补充或坑 green/yellow/red 并注明楼层、标签）；',
      '3. 调 `upsert_strategy_cards` 存进本地并更新面板。',
    ].join('\n');

    const res = await adapter.sendToChat(prompt);
    if (res.sent) {
      showToast('info', `已发到对话框，正在整理这 ${batch.length} 篇，写完会自动刷新`);
    } else if (res.copied) {
      showToast('info', `已复制这 ${batch.length} 篇的整理指令，粘贴到你的对话框发出去就行`);
    } else if (res.fallbackText) {
      setPromptFallback(res.fallbackText);
    }
  };

  const handleAttachSelectedContext = async () => {
    if (!adapter || selectedItems.length === 0) return;
    const summary = selectedItems
      .slice(0, 8)
      .map((it) => {
        const note = it.card ? `｜${it.card.market}·${it.card.health_label}｜${it.card.one_liner}` : '｜未整理';
        return `- #${it.thread_id} ${it.title}${note} (${it.url})`;
      })
      .join('\n');
    const ok = await adapter.attachContext(`已从收藏夹选中以下 ${Math.min(8, selectedItems.length)} 篇帖子：\n${summary}`);
    if (ok) showToast('ok', `已把选中的 ${Math.min(8, selectedItems.length)} 篇附到下次对话，直接提问就行`);
  };

  const handleUpdateUserCard = async (threadId: string, userStatus?: string, userNote?: string) => {
    if (!adapter) return;
    setBusy(`save-${threadId}`);
    try {
      const res = await adapter.callTool('app_update_card_state', {
        thread_id: threadId,
        user_status: userStatus,
        user_note: userNote,
      });
      if (res.dashboard) setDashboard(res.dashboard as VaultDashboardState);
      if (res.ok) showToast('ok', `已保存 #${threadId} 的笔记`);
      else showToast('err', String(res.error || '保存失败'));
    } catch (e) {
      showToast('err', `保存异常：${String(e)}`);
    } finally {
      setBusy(null);
    }
  };

  const handleExportMarkdown = async (ids?: string[]) => {
    if (!adapter) return;
    setBusy('export');
    try {
      const res = await adapter.callTool('export_markdown_cards', {
        thread_ids: ids && ids.length > 0 ? ids : null,
      });
      if (res.ok) {
        const count = Number(res.exported_count || 0);
        const dir = String(res.output_dir || '');
        const indexFile = String(res.index_file || '');
        setLastExport({ count, dir, indexFile });
        showToast('ok', `已导出 ${count} 篇笔记到 ${dir}`);
      } else {
        showToast('err', String(res.error || '导出失败'));
      }
    } catch (e) {
      showToast('err', `导出异常：${String(e)}`);
    } finally {
      setBusy(null);
    }
  };

  const handleExecuteConfirmedModal = async () => {
    if (!modal || !adapter) return;
    setBusy('modal-confirm');
    try {
      if (modal.kind === 'sync_folder') {
        const res = await adapter.callTool('confirm_sync_to_bbs_folder', {
          thread_ids: modal.threadIds,
          folder_name: modal.folderName.trim(),
          confirmed: true,
          confirm_create: true,
        });
        if (res.dashboard) setDashboard(res.dashboard as VaultDashboardState);
        if (res.ok) {
          showToast('ok', `已把 ${res.succeeded}/${res.total} 篇加入「${modal.folderName.trim()}」`);
        } else {
          showToast('err', `部分归档失败（成功 ${res.succeeded ?? 0}/${res.total ?? modal.threadIds.length}）`);
        }
      } else if (modal.kind === 'vote') {
        const res = await adapter.callTool('confirm_vote_thread', {
          thread_id: modal.item.thread_id,
          amount: modal.amount,
          confirmed: true,
        });
        if (res.ok) {
          showToast('ok', `已给 #${modal.item.thread_id} 投了 ${res.meaning}`);
        } else {
          showToast('err', String(res.error || '投籽失败'));
        }
      }
    } catch (e) {
      showToast('err', `执行异常：${String(e)}`);
    } finally {
      setBusy(null);
      setModal(null);
    }
  };

  const stats = dashboard?.stats;
  const totalDenominator = stats ? Math.max(stats.totalFavorites, stats.onlineTotal || 0) : 0;
  const progressPct =
    stats && totalDenominator > 0 ? Math.round((stats.archivedCount / totalDenominator) * 100) : 0;

  return (
    <div className="px-3.5 py-3.5 sm:px-5 sm:py-4 pb-6 max-w-5xl mx-auto text-[13px] leading-relaxed">
      {toolLoadingText && (
        <div
          className="rounded-xl border px-3 py-1.5 mb-2.5 flex items-center gap-2 text-[12px]"
          style={{ background: 'var(--qc-accent-soft)', borderColor: 'var(--qc-accent)', color: 'var(--qc-accent)' }}
        >
          <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
          <span>{toolLoadingText}</span>
        </div>
      )}
      {/* Header */}
      <header className="qc-card rounded-2xl px-4 py-3.5 mb-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0 flex-1">
          <div
            className="w-9 h-9 rounded-xl flex items-center justify-center shrink-0 border"
            style={{
              background: 'var(--qc-accent-soft)',
              borderColor: 'color-mix(in srgb, var(--qc-accent) 24%, transparent)',
              color: 'var(--qc-accent)',
            }}
          >
            <Archive className="w-4.5 h-4.5" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="font-semibold text-[15.5px] tracking-tight truncate">
                收藏夹整理
              </h1>
              <span
                className="text-[10.5px] px-2 py-0.5 rounded-full font-semibold tracking-wide"
                style={{
                  background: adapter?.mode === 'web' ? 'var(--qc-warn-soft)' : 'var(--qc-accent-soft)',
                  color: adapter?.mode === 'web' ? 'var(--qc-warn)' : 'var(--qc-accent)',
                }}
              >
                {adapter?.mode === 'web' ? '网页版' : 'MCP'}
              </span>
            </div>
            <p className="text-[11.5px] truncate mt-0.5" style={{ color: 'var(--qc-text-subtle)' }}>
              把吃灰的收藏帖理成笔记 · 顺带翻翻评论区有没有补充或坑
            </p>
          </div>
        </div>

        <div className="flex items-center gap-1.5 flex-wrap">
          <button
            type="button"
            disabled={busy !== null}
            onClick={() => handleSyncCatalog(15)}
            className="qc-btn-secondary inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-[12px] font-medium cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${busy?.startsWith('sync') ? 'animate-spin' : ''}`} />
            同步收藏
          </button>
          <button
            type="button"
            disabled={busy !== null || !stats?.archivedCount}
            onClick={() => handleExportMarkdown()}
            className="qc-btn-secondary inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-[12px] font-medium cursor-pointer disabled:opacity-50"
          >
            <Download className="w-3.5 h-3.5" />
            导出笔记
          </button>
          {adapter?.mode === 'mcp-app' && (
            <button
              type="button"
              disabled={busy !== null}
              onClick={handleOpenWeb}
              className="qc-btn-secondary inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-[12px] font-medium cursor-pointer disabled:opacity-50"
              title="在浏览器大屏打开同款网页版（共享同一份数据）"
            >
              <MonitorUp className="w-3.5 h-3.5" style={{ color: 'var(--qc-accent)' }} />
              <span className="hidden sm:inline">网页打开</span>
            </button>
          )}
          {adapter?.mode === 'web' && (
            <button
              type="button"
              aria-label="切换深浅色主题"
              title="切换深浅色主题"
              onClick={toggleThemeWeb}
              className="qc-btn-secondary p-1.5 rounded-lg cursor-pointer"
            >
              {theme === 'dark' ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>
          )}
        </div>
      </header>

      {/* Warning if qc missing */}
      {dashboard && !dashboard.qcStatus.installed && (
        <div
          className="rounded-xl border px-3.5 py-2.5 mb-3 flex items-start gap-2.5"
          style={{ background: 'var(--qc-danger-soft)', borderColor: 'var(--qc-danger)', color: 'var(--qc-danger)' }}
        >
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
          <div className="text-[12px]">
            未检测到本机官方 `qc` CLI，请先前往
            <button type="button" onClick={() => adapter?.openLink('https://www.quantclass.cn/mcp')} className="underline mx-1 cursor-pointer">
              quantclass.cn/mcp
            </button>
            安装并登录后重试。
          </div>
        </div>
      )}

      {/* Toast */}
      {toast && (
        <div
          className="rounded-xl border px-3.5 py-2 mb-3 flex items-center justify-between gap-2 text-[12px]"
          style={{
            background:
              toast.type === 'ok'
                ? 'var(--qc-success-soft)'
                : toast.type === 'err'
                  ? 'var(--qc-danger-soft)'
                  : 'var(--qc-accent-soft)',
            borderColor:
              toast.type === 'ok'
                ? 'var(--qc-success)'
                : toast.type === 'err'
                  ? 'var(--qc-danger)'
                  : 'var(--qc-accent)',
            color:
              toast.type === 'ok'
                ? 'var(--qc-success)'
                : toast.type === 'err'
                  ? 'var(--qc-danger)'
                  : 'var(--qc-accent)',
          }}
        >
          <span>{toast.text}</span>
          <button type="button" onClick={() => setToast(null)} className="cursor-pointer opacity-75">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Export result quick-open bar */}
      {lastExport && (
        <div
          className="rounded-xl border px-3.5 py-2 mb-3 flex flex-wrap items-center justify-between gap-2 text-[12px]"
          style={{ background: 'var(--qc-success-soft)', borderColor: 'var(--qc-success)', color: 'var(--qc-success)' }}
        >
          <span className="truncate">
            已导出 {lastExport.count} 篇 Markdown：<code className="font-mono text-[11px]">{lastExport.indexFile}</code>
          </span>
          <div className="flex items-center gap-2.5 shrink-0">
            <button
              type="button"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(lastExport.dir);
                  showToast('ok', '已复制导出目录路径');
                } catch {
                  setPromptFallback(lastExport.dir);
                }
              }}
              className="inline-flex items-center gap-1 font-medium hover:underline cursor-pointer"
            >
              <Copy className="w-3 h-3" /> 复制路径
            </button>
            {adapter?.mode === 'mcp-app' && (
              <button
                type="button"
                onClick={async () => {
                  const opened = await adapter.openLocalFile(lastExport.indexFile);
                  if (!opened) showToast('info', `文件已保存在：${lastExport.indexFile}`);
                }}
                className="font-semibold underline cursor-pointer"
              >
                打开索引文件
              </button>
            )}
            <button type="button" aria-label="关闭提示" onClick={() => setLastExport(null)} className="cursor-pointer opacity-75">
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* Subtle callout when online has more favorites beyond fast initial seed */}
      {stats?.hasMoreOnline && (
        <div
          className="rounded-xl border px-3.5 py-2 mb-3 flex flex-wrap items-center justify-between gap-2 text-[12px]"
          style={{ background: 'var(--qc-accent-soft)', borderColor: 'var(--qc-accent)', color: 'var(--qc-accent)' }}
        >
          <span>
            当前本地已同步 {stats.totalFavorites}
            {stats.onlineTotal && stats.onlineTotal > stats.totalFavorites ? ` / 线上共 ${stats.onlineTotal}` : ''} 篇收藏，还有未拉完的帖子。
          </span>
          <button
            type="button"
            disabled={busy !== null}
            onClick={() => handleSyncCatalog(20)}
            className="font-semibold underline cursor-pointer disabled:opacity-50"
          >
            拉取全部 →
          </button>
        </div>
      )}

      {/* Compact Single-Line Progress & Feedback Strip (Scheme A) */}
      <div
        className="qc-card rounded-xl px-3.5 py-2 mb-3 flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5 text-[12px]"
        style={{ color: 'var(--qc-text-muted)' }}
      >
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <button
            type="button"
            onClick={() => {
              setActiveTab('vault');
              setHealthFilter('all');
              setStatusFilter('all');
            }}
            className="font-semibold tabular-nums cursor-pointer hover:underline"
            style={{ color: 'var(--qc-text)' }}
          >
            {stats?.onlineTotal && stats.onlineTotal > stats.totalFavorites
              ? `${stats.totalFavorites}/${stats.onlineTotal}`
              : stats?.totalFavorites ?? 0}{' '}
            篇收藏
          </button>
          <span className="text-[11.5px]" style={{ color: 'var(--qc-text-subtle)' }}>
            （{stats?.folderCount ?? 0} 个夹）
          </span>
          <span className="opacity-30">·</span>
          <span className="inline-flex items-center gap-1.5 tabular-nums">
            <span>
              已整理 <strong style={{ color: 'var(--qc-accent)' }}>{stats?.archivedCount ?? 0}</strong> 篇 ({progressPct}%)
            </span>
            <span className="inline-block w-14 h-1.5 rounded-full overflow-hidden align-middle" style={{ background: 'var(--qc-surface-muted)' }}>
              <span className="block h-full rounded-full transition-all" style={{ width: `${progressPct}%`, background: 'var(--qc-accent)' }} />
            </span>
          </span>
          <span className="opacity-30">·</span>
          {[
            { id: 'green' as const, label: '可参考', count: stats?.healthCounts.green ?? 0, color: 'var(--qc-success)' },
            { id: 'yellow' as const, label: '有补充', count: stats?.healthCounts.yellow ?? 0, color: 'var(--qc-warn)' },
            { id: 'red' as const, label: '有坑', count: stats?.healthCounts.red ?? 0, color: 'var(--qc-danger)' },
          ].map((h) => {
            const active = healthFilter === h.id && activeTab === 'vault';
            return (
              <button
                key={h.id}
                type="button"
                onClick={() => {
                  setActiveTab('vault');
                  setHealthFilter(healthFilter === h.id ? 'all' : h.id);
                }}
                className="inline-flex items-center gap-1 tabular-nums px-1.5 py-0.5 rounded-md cursor-pointer transition"
                style={{
                  background: active ? 'var(--qc-surface-muted)' : 'transparent',
                  color: active ? h.color : 'var(--qc-text-muted)',
                  fontWeight: active ? 600 : 400,
                }}
              >
                <span style={{ color: h.color }}>●</span>
                <span>{h.label} {h.count}</span>
              </button>
            );
          })}
        </div>

        <span className="text-[11px] tabular-nums shrink-0" style={{ color: 'var(--qc-text-subtle)' }}>
          {stats?.lastSyncedAt ? `更新于 ${stats.lastSyncedAt.slice(11, 16)}` : '正在同步'}
        </span>
      </div>

      {/* Tabs */}
      <nav
        className="grid grid-cols-3 gap-1 p-1 rounded-xl border mb-3.5"
        style={{ background: 'var(--qc-surface-muted)', borderColor: 'var(--qc-border)' }}
      >
        {[
          { id: 'vault' as const, label: '收藏列表', shortLabel: '列表', icon: BookOpen, badge: filteredItems.length },
          { id: 'archaeology' as const, label: '按夹整理', shortLabel: '收藏夹', icon: FolderKanban, badge: dashboard?.folders.length ?? 0 },
          { id: 'compare' as const, label: '并排对比', shortLabel: '对比', icon: Scale, badge: compareItems.length },
        ].map((tab) => {
          const active = activeTab === tab.id;
          const Icon = tab.icon;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className="min-w-0 flex items-center justify-center gap-1 py-2 px-1.5 sm:px-2.5 rounded-lg text-[11.5px] sm:text-[12.5px] font-medium transition cursor-pointer"
              style={
                active
                  ? { background: 'var(--qc-surface)', color: 'var(--qc-accent)', boxShadow: '0 1px 2px rgba(0,0,0,0.06)' }
                  : { color: 'var(--qc-text-muted)' }
              }
            >
              <Icon className="w-3.5 h-3.5 shrink-0 hidden sm:inline-block" />
              <span className="truncate sm:hidden">{tab.shortLabel}</span>
              <span className="truncate hidden sm:inline">{tab.label}</span>
              <span className="text-[10.5px] px-1.5 rounded-full tabular-nums shrink-0" style={{ background: active ? 'var(--qc-accent-soft)' : 'transparent' }}>
                {tab.badge}
              </span>
            </button>
          );
        })}
      </nav>

      {/* Floating Batch Action Bar (only on Vault / Folder tabs, never on Compare tab) */}
      {selectedIds.length > 0 && activeTab !== 'compare' && (
        <div
          className="rounded-xl border px-3.5 py-2.5 mb-3 flex flex-wrap items-center justify-between gap-2"
          style={{ background: 'var(--qc-accent-soft)', borderColor: 'var(--qc-accent)' }}
        >
          <div className="text-[12.5px] font-medium" style={{ color: 'var(--qc-accent)' }}>
            已选 <strong>{selectedIds.length}</strong> 篇
            {selectedIds.length > 8 && <span className="ml-1 text-[11px] opacity-80">（每次最多整理前 8 篇）</span>}
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            <button
              type="button"
              onClick={() => handleDispatchArchaeology(selectedIds)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[12px] font-semibold text-white cursor-pointer"
              style={{ background: 'var(--qc-accent)' }}
            >
              <Sparkles className="w-3.5 h-3.5" /> 整理这几篇
            </button>
            {adapter?.canUpdateContext && (
              <button
                type="button"
                onClick={handleAttachSelectedContext}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[12px] font-medium cursor-pointer"
                style={{ background: 'var(--qc-surface)', borderColor: 'var(--qc-border)' }}
              >
                <Paperclip className="w-3.5 h-3.5" /> 附给对话
              </button>
            )}
            <button
              type="button"
              onClick={() => {
                const chosenArch = selectedItems.filter((i) => i.archived && i.card).map((i) => i.thread_id);
                if (chosenArch.length > 0) setCompareIds(chosenArch.slice(0, 4));
                setActiveTab('compare');
              }}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[12px] font-medium cursor-pointer"
              style={{ background: 'var(--qc-surface)', borderColor: 'var(--qc-border)' }}
            >
              <Scale className="w-3.5 h-3.5" /> 放一起对比
            </button>
            <button
              type="button"
              onClick={() =>
                setModal({
                  kind: 'sync_folder',
                  threadIds: selectedIds,
                  folderName: selectedItems[0]?.card?.recommended_folder || '整理-精选策略',
                })
              }
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[12px] font-medium cursor-pointer"
              style={{ background: 'var(--qc-surface)', borderColor: 'var(--qc-border)' }}
            >
              <FolderPlus className="w-3.5 h-3.5" /> 归入收藏夹
            </button>
            <button
              type="button"
              onClick={() => handleExportMarkdown(selectedIds)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[12px] font-medium cursor-pointer"
              style={{ background: 'var(--qc-surface)', borderColor: 'var(--qc-border)' }}
            >
              <Download className="w-3.5 h-3.5" /> 导出笔记
            </button>
            <button
              type="button"
              onClick={() => setSelectedIds([])}
              className="text-[12px] px-1.5 py-1 cursor-pointer opacity-75 hover:opacity-100"
            >
              取消
            </button>
          </div>
        </div>
      )}

      {/* Loading */}
      {!dashboard ? (
        <div
          className="rounded-xl border p-8 flex flex-col items-center justify-center gap-2"
          style={{ background: 'var(--qc-surface)', borderColor: 'var(--qc-border)', color: 'var(--qc-text-muted)' }}
        >
          <Loader2 className="w-5 h-5 animate-spin" />
          <span>正在同步你的收藏夹...</span>
        </div>
      ) : null}

      {/* TAB 1: Strategy Asset Vault */}
      {dashboard && activeTab === 'vault' && (
        <section className="space-y-3">
          <div className="qc-card rounded-xl p-3 flex flex-wrap items-center gap-2">
            <div className="relative flex-1 min-w-[180px]">
              <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 opacity-45" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="搜标题 / 因子 / 标签 / #ID..."
                className="qc-input w-full pl-8 pr-7 py-1.5 rounded-lg text-[12.5px]"
              />
              {query && (
                <button
                  type="button"
                  aria-label="清空搜索"
                  onClick={() => setQuery('')}
                  className="absolute right-2 top-1/2 -translate-y-1/2 opacity-50 hover:opacity-100 cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            <select
              value={folderFilter}
              onChange={(e) => setFolderFilter(e.target.value)}
              className="qc-input px-2 py-1.5 rounded-lg text-[12px]"
            >
              <option value="ALL">全部收藏夹</option>
              {dashboard.folders.map((f) => (
                <option key={f.id} value={f.name}>
                  {f.name} ({f.thread_count})
                </option>
              ))}
            </select>

            <select
              value={marketFilter}
              onChange={(e) => setMarketFilter(e.target.value)}
              className="qc-input px-2 py-1.5 rounded-lg text-[12px]"
            >
              <option value="ALL">全部方向</option>
              {dashboard.taxonomy.markets.map((m) => (
                <option key={m} value={m}>{m}</option>
              ))}
            </select>

            <div className="flex items-center gap-1">
              {[
                { id: 'all' as const, label: '全部' },
                { id: 'archived' as const, label: '已整理' },
                { id: 'pending' as const, label: '未整理' },
              ].map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setStatusFilter(s.id)}
                  className="px-2 py-1 rounded-lg border text-[11.5px] cursor-pointer"
                  style={
                    statusFilter === s.id
                      ? { background: 'var(--qc-accent-soft)', borderColor: 'var(--qc-accent)', color: 'var(--qc-accent)', fontWeight: 600 }
                      : { background: 'var(--qc-bg)', borderColor: 'var(--qc-border)', color: 'var(--qc-text-muted)' }
                  }
                >
                  {s.label}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-1 flex-wrap">
              {(['all', 'green', 'yellow', 'red'] as const).map((h) => (
                <button
                  key={h}
                  type="button"
                  onClick={() => setHealthFilter(h)}
                  className="px-2 py-1 rounded-lg border text-[11.5px] cursor-pointer"
                  style={
                    healthFilter === h
                      ? { background: 'var(--qc-accent-soft)', borderColor: 'var(--qc-accent)', color: 'var(--qc-accent)', fontWeight: 600 }
                      : { background: 'var(--qc-bg)', borderColor: 'var(--qc-border)', color: 'var(--qc-text-muted)' }
                  }
                >
                  {h === 'all' ? '全部反馈' : h === 'green' ? '🟢 可参考' : h === 'yellow' ? '🟡 有补充' : '🔴 有坑'}
                </button>
              ))}
            </div>
          </div>

          {filteredItems.some((i) => !i.archived) && selectedIds.length === 0 && (
            <div className="flex items-center justify-between px-1 text-[11.5px]" style={{ color: 'var(--qc-text-subtle)' }}>
              <span>共 {filteredItems.length} 篇，勾选几篇就能批量整理、对比或重新归类</span>
              <button
                type="button"
                onClick={() =>
                  setSelectedIds(
                    filteredItems
                      .filter((i) => !i.archived && i.can_view_content)
                      .slice(0, 6)
                      .map((i) => i.thread_id),
                  )
                }
                className="font-medium hover:underline cursor-pointer"
                style={{ color: 'var(--qc-accent)' }}
              >
                选本页前 6 篇未整理的 →
              </button>
            </div>
          )}

          <div className="space-y-2.5">
            {filteredItems.slice(0, visibleCount).map((item) => {
              const selected = selectedIds.includes(item.thread_id);
              const expanded = expandedId === item.thread_id;
              const card = item.card;
              const preview = previewMap[item.thread_id];
              const hStyle = card ? HEALTH_STYLE[card.health_status] || HEALTH_STYLE.green : null;

              return (
                <article
                  key={item.thread_id}
                  className="qc-card qc-card-interactive rounded-xl overflow-hidden"
                  style={{
                    borderColor: selected ? 'var(--qc-accent)' : undefined,
                    borderLeftWidth: hStyle ? '4px' : '1px',
                    borderLeftColor: hStyle ? hStyle.dot : undefined,
                  }}
                >
                  <div className="p-3.5">
                    <div className="flex items-start gap-2.5">
                      <button
                        type="button"
                        onClick={() => toggleSelect(item.thread_id)}
                        className="mt-0.5 shrink-0 cursor-pointer"
                        style={{ color: selected ? 'var(--qc-accent)' : 'var(--qc-text-subtle)' }}
                      >
                        {selected ? <CheckSquare className="w-4.5 h-4.5" /> : <Square className="w-4.5 h-4.5" />}
                      </button>

                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5 flex-wrap mb-1">
                          <span className="font-mono text-[11px] px-1.5 py-0.5 rounded" style={{ background: 'var(--qc-surface-muted)', color: 'var(--qc-text-muted)' }}>
                            #{item.thread_id}
                          </span>
                          {item.is_essence && (
                            <span className="text-[10.5px] px-1.5 py-0.5 rounded font-medium" style={{ background: 'var(--qc-warn-soft)', color: 'var(--qc-warn)' }}>
                              精华
                            </span>
                          )}
                          {card ? (
                            <>
                              <span className="text-[11px] px-2 py-0.5 rounded-full font-medium" style={{ background: 'var(--qc-accent-soft)', color: 'var(--qc-accent)' }}>
                                {formatMarketAndType(card.market, card.asset_type)}
                              </span>
                              <span className="text-[11px] px-2 py-0.5 rounded-full font-medium" style={{ background: hStyle!.bg, color: hStyle!.color }}>
                                {hStyle!.label}
                              </span>
                            </>
                          ) : (
                            <span className="text-[11px] px-2 py-0.5 rounded-full" style={{ background: 'var(--qc-surface-muted)', color: 'var(--qc-text-subtle)' }}>
                              未整理
                            </span>
                          )}
                          {item.folders.map((f, idx) => (
                            <span key={idx} className="text-[10.5px] px-1.5 py-0.5 rounded border" style={{ borderColor: 'var(--qc-border)', color: 'var(--qc-text-subtle)' }}>
                              {f.name}
                            </span>
                          ))}
                        </div>

                        <div className="flex items-start justify-between gap-3">
                          <button
                            type="button"
                            onClick={() => setExpandedId(expanded ? null : item.thread_id)}
                            className="text-left font-semibold text-[14px] hover:underline cursor-pointer"
                          >
                            {item.title}
                          </button>
                          <div className="shrink-0 text-[11.5px] tabular-nums" style={{ color: 'var(--qc-text-subtle)' }}>
                            {item.vote_count} 籽 · {item.post_count} 回复
                          </div>
                        </div>

                        {card ? (
                          <div className="mt-2 space-y-2">
                            <p className="text-[12.5px]" style={{ color: 'var(--qc-text-muted)' }}>
                              <strong>核心思路：</strong>{card.one_liner}
                            </p>
                            {card.key_factors.length > 0 && (
                              <div className="flex flex-wrap gap-1.5">
                                {card.key_factors.map((f, idx) => (
                                  <span key={idx} className="text-[11px] px-2 py-0.5 rounded font-mono" style={{ background: 'var(--qc-bg)', border: '1px solid var(--qc-border)' }}>
                                    {f}
                                  </span>
                                ))}
                              </div>
                            )}
                            {card.errata_notes.length > 0 && (
                              <div className="rounded-lg p-2 text-[11.5px] border" style={{ background: hStyle!.bg, borderColor: hStyle!.dot }}>
                                <div className="font-semibold flex items-center gap-1 mb-0.5" style={{ color: hStyle!.color }}>
                                  <ShieldAlert className="w-3.5 h-3.5" />
                                  评论区提醒（{card.errata_notes.length} 条）
                                </div>
                                <ul className="space-y-0.5">
                                  {(expanded ? card.errata_notes : card.errata_notes.slice(0, 2)).map((e, idx) => (
                                    <li key={idx}>
                                      <strong>[{e.kind} · {e.floor_ref}]</strong>（{e.author}）：{e.summary}
                                    </li>
                                  ))}
                                </ul>
                              </div>
                            )}

                            {expanded && (
                              <div className="pt-2 border-t space-y-2.5 text-[12px]" style={{ borderColor: 'var(--qc-border)' }}>
                                {card.core_logic && (
                                  <div>
                                    <div className="font-semibold mb-0.5">具体思路</div>
                                    <p className="whitespace-pre-wrap" style={{ color: 'var(--qc-text-muted)' }}>{card.core_logic}</p>
                                  </div>
                                )}
                                {(card.key_params || card.backtest_scope) && (
                                  <div className="grid sm:grid-cols-2 gap-2">
                                    <div className="rounded-lg p-2 border" style={{ background: 'var(--qc-bg)', borderColor: 'var(--qc-border)' }}>
                                      <span className="font-semibold">参数：</span>
                                      <span style={{ color: 'var(--qc-text-muted)' }}>{card.key_params || '未注明'}</span>
                                    </div>
                                    <div className="rounded-lg p-2 border" style={{ background: 'var(--qc-bg)', borderColor: 'var(--qc-border)' }}>
                                      <span className="font-semibold">回测范围：</span>
                                      <span style={{ color: 'var(--qc-text-muted)' }}>{card.backtest_scope || '未注明'}</span>
                                    </div>
                                  </div>
                                )}
                                {item.attachments.length > 0 && (
                                  <div className="flex items-center gap-2 flex-wrap">
                                    <Paperclip className="w-3.5 h-3.5 opacity-70" />
                                    {item.attachments.map((a, i) => (
                                      <span key={i} className="text-[11px] font-mono px-2 py-0.5 rounded border" style={{ borderColor: 'var(--qc-border)' }}>
                                        {a.file_name}
                                      </span>
                                    ))}
                                  </div>
                                )}
                                <div className="flex flex-wrap items-center gap-2 pt-1">
                                  <select
                                    value={card.user_status}
                                    onChange={(e) => handleUpdateUserCard(item.thread_id, e.target.value, undefined)}
                                    className="px-2 py-1 rounded-lg border text-[12px]"
                                    style={{ background: 'var(--qc-bg)', borderColor: 'var(--qc-border)', color: 'var(--qc-text)' }}
                                  >
                                    {USER_STATUS_OPTIONS.map((o) => (
                                      <option key={o.id} value={o.id}>{o.label}</option>
                                    ))}
                                  </select>
                                  <input
                                    type="text"
                                    value={noteDrafts[item.thread_id] ?? card.user_note}
                                    onChange={(e) => setNoteDrafts((p) => ({ ...p, [item.thread_id]: e.target.value }))}
                                    placeholder="记点自己的笔记或复现结果..."
                                    className="flex-1 min-w-[160px] px-2.5 py-1 rounded-lg border text-[12px] outline-none"
                                    style={{ background: 'var(--qc-bg)', borderColor: 'var(--qc-border)', color: 'var(--qc-text)' }}
                                  />
                                  <button
                                    type="button"
                                    disabled={busy === `save-${item.thread_id}`}
                                    onClick={() => handleUpdateUserCard(item.thread_id, undefined, noteDrafts[item.thread_id] ?? card.user_note)}
                                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[12px] cursor-pointer"
                                    style={{ borderColor: 'var(--qc-accent)', color: 'var(--qc-accent)' }}
                                  >
                                    <Check className="w-3.5 h-3.5" /> 保存
                                  </button>
                                </div>
                              </div>
                            )}
                          </div>
                        ) : (
                          <div className="mt-1.5 space-y-2">
                            <div className="text-[11.5px]" style={{ color: 'var(--qc-text-subtle)' }}>
                              作者：{item.author_name || '未知'} · 收藏于 {item.favorited_at ? item.favorited_at.slice(0, 10) : '未知'}
                              {!item.can_view_content && (
                                <span className="ml-2 font-medium" style={{ color: 'var(--qc-danger)' }}>
                                  （当前账号无权看正文，整理时会自动跳过）
                                </span>
                              )}
                            </div>

                            {expanded && busy === `preview-${item.thread_id}` && (
                              <div className="rounded-lg p-3 border text-[12px] flex items-center gap-2" style={{ background: 'var(--qc-bg)', borderColor: 'var(--qc-border)', color: 'var(--qc-text-muted)' }}>
                                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                <span>正在加载正文和评论区...</span>
                              </div>
                            )}

                            {expanded && preview && (
                              <div className="rounded-lg p-3 border space-y-2 text-[12px]" style={{ background: 'var(--qc-bg)', borderColor: 'var(--qc-border)' }}>
                                <div className="flex items-center justify-between flex-wrap gap-1">
                                  <span className="font-semibold" style={{ color: 'var(--qc-accent)' }}>正文与回复预览</span>
                                  <span className="text-[11px]" style={{ color: 'var(--qc-text-subtle)' }}>
                                    留了 {preview.substantive_posts?.length ?? 0} 条有效回复，滤掉 {preview.water_posts_filtered ?? 0} 条水贴
                                  </span>
                                </div>
                                <pre className="whitespace-pre-wrap font-sans text-[12px] max-h-48 overflow-auto p-2.5 rounded border leading-relaxed" style={{ background: 'var(--qc-surface)', borderColor: 'var(--qc-border)', color: 'var(--qc-text-muted)' }}>
                                  {cleanPreviewMarkdown(preview.body_markdown)}
                                </pre>
                                {(preview.substantive_posts?.length || 0) > 0 && (
                                  <div className="space-y-1">
                                    <div className="font-semibold text-[11.5px]">评论区摘录</div>
                                    {preview.substantive_posts!.slice(0, 4).map((p) => (
                                      <div key={p.post_id} className="text-[11.5px] p-1.5 rounded border" style={{ background: 'var(--qc-surface)', borderColor: 'var(--qc-border)' }}>
                                        <strong>{p.author}{p.is_op ? ' [楼主]' : ''}</strong>：{p.content.slice(0, 160)}
                                        {(p.comments?.length || 0) > 0 && (
                                          <div className="mt-0.5 pl-2 opacity-80">↳ 楼中楼({p.comments![0].author})：{p.comments![0].content.slice(0, 100)}</div>
                                        )}
                                      </div>
                                    ))}
                                  </div>
                                )}
                              </div>
                            )}
                          </div>
                        )}

                        <div className="mt-2.5 pt-2 border-t flex flex-wrap items-center justify-between gap-2 text-[11.5px]" style={{ borderColor: 'var(--qc-border)' }}>
                          <div className="flex items-center gap-3">
                            {card ? (
                              <button
                                type="button"
                                onClick={() => setExpandedId(expanded ? null : item.thread_id)}
                                className="cursor-pointer hover:underline"
                                style={{ color: 'var(--qc-accent)' }}
                              >
                                {expanded ? '收起' : '看详细笔记'}
                              </button>
                            ) : (
                              item.can_view_content && (
                                <>
                                  <button
                                    type="button"
                                    onClick={() => handlePreviewThread(item.thread_id)}
                                    className="cursor-pointer hover:underline inline-flex items-center gap-1"
                                    style={{ color: 'var(--qc-text-muted)' }}
                                  >
                                    <Eye className="w-3 h-3" /> {expanded && preview ? '收起预览' : '快速预览'}
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => handleDispatchArchaeology([item.thread_id], item.title.slice(0, 14))}
                                    className="cursor-pointer hover:underline inline-flex items-center gap-1 font-medium"
                                    style={{ color: 'var(--qc-accent)' }}
                                  >
                                    <Sparkles className="w-3 h-3" /> 整理这篇
                                  </button>
                                </>
                              )
                            )}
                            <button
                              type="button"
                              onClick={() => setModal({ kind: 'vote', item, amount: 2 })}
                              className="cursor-pointer hover:underline inline-flex items-center gap-1"
                              style={{ color: 'var(--qc-text-muted)' }}
                            >
                              <Award className="w-3 h-3" /> 投籽
                            </button>
                          </div>

                          <button
                            type="button"
                            onClick={() => adapter?.openLink(item.url)}
                            className="inline-flex items-center gap-1 cursor-pointer hover:underline"
                            style={{ color: 'var(--qc-text-subtle)' }}
                          >
                            原帖 <ExternalLink className="w-3 h-3" />
                          </button>
                        </div>
                      </div>
                    </div>
                  </div>
                </article>
              );
            })}

            {filteredItems.length > visibleCount && (
              <div className="flex items-center justify-center gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setVisibleCount((c) => c + 50)}
                  className="px-4 py-1.5 rounded-lg border text-[12px] font-medium cursor-pointer"
                  style={{ background: 'var(--qc-surface)', borderColor: 'var(--qc-border)' }}
                >
                  再加载 50 篇（当前 {visibleCount} / {filteredItems.length}）
                </button>
                <button
                  type="button"
                  onClick={() => setVisibleCount(filteredItems.length)}
                  className="px-3 py-1.5 rounded-lg text-[12px] cursor-pointer hover:underline"
                  style={{ color: 'var(--qc-accent)' }}
                >
                  全部展开
                </button>
              </div>
            )}
          </div>
        </section>
      )}

      {/* TAB 2: Folder Panorama & Batch Organization */}
      {dashboard && activeTab === 'archaeology' && (
        <section className="grid sm:grid-cols-2 gap-3">
          {dashboard.folders.map((folder) => {
            const inFolder = dashboard.items.filter((i) => i.folders.some((f) => f.name === folder.name));
            const doneCount = inFolder.filter((i) => i.archived).length;
            const pendingIds = inFolder.filter((i) => !i.archived && i.can_view_content).map((i) => i.thread_id);
            const denom = Math.max(folder.thread_count, inFolder.length);
            const pct = denom > 0 ? Math.round((doneCount / denom) * 100) : 0;
            const incompleteSync = inFolder.length < folder.thread_count;

            return (
              <div
                key={folder.id}
                className="qc-card qc-card-interactive rounded-xl p-3.5 space-y-2.5"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-semibold text-[14px] flex items-center gap-1.5 flex-wrap">
                      <span className="truncate">{folder.name}</span>
                      {folder.is_default && (
                        <span className="text-[10px] px-1.5 py-0.5 rounded" style={{ background: 'var(--qc-surface-muted)' }}>默认</span>
                      )}
                    </div>
                    <div className="text-[11.5px] tabular-nums" style={{ color: 'var(--qc-text-subtle)' }}>
                      共 {folder.thread_count} 篇 · 已拉取 {inFolder.length} 篇 · 已整理 {doneCount} 篇
                    </div>
                  </div>
                  <span className="text-[12px] font-semibold tabular-nums shrink-0" style={{ color: 'var(--qc-accent)' }}>{pct}%</span>
                </div>

                <div className="h-1.5 rounded-full overflow-hidden" style={{ background: 'var(--qc-surface-muted)' }}>
                  <div className="h-full rounded-full transition-all" style={{ width: `${pct}%`, background: 'var(--qc-accent)' }} />
                </div>

                <div className="flex items-center justify-between gap-2 pt-1 flex-wrap">
                  <div className="flex items-center gap-2.5">
                    <button
                      type="button"
                      onClick={() => {
                        setFolderFilter(folder.name);
                        setActiveTab('vault');
                      }}
                      className="text-[12px] hover:underline cursor-pointer"
                      style={{ color: 'var(--qc-text-muted)' }}
                    >
                      看夹里的帖子
                    </button>
                    {incompleteSync && (
                      <button
                        type="button"
                        disabled={busy !== null}
                        onClick={() => handleSyncCatalog(Math.max(3, Math.ceil(folder.thread_count / 30) + 1), folder.id, folder.name)}
                        className="inline-flex items-center gap-1 text-[11.5px] hover:underline cursor-pointer disabled:opacity-40"
                        style={{ color: 'var(--qc-accent)' }}
                      >
                        <RefreshCw className={`w-3 h-3 ${busy === `sync-folder-${folder.id}` ? 'animate-spin' : ''}`} />
                        {inFolder.length === 0 ? `拉取本夹 (${folder.thread_count})` : `补齐 (${inFolder.length}/${folder.thread_count})`}
                      </button>
                    )}
                  </div>

                  {inFolder.length === 0 && folder.thread_count > 0 ? (
                    <button
                      type="button"
                      disabled={busy !== null}
                      onClick={() => handleSyncCatalog(Math.max(3, Math.ceil(folder.thread_count / 30) + 1), folder.id, folder.name)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[12px] font-medium cursor-pointer disabled:opacity-40"
                      style={{ borderColor: 'var(--qc-accent)', color: 'var(--qc-accent)', background: 'var(--qc-accent-soft)' }}
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${busy === `sync-folder-${folder.id}` ? 'animate-spin' : ''}`} />
                      拉取这个夹
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={pendingIds.length === 0}
                      onClick={() => handleDispatchArchaeology(pendingIds.slice(0, 6), `收藏夹「${folder.name}」`)}
                      className="qc-btn-primary inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[12px] font-medium cursor-pointer disabled:opacity-40"
                    >
                      <Sparkles className="w-3.5 h-3.5" />
                      {pendingIds.length > 0
                        ? `整理前 ${Math.min(6, pendingIds.length)} 篇`
                        : folder.thread_count === 0
                          ? '空收藏夹'
                          : '都整理完了'}
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </section>
      )}

      {/* TAB 3: Side-by-side Strategy PK Matrix */}
      {dashboard && activeTab === 'compare' && (
        <section className="space-y-3">
          {archivedItems.length === 0 ? (
            <div
              className="qc-card rounded-xl p-8 text-center space-y-2"
              style={{ color: 'var(--qc-text-muted)' }}
            >
              <Scale className="w-6 h-6 mx-auto opacity-50" />
              <div>先在列表里整理几篇帖子，就能在这里并排对照思路、参数和评论区反馈。</div>
            </div>
          ) : (
            <>
              {/* In-place note picker so users can switch compared notes without leaving Tab 3 */}
              <div className="qc-card rounded-xl p-3 space-y-2">
                <div className="flex items-center justify-between gap-2 text-[11.5px]" style={{ color: 'var(--qc-text-subtle)' }}>
                  <span>点选 2~4 篇已整理的笔记放一起对比（当前显示 {compareItems.length} 篇）：</span>
                  {compareIds.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setCompareIds([])}
                      className="hover:underline cursor-pointer"
                      style={{ color: 'var(--qc-accent)' }}
                    >
                      恢复默认前 3 篇
                    </button>
                  )}
                </div>
                <div className="flex items-center gap-1.5 flex-wrap">
                  {archivedItems.map((it) => {
                    const active = compareItems.some((c) => c.thread_id === it.thread_id);
                    const s = HEALTH_STYLE[it.card?.health_status || 'green'];
                    return (
                      <button
                        key={it.thread_id}
                        type="button"
                        onClick={() => {
                          const currIds = compareItems.map((c) => c.thread_id);
                          if (currIds.includes(it.thread_id)) {
                            if (currIds.length > 1) {
                              setCompareIds(currIds.filter((id) => id !== it.thread_id));
                            }
                          } else {
                            setCompareIds([...currIds.slice(-3), it.thread_id]);
                          }
                        }}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11.5px] max-w-[230px] cursor-pointer transition"
                        style={
                          active
                            ? { background: 'var(--qc-accent-soft)', borderColor: 'var(--qc-accent)', color: 'var(--qc-accent)', fontWeight: 600 }
                            : { background: 'var(--qc-bg)', borderColor: 'var(--qc-border)', color: 'var(--qc-text-muted)' }
                        }
                      >
                        <span className="w-2 h-2 rounded-full shrink-0" style={{ background: s.dot }} />
                        <span className="truncate">#{it.thread_id} {it.title}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
              {/* Narrow side-pane stacked PK cards (<640px) — zero horizontal overflow */}
              <div className="sm:hidden space-y-2.5">
                {[
                  { label: '方向 / 类型', render: (it: VaultItem) => formatMarketAndType(it.card?.market, it.card?.asset_type) },
                  {
                    label: '评论区反馈',
                    render: (it: VaultItem) => {
                      const s = HEALTH_STYLE[it.card?.health_status || 'green'];
                      return <span className="px-2 py-0.5 rounded-full text-[11px] font-medium" style={{ background: s.bg, color: s.color }}>{s.label}</span>;
                    },
                  },
                  { label: '核心思路', render: (it: VaultItem) => it.card?.one_liner || '—' },
                  { label: '用到的因子', render: (it: VaultItem) => (it.card?.key_factors || []).join(' / ') || '—' },
                  { label: '参数与回测', render: (it: VaultItem) => [it.card?.key_params, it.card?.backtest_scope].filter(Boolean).join(' ｜ ') || '—' },
                  {
                    label: '评论区提醒',
                    render: (it: VaultItem) =>
                      (it.card?.errata_notes || []).length > 0
                        ? it.card!.errata_notes.map((e) => `[${e.kind}] ${e.summary}`).join('；')
                        : '暂未看到明显问题',
                  },
                ].map((dim) => (
                  <div
                    key={dim.label}
                    className="rounded-xl border p-3 space-y-2"
                    style={{ background: 'var(--qc-surface)', borderColor: 'var(--qc-border)' }}
                  >
                    <div className="text-[11.5px] font-semibold" style={{ color: 'var(--qc-accent)' }}>{dim.label}</div>
                    <div className="space-y-1.5">
                      {compareItems.map((it) => {
                        const s = HEALTH_STYLE[it.card?.health_status || 'green'];
                        return (
                          <div key={it.thread_id} className="rounded-lg p-2 border text-[12px]" style={{ background: 'var(--qc-bg)', borderColor: 'var(--qc-border)' }}>
                            <div className="flex items-center gap-1.5 mb-0.5">
                              <span className="w-2 h-2 rounded-full shrink-0" style={{ background: s.dot }} />
                              <button
                                type="button"
                                onClick={() => adapter?.openLink(it.url)}
                                className="font-semibold text-[11.5px] truncate hover:underline cursor-pointer text-left"
                              >
                                #{it.thread_id} {it.title}
                              </button>
                            </div>
                            <div style={{ color: 'var(--qc-text-muted)' }}>{dim.render(it)}</div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </div>

              {/* Desktop side-by-side matrix (>=640px) */}
              <div className="hidden sm:block rounded-xl border overflow-x-auto" style={{ background: 'var(--qc-surface)', borderColor: 'var(--qc-border)' }}>
                <table className="w-full border-collapse text-[12px]">
                  <thead>
                    <tr style={{ background: 'var(--qc-surface-muted)' }}>
                      <th className="p-3 text-left border-b whitespace-nowrap w-28" style={{ borderColor: 'var(--qc-border)' }}>对比维度</th>
                      {compareItems.map((it) => (
                        <th key={it.thread_id} className="p-3 text-left border-b min-w-[200px]" style={{ borderColor: 'var(--qc-border)' }}>
                          <button
                            type="button"
                            onClick={() => adapter?.openLink(it.url)}
                            className="font-semibold hover:underline cursor-pointer text-left"
                          >
                            #{it.thread_id} {it.title}
                          </button>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {[
                      { label: '方向 / 类型', render: (it: VaultItem) => formatMarketAndType(it.card?.market, it.card?.asset_type) },
                      {
                        label: '评论区反馈',
                        render: (it: VaultItem) => {
                          const s = HEALTH_STYLE[it.card?.health_status || 'green'];
                          return <span className="px-2 py-0.5 rounded-full font-medium" style={{ background: s.bg, color: s.color }}>{s.label}</span>;
                        },
                      },
                      { label: '核心思路', render: (it: VaultItem) => it.card?.one_liner || '—' },
                      { label: '用到的因子', render: (it: VaultItem) => (it.card?.key_factors || []).join(' / ') || '—' },
                      { label: '参数与回测', render: (it: VaultItem) => [it.card?.key_params, it.card?.backtest_scope].filter(Boolean).join(' ｜ ') || '—' },
                      {
                        label: '评论区提醒',
                        render: (it: VaultItem) =>
                          (it.card?.errata_notes || []).length > 0
                            ? it.card!.errata_notes.map((e) => `[${e.kind}] ${e.summary}`).join('；')
                            : '暂未看到明显问题',
                      },
                      { label: '我的进度', render: (it: VaultItem) => it.card?.user_status_label || '还没试' },
                    ].map((row) => (
                      <tr key={row.label}>
                        <td className="p-3 font-semibold border-b align-top whitespace-nowrap" style={{ borderColor: 'var(--qc-border)', color: 'var(--qc-text-subtle)' }}>
                          {row.label}
                        </td>
                        {compareItems.map((it) => (
                          <td key={it.thread_id} className="p-3 border-b align-top" style={{ borderColor: 'var(--qc-border)', color: 'var(--qc-text-muted)' }}>
                            {row.render(it)}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </section>
      )}

      {/* Confirmation Modal */}
      {modal && (
        <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div
            className="w-full max-w-md rounded-2xl border p-4 space-y-3 shadow-2xl"
            style={{ background: 'var(--qc-surface)', borderColor: 'var(--qc-border)' }}
          >
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-[14.5px] flex items-center gap-1.5">
                <ShieldCheck className="w-4.5 h-4.5" style={{ color: 'var(--qc-accent)' }} />
                {modal.kind === 'sync_folder' ? '归入线上收藏夹' : '给这篇帖子投籽'}
              </h3>
              <button type="button" aria-label="关闭弹窗" onClick={() => setModal(null)} className="cursor-pointer opacity-70">
                <X className="w-4 h-4" />
              </button>
            </div>

            {modal.kind === 'sync_folder' ? (
              <div className="space-y-2.5 text-[12.5px]">
                <p style={{ color: 'var(--qc-text-muted)' }}>
                  把选中的 <strong>{modal.threadIds.length}</strong> 篇加入下面这个收藏夹（没有的话会自动新建）。
                </p>
                <input
                  type="text"
                  value={modal.folderName}
                  onChange={(e) => setModal({ ...modal, folderName: e.target.value })}
                  placeholder="输入收藏夹名，比如：整理-选币因子"
                  className="w-full px-3 py-1.5 rounded-lg border text-[13px] outline-none"
                  style={{ background: 'var(--qc-bg)', borderColor: 'var(--qc-border)', color: 'var(--qc-text)' }}
                />
                <p className="text-[11.5px] rounded-lg p-2 border" style={{ background: 'var(--qc-success-soft)', borderColor: 'var(--qc-success)', color: 'var(--qc-success)' }}>
                  只会新增归类（走 <code className="font-mono font-semibold">fav-by-name</code>），不会删掉你原来收藏夹里的帖子。
                </p>
              </div>
            ) : (
              <div className="space-y-2.5 text-[12.5px]">
                <div className="font-medium">#{modal.item.thread_id} {modal.item.title}</div>
                <div className="space-y-1.5">
                  {VOTE_OPTIONS.map((v) => (
                    <label
                      key={v.n}
                      className="flex items-center gap-2 px-3 py-2 rounded-lg border cursor-pointer"
                      style={
                        modal.amount === v.n
                          ? { borderColor: 'var(--qc-accent)', background: 'var(--qc-accent-soft)' }
                          : { borderColor: 'var(--qc-border)', background: 'var(--qc-bg)' }
                      }
                    >
                      <input
                        type="radio"
                        name="vote-amount"
                        checked={modal.amount === v.n}
                        onChange={() => setModal({ ...modal, amount: v.n })}
                      />
                      <span>{v.label}</span>
                    </label>
                  ))}
                </div>
              </div>
            )}

            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setModal(null)}
                className="px-3 py-1.5 rounded-lg border text-[12.5px] cursor-pointer"
                style={{ borderColor: 'var(--qc-border)', background: 'var(--qc-bg)' }}
              >
                取消
              </button>
              <button
                type="button"
                disabled={busy === 'modal-confirm' || (modal.kind === 'sync_folder' && !modal.folderName.trim())}
                onClick={handleExecuteConfirmedModal}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-[12.5px] font-semibold text-white cursor-pointer disabled:opacity-50"
                style={{ background: 'var(--qc-accent)' }}
              >
                {busy === 'modal-confirm' && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                确认
              </button>
            </div>
          </div>
        </div>
      )}
      {/* Prompt Copy Fallback Modal */}
      {promptFallback && (
        <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div
            className="w-full max-w-md rounded-2xl border p-4 space-y-2.5 shadow-2xl"
            style={{ background: 'var(--qc-surface)', borderColor: 'var(--qc-border)' }}
          >
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-[14px]">复制指令到对话框</h3>
              <button type="button" aria-label="关闭弹窗" onClick={() => setPromptFallback(null)} className="cursor-pointer opacity-70">
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-[12px]" style={{ color: 'var(--qc-text-muted)' }}>
              当前视图没有绑定聊天会话，复制下面这段发给任意对话窗口即可：
            </p>
            <textarea
              readOnly
              rows={6}
              value={promptFallback}
              onFocus={(e) => e.currentTarget.select()}
              className="w-full p-2.5 rounded-lg border text-[12px] font-mono outline-none"
              style={{ background: 'var(--qc-bg)', borderColor: 'var(--qc-border)', color: 'var(--qc-text)' }}
            />
            <div className="flex justify-end">
              <button
                type="button"
                onClick={() => setPromptFallback(null)}
                className="px-3.5 py-1.5 rounded-lg text-[12.5px] font-medium text-white cursor-pointer"
                style={{ background: 'var(--qc-accent)' }}
              >
                知道了
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
