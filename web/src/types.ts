export interface FolderInfo {
  id: string;
  name: string;
  description: string;
  thread_count: number;
  is_default: boolean;
  updated_at?: string;
}

export interface ErrataNote {
  floor_ref: string;
  author: string;
  kind: string;
  summary: string;
}

export interface StrategyCard {
  market: string;
  asset_type: string;
  one_liner: string;
  core_logic: string;
  key_factors: string[];
  key_params: string;
  backtest_scope: string;
  health_status: 'green' | 'yellow' | 'red';
  health_label: string;
  errata_notes: ErrataNote[];
  tags: string[];
  recommended_folder: string;
  user_status: 'todo' | 'verified' | 'borrowed' | 'dropped';
  user_status_label: string;
  user_note: string;
  archaeologized_at: string;
}

export interface VaultItem {
  thread_id: string;
  title: string;
  url: string;
  category_name: string;
  author_name: string;
  created_at: string;
  last_posted_at: string;
  favorited_at: string;
  is_essence: boolean;
  vote_count: number;
  hulu_count: number;
  view_count: number;
  post_count: number;
  can_view_content: boolean;
  content_denied_reason: string;
  folders: Array<{ id?: string | number | null; name: string }>;
  topics: string[];
  attachments: Array<{ id?: string; file_name: string; file_size?: number }>;
  archived: boolean;
  card: StrategyCard | null;
}

export interface VaultDashboardState {
  app: 'qc-fav-vault';
  activeTab: 'vault' | 'archaeology' | 'compare';
  qcStatus: {
    installed: boolean;
    path: string;
    warning?: string | null;
  };
  stats: {
    totalFavorites: number;
    onlineTotal?: number | null;
    filteredCount: number;
    returnedCount?: number;
    itemsTruncated?: boolean;
    archivedCount: number;
    pendingCount: number;
    folderCount: number;
    healthCounts: { green: number; yellow: number; red: number };
    marketCounts: Record<string, number>;
    hasMoreOnline: boolean;
    lastSyncedAt?: string | null;
  };
  taxonomy: {
    markets: string[];
    assetTypes: string[];
    healthMeta: Record<string, { code: string; label: string; desc: string }>;
    userStatusMeta: Record<string, string>;
    voteMeanings: Record<string, string>;
  };
  folders: FolderInfo[];
  items: VaultItem[];
}
