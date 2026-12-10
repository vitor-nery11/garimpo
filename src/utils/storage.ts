import type { AppTab } from '../types/garimpo';

export const STORAGE_KEYS = {
  leads: 'garimpo_leads_v2',
  brain: 'garimpo_brain_v1',
  connections: 'garimpo_connections_v2',
  stats: 'garimpo_stats_v2',
  history: 'garimpo_search_history_v1',
  blacklist: 'garimpo_blacklist_v1',
  searchResults: 'garimpo_search_results_v1',
} as const;

export const TAB_TO_PATH: Record<AppTab, string> = {
  dashboard: '/',
  prospeccao: '/prospeccao',
  kanban: '/kanban',
  followup: '/followup',
  chat: '/chat',
  cerebro: '/cerebro',
  conexoes: '/conexoes',
};

export function pathToTab(pathname: string): AppTab {
  if (pathname.startsWith('/prospeccao')) return 'prospeccao';
  if (pathname.startsWith('/kanban')) return 'kanban';
  if (pathname.startsWith('/followup')) return 'followup';
  if (pathname.startsWith('/chat')) return 'chat';
  if (pathname.startsWith('/cerebro')) return 'cerebro';
  if (pathname.startsWith('/conexoes')) return 'conexoes';
  return 'dashboard';
}

export function loadFromStorage<T>(key: string, fallback: T): T {
  try {
    localStorage.removeItem('garimpo_leads_v1');
    localStorage.removeItem('garimpo_stats_v1');
    const raw = localStorage.getItem(key);
    if (!raw) return fallback;
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

export function checkWithinBusinessHours(start: string, end: string): boolean {
  const now = new Date();
  const [sh, sm] = start.split(':').map(Number);
  const [eh, em] = end.split(':').map(Number);
  if (Number.isNaN(sh) || Number.isNaN(sm) || Number.isNaN(eh) || Number.isNaN(em)) {
    return true;
  }
  const currentMin = now.getHours() * 60 + now.getMinutes();
  const startMin = sh * 60 + sm;
  const endMin = eh * 60 + em;
  return currentMin >= startMin && currentMin <= endMin;
}
