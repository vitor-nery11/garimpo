export type SiteDiagnostic = 'sem_site' | 'so_instagram' | 'possui_site';

export type LeadTemperature = 'quente' | 'morno' | 'frio';

export type BusinessStatus = 'active' | 'closed';

export type GatekeeperRisk = 'baixo' | 'medio' | 'alto';

export type FunnelStage =
  | 'na_fila'
  | 'abordado'
  | 'em_conversa_ia'
  | 'assumir_conversa'
  | 'proposta_fechado'
  | 'sem_interesse';

export type MessageSender = 'lead' | 'ai' | 'user';

export interface ChatMessage {
  id: string;
  sender: MessageSender;
  text: string;
  timestamp: string; // ISO or HH:mm display string
  timeLabel: string;
}

export interface Lead {
  id: string;
  companyName: string;
  niche: string;
  city: string;
  neighborhood: string;
  phone: string; // digits only with country code e.g. 5511999990001
  websiteUrl?: string;
  instagramHandle?: string;
  diagnostic: SiteDiagnostic;
  stage: FunnelStage;
  aiActive: boolean;
  lastMessageMinutesAgo: number;
  handoffSummary?: string;
  dispatchError?: string;
  dispatchAttempts?: number;
  followupCount?: number;
  lastFollowupAt?: string;
  nextFollowupAt?: string;
  meetingScheduled?: boolean;
  meetingAt?: string;
  dealClosed?: boolean;
  dealValue?: number;
  createdAt?: string;
  messages: ChatMessage[];
  rating?: number;
  reviewsCount?: number;
}

export interface ProspectingCandidate {
  id: string;
  companyName: string;
  niche: string;
  city: string;
  neighborhood: string;
  phone: string;
  websiteUrl?: string;
  instagramHandle?: string;
  mapsUrl?: string;
  diagnostic: SiteDiagnostic;
  rating: number | null;
  reviewsCount: number;
  hasWhatsapp?: boolean;
  alreadyQueued?: boolean;
  isMobilePhone?: boolean;
  isFreeSite?: boolean;
  weakSite?: boolean;
  siteIssues: string[];
  businessStatus?: BusinessStatus;
  leadScore: number;
  temperature: LeadTemperature;
  likelyOwnerDirect?: boolean;
  gatekeeperRisk?: GatekeeperRisk;
  scoreReasons: string[];
}

export interface ProspectingSearchOptions {
  onlyHot?: boolean;
  auditWebsites?: boolean;
  skipAlreadyContacted?: boolean;
  verifyWhatsapp?: boolean;
  prioritizeOwnerDirect?: boolean;
}

export interface DismissedProspect {
  id: string;
  phone: string;
  companyName: string;
  reason: string;
  createdAt: string;
}

export interface ProspectingSearchHistoryItem {
  id: string;
  city: string;
  niche: string;
  limit: number;
  onlyHot: boolean;
  totalFound: number;
  hotFound: number;
  timestamp: string;
}

export interface ProspectingRunItem {
  id: string;
  city: string;
  niche: string;
  requestedLimit: number;
  onlyHot: boolean;
  totalFound: number;
  newFound: number;
  skippedContacted: number;
  exhausted: boolean;
  createdAt: string;
}

export interface MessageTemplate {
  id: string;
  label: string;
  content: string;
}

export interface BrainConfig {
  personaPrompt: string;
  problemSolved: string;
  commonObjections: string;
  handoffTriggers: string;
  templates: MessageTemplate[];
  allowedStartTime: string;
  allowedEndTime: string;
  maxDailyMessages: number;
  minIntervalSec: number;
  maxIntervalSec: number;
}

export interface ConnectionConfig {
  whatsappConnected: boolean;
  whatsappPhone: string;
  whatsappDeviceName: string;
  whatsappQrBase64?: string | null;
  lastSyncAt: string;
  alertPhone: string;
  searchProvider: 'playwright' | 'google_places' | 'serper';
  searchApiKey: string;
  aiProvider: 'openai' | 'gemini' | 'groq';
  aiApiKey: string;
}

export type BackendMode = 'api' | 'demo';

export interface DailyStats {
  leadsExtractedToday: number;
  leadsCapturedToday: number;
  totalLeads: number;
  contactedLeadsCount: number;
  uncontactedLeadsCount: number;
  messagesSentToday: number;
  repliesReceivedToday: number;
  repliedLeadsCount: number;
  humanRepliedLeadsCount?: number;
  botOnlyLeadsCount?: number;
  overallResponseRate: number;
  humanResponseRate?: number;
  transferredToHumanCount: number;
  qualifiedLeadsCount: number;
  proposalLeadsCount: number;
  meetingsScheduledCount: number;
  closedDealsCount: number;
  totalRevenue: number;
}

export interface IntegrationErrors {
  aiErrorsToday: number;
  evolutionErrorsToday: number;
  failedDispatchesCount: number;
}

export interface ProspectingJobProgress {
  jobId: string;
  status: 'pending' | 'running' | 'completed' | 'failed' | 'cancelled';
  progress: number;
  step: string;
  message: string;
  totalFound: number;
  skippedAlreadyContacted?: number;
  exhausted?: boolean;
  error?: string | null;
}

export interface LastSearchSummary {
  city: string;
  niche: string;
  newFound: number;
  skippedAlreadyContacted: number;
  exhausted: boolean;
}

export interface TerritoryCoverageItem {
  key: string;
  city: string;
  niche: string;
  cityNorm: string;
  nicheNorm: string;
  totalLeads: number;
  naFila: number;
  abordado: number;
  emConversaIa: number;
  assumirConversa: number;
  propostaFechado: number;
  semInteresse: number;
  dispatchedTotal: number;
  repliedTotal: number;
  searchesCount: number;
  lastSearchedAt: string | null;
  lastDispatchedAt: string | null;
  exhausted: boolean;
  status: 'em_andamento' | 'saturado';
  neighborhoods: string[];
}

export interface TerritoryCoverageSummary {
  totalTerritories: number;
  totalUniqueLeads: number;
  totalDispatched: number;
  totalDismissed: number;
  territories: TerritoryCoverageItem[];
}

export interface AuthState {
  authRequired: boolean;
  authenticated: boolean;
  username: string | null;
}

export type AppTab =
  | 'dashboard'
  | 'prospeccao'
  | 'kanban'
  | 'followup'
  | 'chat'
  | 'cerebro'
  | 'conexoes';

export type SilenceReason = 'sem_resposta' | 'so_bot' | 'sumiu_conversa';
export type FollowupStatus = 'ready' | 'waiting' | 'queued' | 'completed';

export interface FollowupSettings {
  followupEnabled: boolean;
  followupNextDay: boolean;
  followupDelayHours: number;
  maxFollowups: number;
  followupAutoNoInterest: boolean;
  followupCadenceDays: number[];
  followupDailyQuota: number;
  followupWindowStart: string;
  followupWindowEnd: string;
  followupAiEnabled: boolean;
  followupTemplates: MessageTemplate[];
}

export interface FollowupCandidate {
  leadId: string;
  companyName: string;
  niche: string;
  city: string;
  phone: string;
  diagnostic: SiteDiagnostic;
  stage: FunnelStage;
  silenceReason: SilenceReason;
  status: FollowupStatus;
  followupCount: number;
  maxFollowups: number;
  nextStep: number;
  hoursSinceLastOutbound: number;
  lastOutboundAt: string;
  lastFollowupAt: string | null;
  nextFollowupAt: string | null;
  isScheduled: boolean;
  lastMessageText: string;
  previewMessage: string;
}

export interface FollowupOverview {
  settings: FollowupSettings;
  readyCount: number;
  waitingCount: number;
  queuedCount: number;
  completedCount: number;
  scheduledCount: number;
  recoveredCount: number;
  recoveryRate: number;
  followupsSentToday: number;
  candidates: FollowupCandidate[];
}

export interface ToastNotification {
  id: string;
  title: string;
  description?: string;
  type: 'success' | 'info' | 'warning';
}

export type KnowledgeCategory =
  | 'objecao'
  | 'case'
  | 'faq'
  | 'servico'
  | 'conversa_vencedora';

export interface KnowledgeDocument {
  id: string;
  title: string;
  category: KnowledgeCategory;
  nicheTag: string;
  content: string;
  sourceLeadId?: string | null;
  enabled: boolean;
  chunkCount: number;
  embeddingModel: string;
  createdAt: string;
  updatedAt: string;
}

export interface KnowledgeSearchHit {
  documentId: string;
  title: string;
  category: string;
  nicheTag: string;
  content: string;
  score: number;
  matchMode: string;
}

export interface RagSourceBadge {
  document_id: string;
  title: string;
  category: string;
  niche_tag: string;
  score: number;
  match_mode: string;
}
