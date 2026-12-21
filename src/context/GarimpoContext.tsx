import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  INITIAL_BRAIN_CONFIG,
  INITIAL_CONNECTION_CONFIG,
  INITIAL_DAILY_STATS,
  INITIAL_LEADS,
} from '../data/mockData';
import { useGarimpoEvents, type GarimpoSseEvent } from '../hooks/useGarimpoEvents';
import { useProspecting } from '../hooks/useProspecting';
import { useToasts } from '../hooks/useToasts';
import {
  clearAuthToken,
  garimpoApi,
  mapApiConnToUi,
  mapApiIntegrationErrors,
  type ApiWhatsAppStatus,
} from '../services/api';
import type {
  AppTab,
  AuthState,
  BackendMode,
  BrainConfig,
  ConnectionConfig,
  DailyStats,
  DismissedProspect,
  FunnelStage,
  IntegrationErrors,
  LastSearchSummary,
  Lead,
  ProspectingCandidate,
  ProspectingJobProgress,
  ProspectingRunItem,
  ProspectingSearchHistoryItem,
  ProspectingSearchOptions,
  TerritoryCoverageSummary,
  ToastNotification,
} from '../types/garimpo';
import {
  checkWithinBusinessHours,
  loadFromStorage,
  pathToTab,
  STORAGE_KEYS,
  TAB_TO_PATH,
} from '../utils/storage';

interface GarimpoContextValue {
  backendMode: BackendMode;
  sseConnected: boolean;
  authState: AuthState;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
  retryApiConnection: () => Promise<void>;
  activeTab: AppTab;
  setActiveTab: (tab: AppTab) => void;
  leads: Lead[];
  selectedChatLeadId: string | null;
  setSelectedChatLeadId: (id: string | null) => void;
  openLeadInChat: (leadId: string) => void;
  workerRunning: boolean;
  toggleWorker: () => void;
  nextDispatchSeconds: number;
  dispatchQueueSize: number;
  followupWorkerRunning: boolean;
  toggleFollowupWorker: () => void;
  nextFollowupSeconds: number;
  followupQueueSize: number;
  isWithinBusinessHours: boolean;
  dailyStats: DailyStats;
  integrationErrors: IntegrationErrors;
  hotLeads: Lead[];
  responseRate: number;
  // Prospecção
  searchResults: ProspectingCandidate[];
  isSearching: boolean;
  searchProgress: ProspectingJobProgress | null;
  lastSearchSummary: LastSearchSummary | null;
  territoryCoverage: TerritoryCoverageSummary;
  prospectingRuns: ProspectingRunItem[];
  searchHistory: ProspectingSearchHistoryItem[];
  clearSearchHistory: () => void;
  blacklist: DismissedProspect[];
  dismissCandidate: (candidate: ProspectingCandidate, reason?: string) => Promise<void>;
  restoreBlacklisted: (itemId: string) => Promise<void>;
  runProspectingSearch: (
    city: string,
    niche: string,
    limit: number,
    options?: ProspectingSearchOptions
  ) => void;
  cancelProspectingSearch: () => void;
  sendCandidatesToQueue: (
    candidateIds: string[],
    targetService?:
      | 'geral'
      | 'site'
      | 'agendamento_whatsapp'
      | 'triagem_ia'
      | 'automacao_sistema'
  ) => void;
  // Kanban & DLQ
  moveLeadStage: (leadId: string, newStage: FunnelStage) => void;
  retryLeadDispatch: (leadId: string) => Promise<void>;
  retryAllDlqLeads: () => Promise<void>;
  // Chat
  toggleLeadAi: (leadId: string) => void;
  updateLeadCommercial: (
    leadId: string,
    next: {
      meetingScheduled?: boolean;
      meetingAt?: string | null;
      dealClosed?: boolean;
      dealValue?: number | null;
      nextFollowupAt?: string | null;
    }
  ) => Promise<void>;
  sendManualMessage: (leadId: string, text: string) => void;
  deleteLead: (leadId: string) => Promise<void>;
  // Brain
  brainConfig: BrainConfig;
  updateBrainConfig: (next: BrainConfig) => void;
  refreshBrainConfig: () => Promise<BrainConfig | null>;
  // Connections
  connectionConfig: ConnectionConfig;
  updateConnectionConfig: (next: ConnectionConfig) => void;
  toggleWhatsappConnection: (connected: boolean) => void;
  requestWhatsappQrCode: () => Promise<void>;
  refreshWhatsappStatus: () => Promise<void>;
  sendTestAlert: (phone: string) => Promise<void>;
  syncWhatsAppHistory: () => Promise<void>;
  // Toasts
  toasts: ToastNotification[];
  pushToast: (title: string, description?: string, type?: ToastNotification['type']) => void;
  dismissToast: (id: string) => void;
}

const GarimpoContext = createContext<GarimpoContextValue | null>(null);

const EMPTY_ERRORS: IntegrationErrors = {
  aiErrorsToday: 0,
  evolutionErrorsToday: 0,
  failedDispatchesCount: 0,
};

export function GarimpoProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const location = useLocation();
  const navigate = useNavigate();
  const { toasts, pushToast, dismissToast } = useToasts();

  const [backendMode, setBackendMode] = useState<BackendMode>('demo');
  const [authState, setAuthState] = useState<AuthState>({
    authRequired: false,
    authenticated: true,
    username: null,
  });

  // URL-driven activeTab via React Router
  const activeTab: AppTab = useMemo(() => pathToTab(location.pathname), [location.pathname]);
  const setActiveTab = useCallback(
    (tab: AppTab) => {
      navigate(TAB_TO_PATH[tab]);
    },
    [navigate]
  );

  // Local fallback state (used only in Demo mode or optimistic settings cache)
  const [demoLeads, setDemoLeads] = useState<Lead[]>(() =>
    loadFromStorage(STORAGE_KEYS.leads, INITIAL_LEADS)
  );
  const [demoStats, setDemoStats] = useState<DailyStats>(() =>
    loadFromStorage(STORAGE_KEYS.stats, INITIAL_DAILY_STATS)
  );
  const [demoWorkerRunning, setDemoWorkerRunning] = useState(true);
  const [demoFollowupWorkerRunning, setDemoFollowupWorkerRunning] = useState(false);
  const [countdownSeconds, setCountdownSeconds] = useState(0);
  const [followupCountdownSeconds, setFollowupCountdownSeconds] = useState(0);

  const [selectedChatLeadId, setSelectedChatLeadId] = useState<string | null>(() => {
    const match = location.pathname.match(/^\/chat\/([^/]+)$/);
    return match ? decodeURIComponent(match[1]) : null;
  });

  const [brainConfig, setBrainConfig] = useState<BrainConfig>(() =>
    loadFromStorage(STORAGE_KEYS.brain, INITIAL_BRAIN_CONFIG)
  );
  const [connectionConfig, setConnectionConfig] = useState<ConnectionConfig>(() =>
    loadFromStorage(STORAGE_KEYS.connections, INITIAL_CONNECTION_CONFIG)
  );

  const lastWaStatusRef = useRef<ApiWhatsAppStatus>({
    connected: false,
    state: 'close',
    instance_name: 'garimpo_prospeccao',
  });

  // Sync URL /chat/:leadId with selectedChatLeadId
  useEffect(() => {
    const match = location.pathname.match(/^\/chat\/([^/]+)$/);
    if (match) {
      setSelectedChatLeadId(decodeURIComponent(match[1]));
    }
  }, [location.pathname]);

  // Listen for global 401 unauthorized events from API client
  useEffect(() => {
    const onUnauthorized = () => {
      clearAuthToken();
      setAuthState((prev) => ({
        ...prev,
        authRequired: true,
        authenticated: false,
      }));
    };
    window.addEventListener('garimpo:unauthorized', onUnauthorized);
    return () => window.removeEventListener('garimpo:unauthorized', onUnauthorized);
  }, []);

  const apiReady = backendMode === 'api' && authState.authenticated;

  // Real-time SSE stream invalidating TanStack Query caches instantaneously
  const { sseConnected } = useGarimpoEvents({
    enabled: apiReady,
    onEvent: useCallback(
      (evt: GarimpoSseEvent) => {
        if (evt.type === 'lead_handoff') {
          const company = String(evt.data.company_name || 'Lead');
          pushToast(
            'Lead quente pronto para assumir!',
            `${company} pediu atendimento humano.`,
            'success'
          );
        } else if (evt.type === 'dispatch_failed') {
          const company = String(evt.data.company_name || 'Lead');
          pushToast(
            'Falha definitiva no disparo (3x)',
            `${company} foi marcado com erro de envio para sua revisão.`,
            'warning'
          );
        } else if (evt.type === 'circuit_breaker_tripped') {
          const msg = String(
            evt.data.message ||
              'WhatsApp desconectado ou instável. Worker pausado automaticamente.'
          );
          pushToast('Proteção Anti-Ban: Worker pausado', msg, 'warning');
        }
      },
      [pushToast]
    ),
  });

  // TanStack Query: Dashboard (backup polling 20s when SSE connected, 5s fallback otherwise)
  const dashboardQuery = useQuery({
    queryKey: ['dashboard'],
    queryFn: () => garimpoApi.getDashboard(),
    enabled: apiReady,
    refetchInterval: sseConnected ? 20000 : 5000,
  });

  // TanStack Query: Leads
  const leadsQuery = useQuery({
    queryKey: ['leads'],
    queryFn: () => garimpoApi.listLeads(),
    enabled: apiReady,
    refetchInterval: sseConnected ? 20000 : 5000,
  });

  const leads = useMemo(
    () => (apiReady ? (leadsQuery.data ?? []) : demoLeads),
    [apiReady, leadsQuery.data, demoLeads]
  );

  const workerRunning = apiReady
    ? (dashboardQuery.data?.worker.running ?? false)
    : demoWorkerRunning;

  const dispatchQueueSize = apiReady
    ? (dashboardQuery.data?.worker.queue_size ?? 0)
    : leads.filter((l) => l.stage === 'na_fila').length;

  const followupWorkerRunning = apiReady
    ? (dashboardQuery.data?.worker.followup_running ?? false)
    : demoFollowupWorkerRunning;

  const followupQueueSize = apiReady
    ? (dashboardQuery.data?.worker.followup_queue_size ?? 0)
    : 0;

  const isWithinBusinessHours = apiReady
    ? (dashboardQuery.data?.worker.within_business_hours ?? true)
    : checkWithinBusinessHours(brainConfig.allowedStartTime, brainConfig.allowedEndTime);

  const dailyStats: DailyStats = useMemo(() => {
    if (apiReady && dashboardQuery.data) {
      const m = dashboardQuery.data.metrics;
      const totalFromStages = Object.values(dashboardQuery.data.stage_counts ?? {}).reduce(
        (acc, v) => acc + v,
        0
      );
      const uncontacted =
        m.uncontacted_leads_count ?? dashboardQuery.data.stage_counts?.na_fila ?? 0;
      const totalLeads = m.total_leads ?? totalFromStages;
      return {
        leadsExtractedToday: m.leads_extracted_today,
        leadsCapturedToday: m.leads_captured_today ?? m.leads_extracted_today,
        totalLeads,
        contactedLeadsCount:
          m.contacted_leads_count ?? Math.max(0, totalLeads - uncontacted),
        uncontactedLeadsCount: uncontacted,
        messagesSentToday: m.messages_sent_today,
        repliesReceivedToday: m.replies_received_today,
        repliedLeadsCount: m.replied_leads_count ?? 0,
        humanRepliedLeadsCount: m.human_replied_leads_count ?? m.replied_leads_count ?? 0,
        botOnlyLeadsCount: m.bot_only_leads_count ?? 0,
        overallResponseRate: m.overall_response_rate ?? m.response_rate,
        humanResponseRate: m.human_response_rate ?? m.overall_response_rate ?? m.response_rate,
        transferredToHumanCount: m.transferred_to_human_count ?? m.hot_leads_count,
        qualifiedLeadsCount:
          m.qualified_leads_count ??
          (dashboardQuery.data.stage_counts?.em_conversa_ia ?? 0) +
            (dashboardQuery.data.stage_counts?.assumir_conversa ?? 0) +
            (dashboardQuery.data.stage_counts?.proposta_fechado ?? 0),
        proposalLeadsCount:
          m.proposal_leads_count ??
          (dashboardQuery.data.stage_counts?.proposta_fechado ?? 0),
        meetingsScheduledCount: m.meetings_scheduled_count ?? 0,
        closedDealsCount: m.closed_deals_count ?? 0,
        totalRevenue: m.total_revenue ?? 0,
      };
    }
    const todayKey = new Date().toLocaleDateString('pt-BR');
    const capturedToday = leads.filter(
      (l) => l.createdAt && new Date(l.createdAt).toLocaleDateString('pt-BR') === todayKey
    ).length;
    const uncontacted = leads.filter((l) => l.stage === 'na_fila').length;
    const contacted = Math.max(0, leads.length - uncontacted);
    const repliedCount = leads.filter((l) => l.messages.some((msg) => msg.sender === 'lead')).length;
    const transferred = leads.filter(
      (l) =>
        l.stage === 'assumir_conversa' ||
        l.stage === 'proposta_fechado' ||
        Boolean(l.handoffSummary)
    ).length;
    const qualified = leads.filter(
      (l) =>
        l.stage === 'em_conversa_ia' ||
        l.stage === 'assumir_conversa' ||
        l.stage === 'proposta_fechado' ||
        Boolean(l.handoffSummary) ||
        Boolean(l.meetingScheduled) ||
        Boolean(l.dealClosed)
    ).length;
    const proposal = leads.filter(
      (l) => l.stage === 'proposta_fechado' || Boolean(l.dealClosed)
    ).length;
    const meetings = leads.filter((l) => Boolean(l.meetingScheduled)).length;
    const closedLeads = leads.filter((l) => Boolean(l.dealClosed));
    const revenue = closedLeads.reduce((acc, l) => acc + (l.dealValue ?? 0), 0);
    return {
      ...demoStats,
      leadsCapturedToday: Math.max(demoStats.leadsExtractedToday, capturedToday),
      totalLeads: leads.length,
      contactedLeadsCount: contacted,
      uncontactedLeadsCount: uncontacted,
      repliedLeadsCount: repliedCount,
      humanRepliedLeadsCount: repliedCount,
      botOnlyLeadsCount: 0,
      overallResponseRate: contacted > 0 ? Math.round((repliedCount / contacted) * 100) : 0,
      humanResponseRate: contacted > 0 ? Math.round((repliedCount / contacted) * 100) : 0,
      transferredToHumanCount: transferred,
      qualifiedLeadsCount: qualified,
      proposalLeadsCount: proposal,
      meetingsScheduledCount: meetings,
      closedDealsCount: closedLeads.length,
      totalRevenue: revenue,
    };
  }, [apiReady, dashboardQuery.data, demoStats, leads]);

  const integrationErrors: IntegrationErrors = useMemo(
    () => (apiReady ? mapApiIntegrationErrors(dashboardQuery.data?.errors) : EMPTY_ERRORS),
    [apiReady, dashboardQuery.data]
  );

  // Sync WhatsApp status & countdowns from dashboard query
  useEffect(() => {
    if (!apiReady || !dashboardQuery.data) return;
    setCountdownSeconds(dashboardQuery.data.worker.next_dispatch_seconds);
    setFollowupCountdownSeconds(dashboardQuery.data.worker.next_followup_seconds ?? 0);
    const connected = dashboardQuery.data.worker.whatsapp_connected;
    setConnectionConfig((prev) =>
      prev.whatsappConnected === connected ? prev : { ...prev, whatsappConnected: connected }
    );
  }, [apiReady, dashboardQuery.data]);

  // Smooth 1s local countdowns between dashboard updates
  useEffect(() => {
    if (!workerRunning || countdownSeconds <= 0) return;
    const timer = window.setInterval(() => {
      setCountdownSeconds((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [workerRunning, countdownSeconds]);

  useEffect(() => {
    if (!followupWorkerRunning || followupCountdownSeconds <= 0) return;
    const timer = window.setInterval(() => {
      setFollowupCountdownSeconds((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [followupWorkerRunning, followupCountdownSeconds]);

  // Keep selectedChatLeadId valid
  useEffect(() => {
    if (leads.length === 0) return;
    setSelectedChatLeadId((prev) => {
      if (prev && leads.some((l) => l.id === prev)) return prev;
      return leads.find((l) => l.stage === 'assumir_conversa')?.id ?? leads[0]?.id ?? null;
    });
  }, [leads]);

  // Modular Prospecting hook (async jobs, history, blacklist, queue)
  const prospecting = useProspecting({
    backendMode,
    leads,
    setDemoLeads,
    setDemoStats,
    pushToast,
  });

  const loadSettingsFromApi = useCallback(async () => {
    const [brain, connRaw, waStatus, dismissedList] = await Promise.all([
      garimpoApi.getBrainSettings(),
      garimpoApi.getConnectionSettingsRaw(),
      garimpoApi.getWhatsAppStatus(),
      garimpoApi.listBlacklist().catch(() => [] as DismissedProspect[]),
    ]);
    lastWaStatusRef.current = waStatus;
    setBrainConfig(brain);
    prospecting.setBlacklist(dismissedList);
    setConnectionConfig((prev) => ({
      ...mapApiConnToUi(connRaw, waStatus),
      whatsappQrBase64: waStatus.qr_code_base64 ?? prev.whatsappQrBase64 ?? null,
    }));
  }, [prospecting.setBlacklist]);

  const bootstrapApi = useCallback(
    async (notifyOnSuccess = false) => {
      try {
        await garimpoApi.health();
        const auth = await garimpoApi.authStatus();
        setAuthState(auth);
        setBackendMode('api');
        if (auth.authenticated) {
          await loadSettingsFromApi();
          await Promise.all([
            queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
            queryClient.invalidateQueries({ queryKey: ['leads'] }),
          ]);
        }
        if (notifyOnSuccess) {
          pushToast(
            'Conectado ao backend FastAPI',
            'Dados sincronizados em tempo real via PostgreSQL, Redis e SSE.',
            'success'
          );
        }
      } catch {
        setBackendMode('demo');
        if (notifyOnSuccess) {
          pushToast(
            'Backend indisponível no momento',
            'Continuando em Modo Demo local.',
            'warning'
          );
        }
      }
    },
    [loadSettingsFromApi, pushToast, queryClient]
  );

  // Initial API discovery + auto-reconnect when offline
  useEffect(() => {
    void bootstrapApi(false);
  }, [bootstrapApi]);

  useEffect(() => {
    if (backendMode === 'api') return;
    const probe = window.setInterval(() => {
      void bootstrapApi(false);
    }, 6000);
    return () => window.clearInterval(probe);
  }, [backendMode, bootstrapApi]);

  // Persist demo state locally
  useEffect(() => {
    if (backendMode !== 'demo') return;
    try {
      localStorage.setItem(STORAGE_KEYS.leads, JSON.stringify(demoLeads));
      localStorage.setItem(STORAGE_KEYS.stats, JSON.stringify(demoStats));
      localStorage.setItem(STORAGE_KEYS.brain, JSON.stringify(brainConfig));
      localStorage.setItem(STORAGE_KEYS.connections, JSON.stringify(connectionConfig));
    } catch {
      // Ignore storage errors
    }
  }, [backendMode, demoLeads, demoStats, brainConfig, connectionConfig]);

  const login = useCallback(
    async (username: string, password: string) => {
      const res = await garimpoApi.login(username, password);
      setAuthState({
        authRequired: true,
        authenticated: true,
        username: res.username,
      });
      await loadSettingsFromApi();
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
        queryClient.invalidateQueries({ queryKey: ['leads'] }),
      ]);
      pushToast('Sessão iniciada', `Bem-vindo, ${res.username}.`, 'success');
    },
    [loadSettingsFromApi, pushToast, queryClient]
  );

  const logout = useCallback(() => {
    clearAuthToken();
    queryClient.clear();
    setAuthState((prev) => ({ ...prev, authenticated: false, username: null }));
  }, [queryClient]);

  const retryApiConnection = useCallback(async () => {
    await bootstrapApi(true);
  }, [bootstrapApi]);

  const openLeadInChat = useCallback(
    (leadId: string) => {
      setSelectedChatLeadId(leadId);
      navigate(`/chat/${encodeURIComponent(leadId)}`);
    },
    [navigate]
  );

  const toggleWorker = useCallback(() => {
    if (apiReady) {
      void (async () => {
        try {
          const res = await garimpoApi.toggleWorker();
          void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
          pushToast(
            res.running ? 'Disparos iniciais ativados' : 'Disparos iniciais pausados',
            res.running
              ? 'Fila de novas abordagens rodando com cadência anti-ban.'
              : 'Novas abordagens pausadas (follow-up e conversas ativas são independentes).',
            res.running ? 'success' : 'info'
          );
        } catch (err) {
          pushToast(
            'Erro ao alternar Worker de disparos',
            err instanceof Error ? err.message : 'Tente novamente.',
            'warning'
          );
        }
      })();
      return;
    }
    setDemoWorkerRunning((prev) => !prev);
  }, [apiReady, pushToast, queryClient]);

  const toggleFollowupWorker = useCallback(() => {
    if (apiReady) {
      void (async () => {
        try {
          const res = await garimpoApi.toggleFollowupWorker();
          void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
          void queryClient.invalidateQueries({ queryKey: ['followups'] });
          pushToast(
            res.followup_running ? 'Worker de Follow-up ativado' : 'Worker de Follow-up pausado',
            res.followup_running
              ? 'Reenvios de lembrete rodando com cadência anti-ban independente.'
              : 'Reenvios de follow-up pausados sem afetar os disparos iniciais.',
            res.followup_running ? 'success' : 'info'
          );
        } catch (err) {
          pushToast(
            'Erro ao alternar Worker de Follow-up',
            err instanceof Error ? err.message : 'Tente novamente.',
            'warning'
          );
        }
      })();
      return;
    }
    setDemoFollowupWorkerRunning((prev) => !prev);
  }, [apiReady, pushToast, queryClient]);

  const moveLeadStage = useCallback(
    (leadId: string, newStage: FunnelStage) => {
      if (apiReady) {
        void (async () => {
          try {
            await garimpoApi.updateLeadStage(leadId, newStage);
            await Promise.all([
              queryClient.invalidateQueries({ queryKey: ['leads'] }),
              queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
            ]);
          } catch (err) {
            pushToast(
              'Erro ao mover lead',
              err instanceof Error ? err.message : 'Tente novamente.',
              'warning'
            );
          }
        })();
        return;
      }
      setDemoLeads((prev) =>
        prev.map((l) =>
          l.id === leadId
            ? {
                ...l,
                stage: newStage,
                aiActive:
                  newStage === 'assumir_conversa' ||
                  newStage === 'proposta_fechado' ||
                  newStage === 'sem_interesse'
                    ? false
                    : l.aiActive,
              }
            : l
        )
      );
    },
    [apiReady, pushToast, queryClient]
  );

  const retryLeadDispatch = useCallback(
    async (leadId: string) => {
      if (!apiReady) return;
      try {
        const updated = await garimpoApi.retryLeadDispatch(leadId);
        await Promise.all([
          queryClient.invalidateQueries({ queryKey: ['leads'] }),
          queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
        ]);
        pushToast(
          'Reenfileirado para disparo',
          `${updated.companyName} voltou para a fila de envios.`,
          'success'
        );
      } catch (err) {
        pushToast(
          'Erro ao reenfileirar lead',
          err instanceof Error ? err.message : 'Tente novamente.',
          'warning'
        );
      }
    },
    [apiReady, pushToast, queryClient]
  );

  const retryAllDlqLeads = useCallback(async () => {
    if (!apiReady) return;
    try {
      const res = await garimpoApi.retryAllDlqLeads();
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['leads'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
        queryClient.invalidateQueries({ queryKey: ['territory-coverage'] }),
      ]);
      pushToast(
        res.recovered_count > 0
          ? `${res.recovered_count} lead(s) recuperado(s) para a fila`
          : 'Nenhum lead pendente na fila de erros',
        res.recovered_count > 0
          ? 'Os contatos voltaram para "Na Fila" com segurança. Reconecte o WhatsApp antes de dar play no Worker.'
          : 'A fila de erros (DLQ) já está limpa.',
        res.recovered_count > 0 ? 'success' : 'info'
      );
    } catch (err) {
      pushToast(
        'Erro ao recuperar leads da fila de erros',
        err instanceof Error ? err.message : 'Tente novamente.',
        'warning'
      );
    }
  }, [apiReady, pushToast, queryClient]);

  const updateLeadCommercial = useCallback(
    async (
      leadId: string,
      next: {
        meetingScheduled?: boolean;
        meetingAt?: string | null;
        dealClosed?: boolean;
        dealValue?: number | null;
        nextFollowupAt?: string | null;
      }
    ) => {
      if (apiReady) {
        try {
          await garimpoApi.updateLeadCommercial(leadId, {
            ...(next.meetingScheduled !== undefined
              ? { meeting_scheduled: next.meetingScheduled }
              : {}),
            ...(next.meetingAt !== undefined ? { meeting_at: next.meetingAt } : {}),
            ...(next.dealClosed !== undefined ? { deal_closed: next.dealClosed } : {}),
            ...(next.dealValue !== undefined ? { deal_value: next.dealValue } : {}),
            ...(next.nextFollowupAt !== undefined
              ? { next_followup_at: next.nextFollowupAt }
              : {}),
          });
          await Promise.all([
            queryClient.invalidateQueries({ queryKey: ['leads'] }),
            queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
            queryClient.invalidateQueries({ queryKey: ['territory-coverage'] }),
            queryClient.invalidateQueries({ queryKey: ['followups'] }),
          ]);
          pushToast('Atualizado com sucesso', 'Dados do lead e esteira sincronizados.', 'success');
        } catch (err) {
          pushToast(
            'Erro ao salvar resultado',
            err instanceof Error ? err.message : 'Tente novamente.',
            'warning'
          );
        }
        return;
      }

      setDemoLeads((prev) =>
        prev.map((lead) => {
          if (lead.id !== leadId) return lead;
          const nextClosed = next.dealClosed ?? lead.dealClosed;
          return {
            ...lead,
            meetingScheduled: next.meetingScheduled ?? lead.meetingScheduled,
            meetingAt:
              next.meetingAt === null
                ? undefined
                : (next.meetingAt ?? lead.meetingAt),
            dealClosed: nextClosed,
            dealValue:
              next.dealValue === null
                ? undefined
                : (next.dealValue ?? lead.dealValue),
            nextFollowupAt:
              next.nextFollowupAt === null
                ? undefined
                : (next.nextFollowupAt ?? lead.nextFollowupAt),
            stage: nextClosed ? 'proposta_fechado' : lead.stage,
            aiActive: nextClosed ? false : lead.aiActive,
          };
        })
      );
      pushToast('Resultado atualizado (Demo)', 'Dashboard atualizado.', 'success');
    },
    [apiReady, pushToast, queryClient]
  );

  const toggleLeadAi = useCallback(
    (leadId: string) => {
      const target = leads.find((l) => l.id === leadId);
      if (!target) return;
      const nextState = !target.aiActive;
      if (apiReady) {
        void (async () => {
          try {
            await garimpoApi.toggleLeadAi(leadId, nextState);
            void queryClient.invalidateQueries({ queryKey: ['leads'] });
            pushToast(
              nextState ? 'IA reativada' : 'IA pausada para este contato',
              target.companyName,
              'info'
            );
          } catch (err) {
            pushToast(
              'Erro ao alternar IA',
              err instanceof Error ? err.message : 'Tente novamente.',
              'warning'
            );
          }
        })();
        return;
      }
      setDemoLeads((prev) =>
        prev.map((l) => (l.id === leadId ? { ...l, aiActive: nextState } : l))
      );
    },
    [apiReady, leads, pushToast, queryClient]
  );

  const sendManualMessage = useCallback(
    (leadId: string, text: string) => {
      const clean = text.trim();
      if (!clean) return;
      if (apiReady) {
        void (async () => {
          try {
            await garimpoApi.sendManualMessage(leadId, clean);
            await Promise.all([
              queryClient.invalidateQueries({ queryKey: ['leads'] }),
              queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
            ]);
          } catch (err) {
            pushToast(
              'Falha ao enviar mensagem',
              err instanceof Error ? err.message : 'Verifique a conexão do WhatsApp.',
              'warning'
            );
          }
        })();
        return;
      }
      const now = new Date();
      const timeLabel = now.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
      setDemoLeads((prev) =>
        prev.map((l) =>
          l.id === leadId
            ? {
                ...l,
                aiActive: false,
                lastMessageMinutesAgo: 0,
                messages: [
                  ...l.messages,
                  {
                    id: `msg-${Date.now()}`,
                    sender: 'user',
                    text: clean,
                    timestamp: now.toISOString(),
                    timeLabel,
                  },
                ],
              }
            : l
        )
      );
    },
    [apiReady, pushToast, queryClient]
  );

  const deleteLead = useCallback(
    async (leadId: string) => {
      const target = leads.find((l) => l.id === leadId);
      if (apiReady) {
        try {
          await garimpoApi.deleteLead(leadId);
          if (selectedChatLeadId === leadId) {
            setSelectedChatLeadId(null);
            if (location.pathname.startsWith('/chat/')) {
              navigate('/chat', { replace: true });
            }
          }
          await Promise.all([
            queryClient.invalidateQueries({ queryKey: ['leads'] }),
            queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
            queryClient.invalidateQueries({ queryKey: ['followups'] }),
            queryClient.invalidateQueries({ queryKey: ['territory-coverage'] }),
          ]);
          pushToast(
            'Contato apagado',
            target ? `${target.companyName} foi removido permanentemente.` : 'Lead removido.',
            'info'
          );
        } catch (err) {
          pushToast(
            'Erro ao apagar contato',
            err instanceof Error ? err.message : 'Tente novamente.',
            'warning'
          );
        }
        return;
      }

      setDemoLeads((prev) => prev.filter((l) => l.id !== leadId));
      if (selectedChatLeadId === leadId) {
        setSelectedChatLeadId(null);
      }
      pushToast(
        'Contato apagado (Demo)',
        target ? target.companyName : 'Lead removido.',
        'info'
      );
    },
    [apiReady, leads, location.pathname, navigate, pushToast, queryClient, selectedChatLeadId]
  );

  const updateBrainConfig = useCallback(
    (next: BrainConfig) => {
      setBrainConfig(next);
      if (apiReady) {
        void (async () => {
          try {
            const saved = await garimpoApi.updateBrainSettings(next);
            setBrainConfig(saved);
            pushToast('Cérebro da IA salvo', 'Configurações atualizadas no PostgreSQL.', 'success');
          } catch (err) {
            pushToast(
              'Erro ao salvar Cérebro',
              err instanceof Error ? err.message : 'Tente novamente.',
              'warning'
            );
          }
        })();
        return;
      }
      pushToast('Cérebro salvo (Demo)', 'Configurações atualizadas localmente.', 'success');
    },
    [apiReady, pushToast]
  );

  const refreshBrainConfig = useCallback(async () => {
    if (!apiReady) return null;
    try {
      const fresh = await garimpoApi.getBrainSettings();
      setBrainConfig(fresh);
      return fresh;
    } catch {
      return null;
    }
  }, [apiReady]);

  const updateConnectionConfig = useCallback(
    (next: ConnectionConfig) => {
      setConnectionConfig(next);
      if (apiReady) {
        void (async () => {
          try {
            const saved = await garimpoApi.updateConnectionSettings(next, lastWaStatusRef.current);
            setConnectionConfig(saved);
            pushToast('Conexões salvas', 'Chaves protegidas e configurações atualizadas.', 'success');
          } catch (err) {
            pushToast(
              'Erro ao salvar conexões',
              err instanceof Error ? err.message : 'Tente novamente.',
              'warning'
            );
          }
        })();
        return;
      }
      pushToast('Conexões salvas (Demo)', 'Salvo localmente.', 'success');
    },
    [apiReady, pushToast]
  );

  const requestWhatsappQrCode = useCallback(async () => {
    if (!apiReady) return;
    try {
      const wa = await garimpoApi.connectWhatsApp();
      lastWaStatusRef.current = wa;
      setConnectionConfig((prev) => ({
        ...prev,
        whatsappConnected: wa.connected,
        whatsappQrBase64: wa.qr_code_base64 ?? null,
        lastSyncAt: wa.connected ? 'Sincronizado agora' : wa.state,
      }));
      pushToast('QR Code gerado', 'Escaneie com o WhatsApp do número de prospecção.', 'info');
    } catch (err) {
      pushToast(
        'Erro ao gerar QR Code',
        err instanceof Error ? err.message : 'Verifique a Evolution API.',
        'warning'
      );
    }
  }, [apiReady, pushToast]);

  const refreshWhatsappStatus = useCallback(async () => {
    if (!apiReady) return;
    try {
      const wa = await garimpoApi.getWhatsAppStatus();
      lastWaStatusRef.current = wa;
      setConnectionConfig((prev) => ({
        ...prev,
        whatsappConnected: wa.connected,
        whatsappPhone: wa.phone || prev.whatsappPhone,
        whatsappQrBase64: wa.connected ? null : (wa.qr_code_base64 ?? prev.whatsappQrBase64),
        lastSyncAt: wa.connected ? 'Sincronizado agora' : wa.state,
      }));
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
    } catch {
      // Ignore refresh failure
    }
  }, [apiReady, queryClient]);

  const toggleWhatsappConnection = useCallback(
    (connected: boolean) => {
      if (apiReady) {
        void (async () => {
          if (!connected) {
            await garimpoApi.logoutWhatsApp();
            await refreshWhatsappStatus();
            pushToast('WhatsApp desconectado', 'Sessão encerrada na Evolution API.', 'info');
          } else {
            await requestWhatsappQrCode();
          }
        })();
        return;
      }
      setConnectionConfig((prev) => ({ ...prev, whatsappConnected: connected }));
    },
    [apiReady, pushToast, refreshWhatsappStatus, requestWhatsappQrCode]
  );

  const sendTestAlert = useCallback(
    async (phone: string) => {
      if (!apiReady) {
        pushToast('Teste simulado (Demo)', `Alerta enviado para ${phone}.`, 'info');
        return;
      }
      try {
        await garimpoApi.sendTestAlert(phone);
        pushToast('Alerta enviado!', `Verifique o WhatsApp ${phone}.`, 'success');
      } catch (err) {
        pushToast(
          'Falha no alerta de teste',
          err instanceof Error ? err.message : 'Verifique a conexão do WhatsApp.',
          'warning'
        );
      }
    },
    [apiReady, pushToast]
  );

  const syncWhatsAppHistory = useCallback(async () => {
    if (!apiReady) return;
    try {
      const res = await garimpoApi.syncWhatsAppHistory();
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['leads'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
      ]);
      pushToast(
        'Histórico sincronizado',
        res.synced_messages > 0
          ? `${res.synced_messages} novas mensagens importadas em ${res.updated_leads} leads.`
          : 'Nenhuma mensagem pendente na Evolution API.',
        'success'
      );
    } catch (err) {
      pushToast(
        'Erro ao sincronizar WhatsApp',
        err instanceof Error ? err.message : 'Tente novamente.',
        'warning'
      );
    }
  }, [apiReady, pushToast, queryClient]);

  const hotLeads = useMemo(
    () => leads.filter((l) => l.stage === 'assumir_conversa'),
    [leads]
  );

  const responseRate = useMemo(() => {
    if (dailyStats.messagesSentToday <= 0) return 0;
    return Math.round((dailyStats.repliesReceivedToday / dailyStats.messagesSentToday) * 100);
  }, [dailyStats]);

  const value: GarimpoContextValue = {
    backendMode,
    sseConnected,
    authState,
    login,
    logout,
    retryApiConnection,
    activeTab,
    setActiveTab,
    leads,
    selectedChatLeadId,
    setSelectedChatLeadId,
    openLeadInChat,
    workerRunning,
    toggleWorker,
    nextDispatchSeconds: countdownSeconds,
    dispatchQueueSize,
    followupWorkerRunning,
    toggleFollowupWorker,
    nextFollowupSeconds: followupCountdownSeconds,
    followupQueueSize,
    isWithinBusinessHours,
    dailyStats,
    integrationErrors,
    hotLeads,
    responseRate,
    searchResults: prospecting.searchResults,
    isSearching: prospecting.isSearching,
    searchProgress: prospecting.searchProgress,
    lastSearchSummary: prospecting.lastSearchSummary,
    territoryCoverage: prospecting.territoryCoverage,
    prospectingRuns: prospecting.prospectingRuns,
    searchHistory: prospecting.searchHistory,
    clearSearchHistory: prospecting.clearSearchHistory,
    blacklist: prospecting.blacklist,
    dismissCandidate: prospecting.dismissCandidate,
    restoreBlacklisted: prospecting.restoreBlacklisted,
    runProspectingSearch: prospecting.runProspectingSearch,
    cancelProspectingSearch: prospecting.cancelProspectingSearch,
    sendCandidatesToQueue: prospecting.sendCandidatesToQueue,
    moveLeadStage,
    retryLeadDispatch,
    retryAllDlqLeads,
    toggleLeadAi,
    updateLeadCommercial,
    sendManualMessage,
    deleteLead,
    brainConfig,
    updateBrainConfig,
    refreshBrainConfig,
    connectionConfig,
    updateConnectionConfig,
    toggleWhatsappConnection,
    requestWhatsappQrCode,
    refreshWhatsappStatus,
    sendTestAlert,
    syncWhatsAppHistory,
    toasts,
    pushToast,
    dismissToast,
  };

  return <GarimpoContext.Provider value={value}>{children}</GarimpoContext.Provider>;
}

export function useGarimpo() {
  const ctx = useContext(GarimpoContext);
  if (!ctx) {
    throw new Error('useGarimpo must be used inside GarimpoProvider');
  }
  return ctx;
}
