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
import {
  INITIAL_BRAIN_CONFIG,
  INITIAL_CONNECTION_CONFIG,
  INITIAL_DAILY_STATS,
  INITIAL_LEADS,
  PROSPECTING_CATALOG,
} from '../data/mockData';
import {
  garimpoApi,
  mapApiConnToUi,
  type ApiWhatsAppStatus,
} from '../services/api';
import type {
  AppTab,
  BackendMode,
  BrainConfig,
  ConnectionConfig,
  DailyStats,
  DismissedProspect,
  FunnelStage,
  Lead,
  ProspectingCandidate,
  ProspectingSearchHistoryItem,
  ProspectingSearchOptions,
  SiteDiagnostic,
  ToastNotification,
} from '../types/garimpo';

interface GarimpoContextValue {
  backendMode: BackendMode;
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
  isWithinBusinessHours: boolean;
  dailyStats: DailyStats;
  hotLeads: Lead[];
  responseRate: number;
  // Prospecção
  searchResults: ProspectingCandidate[];
  isSearching: boolean;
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
  sendCandidatesToQueue: (candidateIds: string[]) => void;
  // Kanban
  moveLeadStage: (leadId: string, newStage: FunnelStage) => void;
  // Chat
  toggleLeadAi: (leadId: string) => void;
  sendManualMessage: (leadId: string, text: string) => void;
  // Brain
  brainConfig: BrainConfig;
  updateBrainConfig: (next: BrainConfig) => void;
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

const STORAGE_KEYS = {
  leads: 'garimpo_leads_v2',
  brain: 'garimpo_brain_v1',
  connections: 'garimpo_connections_v2',
  stats: 'garimpo_stats_v2',
  history: 'garimpo_search_history_v1',
  blacklist: 'garimpo_blacklist_v1',
  searchResults: 'garimpo_search_results_v1',
};

function loadFromStorage<T>(key: string, fallback: T): T {
  try {
    // Clean up legacy seeded mock storage keys if present
    localStorage.removeItem('garimpo_leads_v1');
    localStorage.removeItem('garimpo_stats_v1');
    const raw = localStorage.getItem(key);
    if (!raw) return fallback;
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

function checkWithinBusinessHours(start: string, end: string): boolean {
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

function generateDynamicCandidates(
  city: string,
  niche: string,
  limit: number,
  existingLeads: Lead[]
): ProspectingCandidate[] {
  const cleanCity = city.trim() || 'São Paulo';
  const cleanNiche = niche.trim() || 'Clínica Odontológica';
  const existingNames = new Set(existingLeads.map((l) => l.companyName.toLowerCase()));

  const matchingCatalog = PROSPECTING_CATALOG.filter((item) => {
    const cityMatch =
      !city.trim() ||
      item.city.toLowerCase().includes(cleanCity.toLowerCase()) ||
      item.neighborhood.toLowerCase().includes(cleanCity.toLowerCase());
    const nicheMatch =
      !niche.trim() || item.niche.toLowerCase().includes(cleanNiche.toLowerCase());
    return cityMatch && nicheMatch;
  });

  const prefixes = [
    'Centro',
    'Clínica',
    'Espaço',
    'Grupo',
    'Studio',
    'Instituto',
    'Oficina',
    'Rede',
    'Casa',
    'Soluções',
    'Prime',
    'Ateliê',
  ];
  const suffixes = [
    'Prime',
    'Integrada',
    'Premium',
    'Brasil',
    'Moderna',
    'Master',
    'Nova Era',
    'Excelência',
    'Avançada',
    'Pro',
    'Express',
    'Popular',
  ];
  const neighborhoods = ['Centro', 'Jardins', 'Vila Nova', 'Boa Vista', 'Santa Cruz', 'Industrial'];
  const diagnostics: SiteDiagnostic[] = [
    'sem_site',
    'so_instagram',
    'sem_site',
    'possui_site',
    'so_instagram',
    'sem_site',
  ];

  const combined: ProspectingCandidate[] = matchingCatalog.map((item) => ({
    ...item,
    alreadyQueued: existingNames.has(item.companyName.toLowerCase()),
  }));

  let idx = 0;
  while (combined.length < limit) {
    const prefix = prefixes[idx % prefixes.length];
    const suffix = suffixes[(idx * 3 + 1) % suffixes.length];
    const neighborhood = neighborhoods[(idx * 2) % neighborhoods.length];
    const diagnostic = diagnostics[idx % diagnostics.length];
    const shortNiche = cleanNiche.split(' ')[0] || 'Comercial';
    const companyName = `${prefix} ${shortNiche} ${suffix} ${idx + 1}`;
    const slug = companyName
      .toLowerCase()
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/[^a-z0-9]+/g, '');

    const rating = Number((4.3 + ((idx * 7) % 7) * 0.1).toFixed(1));
    const reviewsCount = 24 + ((idx * 19) % 180);
    const isFreeSite = diagnostic === 'so_instagram' && idx % 2 === 1;
    const leadScore =
      diagnostic === 'possui_site'
        ? 30
        : Math.min(98, (isFreeSite ? 36 : diagnostic === 'sem_site' ? 34 : 32) + (rating >= 4.7 ? 14 : 10) + 20 + 18 + 7 + 5);
    const temperature =
      diagnostic === 'possui_site' ? 'frio' : leadScore >= 75 ? 'quente' : 'morno';
    const scoreReasons =
      diagnostic === 'possui_site'
        ? ['Já possui site próprio', `Nota ${rating.toFixed(1)}★`]
        : [
            isFreeSite
              ? 'Site gratuito (alta chance de upgrade)'
              : diagnostic === 'sem_site'
                ? 'Sem site no Google'
                : 'Só Instagram/Bio (sem site próprio)',
            `Negócio consolidado (${reviewsCount} aval.)`,
            'WhatsApp ativo',
            'Celular direto',
          ];

    combined.push({
      id: `gen-${Date.now()}-${idx}`,
      companyName,
      niche: cleanNiche,
      city: cleanCity,
      neighborhood,
      phone: `55119${String(81000000 + idx * 13791).slice(0, 8)}`,
      diagnostic,
      websiteUrl:
        diagnostic === 'possui_site'
          ? `https://${slug}.com.br`
          : isFreeSite
            ? `https://${slug}.wixsite.com/inicio`
            : undefined,
      instagramHandle: diagnostic === 'so_instagram' && !isFreeSite ? `@${slug}` : undefined,
      mapsUrl: `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${companyName} ${cleanCity}`)}`,
      rating,
      reviewsCount,
      hasWhatsapp: true,
      alreadyQueued: existingNames.has(companyName.toLowerCase()),
      isMobilePhone: true,
      isFreeSite,
      weakSite: false,
      siteIssues: [],
      businessStatus: 'active',
      leadScore,
      temperature,
      scoreReasons,
    });
    idx += 1;
  }

  return combined
    .sort((a, b) => b.leadScore - a.leadScore || b.reviewsCount - a.reviewsCount)
    .slice(0, limit);
}

export function GarimpoProvider({ children }: { children: ReactNode }) {
  const [backendMode, setBackendMode] = useState<BackendMode>('demo');
  const [activeTab, setActiveTab] = useState<AppTab>('dashboard');
  const [leads, setLeads] = useState<Lead[]>(() =>
    loadFromStorage(STORAGE_KEYS.leads, INITIAL_LEADS)
  );
  const [brainConfig, setBrainConfig] = useState<BrainConfig>(() =>
    loadFromStorage(STORAGE_KEYS.brain, INITIAL_BRAIN_CONFIG)
  );
  const [connectionConfig, setConnectionConfig] = useState<ConnectionConfig>(() =>
    loadFromStorage(STORAGE_KEYS.connections, INITIAL_CONNECTION_CONFIG)
  );
  const [dailyStats, setDailyStats] = useState<DailyStats>(() =>
    loadFromStorage(STORAGE_KEYS.stats, INITIAL_DAILY_STATS)
  );

  const [selectedChatLeadId, setSelectedChatLeadId] = useState<string | null>(
    () => leads.find((l) => l.stage === 'assumir_conversa')?.id ?? leads[0]?.id ?? null
  );

  const [workerRunning, setWorkerRunning] = useState<boolean>(true);
  const [apiWithinHours, setApiWithinHours] = useState<boolean | null>(null);
  const [nextDispatchSeconds, setNextDispatchSeconds] = useState<number>(0);
  const [searchResults, setSearchResults] = useState<ProspectingCandidate[]>(() =>
    loadFromStorage(STORAGE_KEYS.searchResults, [])
  );
  const [isSearching, setIsSearching] = useState<boolean>(false);
  const [searchHistory, setSearchHistory] = useState<ProspectingSearchHistoryItem[]>(() =>
    loadFromStorage(STORAGE_KEYS.history, [])
  );
  const [blacklist, setBlacklist] = useState<DismissedProspect[]>(() =>
    loadFromStorage(STORAGE_KEYS.blacklist, [])
  );
  const [toasts, setToasts] = useState<ToastNotification[]>([]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEYS.searchResults, JSON.stringify(searchResults));
    } catch {
      // Ignore storage quota errors
    }
  }, [searchResults]);

  useEffect(() => {
    localStorage.setItem(STORAGE_KEYS.history, JSON.stringify(searchHistory));
  }, [searchHistory]);

  useEffect(() => {
    if (backendMode === 'demo') {
      localStorage.setItem(STORAGE_KEYS.blacklist, JSON.stringify(blacklist));
    }
  }, [blacklist, backendMode]);

  const lastWaStatusRef = useRef<ApiWhatsAppStatus>({
    connected: false,
    state: 'close',
    instance_name: 'garimpo_prospeccao',
  });

  // Persist local fallback state only while in demo mode
  useEffect(() => {
    if (backendMode === 'demo') {
      localStorage.setItem(STORAGE_KEYS.leads, JSON.stringify(leads));
    }
  }, [leads, backendMode]);

  useEffect(() => {
    if (backendMode === 'demo') {
      localStorage.setItem(STORAGE_KEYS.brain, JSON.stringify(brainConfig));
    }
  }, [brainConfig, backendMode]);

  useEffect(() => {
    if (backendMode === 'demo') {
      localStorage.setItem(STORAGE_KEYS.connections, JSON.stringify(connectionConfig));
    }
  }, [connectionConfig, backendMode]);

  useEffect(() => {
    if (backendMode === 'demo') {
      localStorage.setItem(STORAGE_KEYS.stats, JSON.stringify(dailyStats));
    }
  }, [dailyStats, backendMode]);

  const pushToast = useCallback(
    (title: string, description?: string, type: ToastNotification['type'] = 'success') => {
      const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
      setToasts((prev) => [...prev, { id, title, description, type }]);
      setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== id));
      }, 4000);
    },
    []
  );

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const syncFromApi = useCallback(async (includeSettings: boolean) => {
    const [dashboard, apiLeads] = await Promise.all([
      garimpoApi.getDashboard(),
      garimpoApi.listLeads(),
    ]);

    setWorkerRunning(dashboard.worker.running);
    setApiWithinHours(dashboard.worker.within_business_hours);
    setNextDispatchSeconds(dashboard.worker.next_dispatch_seconds);
    setDailyStats({
      leadsExtractedToday: dashboard.metrics.leads_extracted_today,
      messagesSentToday: dashboard.metrics.messages_sent_today,
      repliesReceivedToday: dashboard.metrics.replies_received_today,
    });
    setLeads(apiLeads);
    const queuedTails = new Set(
      apiLeads.map((l) => l.phone.replace(/\D/g, '').slice(-8)).filter(Boolean)
    );
    setSearchResults((prev) => {
      if (prev.length === 0) return prev;
      let changed = false;
      const next = prev.map((item) => {
        const tail = item.phone.replace(/\D/g, '').slice(-8);
        const nowQueued = Boolean(tail && queuedTails.has(tail));
        if (Boolean(item.alreadyQueued) !== nowQueued) {
          changed = true;
          return { ...item, alreadyQueued: nowQueued };
        }
        return item;
      });
      return changed ? next : prev;
    });
    setSelectedChatLeadId((prev) => {
      if (prev && apiLeads.some((l) => l.id === prev)) return prev;
      return (
        apiLeads.find((l) => l.stage === 'assumir_conversa')?.id ??
        apiLeads[0]?.id ??
        null
      );
    });

    if (includeSettings) {
      const [brain, connRaw, waStatus, dismissedList] = await Promise.all([
        garimpoApi.getBrainSettings(),
        garimpoApi.getConnectionSettingsRaw(),
        garimpoApi.getWhatsAppStatus(),
        garimpoApi.listBlacklist().catch(() => [] as DismissedProspect[]),
      ]);
      lastWaStatusRef.current = waStatus;
      setBrainConfig(brain);
      setBlacklist(dismissedList);
      setConnectionConfig((prev) => ({
        ...mapApiConnToUi(connRaw, waStatus),
        whatsappQrBase64: waStatus.qr_code_base64 ?? prev.whatsappQrBase64 ?? null,
      }));
    } else {
      setConnectionConfig((prev) => {
        if (prev.whatsappConnected === dashboard.worker.whatsapp_connected) {
          return prev;
        }
        return {
          ...prev,
          whatsappConnected: dashboard.worker.whatsapp_connected,
        };
      });
    }
  }, []);

  const bootstrapApi = useCallback(
    async (notifyOnSuccess = false) => {
      try {
        await garimpoApi.health();
        await syncFromApi(true);
        setBackendMode('api');
        if (notifyOnSuccess) {
          pushToast(
            'Conectado ao backend FastAPI',
            'Dados sincronizados com PostgreSQL e Redis.',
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
    [syncFromApi, pushToast]
  );

  // Initial API discovery
  useEffect(() => {
    void bootstrapApi(false);
  }, [bootstrapApi]);

  // Real-time 5s polling when connected, or 6s auto-reconnect probe when in demo mode
  useEffect(() => {
    if (backendMode !== 'api') {
      const probe = window.setInterval(() => {
        void bootstrapApi(false);
      }, 6000);
      return () => window.clearInterval(probe);
    }

    let consecutiveFailures = 0;

    const interval = window.setInterval(() => {
      void syncFromApi(false)
        .then(() => {
          consecutiveFailures = 0;
        })
        .catch(() => {
          consecutiveFailures += 1;
          if (consecutiveFailures >= 3) {
            setBackendMode('demo');
            pushToast(
              'Conexão com a API interrompida',
              'Tentando reconectar automaticamente em segundo plano...',
              'warning'
            );
          }
        });
    }, 5000);
    return () => window.clearInterval(interval);
  }, [backendMode, syncFromApi, bootstrapApi, pushToast]);

  const isWithinBusinessHours = useMemo(() => {
    if (backendMode === 'api' && apiWithinHours !== null) {
      return apiWithinHours;
    }
    return checkWithinBusinessHours(
      brainConfig.allowedStartTime,
      brainConfig.allowedEndTime
    );
  }, [backendMode, apiWithinHours, brainConfig.allowedStartTime, brainConfig.allowedEndTime]);

  // Local 1s countdown tick for Worker indicator
  useEffect(() => {
    if (!workerRunning || !isWithinBusinessHours || !connectionConfig.whatsappConnected) {
      return;
    }

    const timer = window.setInterval(() => {
      setNextDispatchSeconds((prev) => {
        if (prev <= 1) {
          if (backendMode === 'api') return 0;
          const min = Math.max(15, brainConfig.minIntervalSec);
          const max = Math.max(min, brainConfig.maxIntervalSec);
          return Math.floor(Math.random() * (max - min + 1)) + min;
        }
        return prev - 1;
      });
    }, 1000);

    return () => window.clearInterval(timer);
  }, [
    backendMode,
    workerRunning,
    isWithinBusinessHours,
    connectionConfig.whatsappConnected,
    brainConfig.minIntervalSec,
    brainConfig.maxIntervalSec,
  ]);

  const toggleWorker = useCallback(() => {
    if (backendMode === 'api') {
      void garimpoApi
        .toggleWorker()
        .then(({ running }) => {
          setWorkerRunning(running);
          pushToast(
            running ? 'Worker ativado' : 'Worker pausado',
            running
              ? 'Os disparos automáticos retomaram respeitando a cadência anti-ban.'
              : 'Todos os disparos em fila foram pausados imediatamente.',
            running ? 'success' : 'warning'
          );
        })
        .catch(() => {
          pushToast('Erro ao alternar Worker', 'Verifique a conexão com a API.', 'warning');
        });
      return;
    }

    setWorkerRunning((prev) => {
      const next = !prev;
      pushToast(
        next ? 'Worker ativado' : 'Worker pausado',
        next
          ? 'Os disparos automáticos retomaram respeitando a cadência anti-ban.'
          : 'Todos os disparos em fila foram pausados imediatamente.',
        next ? 'success' : 'warning'
      );
      return next;
    });
  }, [backendMode, pushToast]);

  const openLeadInChat = useCallback((leadId: string) => {
    setSelectedChatLeadId(leadId);
    setActiveTab('chat');
  }, []);

  const recordSearchHistory = useCallback(
    (
      city: string,
      niche: string,
      limit: number,
      onlyHot: boolean,
      results: ProspectingCandidate[]
    ) => {
      const cleanCity = city.trim();
      const cleanNiche = niche.trim();
      if (!cleanCity || !cleanNiche) return;
      const hotFound = results.filter((r) => r.temperature === 'quente').length;
      const entry: ProspectingSearchHistoryItem = {
        id: `${Date.now()}`,
        city: cleanCity,
        niche: cleanNiche,
        limit,
        onlyHot,
        totalFound: results.length,
        hotFound,
        timestamp: new Date().toISOString(),
      };
      setSearchHistory((prev) => {
        const filtered = prev.filter(
          (item) =>
            !(
              item.city.toLowerCase() === cleanCity.toLowerCase() &&
              item.niche.toLowerCase() === cleanNiche.toLowerCase()
            )
        );
        return [entry, ...filtered].slice(0, 8);
      });
    },
    []
  );

  const clearSearchHistory = useCallback(() => {
    setSearchHistory([]);
  }, []);

  const dismissCandidate = useCallback(
    async (candidate: ProspectingCandidate, reason = 'Descartado na prospecção') => {
      setSearchResults((prev) => prev.filter((item) => item.id !== candidate.id));
      if (backendMode === 'api') {
        try {
          const saved = await garimpoApi.addToBlacklist(
            candidate.phone,
            candidate.companyName,
            reason
          );
          setBlacklist((prev) => [
            saved,
            ...prev.filter((item) => item.id !== saved.id),
          ]);
          pushToast(
            'Empresa descartada',
            `${candidate.companyName} não aparecerá nas próximas buscas.`,
            'info'
          );
        } catch {
          pushToast(
            'Erro ao descartar',
            'Não foi possível salvar na blacklist do servidor.',
            'warning'
          );
        }
        return;
      }

      const localEntry: DismissedProspect = {
        id: `bl-${Date.now()}`,
        phone: candidate.phone,
        companyName: candidate.companyName,
        reason,
        createdAt: new Date().toISOString(),
      };
      setBlacklist((prev) => [localEntry, ...prev]);
      pushToast(
        'Empresa descartada',
        `${candidate.companyName} ocultada das buscas.`,
        'info'
      );
    },
    [backendMode, pushToast]
  );

  const restoreBlacklisted = useCallback(
    async (itemId: string) => {
      const target = blacklist.find((b) => b.id === itemId);
      setBlacklist((prev) => prev.filter((b) => b.id !== itemId));
      if (backendMode === 'api') {
        try {
          await garimpoApi.removeFromBlacklist(itemId);
          pushToast(
            'Empresa restaurada',
            target ? `${target.companyName} pode voltar nas buscas.` : undefined,
            'success'
          );
        } catch {
          pushToast('Erro ao restaurar', 'Falha ao remover da blacklist.', 'warning');
        }
        return;
      }
      pushToast('Empresa restaurada', target?.companyName, 'success');
    },
    [backendMode, blacklist, pushToast]
  );

  const runProspectingSearch = useCallback(
    (city: string, niche: string, limit: number, options?: ProspectingSearchOptions) => {
      setIsSearching(true);
      const onlyHot = Boolean(options?.onlyHot);
      const auditWebsites = options?.auditWebsites ?? true;

      const executeSearch = async () => {
        let useApi = backendMode === 'api';
        if (!useApi) {
          try {
            await garimpoApi.health();
            setBackendMode('api');
            useApi = true;
          } catch {
            useApi = false;
          }
        }

        if (useApi) {
          try {
            const results = await garimpoApi.searchProspects(city, niche, limit, {
              onlyHot,
              auditWebsites,
            });
            setSearchResults(results);
            recordSearchHistory(city, niche, limit, onlyHot, results);
            const hotCount = results.filter((r) => r.temperature === 'quente').length;
            const weakSiteCount = results.filter((r) => r.weakSite).length;
            setDailyStats((prev) => ({
              ...prev,
              leadsExtractedToday: prev.leadsExtractedToday + results.length,
            }));
            pushToast(
              onlyHot
                ? `${results.length} oportunidade(s) quente(s) encontrada(s)`
                : `${results.length} empresas ranqueadas`,
              weakSiteCount > 0
                ? `${hotCount} quente(s) · ${weakSiteCount} site(s) fraco(s) para redesign.`
                : `${hotCount} quente(s) no topo da lista.`,
              'info'
            );
          } catch (err) {
            const detail =
              err instanceof Error ? err.message : 'Falha ao consultar o endpoint de prospecção.';
            pushToast('Erro na busca', detail, 'warning');
          } finally {
            setIsSearching(false);
          }
          return;
        }

        window.setTimeout(() => {
          const dismissedPhones = new Set(blacklist.map((b) => b.phone));
          let results = generateDynamicCandidates(city, niche, limit * 2, leads).filter(
            (r) => !dismissedPhones.has(r.phone)
          );
          if (onlyHot) {
            results = results.filter((r) => r.temperature === 'quente' && !r.alreadyQueued);
          }
          results = results.slice(0, limit);
          setSearchResults(results);
          recordSearchHistory(city, niche, limit, onlyHot, results);
          setIsSearching(false);
          const hotCount = results.filter((r) => r.temperature === 'quente').length;
          setDailyStats((prev) => ({
            ...prev,
            leadsExtractedToday: prev.leadsExtractedToday + results.length,
          }));
          pushToast(
            `${results.length} empresas ranqueadas (Modo Demo)`,
            `${hotCount} quente(s) no topo da lista.`,
            'info'
          );
        }, 650);
      };

      void executeSearch();
    },
    [backendMode, blacklist, leads, pushToast, recordSearchHistory]
  );

  const sendCandidatesToQueue = useCallback(
    (candidateIds: string[]) => {
      const selected = searchResults.filter(
        (c) => candidateIds.includes(c.id) && !c.alreadyQueued
      );
      if (selected.length === 0) return;

      if (backendMode === 'api') {
        void garimpoApi
          .enqueueProspects(selected)
          .then(async (res) => {
            setSearchResults((prev) =>
              prev.map((item) =>
                candidateIds.includes(item.id) ? { ...item, alreadyQueued: true } : item
              )
            );
            await syncFromApi(false);
            pushToast(
              `${res.enqueued_count} lead(s) enviados para a fila`,
              res.skipped_duplicates > 0
                ? `${res.skipped_duplicates} duplicado(s) ignorado(s).`
                : 'Já disponíveis na fila do Redis e coluna "Na Fila" do Kanban.',
              'success'
            );
          })
          .catch(() => {
            pushToast('Erro ao enfileirar leads', 'Não foi possível salvar no backend.', 'warning');
          });
        return;
      }

      const newLeads: Lead[] = selected.map((c) => ({
        id: `lead-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        companyName: c.companyName,
        niche: c.niche,
        city: c.city,
        neighborhood: c.neighborhood,
        phone: c.phone,
        websiteUrl: c.websiteUrl,
        instagramHandle: c.instagramHandle,
        diagnostic: c.diagnostic,
        stage: 'na_fila',
        aiActive: true,
        lastMessageMinutesAgo: 0,
        rating: c.rating ?? undefined,
        reviewsCount: c.reviewsCount,
        messages: [],
      }));

      setLeads((prev) => [...newLeads, ...prev]);
      setSearchResults((prev) =>
        prev.map((item) =>
          candidateIds.includes(item.id) ? { ...item, alreadyQueued: true } : item
        )
      );
      pushToast(
        `${newLeads.length} lead(s) enviados para a fila`,
        'Eles já estão na coluna "Na Fila" do Funil de Vendas.',
        'success'
      );
    },
    [backendMode, searchResults, syncFromApi, pushToast]
  );

  const moveLeadStage = useCallback(
    (leadId: string, newStage: FunnelStage) => {
      setLeads((prev) =>
        prev.map((lead) => {
          if (lead.id !== leadId) return lead;
          const shouldPauseAi =
            newStage === 'assumir_conversa' ||
            newStage === 'proposta_fechado' ||
            newStage === 'sem_interesse';
          return {
            ...lead,
            stage: newStage,
            aiActive: shouldPauseAi ? false : lead.aiActive,
          };
        })
      );

      if (backendMode === 'api') {
        void garimpoApi
          .updateLeadStage(leadId, newStage)
          .then((updated) => {
            setLeads((prev) => prev.map((l) => (l.id === leadId ? updated : l)));
          })
          .catch(() => {
            pushToast('Erro ao mover etapa', 'Falha ao sincronizar etapa com o servidor.', 'warning');
          });
      }
    },
    [backendMode, pushToast]
  );

  const toggleLeadAi = useCallback(
    (leadId: string) => {
      const currentLead = leads.find((l) => l.id === leadId);
      if (!currentLead) return;
      const nextAi = !currentLead.aiActive;

      setLeads((prev) =>
        prev.map((lead) => (lead.id === leadId ? { ...lead, aiActive: nextAi } : lead))
      );

      if (backendMode === 'api') {
        void garimpoApi
          .toggleLeadAi(leadId, nextAi)
          .then((updated) => {
            setLeads((prev) => prev.map((l) => (l.id === leadId ? updated : l)));
            pushToast(
              nextAi ? 'IA reativada para este contato' : 'IA pausada para este contato',
              currentLead.companyName,
              nextAi ? 'info' : 'warning'
            );
          })
          .catch(() => {
            pushToast('Erro ao alternar IA', 'Não foi possível atualizar no servidor.', 'warning');
          });
        return;
      }

      pushToast(
        nextAi ? 'IA reativada para este contato' : 'IA pausada para este contato',
        currentLead.companyName,
        nextAi ? 'info' : 'warning'
      );
    },
    [backendMode, leads, pushToast]
  );

  const sendManualMessage = useCallback(
    (leadId: string, text: string) => {
      const trimmed = text.trim();
      if (!trimmed) return;

      if (backendMode === 'api') {
        void garimpoApi
          .sendManualMessage(leadId, trimmed)
          .then((msg) => {
            setLeads((prev) =>
              prev.map((lead) => {
                if (lead.id !== leadId) return lead;
                const nextStage: FunnelStage =
                  lead.stage === 'na_fila' || lead.stage === 'abordado'
                    ? 'assumir_conversa'
                    : lead.stage;
                return {
                  ...lead,
                  aiActive: false,
                  stage: nextStage,
                  lastMessageMinutesAgo: 0,
                  messages: [...lead.messages, msg],
                };
              })
            );
            setDailyStats((prev) => ({
              ...prev,
              messagesSentToday: prev.messagesSentToday + 1,
            }));
          })
          .catch(() => {
            pushToast('Erro ao enviar mensagem', 'Falha na comunicação com a API.', 'warning');
          });
        return;
      }

      const now = new Date();
      const timeLabel = now.toLocaleTimeString('pt-BR', {
        hour: '2-digit',
        minute: '2-digit',
      });

      setLeads((prev) =>
        prev.map((lead) => {
          if (lead.id !== leadId) return lead;
          const nextStage: FunnelStage =
            lead.stage === 'na_fila' || lead.stage === 'abordado'
              ? 'assumir_conversa'
              : lead.stage;
          return {
            ...lead,
            aiActive: false,
            stage: nextStage,
            lastMessageMinutesAgo: 0,
            messages: [
              ...lead.messages,
              {
                id: `msg-${Date.now()}`,
                sender: 'user',
                text: trimmed,
                timestamp: now.toISOString(),
                timeLabel,
              },
            ],
          };
        })
      );
      setDailyStats((prev) => ({
        ...prev,
        messagesSentToday: prev.messagesSentToday + 1,
      }));
    },
    [backendMode, pushToast]
  );

  const updateBrainConfig = useCallback(
    (next: BrainConfig) => {
      if (backendMode === 'api') {
        void garimpoApi
          .updateBrainSettings(next)
          .then((saved) => {
            setBrainConfig(saved);
            pushToast(
              'Configurações da IA salvas',
              'Prompt, variações e regras anti-ban gravados no PostgreSQL.',
              'success'
            );
          })
          .catch(() => {
            pushToast('Erro ao salvar configurações', 'Verifique a conexão com a API.', 'warning');
          });
        return;
      }

      setBrainConfig(next);
      pushToast(
        'Configurações da IA salvas',
        'Prompt, variações e regras anti-ban atualizados.',
        'success'
      );
    },
    [backendMode, pushToast]
  );

  const updateConnectionConfig = useCallback(
    (next: ConnectionConfig) => {
      if (backendMode === 'api') {
        void garimpoApi
          .updateConnectionSettings(next, lastWaStatusRef.current)
          .then((saved) => {
            setConnectionConfig((prev) => ({
              ...saved,
              whatsappQrBase64: prev.whatsappQrBase64,
            }));
            pushToast(
              'Conexões & Alertas atualizados',
              'Chaves e telefone de alerta salvos no PostgreSQL.',
              'success'
            );
          })
          .catch(() => {
            pushToast('Erro ao salvar chaves', 'Falha na comunicação com o backend.', 'warning');
          });
        return;
      }

      setConnectionConfig(next);
      pushToast(
        'Conexões & Alertas atualizados',
        'Chaves e número de alerta salvos com segurança.',
        'success'
      );
    },
    [backendMode, pushToast]
  );

  const requestWhatsappQrCode = useCallback(async () => {
    if (backendMode !== 'api') return;
    try {
      const wa = await garimpoApi.connectWhatsApp();
      lastWaStatusRef.current = wa;
      setConnectionConfig((prev) => ({
        ...prev,
        whatsappConnected: wa.connected,
        whatsappDeviceName: wa.instance_name || prev.whatsappDeviceName,
        whatsappQrBase64: wa.qr_code_base64 ?? null,
        lastSyncAt: wa.connected ? 'Conectado' : 'Aguardando leitura do QR Code',
      }));
      if (wa.qr_code_base64) {
        pushToast('QR Code gerado', 'Escaneie pelo WhatsApp em Aparelhos Conectados.', 'info');
      } else {
        pushToast(
          'Evolution API indisponível',
          'Suba o container evolution-api para gerar o QR Code real.',
          'warning'
        );
      }
    } catch {
      pushToast('Erro ao solicitar QR Code', 'Falha ao chamar /whatsapp/connect.', 'warning');
    }
  }, [backendMode, pushToast]);

  const refreshWhatsappStatus = useCallback(async () => {
    if (backendMode !== 'api') {
      pushToast('Instância verificada', 'Modo Demo ativo.', 'info');
      return;
    }
    try {
      const wa = await garimpoApi.getWhatsAppStatus();
      lastWaStatusRef.current = wa;
      setConnectionConfig((prev) => ({
        ...prev,
        whatsappConnected: wa.connected,
        whatsappDeviceName: wa.instance_name || prev.whatsappDeviceName,
        whatsappPhone: wa.phone || prev.whatsappPhone,
        lastSyncAt: wa.connected ? 'Agora mesmo' : wa.state,
      }));
      pushToast(
        wa.connected ? 'WhatsApp conectado' : 'WhatsApp desconectado',
        `Estado atual da instância: ${wa.state}`,
        wa.connected ? 'success' : 'warning'
      );
    } catch {
      pushToast('Erro ao verificar status', 'Falha ao consultar /whatsapp/status.', 'warning');
    }
  }, [backendMode, pushToast]);

  const toggleWhatsappConnection = useCallback(
    (connected: boolean) => {
      if (backendMode === 'api') {
        if (!connected) {
          void garimpoApi
            .logoutWhatsApp()
            .then(() => {
              lastWaStatusRef.current = {
                ...lastWaStatusRef.current,
                connected: false,
                state: 'close',
              };
              setConnectionConfig((prev) => ({
                ...prev,
                whatsappConnected: false,
                whatsappQrBase64: null,
                lastSyncAt: 'Desconectado',
              }));
              pushToast(
                'Instância desconectada',
                'Sessão encerrada na Evolution API.',
                'warning'
              );
            })
            .catch(() => {
              pushToast('Erro ao desconectar', 'Falha ao chamar /whatsapp/logout.', 'warning');
            });
        } else {
          void requestWhatsappQrCode();
        }
        return;
      }

      setConnectionConfig((prev) => ({
        ...prev,
        whatsappConnected: connected,
        lastSyncAt: connected ? 'Agora mesmo' : 'Desconectado',
      }));
      pushToast(
        connected ? 'WhatsApp pareado com sucesso' : 'Instância desconectada',
        connected
          ? 'Sessão pronta para iniciar ou retomar os disparos.'
          : 'Leia o QR Code para reconectar seu chip de prospecção.',
        connected ? 'success' : 'warning'
      );
    },
    [backendMode, pushToast, requestWhatsappQrCode]
  );

  const hotLeads = useMemo(
    () =>
      leads
        .filter((l) => l.stage === 'assumir_conversa')
        .sort((a, b) => a.lastMessageMinutesAgo - b.lastMessageMinutesAgo),
    [leads]
  );

  const responseRate = useMemo(() => {
    if (dailyStats.messagesSentToday === 0) return 0;
    return Math.round((dailyStats.repliesReceivedToday / dailyStats.messagesSentToday) * 100);
  }, [dailyStats]);

  const sendTestAlert = useCallback(
    async (phone: string) => {
      const target = phone.trim();
      if (!target) {
        pushToast('Informe um número', 'Preencha o Telefone de Alerta antes de testar.', 'warning');
        return;
      }

      if (backendMode !== 'api') {
        pushToast(
          'Backend desconectado (Modo Demo)',
          'Suba a API e clique em "Reconectar" para disparar mensagens reais no WhatsApp.',
          'warning'
        );
        return;
      }

      try {
        const res = await garimpoApi.sendTestAlert(target);
        pushToast(
          'Alerta de teste enviado!',
          `Mensagem enviada no WhatsApp para +${res.phone}.`,
          'success'
        );
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Falha ao enviar alerta de teste.';
        pushToast('Não foi possível enviar o teste', msg, 'warning');
      }
    },
    [backendMode, pushToast]
  );

  const syncWhatsAppHistory = useCallback(async () => {
    if (backendMode !== 'api') {
      pushToast(
        'API offline',
        'Conecte ao backend para sincronizar conversas do WhatsApp.',
        'warning'
      );
      return;
    }
    try {
      const res = await garimpoApi.syncWhatsAppHistory();
      await syncFromApi(false);
      pushToast(
        res.synced_messages > 0
          ? `${res.synced_messages} mensagem(ns) sincronizada(s)`
          : 'Conversas já estão atualizadas',
        res.synced_messages > 0
          ? `Histórico atualizado em ${res.updated_leads} contato(s).`
          : 'Nenhuma mensagem pendente encontrada na Evolution API.',
        res.synced_messages > 0 ? 'success' : 'info'
      );
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : 'Erro ao sincronizar histórico do WhatsApp.';
      pushToast('Erro na sincronização', msg, 'warning');
    }
  }, [backendMode, syncFromApi, pushToast]);

  const value: GarimpoContextValue = {
    backendMode,
    retryApiConnection: () => bootstrapApi(true),
    activeTab,
    setActiveTab,
    leads,
    selectedChatLeadId,
    setSelectedChatLeadId,
    openLeadInChat,
    workerRunning,
    toggleWorker,
    nextDispatchSeconds,
    isWithinBusinessHours,
    dailyStats,
    hotLeads,
    responseRate,
    searchResults,
    isSearching,
    searchHistory,
    clearSearchHistory,
    blacklist,
    dismissCandidate,
    restoreBlacklisted,
    runProspectingSearch,
    sendCandidatesToQueue,
    moveLeadStage,
    toggleLeadAi,
    sendManualMessage,
    brainConfig,
    updateBrainConfig,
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
    throw new Error('useGarimpo must be used within GarimpoProvider');
  }
  return ctx;
}
