import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
} from '@modelcontextprotocol/ext-apps';
import type { VaultDashboardState } from './types';

declare global {
  interface Window {
    __QC_WEB_BRIDGE__?: {
      mode: 'web';
      token: string;
    };
  }
}

export type RuntimeMode = 'mcp-app' | 'web';
export type SurfaceMode = 'mcp-app-chat' | 'mcp-app-global' | 'web';

export interface HostAdapter {
  mode: RuntimeMode;
  surface: SurfaceMode;
  canMessageHost: boolean;
  canUpdateContext: boolean;
  callTool: (name: string, args?: Record<string, unknown>) => Promise<Record<string, unknown>>;
  openLink: (url: string) => Promise<void>;
  openWebWorkbench: () => Promise<{ ok: boolean; url?: string; browserOpened?: boolean }>;
  sendToChat: (text: string) => Promise<{ sent: boolean; copied?: boolean; fallbackText?: string }>;
  attachContext: (text: string) => Promise<boolean>;
  openLocalFile: (absPath: string) => Promise<boolean>;
}

function extractStructured(result: unknown): Record<string, unknown> {
  if (!result || typeof result !== 'object') return {};
  const r = result as Record<string, unknown>;
  if (r.structuredContent && typeof r.structuredContent === 'object') {
    return r.structuredContent as Record<string, unknown>;
  }
  return r;
}

export async function initTransport(handlers: {
  onDashboard: (data: VaultDashboardState, fromToolResult?: boolean) => void;
  onTheme?: (theme: 'light' | 'dark') => void;
  onToolLoading?: (loading: boolean, label?: string) => void;
}): Promise<HostAdapter> {
  const webBridge = window.__QC_WEB_BRIDGE__;

  if (webBridge?.mode === 'web') {
    let savedTheme: 'light' | 'dark' | null = null;
    try {
      const raw = window.localStorage.getItem('qc_fav_vault_theme');
      if (raw === 'light' || raw === 'dark') savedTheme = raw;
    } catch {
      // Ignore storage errors
    }
    const prefersDark = window.matchMedia?.('(prefers-color-scheme: dark)').matches;
    const initialTheme: 'light' | 'dark' = savedTheme || (prefersDark ? 'dark' : 'light');
    document.documentElement.setAttribute('data-theme', initialTheme);
    handlers.onTheme?.(initialTheme);

    const callTool = async (name: string, args: Record<string, unknown> = {}) => {
      const resp = await fetch(`/api/tool/${encodeURIComponent(name)}`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Workbench-Token': webBridge.token,
        },
        body: JSON.stringify(args),
      });
      const json = await resp.json();
      return extractStructured(json);
    };

    const initial = await callTool('app_get_dashboard', { active_tab: 'vault', auto_seed: true });
    if (initial.app === 'qc-fav-vault') {
      handlers.onDashboard(initial as unknown as VaultDashboardState, false);
    }

    let lastFocusSync = Date.now();
    const syncOnFocus = async () => {
      if (document.visibilityState === 'hidden') return;
      const now = Date.now();
      if (now - lastFocusSync < 2500) return;
      lastFocusSync = now;
      try {
        const fresh = await callTool('app_get_dashboard', { auto_seed: false });
        if (fresh.app === 'qc-fav-vault') {
          handlers.onDashboard(fresh as unknown as VaultDashboardState, false);
        }
      } catch {
        // Ignore background refresh error
      }
    };
    window.addEventListener('focus', syncOnFocus);
    document.addEventListener('visibilitychange', syncOnFocus);

    return {
      mode: 'web',
      surface: 'web',
      canMessageHost: false,
      canUpdateContext: false,
      callTool,
      openLink: async (url: string) => {
        window.open(url, '_blank', 'noopener,noreferrer');
      },
      openWebWorkbench: async () => ({ ok: true, url: window.location.href, browserOpened: true }),
      sendToChat: async (text: string) => {
        try {
          await navigator.clipboard.writeText(text);
          return { sent: false, copied: true };
        } catch {
          return { sent: false, copied: false, fallbackText: text };
        }
      },
      attachContext: async () => false,
      openLocalFile: async () => false,
    };
  }

  const app = new App({ name: 'qc-fav-vault', version: '0.1.0' }, {});
  let received = false;

  app.ontoolinput = () => {
    handlers.onToolLoading?.(true, '正在同步最新收藏与笔记...');
  };

  app.ontoolcancelled = () => {
    handlers.onToolLoading?.(false);
  };

  app.ontoolresult = (result: unknown) => {
    handlers.onToolLoading?.(false);
    const structured = extractStructured(result);
    if (structured.app === 'qc-fav-vault') {
      received = true;
      handlers.onDashboard(structured as unknown as VaultDashboardState, true);
    } else if (structured.dashboard && typeof structured.dashboard === 'object') {
      received = true;
      handlers.onDashboard(structured.dashboard as VaultDashboardState, true);
    }
  };

  app.onhostcontextchanged = (ctx) => {
    if (ctx.theme) {
      applyDocumentTheme(ctx.theme);
      document.documentElement.setAttribute('data-theme', ctx.theme);
      handlers.onTheme?.(ctx.theme);
    }
    if (ctx.styles?.variables) {
      applyHostStyleVariables(ctx.styles.variables);
    }
  };

  await app.connect();

  const ctx = app.getHostContext();
  const theme: 'light' | 'dark' = ctx?.theme === 'dark' ? 'dark' : 'light';
  applyDocumentTheme(theme);
  document.documentElement.setAttribute('data-theme', theme);
  handlers.onTheme?.(theme);
  if (ctx?.styles?.variables) {
    applyHostStyleVariables(ctx.styles.variables);
  }

  const caps = (app.getHostCapabilities?.() || {}) as Record<string, unknown>;
  const canMessageHost = Boolean(caps.message);
  const canUpdateContext = Boolean(caps.updateModelContext);
  const canOpenLinks = Boolean(caps.openLinks);
  const surface: SurfaceMode = canMessageHost || canUpdateContext ? 'mcp-app-chat' : 'mcp-app-global';

  const callTool = async (name: string, args: Record<string, unknown> = {}) => {
    const res = await app.callServerTool({ name, arguments: args });
    return extractStructured(res);
  };

  // Race-safe fallback hydrate
  setTimeout(async () => {
    if (received) return;
    try {
      const dash = await callTool('app_get_dashboard', { active_tab: 'vault', auto_seed: true });
      if (!received && dash.app === 'qc-fav-vault') {
        handlers.onDashboard(dash as unknown as VaultDashboardState, false);
      }
    } catch {
      // Ignore transient init race
    }
  }, 650);

  return {
    mode: 'mcp-app',
    surface,
    canMessageHost,
    canUpdateContext,
    callTool,
    openLink: async (url: string) => {
      if (canOpenLinks && typeof app.openLink === 'function') {
        await app.openLink({ url });
      } else {
        window.open(url, '_blank', 'noopener,noreferrer');
      }
    },
    openWebWorkbench: async () => {
      try {
        const res = await callTool('app_open_web', { launch_browser: true });
        const url = typeof res.url === 'string' ? res.url : undefined;
        const browserOpened = Boolean(res.browser_opened);
        if (!browserOpened && url) {
          if (canOpenLinks && typeof app.openLink === 'function') {
            await app.openLink({ url });
          } else {
            window.open(url, '_blank', 'noopener,noreferrer');
          }
        }
        return { ok: Boolean(res.ok), url, browserOpened };
      } catch {
        return { ok: false };
      }
    },
    sendToChat: async (text: string) => {
      if (canMessageHost && typeof app.sendMessage === 'function') {
        await app.sendMessage({
          role: 'user',
          content: [{ type: 'text', text }],
        });
        return { sent: true };
      }
      try {
        await navigator.clipboard.writeText(text);
        return { sent: false, copied: true };
      } catch {
        return { sent: false, copied: false, fallbackText: text };
      }
    },
    attachContext: async (text: string) => {
      if (!canUpdateContext || typeof app.updateModelContext !== 'function') return false;
      try {
        await app.updateModelContext({
          content: [{ type: 'text', text }],
        });
        return true;
      } catch {
        return false;
      }
    },
    openLocalFile: async (absPath: string) => {
      try {
        const uri = absPath.startsWith('file://') ? absPath : `file://${absPath}`;
        // Antigravity extension: open exported markdown in its own aux pane tab (gracefully ignored on other hosts)
        const reqFn = (app as unknown as { request?: (req: unknown, schema?: unknown) => Promise<{ isError?: boolean }> }).request;
        if (typeof reqFn !== 'function') return false;
        const res = await reqFn({
          method: 'com.google.antigravity/toggle-aux-pane',
          params: { tabType: 'fileView', uri },
        });
        return !res?.isError;
      } catch {
        return false;
      }
    },
  };
}
