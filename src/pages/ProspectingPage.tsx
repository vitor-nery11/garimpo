import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  ArrowUpDown,
  Ban,
  CalendarDays,
  CheckCircle2,
  CheckSquare,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Flame,
  Globe,
  History,
  Loader2,
  Map,
  MapPin,
  MessageCircle,
  MessageCircleOff,
  Search,
  Send,
  ShieldCheck,
  SlidersHorizontal,
  Smartphone,
  Square,
  Star,
} from 'lucide-react';
import { DiagnosticBadge } from '../components/DiagnosticBadge';
import { BlacklistModal } from '../components/prospecting/BlacklistModal';
import {
  DailyProspectingHistoryPanel,
  getTodayLocalDateKey,
  toLocalDateKey,
} from '../components/prospecting/DailyProspectingHistoryPanel';
import {
  FilterTab,
  TemperatureScoreBadge,
} from '../components/prospecting/ProspectingBadges';
import {
  normalizeTerritoryText,
  TerritoryCoveragePanel,
} from '../components/prospecting/TerritoryCoveragePanel';
import { useGarimpo } from '../context/GarimpoContext';
import type {
  LeadTemperature,
  ProspectingCandidate,
  SiteDiagnostic,
  TerritoryCoverageItem,
} from '../types/garimpo';

const QUICK_NICHES = [
  'Clínica Odontológica',
  'Oficina Mecânica',
  'Imobiliária',
  'Clínica de Estética',
  'Escritório Contábil',
];

type ProspectingViewMode = 'search' | 'daily_history' | 'territories';
type SortBy = 'score' | 'rating' | 'reviews';
type DiagnosticFilterValue = 'all' | SiteDiagnostic | 'weak_site';

function isCandidateEligible(c: ProspectingCandidate): boolean {
  const hasOpportunity = c.diagnostic !== 'possui_site' || Boolean(c.weakSite);
  return (
    hasOpportunity &&
    !c.alreadyQueued &&
    c.hasWhatsapp !== false &&
    c.businessStatus !== 'closed'
  );
}

function formatBrazilPhone(phone: string): string {
  const digits = phone.replace(/\D/g, '');
  if (digits.length === 13 && digits.startsWith('55')) {
    return `+55 (${digits.slice(2, 4)}) ${digits.slice(4, 9)}-${digits.slice(9)}`;
  }
  if (digits.length === 12 && digits.startsWith('55')) {
    return `+55 (${digits.slice(2, 4)}) ${digits.slice(4, 8)}-${digits.slice(8)}`;
  }
  return `+${digits}`;
}

function isWarningReason(reason: string): boolean {
  const lower = reason.toLowerCase();
  return (
    lower.includes('sem whatsapp') ||
    lower.includes('fechado') ||
    lower.includes('franquia') ||
    lower.includes('nota baixa') ||
    lower.includes('sem avaliações') ||
    lower.includes('já possui site')
  );
}

function isOpportunityIssueReason(reason: string): boolean {
  const lower = reason.toLowerCase();
  return (
    lower.includes('fora do ar') ||
    lower.includes('sem https') ||
    lower.includes('não adaptado') ||
    lower.includes('sem botão whatsapp')
  );
}

export function ProspectingPage() {
  const {
    leads,
    searchResults,
    isSearching,
    searchProgress,
    lastSearchSummary,
    territoryCoverage,
    prospectingRuns,
    searchHistory,
    clearSearchHistory,
    blacklist,
    dismissCandidate,
    restoreBlacklisted,
    runProspectingSearch,
    cancelProspectingSearch,
    sendCandidatesToQueue,
    openLeadInChat,
    setActiveTab,
  } = useGarimpo();

  const [viewMode, setViewMode] = useState<ProspectingViewMode>('search');
  const [city, setCity] = useState('São Paulo');
  const [niche, setNiche] = useState('Clínica Odontológica');
  const [targetService, setTargetService] = useState<
    'geral' | 'site' | 'agendamento_whatsapp' | 'triagem_ia' | 'automacao_sistema'
  >('geral');
  const [limit, setLimit] = useState<number>(15);
  const [onlyHot, setOnlyHot] = useState<boolean>(false);
  const [auditWebsites, setAuditWebsites] = useState<boolean>(true);
  const [skipAlreadyContacted, setSkipAlreadyContacted] = useState<boolean>(true);
  const [verifyWhatsapp, setVerifyWhatsapp] = useState<boolean>(false);
  const [prioritizeOwnerDirect, setPrioritizeOwnerDirect] = useState<boolean>(true);
  const [showAdvancedOptions, setShowAdvancedOptions] = useState<boolean>(false);
  const [showMoreFilters, setShowMoreFilters] = useState<boolean>(false);

  const todayCount = useMemo(() => {
    const todayKey = getTodayLocalDateKey();
    const leadsToday = leads.filter((l) => toLocalDateKey(l.createdAt) === todayKey).length;
    const dismissedToday = blacklist.filter(
      (b) => toLocalDateKey(b.createdAt) === todayKey
    ).length;
    return leadsToday + dismissedToday;
  }, [leads, blacklist]);

  const activeOptionsSummary = useMemo(() => {
    const labels: string[] = [];
    if (prioritizeOwnerDirect) labels.push('Dono direto');
    if (skipAlreadyContacted) labels.push('Só inéditos');
    if (auditWebsites) labels.push('Auditar sites');
    if (onlyHot) labels.push('Só quentes');
    if (verifyWhatsapp) labels.push('WA em lote');
    else labels.push('Anti-ban 1-a-1');
    return labels;
  }, [prioritizeOwnerDirect, skipAlreadyContacted, auditWebsites, onlyHot, verifyWhatsapp]);

  const matchingTerritory = useMemo(() => {
    const cNorm = normalizeTerritoryText(city, true);
    const nNorm = normalizeTerritoryText(niche);
    if (!cNorm || !nNorm) return null;
    return (
      territoryCoverage.territories.find(
        (t) => t.cityNorm === cNorm && t.nicheNorm === nNorm
      ) ?? null
    );
  }, [city, niche, territoryCoverage.territories]);

  const [temperatureFilter, setTemperatureFilter] = useState<'all' | LeadTemperature>('all');
  const [diagnosticFilter, setDiagnosticFilter] = useState<DiagnosticFilterValue>('all');
  const [hideQueued, setHideQueued] = useState<boolean>(false);
  const [onlyWhatsapp, setOnlyWhatsapp] = useState<boolean>(false);
  const [sortBy, setSortBy] = useState<SortBy>('score');
  const [blacklistModalOpen, setBlacklistModalOpen] = useState<boolean>(false);

  const getDefaultSelection = (results: ProspectingCandidate[]) => {
    const hotEligible = results
      .filter((r) => isCandidateEligible(r) && r.temperature === 'quente')
      .map((r) => r.id);
    if (hotEligible.length > 0) return hotEligible;
    return results.filter(isCandidateEligible).map((r) => r.id);
  };

  const [selectedIds, setSelectedIds] = useState<string[]>(() =>
    getDefaultSelection(searchResults)
  );

  useEffect(() => {
    setSelectedIds(getDefaultSelection(searchResults));
  }, [searchResults]);

  const filteredResults = useMemo(() => {
    const filtered = searchResults.filter((r) => {
      if (temperatureFilter !== 'all' && r.temperature !== temperatureFilter) {
        return false;
      }
      if (diagnosticFilter === 'weak_site') {
        if (!r.weakSite) return false;
      } else if (diagnosticFilter !== 'all' && r.diagnostic !== diagnosticFilter) {
        return false;
      }
      if (hideQueued && r.alreadyQueued) return false;
      if (onlyWhatsapp && r.hasWhatsapp === false) return false;
      return true;
    });

    return [...filtered].sort((a, b) => {
      if (sortBy === 'rating') {
        return (b.rating ?? -1) - (a.rating ?? -1) || b.reviewsCount - a.reviewsCount;
      }
      if (sortBy === 'reviews') {
        return b.reviewsCount - a.reviewsCount || b.leadScore - a.leadScore;
      }
      return b.leadScore - a.leadScore || b.reviewsCount - a.reviewsCount;
    });
  }, [searchResults, temperatureFilter, diagnosticFilter, hideQueued, onlyWhatsapp, sortBy]);

  const counts = useMemo(
    () => ({
      all: searchResults.length,
      quente: searchResults.filter((r) => r.temperature === 'quente').length,
      morno: searchResults.filter((r) => r.temperature === 'morno').length,
      frio: searchResults.filter((r) => r.temperature === 'frio').length,
      sem_site: searchResults.filter((r) => r.diagnostic === 'sem_site').length,
      so_instagram: searchResults.filter((r) => r.diagnostic === 'so_instagram').length,
      weak_site: searchResults.filter((r) => r.weakSite).length,
      possui_site: searchResults.filter((r) => r.diagnostic === 'possui_site' && !r.weakSite)
        .length,
      hotEligible: searchResults.filter(
        (r) => isCandidateEligible(r) && r.temperature === 'quente'
      ).length,
      allEligible: searchResults.filter(isCandidateEligible).length,
    }),
    [searchResults]
  );

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const selectOnlyHot = () => {
    const hot = filteredResults
      .filter((r) => isCandidateEligible(r) && r.temperature === 'quente')
      .map((r) => r.id);
    setSelectedIds(hot);
  };

  const selectAllEligible = () => {
    const eligible = filteredResults.filter(isCandidateEligible).map((r) => r.id);
    setSelectedIds(eligible);
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setViewMode('search');
    runProspectingSearch(city, niche, limit, {
      onlyHot,
      auditWebsites,
      skipAlreadyContacted,
      verifyWhatsapp,
      prioritizeOwnerDirect,
    });
  };

  const handleSearchNewInTerritory = (item: TerritoryCoverageItem) => {
    setCity(item.city);
    setNiche(item.niche);
    setSkipAlreadyContacted(true);
    setViewMode('search');
    runProspectingSearch(item.city, item.niche, limit, {
      onlyHot,
      auditWebsites,
      skipAlreadyContacted: true,
      verifyWhatsapp,
      prioritizeOwnerDirect,
    });
  };

  const handleSearchAgainFromHistory = (
    targetCity: string,
    targetNiche: string,
    targetLimit: number
  ) => {
    setCity(targetCity);
    setNiche(targetNiche);
    setLimit(targetLimit);
    setSkipAlreadyContacted(true);
    setViewMode('search');
    runProspectingSearch(targetCity, targetNiche, targetLimit, {
      onlyHot,
      auditWebsites,
      skipAlreadyContacted: true,
      verifyWhatsapp,
      prioritizeOwnerDirect,
    });
  };

  const handleReplaySearch = (item: {
    city: string;
    niche: string;
    limit: number;
    onlyHot: boolean;
  }) => {
    setCity(item.city);
    setNiche(item.niche);
    setLimit(item.limit);
    setOnlyHot(item.onlyHot);
    setViewMode('search');
    runProspectingSearch(item.city, item.niche, item.limit, {
      onlyHot: item.onlyHot,
      auditWebsites,
      skipAlreadyContacted,
      verifyWhatsapp,
    });
  };

  const handleBatchSend = () => {
    if (selectedIds.length === 0) return;
    sendCandidatesToQueue(selectedIds, targetService);
    setSelectedIds([]);
  };

  return (
    <div className="space-y-5">
      {/* Compact Notion Header */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-4 border-b border-[#2B2B2B]">
        <div>
          <h2 className="text-[26px] font-semibold tracking-[-0.02em] text-[#EFEFEF] leading-tight">
            Prospecção
          </h2>
          <p className="text-[13.5px] text-[#9B9A97] mt-1">
            Garimpe negócios locais, acompanhe o histórico diário e controle territórios já cobertos.
          </p>
        </div>

        <div className="flex items-center gap-2 self-start sm:self-auto">
          <button
            type="button"
            onClick={() => setBlacklistModalOpen(true)}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[#9B9A97] hover:text-[#EFEFEF] px-3 py-1.5 rounded-md bg-[#202020] border border-[#2F2F2F] hover:border-[#3F3F3F] transition-colors cursor-pointer"
          >
            <Ban className="w-3.5 h-3.5 text-[#7F7E7A]" />
            Descartados ({blacklist.length})
          </button>

          <button
            type="button"
            onClick={() => setActiveTab('kanban')}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[#9B9A97] hover:text-[#EFEFEF] px-3 py-1.5 rounded-md bg-[#202020] border border-[#2F2F2F] hover:border-[#3F3F3F] transition-colors cursor-pointer"
          >
            Ver Kanban <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Notion View Switcher: 3 Clear Sections */}
      <div className="flex flex-wrap items-center gap-1.5 border-b border-[#262626] pb-3">
        <button
          type="button"
          onClick={() => setViewMode('search')}
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors cursor-pointer ${
            viewMode === 'search'
              ? 'bg-white/[0.11] text-[#EFEFEF] border border-[#3E3E3E]'
              : 'bg-transparent text-[#9B9A97] border border-transparent hover:bg-white/[0.04] hover:text-[#EFEFEF]'
          }`}
        >
          <Search className="w-3.5 h-3.5" />
          Nova Busca
          {searchResults.length > 0 && (
            <span className="px-1.5 py-0.5 rounded bg-white/[0.08] font-mono text-[10.5px] text-[#DFDFDD]">
              {searchResults.length}
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={() => setViewMode('daily_history')}
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors cursor-pointer ${
            viewMode === 'daily_history'
              ? 'bg-white/[0.11] text-[#EFEFEF] border border-[#3E3E3E]'
              : 'bg-transparent text-[#9B9A97] border border-transparent hover:bg-white/[0.04] hover:text-[#EFEFEF]'
          }`}
        >
          <CalendarDays className="w-3.5 h-3.5 text-[#7BB5E8]" />
          Histórico do Dia
          <span className="px-1.5 py-0.5 rounded bg-white/[0.08] font-mono text-[10.5px] text-[#DFDFDD]">
            Hoje · {todayCount}
          </span>
        </button>

        <button
          type="button"
          onClick={() => setViewMode('territories')}
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors cursor-pointer ${
            viewMode === 'territories'
              ? 'bg-white/[0.11] text-[#EFEFEF] border border-[#3E3E3E]'
              : 'bg-transparent text-[#9B9A97] border border-transparent hover:bg-white/[0.04] hover:text-[#EFEFEF]'
          }`}
        >
          <Map className="w-3.5 h-3.5 text-[#7CC49A]" />
          Mapa de Territórios
          <span className="px-1.5 py-0.5 rounded bg-white/[0.08] font-mono text-[10.5px] text-[#DFDFDD]">
            {territoryCoverage.totalTerritories}
          </span>
        </button>
      </div>

      {viewMode === 'daily_history' ? (
        <DailyProspectingHistoryPanel
          leads={leads}
          runs={prospectingRuns}
          blacklist={blacklist}
          onOpenChat={openLeadInChat}
          onRestoreBlacklisted={restoreBlacklisted}
          onSearchAgain={handleSearchAgainFromHistory}
        />
      ) : viewMode === 'territories' ? (
        <TerritoryCoveragePanel
          coverage={territoryCoverage}
          onSearchNewInTerritory={handleSearchNewInTerritory}
          onOpenKanban={() => setActiveTab('kanban')}
        />
      ) : (
        <>
          {/* Clean Compact Search Bar */}
          <form
            onSubmit={handleSubmit}
            className="rounded-lg bg-[#202020] border border-[#2C2C2C] p-4 space-y-3"
          >
            {isSearching && searchProgress && (
              <div className="rounded-md bg-[#191919] border border-[#2F2F2F] px-3.5 py-2.5 space-y-1.5">
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="inline-flex items-center gap-2 text-[#EFEFEF] font-medium min-w-0">
                    <Loader2 className="w-3.5 h-3.5 animate-spin text-[#F2A36B] shrink-0" />
                    <span className="truncate">
                      {searchProgress.message || 'Processando prospecção...'}
                    </span>
                  </span>
                  <div className="flex items-center gap-2.5 shrink-0">
                    <span className="font-mono text-[#9B9A97]">{searchProgress.progress}%</span>
                    <button
                      type="button"
                      onClick={cancelProspectingSearch}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-[#3B2322] hover:bg-[#4F2D2B] text-[#F19A96] font-medium text-[11px] transition-colors cursor-pointer"
                    >
                      <Square className="w-2.5 h-2.5 fill-current" />
                      Parar
                    </button>
                  </div>
                </div>
                <div className="h-1.5 w-full rounded-full bg-[#2B2B2B] overflow-hidden">
                  <div
                    className="h-full rounded-full bg-[#F2A36B] transition-all duration-300"
                    style={{ width: `${Math.max(6, Math.min(100, searchProgress.progress))}%` }}
                  />
                </div>
              </div>
            )}

            {/* Primary Search Row */}
            <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5">
              <div className="md:col-span-3 space-y-1">
                <label className="block text-[11.5px] text-[#9B9A97]">Cidade / Bairro</label>
                <div className="relative">
                  <MapPin className="w-3.5 h-3.5 text-[#6F6E69] absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={city}
                    onChange={(e) => setCity(e.target.value)}
                    placeholder="Ex: Vitória da Conquista"
                    className="w-full pl-8 pr-3 py-2 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13.5px] text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252]"
                  />
                </div>
              </div>

              <div className="md:col-span-3 space-y-1">
                <label className="block text-[11.5px] text-[#9B9A97]">Nicho de mercado</label>
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-[#6F6E69] absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={niche}
                    onChange={(e) => setNiche(e.target.value)}
                    placeholder="Ex: pet shop, oficina mecânica"
                    className="w-full pl-8 pr-3 py-2 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13.5px] text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252]"
                  />
                </div>
              </div>

              <div className="md:col-span-2 space-y-1">
                <label className="block text-[11.5px] text-[#9B9A97]">Serviço a ofertar</label>
                <select
                  value={targetService}
                  onChange={(e) =>
                    setTargetService(
                      e.target.value as
                        | 'geral'
                        | 'site'
                        | 'agendamento_whatsapp'
                        | 'triagem_ia'
                        | 'automacao_sistema'
                    )
                  }
                  aria-label="Serviço a ofertar"
                  className="w-full px-2.5 py-2 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13px] text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
                >
                  <option value="geral">Auto (conforme dor)</option>
                  <option value="site">Site / Página Google</option>
                  <option value="agendamento_whatsapp">Agendamento + Lembrete</option>
                  <option value="triagem_ia">Atendente / Triagem IA</option>
                  <option value="automacao_sistema">Automação / Sistema</option>
                </select>
              </div>

              <div className="md:col-span-2 space-y-1">
                <label className="block text-[11.5px] text-[#9B9A97]">Limite</label>
                <select
                  value={limit}
                  onChange={(e) => setLimit(Number(e.target.value))}
                  className="w-full px-3 py-2 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13.5px] text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
                >
                  <option value={8}>8 empresas</option>
                  <option value={15}>15 empresas</option>
                  <option value={25}>25 empresas</option>
                  <option value={40}>40 empresas</option>
                  <option value={60}>60 empresas</option>
                </select>
              </div>

              <div className="md:col-span-2 flex items-end">
                {isSearching ? (
                  <button
                    type="button"
                    onClick={cancelProspectingSearch}
                    className="w-full inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-md bg-[#3B2322] hover:bg-[#4F2D2B] border border-[#5B3432] text-[#F19A96] font-medium text-[13.5px] transition-colors cursor-pointer"
                  >
                    <Square className="w-3.5 h-3.5 fill-current" />
                    Parar busca
                  </button>
                ) : (
                  <button
                    type="submit"
                    className="w-full inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-md bg-[#EBEBEB] hover:bg-white text-[#191919] font-medium text-[13.5px] transition-colors cursor-pointer"
                  >
                    <Search className="w-3.5 h-3.5" />
                    Buscar leads
                  </button>
                )}
              </div>
            </div>

            {/* Slim Utility Bar: Quick Niches + Collapsible Advanced Options */}
            <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-2 pt-2 border-t border-[#2B2B2B]">
              <div className="flex flex-wrap items-center gap-1">
                <span className="text-[11px] text-[#6F6E69] mr-1">Atalhos:</span>
                {QUICK_NICHES.map((item) => (
                  <button
                    key={item}
                    type="button"
                    onClick={() => setNiche(item)}
                    className={`px-2 py-0.5 rounded text-xs transition-colors cursor-pointer ${
                      niche.toLowerCase() === item.toLowerCase()
                        ? 'bg-white/[0.1] text-[#EFEFEF]'
                        : 'text-[#8A8985] hover:text-[#DFDFDD] hover:bg-white/[0.04]'
                    }`}
                  >
                    {item}
                  </button>
                ))}
              </div>

              <button
                type="button"
                onClick={() => setShowAdvancedOptions((v) => !v)}
                className="inline-flex items-center gap-1.5 text-[11.5px] text-[#9B9A97] hover:text-[#EFEFEF] px-2.5 py-1 rounded bg-[#191919] border border-[#2E2E2E] transition-colors self-start lg:self-auto cursor-pointer"
                title={activeOptionsSummary.join(' · ')}
              >
                <SlidersHorizontal className="w-3 h-3" />
                <span>Ajustes avançados</span>
                {showAdvancedOptions ? (
                  <ChevronUp className="w-3 h-3" />
                ) : (
                  <ChevronDown className="w-3 h-3" />
                )}
              </button>
            </div>

            {/* Collapsible Search Strategy Options */}
            {showAdvancedOptions && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 rounded-md bg-[#191919] border border-[#2C2C2C] p-3">
                <label className="inline-flex items-center gap-2 text-xs text-[#DFDFDD] cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={prioritizeOwnerDirect}
                    onChange={(e) => setPrioritizeOwnerDirect(e.target.checked)}
                    className="w-3.5 h-3.5 rounded accent-[#7CC49A] cursor-pointer"
                  />
                  <ShieldCheck className="w-3.5 h-3.5 text-[#7CC49A] shrink-0" />
                  <span>Priorizar Dono Direto (evitar recepção/URA e grandes redes)</span>
                </label>

                <label className="inline-flex items-center gap-2 text-xs text-[#DFDFDD] cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={skipAlreadyContacted}
                    onChange={(e) => setSkipAlreadyContacted(e.target.checked)}
                    className="w-3.5 h-3.5 rounded accent-[#7CC49A] cursor-pointer"
                  />
                  <ShieldCheck className="w-3.5 h-3.5 text-[#7CC49A] shrink-0" />
                  <span>Pular locais já prospectados/abordados</span>
                </label>

                <label className="inline-flex items-center gap-2 text-xs text-[#DFDFDD] cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={onlyHot}
                    onChange={(e) => setOnlyHot(e.target.checked)}
                    className="w-3.5 h-3.5 rounded accent-[#F2A36B] cursor-pointer"
                  />
                  <Flame className="w-3.5 h-3.5 text-[#F2A36B] shrink-0" />
                  <span>Completar só com leads quentes</span>
                </label>

                <label className="inline-flex items-center gap-2 text-xs text-[#DFDFDD] cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={auditWebsites}
                    onChange={(e) => setAuditWebsites(e.target.checked)}
                    className="w-3.5 h-3.5 rounded accent-[#EBEBEB] cursor-pointer"
                  />
                  <Globe className="w-3.5 h-3.5 text-[#7BB5E8] shrink-0" />
                  <span>Auditar sites fracos (fora do ar / sem HTTPS)</span>
                </label>

                <label
                  className="inline-flex items-center gap-2 text-xs text-[#9B9A97] cursor-pointer select-none"
                  title="Anti-ban: desmarcado por padrão para evitar rajadas de consulta na Evolution API. Cada número é validado 1 a 1 segundos antes do envio."
                >
                  <input
                    type="checkbox"
                    checked={verifyWhatsapp}
                    onChange={(e) => setVerifyWhatsapp(e.target.checked)}
                    className="w-3.5 h-3.5 rounded accent-[#DFAB01] cursor-pointer"
                  />
                  <MessageCircle className="w-3.5 h-3.5 text-[#9B9A97] shrink-0" />
                  <span>Validar WhatsApp em lote na busca (maior risco)</span>
                </label>
              </div>
            )}

            {/* Compact Territory Notice */}
            {matchingTerritory && (
              <div
                className={`rounded-md px-3 py-2 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs border ${
                  matchingTerritory.status === 'saturado'
                    ? 'bg-[#292014] border-[#4A381D] text-[#E9B96E]'
                    : 'bg-[#1A2621] border-[#2C4539] text-[#9ED4B4]'
                }`}
              >
                <div className="flex items-start sm:items-center gap-2">
                  <Map className="w-3.5 h-3.5 shrink-0 mt-0.5 sm:mt-0" />
                  <span>
                    Já prospectado: <strong>{matchingTerritory.niche}</strong> em{' '}
                    <strong>{matchingTerritory.city}</strong> ({matchingTerritory.totalLeads} no
                    funil, {matchingTerritory.dispatchedTotal} abordados).{' '}
                    {matchingTerritory.status === 'saturado'
                      ? 'Última busca esgotou inéditos — tente outro bairro ou cidade.'
                      : skipAlreadyContacted
                        ? 'Buscando apenas empresas inéditas.'
                        : 'Ative "Pular locais já prospectados" para evitar repetidos.'}
                  </span>
                </div>
                <div className="flex items-center gap-3 shrink-0">
                  <button
                    type="button"
                    onClick={() => setViewMode('daily_history')}
                    className="text-[11px] font-medium underline underline-offset-2 cursor-pointer hover:text-white"
                  >
                    Histórico do dia
                  </button>
                  <button
                    type="button"
                    onClick={() => setViewMode('territories')}
                    className="text-[11px] font-medium underline underline-offset-2 cursor-pointer hover:text-white"
                  >
                    Ver mapa
                  </button>
                </div>
              </div>
            )}

            {/* Post-Search Summary Banner */}
            {!isSearching &&
              lastSearchSummary &&
              (lastSearchSummary.skippedAlreadyContacted > 0 || lastSearchSummary.exhausted) && (
                <div className="rounded-md bg-[#1B1D22] border border-[#2F3542] px-3 py-2 text-xs text-[#C7D2E5] flex flex-wrap items-center justify-between gap-2">
                  <span>
                    {lastSearchSummary.newFound === 0 ? (
                      <>
                        <strong>Nenhum local inédito restante</strong> para{' '}
                        <strong>{lastSearchSummary.niche}</strong> em{' '}
                        <strong>{lastSearchSummary.city}</strong> (
                        {lastSearchSummary.skippedAlreadyContacted} já conhecidos pulados). Tente um{' '}
                        <strong>bairro específico</strong> ou <strong>cidade vizinha</strong>.
                      </>
                    ) : (
                      <>
                        <strong>{lastSearchSummary.newFound} empresas inéditas</strong> em{' '}
                        <strong>{lastSearchSummary.city}</strong> —{' '}
                        <strong>{lastSearchSummary.skippedAlreadyContacted}</strong> já
                        prospectadas foram puladas automaticamente.
                      </>
                    )}
                  </span>
                </div>
              )}

            {/* Slim Recent Searches Strip */}
            {searchHistory.length > 0 && (
              <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[#2B2B2B]">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="inline-flex items-center gap-1 text-[11px] text-[#6F6E69] mr-0.5">
                    <History className="w-3 h-3" /> Recentes:
                  </span>
                  {searchHistory.slice(0, 4).map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      disabled={isSearching}
                      onClick={() => handleReplaySearch(item)}
                      className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-[#191919] hover:bg-[#2A2A2A] border border-[#2C2C2C] text-[11.5px] text-[#B4B4B2] hover:text-[#EFEFEF] transition-colors cursor-pointer disabled:opacity-50"
                      title="Clique para repetir esta busca"
                    >
                      <span>
                        {item.niche} · {item.city}
                      </span>
                      <span className="text-[10.5px] font-mono text-[#F2A36B]">
                        {item.hotFound}🔥
                      </span>
                    </button>
                  ))}
                </div>

                <div className="flex items-center gap-3">
                  <button
                    type="button"
                    onClick={() => setViewMode('daily_history')}
                    className="text-[11px] text-[#7BB5E8] hover:text-[#A3CCF2] transition-colors cursor-pointer"
                  >
                    Ver histórico completo do dia →
                  </button>
                  <button
                    type="button"
                    onClick={clearSearchHistory}
                    className="text-[11px] text-[#6F6E69] hover:text-[#B4B4B2] transition-colors cursor-pointer"
                  >
                    Limpar
                  </button>
                </div>
              </div>
            )}
          </form>

          {/* Unified Notion Database Container: Integrated Toolbar + Results Table */}
          <div className="rounded-lg border border-[#2B2B2B] bg-[#191919] overflow-hidden">
            {/* Integrated Primary Toolbar */}
            <div className="px-4 py-3 bg-[#202020] border-b border-[#2B2B2B] space-y-2.5">
              <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-2.5">
                <div className="flex flex-wrap items-center gap-1">
                  <FilterTab
                    active={temperatureFilter === 'all'}
                    onClick={() => setTemperatureFilter('all')}
                    label="Todos"
                    count={counts.all}
                  />
                  <FilterTab
                    active={temperatureFilter === 'quente'}
                    onClick={() => setTemperatureFilter('quente')}
                    label="Quentes"
                    count={counts.quente}
                    dot="bg-[#F2A36B]"
                  />
                  <FilterTab
                    active={temperatureFilter === 'morno'}
                    onClick={() => setTemperatureFilter('morno')}
                    label="Mornos"
                    count={counts.morno}
                    dot="bg-[#E9B96E]"
                  />
                  <FilterTab
                    active={temperatureFilter === 'frio'}
                    onClick={() => setTemperatureFilter('frio')}
                    label="Frios"
                    count={counts.frio}
                    dot="bg-[#7BB5E8]"
                  />
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    onClick={selectOnlyHot}
                    disabled={counts.hotEligible === 0}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md bg-[#191919] hover:bg-[#2A2A2A] disabled:opacity-40 border border-[#2F2F2F] text-xs text-[#F2A36B] transition-colors cursor-pointer"
                  >
                    <Flame className="w-3.5 h-3.5" />
                    Só quentes ({counts.hotEligible})
                  </button>

                  <button
                    type="button"
                    onClick={selectAllEligible}
                    disabled={counts.allEligible === 0}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md bg-[#191919] hover:bg-[#2A2A2A] disabled:opacity-40 border border-[#2F2F2F] text-xs text-[#DFDFDD] transition-colors cursor-pointer"
                  >
                    <CheckSquare className="w-3.5 h-3.5 text-[#7CC49A]" />
                    Elegíveis ({counts.allEligible})
                  </button>

                  {selectedIds.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setSelectedIds([])}
                      className="px-2 py-1.5 rounded-md text-xs text-[#8A8985] hover:text-[#EFEFEF] hover:bg-white/[0.04] transition-colors cursor-pointer"
                    >
                      Limpar
                    </button>
                  )}

                  <button
                    type="button"
                    onClick={() => setShowMoreFilters((v) => !v)}
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md border text-xs transition-colors cursor-pointer ${
                      showMoreFilters ||
                      diagnosticFilter !== 'all' ||
                      hideQueued ||
                      onlyWhatsapp ||
                      sortBy !== 'score'
                        ? 'bg-white/[0.08] text-[#EFEFEF] border-[#444444]'
                        : 'bg-[#191919] hover:bg-[#2A2A2A] border-[#2F2F2F] text-[#9B9A97]'
                    }`}
                  >
                    <SlidersHorizontal className="w-3.5 h-3.5" />
                    Filtros
                    {showMoreFilters ? (
                      <ChevronUp className="w-3 h-3" />
                    ) : (
                      <ChevronDown className="w-3 h-3" />
                    )}
                  </button>

                  <button
                    type="button"
                    onClick={handleBatchSend}
                    disabled={selectedIds.length === 0}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-[#EBEBEB] hover:bg-white disabled:bg-[#262626] disabled:text-[#6F6E69] text-[#191919] font-medium text-xs transition-colors cursor-pointer"
                  >
                    <Send className="w-3.5 h-3.5" />
                    Enviar para fila ({selectedIds.length})
                  </button>
                </div>
              </div>

              {/* Collapsible Sub-filters + Sort */}
              {showMoreFilters && (
              <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-2 pt-2 border-t border-[#2A2A2A] text-xs">
                <div className="flex flex-wrap items-center gap-1">
                  <FilterTab
                    active={diagnosticFilter === 'all'}
                    onClick={() => setDiagnosticFilter('all')}
                    label="Todos diagnósticos"
                    count={counts.all}
                    subtle
                  />
                  <FilterTab
                    active={diagnosticFilter === 'sem_site'}
                    onClick={() => setDiagnosticFilter('sem_site')}
                    label="Sem site"
                    count={counts.sem_site}
                    dot="bg-[#E16F64]"
                    subtle
                  />
                  <FilterTab
                    active={diagnosticFilter === 'so_instagram'}
                    onClick={() => setDiagnosticFilter('so_instagram')}
                    label="Instagram / Gratuito"
                    count={counts.so_instagram}
                    dot="bg-[#DFAB01]"
                    subtle
                  />
                  {counts.weak_site > 0 && (
                    <FilterTab
                      active={diagnosticFilter === 'weak_site'}
                      onClick={() => setDiagnosticFilter('weak_site')}
                      label="Site fraco"
                      count={counts.weak_site}
                      dot="bg-[#F2A36B]"
                      subtle
                    />
                  )}
                  <FilterTab
                    active={diagnosticFilter === 'possui_site'}
                    onClick={() => setDiagnosticFilter('possui_site')}
                    label="Possui site"
                    count={counts.possui_site}
                    dot="bg-[#4DAB9A]"
                    subtle
                  />
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setHideQueued((v) => !v)}
                    className={`px-2 py-1 rounded text-[11.5px] border transition-colors cursor-pointer ${
                      hideQueued
                        ? 'bg-white/[0.09] text-[#EFEFEF] border-[#444444]'
                        : 'bg-[#191919] text-[#8A8985] border-[#2C2C2C] hover:text-[#DFDFDD]'
                    }`}
                  >
                    Ocultar já na fila
                  </button>

                  <button
                    type="button"
                    onClick={() => setOnlyWhatsapp((v) => !v)}
                    className={`px-2 py-1 rounded text-[11.5px] border transition-colors cursor-pointer ${
                      onlyWhatsapp
                        ? 'bg-[#1F3329] text-[#7CC49A] border-[#2E4D3E]'
                        : 'bg-[#191919] text-[#8A8985] border-[#2C2C2C] hover:text-[#DFDFDD]'
                    }`}
                  >
                    Só WhatsApp ativo
                  </button>

                  <div className="inline-flex items-center gap-1.5 text-[11.5px] text-[#7F7E7A]">
                    <ArrowUpDown className="w-3 h-3" />
                    <select
                      value={sortBy}
                      onChange={(e) => setSortBy(e.target.value as SortBy)}
                      aria-label="Ordenar resultados"
                      className="bg-[#191919] border border-[#2C2C2C] rounded px-2 py-1 text-[11.5px] text-[#DFDFDD] focus:outline-none focus:border-[#525252]"
                    >
                      <option value="score">Ordenar: Score</option>
                      <option value="rating">Ordenar: Nota</option>
                      <option value="reviews">Ordenar: Avaliações</option>
                    </select>
                  </div>
                </div>
              </div>
              )}
            </div>

            {/* Results Table */}
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-[#2B2B2B] bg-[#1C1C1C] text-[11.5px] font-medium text-[#8A8985]">
                    <th className="py-2.5 pl-4 pr-2 w-10" />
                    <th className="py-2.5 px-3 w-32">Score</th>
                    <th className="py-2.5 px-3">Empresa & sinais</th>
                    <th className="py-2.5 px-3">Presença digital</th>
                    <th className="py-2.5 px-3">Contato & Maps</th>
                    <th className="py-2.5 px-4 text-right">Status / Ações</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#262626] text-[13.5px]">
                  {filteredResults.map((candidate) => {
                    const eligible = isCandidateEligible(candidate);
                    const isIgnored = candidate.diagnostic === 'possui_site' && !candidate.weakSite;
                    const isClosed = candidate.businessStatus === 'closed';
                    const noWhatsapp = candidate.hasWhatsapp === false;
                    const isChecked = selectedIds.includes(candidate.id);
                    const mapsHref =
                      candidate.mapsUrl ||
                      `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(
                        `${candidate.companyName} ${candidate.city}`
                      )}`;

                    return (
                      <tr
                        key={candidate.id}
                        className={`group transition-colors ${
                          !eligible && !candidate.alreadyQueued
                            ? 'opacity-55 hover:bg-white/[0.02]'
                            : isChecked
                              ? 'bg-white/[0.04] hover:bg-white/[0.055]'
                              : 'hover:bg-white/[0.03]'
                        }`}
                      >
                        <td className="py-3 pl-4 pr-2 align-top">
                          <input
                            type="checkbox"
                            checked={isChecked}
                            disabled={!eligible}
                            onChange={() => toggleSelect(candidate.id)}
                            className="mt-1 w-3.5 h-3.5 rounded border-[#444444] bg-[#191919] accent-[#EBEBEB] cursor-pointer disabled:cursor-not-allowed"
                            aria-label={`Selecionar ${candidate.companyName}`}
                          />
                        </td>

                        <td className="py-3 px-3 align-top">
                          <TemperatureScoreBadge
                            score={candidate.leadScore}
                            temperature={candidate.temperature}
                          />
                        </td>

                        <td className="py-3 px-3 align-top">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="font-medium text-[#EFEFEF] leading-snug">
                              {candidate.companyName}
                            </span>
                            {candidate.likelyOwnerDirect && (
                              <span className="px-1.5 py-0.5 rounded text-[10.5px] font-medium bg-[#1F3329] text-[#7CC49A] border border-[#2E523F]">
                                Dono direto
                              </span>
                            )}
                            {candidate.gatekeeperRisk === 'alto' && (
                              <span className="px-1.5 py-0.5 rounded text-[10.5px] font-medium bg-[#392E1E] text-[#E9B96E] border border-[#524024]">
                                Recepção/URA
                              </span>
                            )}
                            <a
                              href={mapsHref}
                              target="_blank"
                              rel="noreferrer"
                              title="Abrir perfil no Google Maps"
                              className="inline-flex items-center gap-0.5 text-[11px] text-[#7F7E7A] hover:text-[#EFEFEF] transition-colors shrink-0"
                            >
                              <MapPin className="w-3 h-3" />
                              <span>Maps</span>
                              <ExternalLink className="w-2.5 h-2.5" />
                            </a>
                          </div>
                          <div className="text-xs text-[#8A8985] mt-0.5">
                            {candidate.niche}
                            {candidate.neighborhood
                              ? ` · ${candidate.neighborhood}, ${candidate.city}`
                              : ` · ${candidate.city}`}
                          </div>
                          {candidate.scoreReasons.length > 0 && (
                            <div className="flex flex-wrap gap-1 mt-2">
                              {candidate.scoreReasons.map((reason) => {
                                const warning = isWarningReason(reason);
                                const issue = isOpportunityIssueReason(reason);
                                return (
                                  <span
                                    key={reason}
                                    className={`inline-flex items-center px-1.5 py-0.5 rounded text-[11px] ${
                                      issue
                                        ? 'bg-[#3D281D] text-[#F2A36B]'
                                        : warning
                                          ? 'bg-[#3B2322]/80 text-[#F19A96]'
                                          : 'bg-[#262626] text-[#B4B4B2]'
                                    }`}
                                  >
                                    {reason}
                                  </span>
                                );
                              })}
                            </div>
                          )}
                        </td>

                        <td className="py-3 px-3 align-top">
                          <div className="flex flex-col items-start gap-1.5">
                            <DiagnosticBadge
                              diagnostic={candidate.diagnostic}
                              isFreeSite={candidate.isFreeSite}
                              weakSite={candidate.weakSite}
                              compact
                            />
                            {candidate.instagramHandle && (
                              <span className="text-[11.5px] font-mono text-[#9B9A97]">
                                {candidate.instagramHandle}
                              </span>
                            )}
                            {candidate.websiteUrl && (
                              <a
                                href={candidate.websiteUrl}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1 text-[11.5px] font-mono text-[#8A8985] hover:text-[#EFEFEF] max-w-[190px] truncate transition-colors"
                                title={candidate.websiteUrl}
                              >
                                <span className="truncate">
                                  {candidate.websiteUrl.replace(/^https?:\/\//, '')}
                                </span>
                                <ExternalLink className="w-3 h-3 shrink-0" />
                              </a>
                            )}
                          </div>
                        </td>

                        <td className="py-3 px-3 align-top">
                          <div className="flex items-center gap-1.5">
                            <span className="font-mono text-xs text-[#DFDFDD]">
                              {formatBrazilPhone(candidate.phone)}
                            </span>
                            {!noWhatsapp && (
                              <a
                                href={`https://wa.me/${candidate.phone}`}
                                target="_blank"
                                rel="noreferrer"
                                title="Abrir conversa direta no WhatsApp"
                                className="text-[#7F7E7A] hover:text-[#7CC49A] transition-colors"
                              >
                                <MessageCircle className="w-3.5 h-3.5" />
                              </a>
                            )}
                          </div>
                          <div className="flex flex-wrap items-center gap-2 mt-1">
                            {noWhatsapp ? (
                              <span className="inline-flex items-center gap-1 text-[11px] text-[#F19A96]">
                                <MessageCircleOff className="w-3 h-3" />
                                Sem WhatsApp
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1 text-[11px] text-[#7CC49A]">
                                <CheckCircle2 className="w-3 h-3" />
                                WhatsApp
                              </span>
                            )}
                            {candidate.isMobilePhone && (
                              <span className="inline-flex items-center gap-0.5 text-[11px] text-[#7F7E7A]">
                                <Smartphone className="w-3 h-3" />
                                Celular
                              </span>
                            )}
                          </div>
                          <div className="inline-flex items-center gap-1 text-xs text-[#E9B96E] mt-1">
                            {candidate.rating !== null ? (
                              <>
                                <Star className="w-3 h-3 fill-[#E9B96E] text-[#E9B96E]" />
                                <span>{candidate.rating.toFixed(1)}</span>
                                <span className="text-[#7F7E7A]">({candidate.reviewsCount})</span>
                              </>
                            ) : (
                              <span className="text-[#6F6E69] text-[11px]">Sem avaliações</span>
                            )}
                          </div>
                        </td>

                        <td className="py-3 px-4 text-right align-top">
                          <div className="inline-flex items-center justify-end gap-1.5">
                            {candidate.alreadyQueued ? (
                              <span className="inline-flex items-center px-2 py-1 rounded text-[11px] font-medium bg-[#1E2D3D] text-[#7BB5E8]">
                                Já na fila
                              </span>
                            ) : isClosed ? (
                              <span className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium bg-[#3B2322] text-[#F19A96]">
                                <AlertTriangle className="w-3 h-3" />
                                Fechado
                              </span>
                            ) : noWhatsapp ? (
                              <span className="inline-flex items-center px-2 py-1 rounded text-[11px] font-medium bg-[#3B2322] text-[#F19A96]">
                                Sem WhatsApp
                              </span>
                            ) : isIgnored ? (
                              <span className="inline-flex items-center px-2 py-1 rounded text-[11px] font-medium bg-[#262626] text-[#8A8985]">
                                Tem site
                              </span>
                            ) : candidate.temperature === 'quente' ? (
                              <span className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium bg-[#3D281D] text-[#F2A36B]">
                                <Flame className="w-3 h-3" />
                                Quente
                              </span>
                            ) : (
                              <span className="inline-flex items-center px-2 py-1 rounded text-[11px] font-medium bg-[#1F3329] text-[#7CC49A]">
                                Elegível
                              </span>
                            )}

                            <button
                              type="button"
                              onClick={() => void dismissCandidate(candidate)}
                              title="Descartar empresa (não mostrar nas próximas buscas)"
                              className="p-1 rounded text-[#6F6E69] hover:text-[#F19A96] hover:bg-[#3B2322]/50 transition-colors cursor-pointer"
                              aria-label={`Descartar ${candidate.companyName}`}
                            >
                              <Ban className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}

                  {filteredResults.length === 0 && (
                    <tr>
                      <td colSpan={6} className="py-12 text-center text-[13px] text-[#7F7E7A]">
                        {searchResults.length === 0
                          ? 'Informe Cidade/Bairro e Nicho acima e clique em "Buscar leads" para começar.'
                          : 'Nenhuma empresa encontrada com os filtros selecionados.'}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      <BlacklistModal
        open={blacklistModalOpen}
        blacklist={blacklist}
        formatPhone={formatBrazilPhone}
        onClose={() => setBlacklistModalOpen(false)}
        onRestore={restoreBlacklisted}
      />

      {viewMode === 'search' && selectedIds.length > 0 && (
        <div className="sticky bottom-4 z-20 mx-auto max-w-xl rounded-lg bg-[#252525]/95 backdrop-blur border border-[#3E3E3E] shadow-2xl shadow-black/60 px-4 py-2.5 flex items-center justify-between gap-3">
          <div className="text-xs text-[#EFEFEF] font-medium">
            <span className="font-mono text-[#7CC49A]">{selectedIds.length}</span>{' '}
            {selectedIds.length === 1 ? 'lead selecionado' : 'leads selecionados'}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setSelectedIds([])}
              className="px-2.5 py-1.5 rounded-md text-xs text-[#9B9A97] hover:text-[#EFEFEF] hover:bg-white/[0.06] transition-colors cursor-pointer"
            >
              Limpar
            </button>
            <button
              type="button"
              onClick={handleBatchSend}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-[#EBEBEB] hover:bg-white text-[#191919] font-medium text-xs transition-colors cursor-pointer"
            >
              <Send className="w-3.5 h-3.5" />
              Enviar para fila
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
