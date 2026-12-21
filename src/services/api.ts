import type {
  AuthState,
  BrainConfig,
  BusinessStatus,
  ChatMessage,
  ConnectionConfig,
  DismissedProspect,
  FollowupCandidate,
  FollowupOverview,
  FollowupSettings,
  FollowupStatus,
  FunnelStage,
  GatekeeperRisk,
  IntegrationErrors,
  KnowledgeCategory,
  KnowledgeDocument,
  KnowledgeSearchHit,
  Lead,
  LeadTemperature,
  MessageSender,
  ProspectingCandidate,
  ProspectingJobProgress,
  ProspectingRunItem,
  ProspectingSearchOptions,
  RagSourceBadge,
  SilenceReason,
  SiteDiagnostic,
  TerritoryCoverageItem,
  TerritoryCoverageSummary,
} from '../types/garimpo';

const API_BASE_URL =
  import.meta.env.VITE_API_URL?.replace(/\/$/, '') || 'http://localhost:8000/api/v1';

const AUTH_TOKEN_KEY = 'garimpo_auth_token_v1';

export function getAuthToken(): string | null {
  try {
    return localStorage.getItem(AUTH_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setAuthToken(token: string): void {
  try {
    localStorage.setItem(AUTH_TOKEN_KEY, token);
  } catch {
    // Ignore storage errors
  }
}

export function clearAuthToken(): void {
  try {
    localStorage.removeItem(AUTH_TOKEN_KEY);
  } catch {
    // Ignore storage errors
  }
}

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

async function request<T>(
  path: string,
  init?: RequestInit,
  timeoutMs = 10000
): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  const token = getAuthToken();

  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(init?.headers ?? {}),
      },
      signal: controller.signal,
      ...init,
    });

    if (!response.ok) {
      const rawText = await response.text();
      let message = rawText || `Erro HTTP ${response.status}`;
      try {
        const parsed = JSON.parse(rawText) as { detail?: string };
        if (parsed.detail) message = parsed.detail;
      } catch {
        // Keep rawText
      }
      if (response.status === 401) {
        window.dispatchEvent(new CustomEvent('garimpo:unauthorized'));
      }
      throw new ApiError(response.status, message);
    }

    return (await response.json()) as T;
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new Error(
        'Tempo limite excedido ao aguardar resposta do servidor. Tente novamente.'
      );
    }
    throw err;
  } finally {
    window.clearTimeout(timer);
  }
}

// ---------------------------------------------------------------------------
// Backend DTOs (snake_case)
// ---------------------------------------------------------------------------

interface ApiMessage {
  id: string;
  sender: MessageSender;
  text: string;
  created_at: string;
}

interface ApiLead {
  id: string;
  company_name: string;
  niche: string;
  city: string;
  neighborhood: string;
  phone: string;
  website_url?: string | null;
  instagram_handle?: string | null;
  diagnostic: SiteDiagnostic;
  stage: FunnelStage;
  ai_active: boolean;
  handoff_summary?: string | null;
  dispatch_error?: string | null;
  dispatch_attempts?: number;
  followup_count?: number;
  last_followup_at?: string | null;
  next_followup_at?: string | null;
  meeting_scheduled?: boolean;
  meeting_at?: string | null;
  deal_closed?: boolean;
  deal_value?: number | null;
  rating?: number | null;
  reviews_count?: number | null;
  last_message_at?: string | null;
  created_at: string;
  messages: ApiMessage[];
}

interface ApiCandidate {
  id: string;
  company_name: string;
  niche: string;
  city: string;
  neighborhood: string;
  phone: string;
  website_url?: string | null;
  instagram_handle?: string | null;
  maps_url?: string | null;
  diagnostic: SiteDiagnostic;
  rating?: number | null;
  reviews_count?: number | null;
  has_whatsapp?: boolean;
  already_queued?: boolean;
  is_mobile_phone?: boolean;
  is_free_site?: boolean;
  weak_site?: boolean;
  site_issues?: string[];
  business_status?: BusinessStatus;
  lead_score?: number;
  temperature?: LeadTemperature;
  likely_owner_direct?: boolean;
  gatekeeper_risk?: GatekeeperRisk;
  score_reasons?: string[];
}

interface ApiDismissedProspect {
  id: string;
  phone: string;
  company_name: string;
  reason: string;
  created_at: string;
}

interface ApiBrainConfig {
  persona_prompt: string;
  problem_solved: string;
  common_objections: string;
  handoff_triggers: string;
  templates: Array<{ id: string; label: string; content: string }>;
  allowed_start_time: string;
  allowed_end_time: string;
  max_daily_messages: number;
  min_interval_sec: number;
  max_interval_sec: number;
}

interface ApiConnectionConfig {
  alert_phone: string;
  search_provider: 'playwright' | 'google_places' | 'serper';
  search_api_key: string;
  ai_provider: 'openai' | 'gemini' | 'groq';
  ai_api_key: string;
}

export interface ApiWhatsAppStatus {
  connected: boolean;
  state: string;
  instance_name: string;
  phone?: string | null;
  qr_code_base64?: string | null;
}

export interface ApiDashboardResponse {
  worker: {
    running: boolean;
    within_business_hours: boolean;
    whatsapp_connected: boolean;
    next_dispatch_seconds: number;
    queue_size: number;
    followup_running?: boolean;
    next_followup_seconds?: number;
    followup_queue_size?: number;
  };
  metrics: {
    leads_extracted_today: number;
    leads_captured_today?: number;
    total_leads?: number;
    contacted_leads_count?: number;
    uncontacted_leads_count?: number;
    messages_sent_today: number;
    replies_received_today: number;
    replied_leads_count?: number;
    human_replied_leads_count?: number;
    bot_only_leads_count?: number;
    response_rate: number;
    overall_response_rate?: number;
    human_response_rate?: number;
    hot_leads_count: number;
    transferred_to_human_count?: number;
    qualified_leads_count?: number;
    proposal_leads_count?: number;
    meetings_scheduled_count?: number;
    closed_deals_count?: number;
    total_revenue?: number;
  };
  hot_leads: ApiLead[];
  stage_counts: Record<string, number>;
  errors?: {
    ai_errors_today: number;
    evolution_errors_today: number;
    failed_dispatches_count: number;
  };
}

interface ApiProspectingJob {
  job_id: string;
  status: 'pending' | 'running' | 'completed' | 'failed' | 'cancelled';
  progress: number;
  step: string;
  message: string;
  total_found: number;
  skipped_already_contacted?: number;
  exhausted?: boolean;
  results: ApiCandidate[];
  error?: string | null;
}

interface ApiTerritoryCoverageItem {
  key: string;
  city: string;
  niche: string;
  city_norm: string;
  niche_norm: string;
  total_leads: number;
  na_fila: number;
  abordado: number;
  em_conversa_ia: number;
  assumir_conversa: number;
  proposta_fechado: number;
  sem_interesse: number;
  dispatched_total: number;
  replied_total: number;
  searches_count: number;
  last_searched_at: string | null;
  last_dispatched_at: string | null;
  exhausted: boolean;
  status: 'em_andamento' | 'saturado';
  neighborhoods: string[];
}

interface ApiTerritoryCoverageResponse {
  total_territories: number;
  total_unique_leads: number;
  total_dispatched: number;
  total_dismissed: number;
  territories: ApiTerritoryCoverageItem[];
}

interface ApiProspectingRun {
  id: string;
  city: string;
  niche: string;
  requested_limit: number;
  only_hot: boolean;
  total_found: number;
  new_found: number;
  skipped_contacted: number;
  exhausted: boolean;
  created_at: string;
}

export function mapApiProspectingRun(dto: ApiProspectingRun): ProspectingRunItem {
  return {
    id: dto.id,
    city: dto.city,
    niche: dto.niche,
    requestedLimit: dto.requested_limit,
    onlyHot: dto.only_hot,
    totalFound: dto.total_found,
    newFound: dto.new_found,
    skippedContacted: dto.skipped_contacted,
    exhausted: dto.exhausted,
    createdAt: dto.created_at,
  };
}

export function mapApiTerritoryCoverage(
  dto: ApiTerritoryCoverageResponse
): TerritoryCoverageSummary {
  return {
    totalTerritories: dto.total_territories,
    totalUniqueLeads: dto.total_unique_leads,
    totalDispatched: dto.total_dispatched,
    totalDismissed: dto.total_dismissed,
    territories: (dto.territories ?? []).map(
      (t): TerritoryCoverageItem => ({
        key: t.key,
        city: t.city,
        niche: t.niche,
        cityNorm: t.city_norm,
        nicheNorm: t.niche_norm,
        totalLeads: t.total_leads,
        naFila: t.na_fila,
        abordado: t.abordado,
        emConversaIa: t.em_conversa_ia,
        assumirConversa: t.assumir_conversa,
        propostaFechado: t.proposta_fechado,
        semInteresse: t.sem_interesse,
        dispatchedTotal: t.dispatched_total,
        repliedTotal: t.replied_total,
        searchesCount: t.searches_count,
        lastSearchedAt: t.last_searched_at,
        lastDispatchedAt: t.last_dispatched_at,
        exhausted: t.exhausted,
        status: t.status,
        neighborhoods: t.neighborhoods ?? [],
      })
    ),
  };
}

interface ApiFollowupSettings {
  followup_enabled: boolean;
  followup_next_day: boolean;
  followup_delay_hours: number;
  max_followups: number;
  followup_auto_no_interest: boolean;
  followup_cadence_days?: number[];
  followup_daily_quota?: number;
  followup_window_start?: string;
  followup_window_end?: string;
  followup_ai_enabled?: boolean;
  followup_templates: Array<{ id: string; label: string; content: string }>;
}

interface ApiFollowupCandidate {
  lead_id: string;
  company_name: string;
  niche: string;
  city: string;
  phone: string;
  diagnostic: SiteDiagnostic;
  stage: FunnelStage;
  silence_reason: SilenceReason;
  status: FollowupStatus;
  followup_count: number;
  max_followups: number;
  next_step: number;
  hours_since_last_outbound: number;
  last_outbound_at: string;
  last_followup_at: string | null;
  next_followup_at?: string | null;
  is_scheduled?: boolean;
  last_message_text: string;
  preview_message: string;
}

interface ApiFollowupOverview {
  settings: ApiFollowupSettings;
  ready_count: number;
  waiting_count: number;
  queued_count: number;
  completed_count: number;
  scheduled_count?: number;
  recovered_count?: number;
  recovery_rate?: number;
  followups_sent_today?: number;
  candidates: ApiFollowupCandidate[];
}

interface ApiKnowledgeDocument {
  id: string;
  title: string;
  category: KnowledgeCategory;
  niche_tag: string;
  content: string;
  source_lead_id?: string | null;
  enabled: boolean;
  chunk_count: number;
  embedding_model: string;
  created_at: string;
  updated_at: string;
}

interface ApiKnowledgeSearchHit {
  document_id: string;
  title: string;
  category: string;
  niche_tag: string;
  content: string;
  score: number;
  match_mode: string;
}

export function mapApiKnowledgeDocument(
  dto: ApiKnowledgeDocument
): KnowledgeDocument {
  return {
    id: dto.id,
    title: dto.title,
    category: dto.category,
    nicheTag: dto.niche_tag,
    content: dto.content,
    sourceLeadId: dto.source_lead_id ?? null,
    enabled: dto.enabled,
    chunkCount: dto.chunk_count,
    embeddingModel: dto.embedding_model,
    createdAt: dto.created_at,
    updatedAt: dto.updated_at,
  };
}

export function mapApiKnowledgeHit(dto: ApiKnowledgeSearchHit): KnowledgeSearchHit {
  return {
    documentId: dto.document_id,
    title: dto.title,
    category: dto.category,
    nicheTag: dto.niche_tag,
    content: dto.content,
    score: dto.score,
    matchMode: dto.match_mode,
  };
}

export function mapApiFollowupSettings(dto: ApiFollowupSettings): FollowupSettings {
  return {
    followupEnabled: dto.followup_enabled,
    followupNextDay: dto.followup_next_day,
    followupDelayHours: dto.followup_delay_hours,
    maxFollowups: dto.max_followups,
    followupAutoNoInterest: dto.followup_auto_no_interest,
    followupCadenceDays: dto.followup_cadence_days ?? [],
    followupDailyQuota: dto.followup_daily_quota ?? 0,
    followupWindowStart: dto.followup_window_start ?? '',
    followupWindowEnd: dto.followup_window_end ?? '',
    followupAiEnabled: dto.followup_ai_enabled ?? true,
    followupTemplates: dto.followup_templates ?? [],
  };
}

export function mapApiFollowupOverview(dto: ApiFollowupOverview): FollowupOverview {
  return {
    settings: mapApiFollowupSettings(dto.settings),
    readyCount: dto.ready_count,
    waitingCount: dto.waiting_count,
    queuedCount: dto.queued_count,
    completedCount: dto.completed_count,
    scheduledCount: dto.scheduled_count ?? 0,
    recoveredCount: dto.recovered_count ?? 0,
    recoveryRate: dto.recovery_rate ?? 0,
    followupsSentToday: dto.followups_sent_today ?? 0,
    candidates: (dto.candidates ?? []).map(
      (c): FollowupCandidate => ({
        leadId: c.lead_id,
        companyName: c.company_name,
        niche: c.niche,
        city: c.city,
        phone: c.phone,
        diagnostic: c.diagnostic,
        stage: c.stage,
        silenceReason: c.silence_reason,
        status: c.status,
        followupCount: c.followup_count,
        maxFollowups: c.max_followups,
        nextStep: c.next_step,
        hoursSinceLastOutbound: c.hours_since_last_outbound,
        lastOutboundAt: c.last_outbound_at,
        lastFollowupAt: c.last_followup_at,
        nextFollowupAt: c.next_followup_at ?? null,
        isScheduled: Boolean(c.is_scheduled ?? c.next_followup_at),
        lastMessageText: c.last_message_text,
        previewMessage: c.preview_message,
      })
    ),
  };
}

export function mapApiIntegrationErrors(
  dto?: ApiDashboardResponse['errors']
): IntegrationErrors {
  return {
    aiErrorsToday: dto?.ai_errors_today ?? 0,
    evolutionErrorsToday: dto?.evolution_errors_today ?? 0,
    failedDispatchesCount: dto?.failed_dispatches_count ?? 0,
  };
}

// ---------------------------------------------------------------------------
// Mappers (snake_case <-> camelCase)
// ---------------------------------------------------------------------------

function formatTimeLabel(isoDate: string): string {
  const dt = new Date(isoDate);
  if (Number.isNaN(dt.getTime())) return '--:--';
  return dt.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
}

function computeMinutesAgo(isoDate?: string | null): number {
  if (!isoDate) return 0;
  const dt = new Date(isoDate).getTime();
  if (Number.isNaN(dt)) return 0;
  return Math.max(0, Math.floor((Date.now() - dt) / 60000));
}

export function mapApiMessage(dto: ApiMessage): ChatMessage {
  return {
    id: dto.id,
    sender: dto.sender,
    text: dto.text,
    timestamp: dto.created_at,
    timeLabel: formatTimeLabel(dto.created_at),
  };
}

export function mapApiLead(dto: ApiLead): Lead {
  return {
    id: dto.id,
    companyName: dto.company_name,
    niche: dto.niche,
    city: dto.city,
    neighborhood: dto.neighborhood,
    phone: dto.phone,
    websiteUrl: dto.website_url ?? undefined,
    instagramHandle: dto.instagram_handle ?? undefined,
    diagnostic: dto.diagnostic,
    stage: dto.stage,
    aiActive: dto.ai_active,
    lastMessageMinutesAgo: computeMinutesAgo(dto.last_message_at),
    handoffSummary: dto.handoff_summary ?? undefined,
    dispatchError: dto.dispatch_error ?? undefined,
    dispatchAttempts: dto.dispatch_attempts ?? 0,
    followupCount: dto.followup_count ?? 0,
    lastFollowupAt: dto.last_followup_at ?? undefined,
    nextFollowupAt: dto.next_followup_at ?? undefined,
    meetingScheduled: dto.meeting_scheduled ?? false,
    meetingAt: dto.meeting_at ?? undefined,
    dealClosed: dto.deal_closed ?? false,
    dealValue: dto.deal_value ?? undefined,
    createdAt: dto.created_at,
    rating: dto.rating ?? undefined,
    reviewsCount: dto.reviews_count ?? undefined,
    messages: (dto.messages ?? []).map(mapApiMessage),
  };
}

export function mapApiCandidate(dto: ApiCandidate): ProspectingCandidate {
  return {
    id: dto.id,
    companyName: dto.company_name,
    niche: dto.niche,
    city: dto.city,
    neighborhood: dto.neighborhood,
    phone: dto.phone,
    websiteUrl: dto.website_url ?? undefined,
    instagramHandle: dto.instagram_handle ?? undefined,
    mapsUrl: dto.maps_url ?? undefined,
    diagnostic: dto.diagnostic,
    rating: dto.rating ?? null,
    reviewsCount: dto.reviews_count ?? 0,
    hasWhatsapp: dto.has_whatsapp ?? true,
    alreadyQueued: dto.already_queued ?? false,
    isMobilePhone: dto.is_mobile_phone ?? true,
    isFreeSite: dto.is_free_site ?? false,
    weakSite: dto.weak_site ?? false,
    siteIssues: dto.site_issues ?? [],
    businessStatus: dto.business_status ?? 'active',
    leadScore: dto.lead_score ?? (dto.diagnostic === 'possui_site' ? 30 : 70),
    temperature:
      dto.temperature ?? (dto.diagnostic === 'possui_site' ? 'frio' : 'morno'),
    likelyOwnerDirect: Boolean(dto.likely_owner_direct),
    gatekeeperRisk: dto.gatekeeper_risk ?? 'medio',
    scoreReasons: dto.score_reasons ?? [],
  };
}

export function mapApiDismissed(dto: ApiDismissedProspect): DismissedProspect {
  return {
    id: dto.id,
    phone: dto.phone,
    companyName: dto.company_name,
    reason: dto.reason,
    createdAt: dto.created_at,
  };
}

export function mapApiBrainToUi(dto: ApiBrainConfig): BrainConfig {
  return {
    personaPrompt: dto.persona_prompt,
    problemSolved: dto.problem_solved,
    commonObjections: dto.common_objections,
    handoffTriggers: dto.handoff_triggers,
    templates: dto.templates,
    allowedStartTime: dto.allowed_start_time,
    allowedEndTime: dto.allowed_end_time,
    maxDailyMessages: dto.max_daily_messages,
    minIntervalSec: dto.min_interval_sec,
    maxIntervalSec: dto.max_interval_sec,
  };
}

export function mapUiBrainToApi(cfg: BrainConfig): ApiBrainConfig {
  return {
    persona_prompt: cfg.personaPrompt,
    problem_solved: cfg.problemSolved,
    common_objections: cfg.commonObjections,
    handoff_triggers: cfg.handoffTriggers,
    templates: cfg.templates,
    allowed_start_time: cfg.allowedStartTime,
    allowed_end_time: cfg.allowedEndTime,
    max_daily_messages: cfg.maxDailyMessages,
    min_interval_sec: cfg.minIntervalSec,
    max_interval_sec: cfg.maxIntervalSec,
  };
}

export function mapApiConnToUi(
  dto: ApiConnectionConfig,
  wa: ApiWhatsAppStatus
): ConnectionConfig {
  return {
    whatsappConnected: wa.connected,
    whatsappPhone: wa.phone || 'Instância pareada via Evolution API',
    whatsappDeviceName: wa.instance_name || 'garimpo_prospeccao',
    whatsappQrBase64: wa.qr_code_base64 ?? null,
    lastSyncAt: wa.connected ? 'Sincronizado agora' : wa.state,
    alertPhone: dto.alert_phone,
    searchProvider: dto.search_provider,
    searchApiKey: dto.search_api_key,
    aiProvider: dto.ai_provider,
    aiApiKey: dto.ai_api_key,
  };
}

export function mapUiConnToApi(cfg: ConnectionConfig): ApiConnectionConfig {
  return {
    alert_phone: cfg.alertPhone,
    search_provider: cfg.searchProvider,
    search_api_key: cfg.searchApiKey,
    ai_provider: cfg.aiProvider,
    ai_api_key: cfg.aiApiKey,
  };
}

// ---------------------------------------------------------------------------
// API Methods
// ---------------------------------------------------------------------------

export const garimpoApi = {
  health: () => request<{ status: string; service: string }>('/health', undefined, 3000),

  authStatus: async (): Promise<AuthState> => {
    const res = await request<{
      auth_required: boolean;
      authenticated: boolean;
      username: string | null;
    }>('/auth/status', undefined, 4000);
    return {
      authRequired: res.auth_required,
      authenticated: res.authenticated,
      username: res.username,
    };
  },

  login: async (username: string, password: string) => {
    const res = await request<{
      access_token: string;
      token_type: string;
      username: string;
      expires_in: number;
    }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    });
    setAuthToken(res.access_token);
    return res;
  },

  getEventsStreamUrl: () => {
    const token = getAuthToken();
    return token
      ? `${API_BASE_URL}/events/stream?token=${encodeURIComponent(token)}`
      : `${API_BASE_URL}/events/stream`;
  },

  getDashboard: () => request<ApiDashboardResponse>('/dashboard'),

  getTerritoryCoverage: async (): Promise<TerritoryCoverageSummary> => {
    const res = await request<ApiTerritoryCoverageResponse>('/prospecting/coverage');
    return mapApiTerritoryCoverage(res);
  },

  listProspectingRuns: async (limit = 120): Promise<ProspectingRunItem[]> => {
    const res = await request<ApiProspectingRun[]>(`/prospecting/runs?limit=${limit}`);
    return res.map(mapApiProspectingRun);
  },

  createProspectingJob: async (
    city: string,
    niche: string,
    limit: number,
    options?: ProspectingSearchOptions
  ): Promise<ProspectingJobProgress & { results: ProspectingCandidate[] }> => {
    const res = await request<ApiProspectingJob>('/prospecting/jobs', {
      method: 'POST',
      body: JSON.stringify({
        city,
        niche,
        limit,
        only_hot: Boolean(options?.onlyHot),
        audit_websites: options?.auditWebsites ?? true,
        skip_already_contacted: options?.skipAlreadyContacted ?? true,
        verify_whatsapp: Boolean(options?.verifyWhatsapp),
        prioritize_owner_direct: Boolean(options?.prioritizeOwnerDirect),
      }),
    });
    return {
      jobId: res.job_id,
      status: res.status,
      progress: res.progress,
      step: res.step,
      message: res.message,
      totalFound: res.total_found,
      skippedAlreadyContacted: res.skipped_already_contacted ?? 0,
      exhausted: Boolean(res.exhausted),
      error: res.error,
      results: (res.results ?? []).map(mapApiCandidate),
    };
  },

  getProspectingJob: async (
    jobId: string
  ): Promise<ProspectingJobProgress & { results: ProspectingCandidate[] }> => {
    const res = await request<ApiProspectingJob>(`/prospecting/jobs/${jobId}`);
    return {
      jobId: res.job_id,
      status: res.status,
      progress: res.progress,
      step: res.step,
      message: res.message,
      totalFound: res.total_found,
      skippedAlreadyContacted: res.skipped_already_contacted ?? 0,
      exhausted: Boolean(res.exhausted),
      error: res.error,
      results: (res.results ?? []).map(mapApiCandidate),
    };
  },

  cancelProspectingJob: async (jobId: string): Promise<ProspectingJobProgress> => {
    const res = await request<ApiProspectingJob>(`/prospecting/jobs/${jobId}/cancel`, {
      method: 'POST',
    });
    return {
      jobId: res.job_id,
      status: res.status,
      progress: res.progress,
      step: res.step,
      message: res.message,
      totalFound: res.total_found,
      skippedAlreadyContacted: res.skipped_already_contacted ?? 0,
      exhausted: Boolean(res.exhausted),
      error: res.error,
    };
  },

  toggleWorker: () =>
    request<{ running: boolean }>('/worker/toggle', { method: 'POST' }),

  toggleFollowupWorker: () =>
    request<{ followup_running: boolean }>('/worker/followup/toggle', { method: 'POST' }),

  searchProspects: async (
    city: string,
    niche: string,
    limit: number,
    options?: ProspectingSearchOptions
  ) => {
    const res = await request<ApiCandidate[]>(
      '/prospecting/search',
      {
        method: 'POST',
        body: JSON.stringify({
          city,
          niche,
          limit,
          only_hot: Boolean(options?.onlyHot),
          audit_websites: options?.auditWebsites ?? true,
          skip_already_contacted: options?.skipAlreadyContacted ?? true,
          verify_whatsapp: Boolean(options?.verifyWhatsapp),
          prioritize_owner_direct: Boolean(options?.prioritizeOwnerDirect),
        }),
      },
      240000
    );
    return res.map(mapApiCandidate);
  },

  listBlacklist: async () => {
    const res = await request<ApiDismissedProspect[]>('/prospecting/blacklist');
    return res.map(mapApiDismissed);
  },

  addToBlacklist: async (phone: string, companyName: string, reason = '') => {
    const res = await request<ApiDismissedProspect>('/prospecting/blacklist', {
      method: 'POST',
      body: JSON.stringify({ phone, company_name: companyName, reason }),
    });
    return mapApiDismissed(res);
  },

  removeFromBlacklist: (itemId: string) =>
    request<{ deleted: boolean }>(`/prospecting/blacklist/${itemId}`, {
      method: 'DELETE',
    }),

  enqueueProspects: (
    candidates: ProspectingCandidate[],
    targetService:
      | 'geral'
      | 'site'
      | 'agendamento_whatsapp'
      | 'triagem_ia'
      | 'automacao_sistema' = 'geral'
  ) =>
    request<{ enqueued_count: number; skipped_duplicates: number; lead_ids: string[] }>(
      '/prospecting/queue',
      {
        method: 'POST',
        body: JSON.stringify({
          candidates: candidates.map((c) => ({
            company_name: c.companyName,
            niche: c.niche,
            city: c.city,
            neighborhood: c.neighborhood,
            phone: c.phone,
            website_url: c.websiteUrl ?? null,
            instagram_handle: c.instagramHandle ?? null,
            diagnostic: c.diagnostic,
            target_service: targetService,
            rating: c.rating,
            reviews_count: c.reviewsCount,
          })),
        }),
      }
    ),

  listLeads: async (stage?: FunnelStage) => {
    const path = stage ? `/leads?stage=${encodeURIComponent(stage)}` : '/leads';
    const res = await request<ApiLead[]>(path);
    return res.map(mapApiLead);
  },

  updateLeadStage: async (leadId: string, stage: FunnelStage) => {
    const res = await request<ApiLead>(`/leads/${leadId}/stage`, {
      method: 'PATCH',
      body: JSON.stringify({ stage }),
    });
    return mapApiLead(res);
  },

  toggleLeadAi: async (leadId: string, aiActive: boolean) => {
    const res = await request<ApiLead>(`/leads/${leadId}/ai`, {
      method: 'PATCH',
      body: JSON.stringify({ ai_active: aiActive }),
    });
    return mapApiLead(res);
  },

  updateLeadCommercial: async (
    leadId: string,
    payload: {
      meeting_scheduled?: boolean;
      meeting_at?: string | null;
      deal_closed?: boolean;
      deal_value?: number | null;
      next_followup_at?: string | null;
    }
  ) => {
    const res = await request<ApiLead>(`/leads/${leadId}/commercial`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
    return mapApiLead(res);
  },

  sendManualMessage: async (leadId: string, text: string) => {
    const res = await request<ApiMessage>(`/leads/${leadId}/messages`, {
      method: 'POST',
      body: JSON.stringify({ text }),
    });
    return mapApiMessage(res);
  },

  getBrainSettings: async () => {
    const res = await request<ApiBrainConfig>('/settings/brain');
    return mapApiBrainToUi(res);
  },

  updateBrainSettings: async (config: BrainConfig) => {
    const res = await request<ApiBrainConfig>('/settings/brain', {
      method: 'PUT',
      body: JSON.stringify(mapUiBrainToApi(config)),
    });
    return mapApiBrainToUi(res);
  },

  getConnectionSettingsRaw: () => request<ApiConnectionConfig>('/settings/connections'),

  updateConnectionSettings: async (
    config: ConnectionConfig,
    waStatus: ApiWhatsAppStatus
  ) => {
    const res = await request<ApiConnectionConfig>('/settings/connections', {
      method: 'PUT',
      body: JSON.stringify(mapUiConnToApi(config)),
    });
    return mapApiConnToUi(res, waStatus);
  },

  getWhatsAppStatus: () => request<ApiWhatsAppStatus>('/whatsapp/status'),

  connectWhatsApp: () =>
    request<ApiWhatsAppStatus>('/whatsapp/connect', { method: 'POST' }, 15000),

  logoutWhatsApp: () =>
    request<{ logged_out: boolean }>('/whatsapp/logout', { method: 'POST' }),

  sendTestAlert: (phone: string) =>
    request<{ sent: boolean; phone: string }>('/whatsapp/test-alert', {
      method: 'POST',
      body: JSON.stringify({ phone }),
    }),

  testBrainOpening: (payload: {
    company_name: string;
    niche: string;
    city: string;
    diagnostic: SiteDiagnostic;
    variation_index?: number;
    target_service?:
      | 'geral'
      | 'site'
      | 'agendamento_whatsapp'
      | 'triagem_ia'
      | 'automacao_sistema';
    templates?: Array<{ id: string; label: string; content: string }>;
  }) =>
    request<{ opening_message: string }>('/settings/brain/test-opening', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  testBrainChat: (payload: {
    company_name: string;
    niche: string;
    city: string;
    neighborhood?: string;
    diagnostic: SiteDiagnostic;
    persona_prompt: string;
    problem_solved: string;
    common_objections: string;
    handoff_triggers: string;
    target_service?:
      | 'geral'
      | 'site'
      | 'agendamento_whatsapp'
      | 'triagem_ia'
      | 'automacao_sistema';
    messages: Array<{ sender: 'lead' | 'ai'; text: string }>;
    ai_provider?: 'openai' | 'gemini' | 'groq';
  }) =>
    request<{
      action: 'reply' | 'handoff' | 'wrong_channel' | 'ignore' | 'close_polite';
      reply_text: string | null;
      handoff_summary: string | null;
      reason: string | null;
      alternative_channel: string | null;
      provider_used: string;
      model_used: string;
      rag_sources?: RagSourceBadge[];
    }>(
      '/settings/brain/test-chat',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
      45000
    ),

  testBrainWhatsApp: (payload: {
    phone?: string;
    company_name: string;
    niche: string;
    city: string;
    neighborhood?: string;
    diagnostic: SiteDiagnostic;
    persona_prompt: string;
    problem_solved: string;
    common_objections: string;
    handoff_triggers: string;
    opening_message?: string;
  }) =>
    request<{
      sent: boolean;
      lead_id: string;
      phone: string;
      opening_message: string;
    }>('/settings/brain/test-whatsapp', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  deleteLead: (leadId: string) =>
    request<{ deleted: boolean }>(`/leads/${leadId}`, { method: 'DELETE' }),

  retryLeadDispatch: async (leadId: string) => {
    const res = await request<ApiLead>(`/leads/${leadId}/retry-dispatch`, {
      method: 'POST',
    });
    return mapApiLead(res);
  },

  retryAllDlqLeads: () =>
    request<{ recovered_count: number; lead_ids: string[] }>('/leads/retry-all-dlq', {
      method: 'POST',
    }),

  syncWhatsAppHistory: () =>
    request<{ synced_messages: number; updated_leads: number }>(
      '/leads/sync-whatsapp',
      { method: 'POST' },
      20000
    ),

  getFollowupsOverview: async (): Promise<FollowupOverview> => {
    const res = await request<ApiFollowupOverview>('/followups');
    return mapApiFollowupOverview(res);
  },

  updateFollowupSettings: async (settings: FollowupSettings): Promise<FollowupSettings> => {
    const res = await request<ApiFollowupSettings>('/followups/settings', {
      method: 'PUT',
      body: JSON.stringify({
        followup_enabled: settings.followupEnabled,
        followup_next_day: settings.followupNextDay,
        followup_delay_hours: settings.followupDelayHours,
        max_followups: settings.maxFollowups,
        followup_auto_no_interest: settings.followupAutoNoInterest,
        followup_cadence_days: settings.followupCadenceDays,
        followup_daily_quota: settings.followupDailyQuota,
        followup_window_start: settings.followupWindowStart,
        followup_window_end: settings.followupWindowEnd,
        followup_ai_enabled: settings.followupAiEnabled,
        followup_templates: settings.followupTemplates,
      }),
    });
    return mapApiFollowupSettings(res);
  },

  enqueueFollowupsBatch: (leadIds: string[]) =>
    request<{ enqueued_count: number; skipped_count: number; lead_ids: string[] }>(
      '/followups/queue',
      {
        method: 'POST',
        body: JSON.stringify({ lead_ids: leadIds }),
      }
    ),

  sendFollowupNow: (leadId: string, customText?: string) =>
    request<{ sent: boolean; lead_id: string; followup_count: number; message_text: string }>(
      `/followups/${leadId}/send-now`,
      {
        method: 'POST',
        body: JSON.stringify({ custom_text: customText ?? null }),
      }
    ),

  scheduleLeadFollowup: (leadId: string, nextFollowupAt: string | null) =>
    request<{ lead_id: string; next_followup_at: string | null }>(
      `/followups/${leadId}/schedule`,
      {
        method: 'PATCH',
        body: JSON.stringify({ next_followup_at: nextFollowupAt }),
      }
    ),

  generateFollowupAiDraft: (leadId: string) =>
    request<{
      lead_id: string;
      message_text: string;
      provider_used: string;
      model_used: string;
    }>(`/followups/${leadId}/ai-draft`, { method: 'POST' }, 25000),

  dismissFollowupLead: (leadId: string) =>
    request<{ dismissed: boolean }>(`/followups/${leadId}/dismiss`, {
      method: 'POST',
    }),

  listKnowledgeDocuments: async (): Promise<KnowledgeDocument[]> => {
    const res = await request<ApiKnowledgeDocument[]>('/knowledge');
    return res.map(mapApiKnowledgeDocument);
  },

  createKnowledgeDocument: async (payload: {
    title: string;
    category: KnowledgeCategory;
    nicheTag: string;
    content: string;
    enabled?: boolean;
  }): Promise<KnowledgeDocument> => {
    const res = await request<ApiKnowledgeDocument>(
      '/knowledge',
      {
        method: 'POST',
        body: JSON.stringify({
          title: payload.title,
          category: payload.category,
          niche_tag: payload.nicheTag,
          content: payload.content,
          enabled: payload.enabled ?? true,
        }),
      },
      20000
    );
    return mapApiKnowledgeDocument(res);
  },

  updateKnowledgeDocument: async (
    docId: string,
    payload: {
      title: string;
      category: KnowledgeCategory;
      nicheTag: string;
      content: string;
      enabled?: boolean;
    }
  ): Promise<KnowledgeDocument> => {
    const res = await request<ApiKnowledgeDocument>(
      `/knowledge/${docId}`,
      {
        method: 'PUT',
        body: JSON.stringify({
          title: payload.title,
          category: payload.category,
          niche_tag: payload.nicheTag,
          content: payload.content,
          enabled: payload.enabled ?? true,
        }),
      },
      20000
    );
    return mapApiKnowledgeDocument(res);
  },

  toggleKnowledgeDocument: async (docId: string): Promise<KnowledgeDocument> => {
    const res = await request<ApiKnowledgeDocument>(`/knowledge/${docId}/toggle`, {
      method: 'PATCH',
    });
    return mapApiKnowledgeDocument(res);
  },

  deleteKnowledgeDocument: (docId: string) =>
    request<{ deleted: boolean }>(`/knowledge/${docId}`, { method: 'DELETE' }),

  searchKnowledgeBase: async (
    query: string,
    niche = '',
    topK = 3
  ): Promise<KnowledgeSearchHit[]> => {
    const res = await request<ApiKnowledgeSearchHit[]>(
      '/knowledge/search',
      {
        method: 'POST',
        body: JSON.stringify({ query, niche, top_k: topK }),
      },
      15000
    );
    return res.map(mapApiKnowledgeHit);
  },

  seedDefaultKnowledge: async () => {
    const res = await request<{
      created_count: number;
      skipped_count: number;
      documents: ApiKnowledgeDocument[];
    }>('/knowledge/seed-defaults', { method: 'POST' }, 25000);
    return {
      createdCount: res.created_count,
      skippedCount: res.skipped_count,
      documents: res.documents.map(mapApiKnowledgeDocument),
    };
  },

  saveLeadToKnowledge: async (leadId: string): Promise<KnowledgeDocument> => {
    const res = await request<ApiKnowledgeDocument>(
      `/knowledge/from-lead/${leadId}`,
      { method: 'POST' },
      20000
    );
    return mapApiKnowledgeDocument(res);
  },

  downloadSystemBackup: async (): Promise<{ filename: string; blob: Blob }> => {
    const token = getAuthToken();
    const response = await fetch(`${API_BASE_URL}/settings/backup`, {
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
    });
    if (!response.ok) {
      throw new ApiError(
        response.status,
        `Falha ao gerar backup (HTTP ${response.status}).`
      );
    }
    const disposition = response.headers.get('Content-Disposition') || '';
    const match = disposition.match(/filename="?([^"]+)"?/i);
    const filename =
      match?.[1] ||
      `garimpo_backup_${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')}.zip`;
    const blob = await response.blob();
    return { filename, blob };
  },
};
