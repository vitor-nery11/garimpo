import { useState, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  BrainCircuit,
  Kanban,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquareText,
  Pause,
  Pickaxe,
  Play,
  Plug,
  RefreshCw,
  RotateCcw,
  Search,
  Send,
  X,
} from 'lucide-react';
import { useGarimpo } from '../context/GarimpoContext';
import { garimpoApi } from '../services/api';
import type { AppTab } from '../types/garimpo';

interface NavItem {
  id: AppTab;
  label: string;
  section: 'workspace' | 'config';
  icon: typeof LayoutDashboard;
}

const NAV_ITEMS: NavItem[] = [
  { id: 'dashboard', label: 'Visão Geral', section: 'workspace', icon: LayoutDashboard },
  { id: 'prospeccao', label: 'Prospecção', section: 'workspace', icon: Search },
  { id: 'kanban', label: 'Funil de Vendas', section: 'workspace', icon: Kanban },
  { id: 'followup', label: 'Follow-up', section: 'workspace', icon: RotateCcw },
  { id: 'chat', label: 'Conversas', section: 'workspace', icon: MessageSquareText },
  { id: 'cerebro', label: 'Cérebro da IA', section: 'config', icon: BrainCircuit },
  { id: 'conexoes', label: 'Conexões & Alertas', section: 'config', icon: Plug },
];

export function formatCountdown(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  if (m === 0) return `${s}s`;
  return `${m}m ${String(s).padStart(2, '0')}s`;
}

export function Layout({ children }: { children: ReactNode }) {
  const {
    backendMode,
    sseConnected,
    authState,
    logout,
    retryApiConnection,
    activeTab,
    setActiveTab,
    hotLeads,
    workerRunning,
    toggleWorker,
    nextDispatchSeconds,
    dispatchQueueSize,
    followupWorkerRunning,
    toggleFollowupWorker,
    nextFollowupSeconds,
    followupQueueSize,
    isWithinBusinessHours,
    connectionConfig,
    toasts,
    dismissToast,
  } = useGarimpo();

  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const followupBadgeQuery = useQuery({
    queryKey: ['followups'],
    queryFn: () => garimpoApi.getFollowupsOverview(),
    enabled: backendMode === 'api' && authState.authenticated,
    staleTime: 15000,
  });
  const followupReadyCount = followupBadgeQuery.data?.readyCount ?? 0;

  const dispatchActive =
    workerRunning && isWithinBusinessHours && connectionConfig.whatsappConnected;

  const dispatchStatusText = !connectionConfig.whatsappConnected
    ? 'WhatsApp desconectado'
    : !workerRunning
      ? `Pausado · ${dispatchQueueSize} na fila`
      : !isWithinBusinessHours
        ? `Fora do horário · ${dispatchQueueSize} na fila`
        : nextDispatchSeconds > 0
          ? `Em ${formatCountdown(nextDispatchSeconds)} · ${dispatchQueueSize} na fila`
          : `Aguardando · ${dispatchQueueSize} na fila`;

  const followupActive =
    followupWorkerRunning && isWithinBusinessHours && connectionConfig.whatsappConnected;

  const followupPendingTotal = followupQueueSize + followupReadyCount;
  const followupStatusText = !connectionConfig.whatsappConnected
    ? 'WhatsApp desconectado'
    : !followupWorkerRunning
      ? `Pausado · ${followupPendingTotal} pendente(s)`
      : !isWithinBusinessHours
        ? `Fora do horário · ${followupPendingTotal} pendente(s)`
        : nextFollowupSeconds > 0
          ? `Em ${formatCountdown(nextFollowupSeconds)} · ${followupPendingTotal} pend.`
          : `Ativo · ${followupPendingTotal} pendente(s)`;

  const isWidePage = activeTab === 'kanban' || activeTab === 'chat';

  const renderNavSection = (section: 'workspace' | 'config', title: string) => (
    <div className="space-y-0.5">
      <div className="px-2.5 pt-2 pb-1 text-[11px] font-medium text-[#6F6E69] select-none">
        {title}
      </div>
      {NAV_ITEMS.filter((item) => item.section === section).map((item) => {
        const Icon = item.icon;
        const isActive = activeTab === item.id;
        const showHotBadge =
          (item.id === 'chat' || item.id === 'kanban') && hotLeads.length > 0;
        const showFollowupBadge = item.id === 'followup' && followupReadyCount > 0;

        return (
          <button
            key={item.id}
            type="button"
            onClick={() => {
              setActiveTab(item.id);
              setMobileMenuOpen(false);
            }}
            className={`w-full flex items-center gap-2.5 px-2.5 py-1.5 rounded-md text-[13.5px] transition-colors cursor-pointer ${
              isActive
                ? 'bg-white/[0.075] text-[#F2F2F0] font-medium'
                : 'text-[#9B9A97] hover:text-[#E6E6E5] hover:bg-white/[0.045]'
            }`}
          >
            <Icon
              className={`w-4 h-4 shrink-0 ${
                isActive ? 'text-[#E6E6E5]' : 'text-[#7F7E7A]'
              }`}
              strokeWidth={1.75}
            />
            <span className="flex-1 text-left truncate">{item.label}</span>
            {showHotBadge && (
              <span className="px-1.5 py-0.5 rounded text-[11px] font-medium bg-[#3D281D] text-[#F2A36B] leading-none">
                {hotLeads.length}
              </span>
            )}
            {showFollowupBadge && (
              <span className="px-1.5 py-0.5 rounded text-[11px] font-medium bg-[#1F3329] text-[#7CC49A] leading-none">
                {followupReadyCount}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );

  return (
    <div className="min-h-screen bg-[#191919] text-[#E6E6E5] flex flex-col lg:flex-row">
      {/* Mobile Header */}
      <header className="lg:hidden flex items-center justify-between px-4 py-2.5 border-b border-[#2B2B2B] bg-[#202020] sticky top-0 z-30">
        <div className="flex items-center gap-2">
          <div className="w-6 h-6 rounded bg-white/[0.08] flex items-center justify-center text-[#E6E6E5]">
            <Pickaxe className="w-3.5 h-3.5" strokeWidth={1.9} />
          </div>
          <span className="font-semibold text-sm text-[#EFEFEF] tracking-tight">
            Garimpo
          </span>
        </div>
        <button
          type="button"
          onClick={() => setMobileMenuOpen((v) => !v)}
          className="p-1.5 rounded-md text-[#9B9A97] hover:text-[#EFEFEF] hover:bg-white/[0.06]"
          aria-label="Abrir menu"
        >
          {mobileMenuOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
        </button>
      </header>

      {/* Notion-style Sidebar */}
      <aside
        className={`${
          mobileMenuOpen ? 'fixed inset-0 z-40 flex' : 'hidden'
        } lg:sticky lg:top-0 lg:h-screen lg:flex lg:w-60 lg:shrink-0 flex-col border-r border-[#2B2B2B] bg-[#202020]`}
      >
        {/* Workspace Header */}
        <div className="px-3.5 py-3 flex items-center justify-between">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-6 h-6 rounded bg-[#2E2E2E] border border-[#3B3B3B] flex items-center justify-center text-[#E6E6E5] shrink-0">
              <Pickaxe className="w-3.5 h-3.5" strokeWidth={1.9} />
            </div>
            <div className="min-w-0">
              <h1 className="font-semibold text-[14px] text-[#EFEFEF] leading-tight truncate">
                Garimpo
              </h1>
              <p className="text-[11px] text-[#7F7E7A] leading-tight truncate">
                Workspace B2B
              </p>
            </div>
          </div>
          {mobileMenuOpen && (
            <button
              type="button"
              onClick={() => setMobileMenuOpen(false)}
              className="lg:hidden p-1 rounded-md text-[#9B9A97] hover:text-[#EFEFEF] hover:bg-white/[0.06]"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>

        {/* Navigation */}
        <nav className="flex-1 px-2 py-1 space-y-4 overflow-y-auto">
          {renderNavSection('workspace', 'Workspace')}
          {renderNavSection('config', 'Configurações')}
        </nav>

        {/* Bottom Workers & System Status */}
        <div className="p-2.5 border-t border-[#2B2B2B] space-y-2">
          <div className="px-1 text-[10.5px] font-medium uppercase tracking-wider text-[#6F6E69] select-none">
            Workers
          </div>

          {/* Card 1: Disparos Iniciais */}
          <div className="rounded-md bg-[#191919] border border-[#2C2C2C] p-2.5 space-y-1.5">
            <div className="flex items-center justify-between gap-1.5">
              <div className="flex items-center gap-1.5 min-w-0">
                <span
                  className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                    !connectionConfig.whatsappConnected
                      ? 'bg-[#E16F64]'
                      : dispatchActive
                        ? 'bg-[#4DAB9A]'
                        : 'bg-[#DFAB01]'
                  }`}
                />
                <Send className="w-3 h-3 text-[#8A8985] shrink-0" />
                <span className="text-[11.5px] font-medium text-[#DFDFDD] truncate">
                  Disparos iniciais
                </span>
              </div>
              <button
                type="button"
                onClick={toggleWorker}
                aria-label={workerRunning ? 'Pausar Disparos iniciais' : 'Iniciar Disparos iniciais'}
                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10.5px] font-medium bg-white/[0.06] hover:bg-white/[0.12] text-[#E6E6E5] transition-colors cursor-pointer shrink-0"
              >
                {workerRunning ? (
                  <>
                    <Pause className="w-2.5 h-2.5" /> Pausar
                  </>
                ) : (
                  <>
                    <Play className="w-2.5 h-2.5" /> Iniciar
                  </>
                )}
              </button>
            </div>
            <div className="text-[10.5px] font-mono text-[#7F7E7A] truncate">
              {dispatchStatusText}
            </div>
          </div>

          {/* Card 2: Follow-up */}
          <div className="rounded-md bg-[#191919] border border-[#2C2C2C] p-2.5 space-y-1.5">
            <div className="flex items-center justify-between gap-1.5">
              <div className="flex items-center gap-1.5 min-w-0">
                <span
                  className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                    !connectionConfig.whatsappConnected
                      ? 'bg-[#E16F64]'
                      : followupActive
                        ? 'bg-[#7BB5E8]'
                        : 'bg-[#DFAB01]'
                  }`}
                />
                <RotateCcw className="w-3 h-3 text-[#8A8985] shrink-0" />
                <span className="text-[11.5px] font-medium text-[#DFDFDD] truncate">
                  Follow-up
                </span>
              </div>
              <button
                type="button"
                onClick={toggleFollowupWorker}
                aria-label={followupWorkerRunning ? 'Pausar Follow-up' : 'Iniciar Follow-up'}
                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10.5px] font-medium bg-white/[0.06] hover:bg-white/[0.12] text-[#E6E6E5] transition-colors cursor-pointer shrink-0"
              >
                {followupWorkerRunning ? (
                  <>
                    <Pause className="w-2.5 h-2.5" /> Pausar
                  </>
                ) : (
                  <>
                    <Play className="w-2.5 h-2.5" /> Iniciar
                  </>
                )}
              </button>
            </div>
            <div className="text-[10.5px] font-mono text-[#7F7E7A] truncate">
              {followupStatusText}
            </div>
          </div>

          <div className="flex items-center justify-between px-2 py-1 text-[11px] text-[#7F7E7A]">
            <div className="flex items-center gap-1.5">
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  backendMode === 'api' ? 'bg-[#4DAB9A]' : 'bg-[#DFAB01]'
                }`}
              />
              <span>
                {backendMode === 'api'
                  ? sseConnected
                    ? 'Tempo real (SSE)'
                    : 'API conectada'
                  : 'Modo offline'}
              </span>
            </div>
            {backendMode === 'demo' && (
              <button
                type="button"
                onClick={() => void retryApiConnection()}
                className="inline-flex items-center gap-1 text-[11px] text-[#9B9A97] hover:text-[#EFEFEF] cursor-pointer"
                title="Tentar reconectar à API"
              >
                <RefreshCw className="w-3 h-3" />
                Reconectar
              </button>
            )}
            {authState.authRequired && authState.authenticated && (
              <button
                type="button"
                onClick={logout}
                className="inline-flex items-center gap-1 text-[11px] text-[#9B9A97] hover:text-[#EFEFEF] cursor-pointer"
                title="Sair da sessão"
              >
                <LogOut className="w-3 h-3" />
                Sair
              </button>
            )}
          </div>
        </div>
      </aside>

      {/* Main Canvas */}
      <main className="flex-1 min-w-0 flex flex-col bg-[#191919]">
        <div
          className={`flex-1 w-full mx-auto px-5 py-6 sm:px-8 sm:py-8 lg:px-10 ${
            isWidePage ? 'max-w-[1600px]' : 'max-w-[1220px]'
          }`}
        >
          {children}
        </div>
      </main>

      {/* Minimalist Toasts */}
      <div className="fixed bottom-4 right-4 z-50 flex flex-col gap-2 max-w-sm w-full pointer-events-none px-4 sm:px-0">
        {toasts.map((toast) => (
          <div
            key={toast.id}
            className="pointer-events-auto rounded-lg border border-[#333333] bg-[#252525] px-3.5 py-2.5 flex items-start gap-2.5 shadow-lg shadow-black/40"
          >
            <span
              className={`mt-1.5 w-1.5 h-1.5 rounded-full shrink-0 ${
                toast.type === 'success'
                  ? 'bg-[#4DAB9A]'
                  : toast.type === 'warning'
                    ? 'bg-[#DFAB01]'
                    : 'bg-[#7BB5E8]'
              }`}
            />
            <div className="flex-1 min-w-0">
              <p className="text-[13px] font-medium text-[#EFEFEF]">{toast.title}</p>
              {toast.description && (
                <p className="text-xs text-[#9B9A97] mt-0.5 leading-snug">
                  {toast.description}
                </p>
              )}
            </div>
            <button
              type="button"
              onClick={() => dismissToast(toast.id)}
              className="text-[#7F7E7A] hover:text-[#E6E6E5] p-0.5"
              aria-label="Fechar notificação"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
