import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  CheckSquare,
  ExternalLink,
  Filter,
  Flame,
  Loader2,
  MapPin,
  MessageCircleOff,
  Search,
  Send,
  Smartphone,
  Snowflake,
  Sparkles,
  Star,
  ThermometerSun,
} from 'lucide-react';
import { DiagnosticBadge } from '../components/DiagnosticBadge';
import { useGarimpo } from '../context/GarimpoContext';
import type {
  LeadTemperature,
  ProspectingCandidate,
  SiteDiagnostic,
} from '../types/garimpo';

const QUICK_NICHES = [
  'Clínica Odontológica',
  'Oficina Mecânica',
  'Imobiliária',
  'Clínica de Estética',
  'Escritório Contábil',
];

function isCandidateEligible(c: ProspectingCandidate): boolean {
  return (
    c.diagnostic !== 'possui_site' &&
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

export function ProspectingPage() {
  const {
    searchResults,
    isSearching,
    runProspectingSearch,
    sendCandidatesToQueue,
    setActiveTab,
  } = useGarimpo();

  const [city, setCity] = useState('São Paulo');
  const [niche, setNiche] = useState('Clínica Odontológica');
  const [limit, setLimit] = useState<number>(15);
  const [temperatureFilter, setTemperatureFilter] = useState<'all' | LeadTemperature>('all');
  const [diagnosticFilter, setDiagnosticFilter] = useState<'all' | SiteDiagnostic>('all');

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

  // Sync default selection whenever new searchResults arrive (prioritizing hot leads)
  useEffect(() => {
    setSelectedIds(getDefaultSelection(searchResults));
  }, [searchResults]);

  const filteredResults = useMemo(() => {
    return searchResults.filter((r) => {
      if (temperatureFilter !== 'all' && r.temperature !== temperatureFilter) {
        return false;
      }
      if (diagnosticFilter !== 'all' && r.diagnostic !== diagnosticFilter) {
        return false;
      }
      return true;
    });
  }, [searchResults, temperatureFilter, diagnosticFilter]);

  const counts = useMemo(
    () => ({
      all: searchResults.length,
      quente: searchResults.filter((r) => r.temperature === 'quente').length,
      morno: searchResults.filter((r) => r.temperature === 'morno').length,
      frio: searchResults.filter((r) => r.temperature === 'frio').length,
      sem_site: searchResults.filter((r) => r.diagnostic === 'sem_site').length,
      so_instagram: searchResults.filter((r) => r.diagnostic === 'so_instagram').length,
      possui_site: searchResults.filter((r) => r.diagnostic === 'possui_site').length,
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
    runProspectingSearch(city, niche, limit);
  };

  const handleBatchSend = () => {
    if (selectedIds.length === 0) return;
    sendCandidatesToQueue(selectedIds);
    setSelectedIds([]);
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight text-white">
            Nova Prospecção (Captação & Ranking de Leads Quentes)
          </h2>
          <p className="text-sm text-slate-400 mt-1">
            Extraia negócios locais e ranqueie automaticamente do mais quente ao mais frio com base em ausência de site próprio, reputação no Google Maps e WhatsApp ativo.
          </p>
        </div>

        <button
          type="button"
          onClick={() => setActiveTab('kanban')}
          className="text-xs font-medium text-slate-300 hover:text-white px-3.5 py-2 rounded-xl bg-slate-900 border border-slate-800 hover:border-slate-700 transition self-start sm:self-auto cursor-pointer"
        >
          Ver Fila no Kanban →
        </button>
      </div>

      {/* Formulário de Busca */}
      <form
        onSubmit={handleSubmit}
        className="rounded-2xl bg-slate-900 border border-slate-800 p-5 space-y-4 shadow-lg"
      >
        <div className="grid grid-cols-1 md:grid-cols-12 gap-4">
          <div className="md:col-span-4 space-y-1.5">
            <label className="block text-xs font-medium text-slate-300">
              Cidade / Bairro
            </label>
            <div className="relative">
              <MapPin className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={city}
                onChange={(e) => setCity(e.target.value)}
                placeholder="Ex: São Paulo, Moema"
                className="w-full pl-9 pr-3 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white placeholder:text-slate-600 focus:outline-none focus:border-emerald-500/60"
              />
            </div>
          </div>

          <div className="md:col-span-4 space-y-1.5">
            <label className="block text-xs font-medium text-slate-300">
              Nicho de Mercado
            </label>
            <div className="relative">
              <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={niche}
                onChange={(e) => setNiche(e.target.value)}
                placeholder="Ex: clínica odontológica, oficina mecânica"
                className="w-full pl-9 pr-3 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white placeholder:text-slate-600 focus:outline-none focus:border-emerald-500/60"
              />
            </div>
          </div>

          <div className="md:col-span-2 space-y-1.5">
            <label className="block text-xs font-medium text-slate-300">
              Limite de Resultados
            </label>
            <select
              value={limit}
              onChange={(e) => setLimit(Number(e.target.value))}
              className="w-full px-3 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white focus:outline-none focus:border-emerald-500/60"
            >
              <option value={8}>8 empresas</option>
              <option value={15}>15 empresas</option>
              <option value={25}>25 empresas</option>
              <option value={40}>40 empresas</option>
            </select>
          </div>

          <div className="md:col-span-2 flex items-end">
            <button
              type="submit"
              disabled={isSearching}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 disabled:opacity-60 text-slate-950 font-semibold text-sm transition cursor-pointer"
            >
              {isSearching ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  Garimpando...
                </>
              ) : (
                <>
                  <Search className="w-4 h-4" />
                  Buscar Leads
                </>
              )}
            </button>
          </div>
        </div>

        {/* Sugestões rápidas de nicho + critério de ranking */}
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 pt-1 border-t border-slate-800/70">
          <div className="flex flex-wrap items-center gap-2 pt-2">
            <span className="text-[11px] text-slate-500 font-medium">Nichos sugeridos:</span>
            {QUICK_NICHES.map((item) => (
              <button
                key={item}
                type="button"
                onClick={() => setNiche(item)}
                className={`px-2.5 py-1 rounded-lg text-xs transition cursor-pointer border ${
                  niche.toLowerCase() === item.toLowerCase()
                    ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                    : 'bg-slate-950 text-slate-400 border-slate-800 hover:text-slate-200'
                }`}
              >
                {item}
              </button>
            ))}
          </div>

          <div className="inline-flex items-center gap-1.5 text-[11px] text-amber-300/90 bg-amber-500/10 border border-amber-500/20 px-2.5 py-1.5 rounded-lg mt-2 lg:mt-0 self-start lg:self-auto">
            <Sparkles className="w-3.5 h-3.5 shrink-0" />
            <span>
              Score 0–100 prioriza: sem site / Instagram / site gratuito + nota alta + avaliações + WhatsApp ativo
            </span>
          </div>
        </div>
      </form>

      {/* Toolbar de Filtros (Temperatura + Diagnóstico) + Ações em Lote */}
      <div className="space-y-3">
        <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs text-slate-400 mr-1">
              <Flame className="w-3.5 h-3.5 text-orange-400" /> Temperatura:
            </span>
            <FilterChip
              active={temperatureFilter === 'all'}
              onClick={() => setTemperatureFilter('all')}
              label={`Todos (${counts.all})`}
            />
            <FilterChip
              active={temperatureFilter === 'quente'}
              onClick={() => setTemperatureFilter('quente')}
              label={`🔥 Quentes (${counts.quente})`}
              tone="hot"
            />
            <FilterChip
              active={temperatureFilter === 'morno'}
              onClick={() => setTemperatureFilter('morno')}
              label={`🟠 Mornos (${counts.morno})`}
              tone="warm"
            />
            <FilterChip
              active={temperatureFilter === 'frio'}
              onClick={() => setTemperatureFilter('frio')}
              label={`❄️ Frios (${counts.frio})`}
              tone="cold"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={selectOnlyHot}
              disabled={counts.hotEligible === 0}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-orange-500/15 hover:bg-orange-500/25 disabled:opacity-40 border border-orange-500/30 text-xs font-medium text-orange-200 transition cursor-pointer"
            >
              <Flame className="w-3.5 h-3.5 text-orange-400" />
              Só Quentes ({counts.hotEligible})
            </button>

            <button
              type="button"
              onClick={selectAllEligible}
              disabled={counts.allEligible === 0}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-40 border border-slate-800 text-xs font-medium text-slate-300 transition cursor-pointer"
            >
              <CheckSquare className="w-3.5 h-3.5 text-emerald-400" />
              Todos Elegíveis ({counts.allEligible})
            </button>

            <button
              type="button"
              onClick={() => setSelectedIds([])}
              className="px-3 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs font-medium text-slate-400 hover:text-slate-200 transition cursor-pointer"
            >
              Limpar
            </button>

            <button
              type="button"
              onClick={handleBatchSend}
              disabled={selectedIds.length === 0}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 disabled:bg-slate-800 disabled:text-slate-500 text-slate-950 font-semibold text-xs transition cursor-pointer shadow-sm"
            >
              <Send className="w-3.5 h-3.5" />
              Enviar para Fila ({selectedIds.length})
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 text-xs text-slate-400 mr-1">
            <Filter className="w-3.5 h-3.5" /> Diagnóstico:
          </span>
          <FilterChip
            active={diagnosticFilter === 'all'}
            onClick={() => setDiagnosticFilter('all')}
            label={`Todos (${counts.all})`}
          />
          <FilterChip
            active={diagnosticFilter === 'sem_site'}
            onClick={() => setDiagnosticFilter('sem_site')}
            label={`🔴 Sem Site (${counts.sem_site})`}
          />
          <FilterChip
            active={diagnosticFilter === 'so_instagram'}
            onClick={() => setDiagnosticFilter('so_instagram')}
            label={`🟡 Instagram / Site Gratuito (${counts.so_instagram})`}
          />
          <FilterChip
            active={diagnosticFilter === 'possui_site'}
            onClick={() => setDiagnosticFilter('possui_site')}
            label={`🟢 Possui Site (${counts.possui_site})`}
          />
        </div>
      </div>

      {/* Tabela de Resultados Ranqueados */}
      <div className="rounded-2xl bg-slate-900 border border-slate-800 overflow-hidden shadow-xl">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-slate-800 bg-slate-950/60 text-[11px] uppercase tracking-wider text-slate-400">
                <th className="py-3.5 pl-4 pr-2 w-10">Sel.</th>
                <th className="py-3.5 px-3 w-36">Score / Temp.</th>
                <th className="py-3.5 px-3">Empresa & Motivos de Qualificação</th>
                <th className="py-3.5 px-3">Diagnóstico Digital</th>
                <th className="py-3.5 px-3">Contato / Maps</th>
                <th className="py-3.5 px-4 text-right">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80 text-sm">
              {filteredResults.map((candidate) => {
                const eligible = isCandidateEligible(candidate);
                const isIgnored = candidate.diagnostic === 'possui_site';
                const isClosed = candidate.businessStatus === 'closed';
                const noWhatsapp = candidate.hasWhatsapp === false;
                const isChecked = selectedIds.includes(candidate.id);
                const disabled = !eligible;

                return (
                  <tr
                    key={candidate.id}
                    className={`transition ${
                      !eligible && !candidate.alreadyQueued
                        ? 'bg-slate-950/40 opacity-65'
                        : isChecked
                          ? 'bg-emerald-500/5 hover:bg-emerald-500/10'
                          : 'hover:bg-slate-800/40'
                    }`}
                  >
                    <td className="py-3.5 pl-4 pr-2 align-top">
                      <input
                        type="checkbox"
                        checked={isChecked}
                        disabled={disabled}
                        onChange={() => toggleSelect(candidate.id)}
                        className="mt-1 w-4 h-4 rounded border-slate-700 bg-slate-950 text-emerald-500 focus:ring-emerald-500/40 cursor-pointer disabled:cursor-not-allowed"
                        aria-label={`Selecionar ${candidate.companyName}`}
                      />
                    </td>

                    {/* Score & Temperatura */}
                    <td className="py-3.5 px-3 align-top">
                      <TemperatureScoreBadge
                        score={candidate.leadScore}
                        temperature={candidate.temperature}
                      />
                    </td>

                    {/* Empresa + Localização + Motivos */}
                    <td className="py-3.5 px-3 align-top">
                      <div className="font-semibold text-white">{candidate.companyName}</div>
                      <div className="text-xs text-slate-400 mt-0.5">
                        {candidate.niche}
                        {candidate.neighborhood
                          ? ` • ${candidate.neighborhood}, ${candidate.city}`
                          : ` • ${candidate.city}`}
                      </div>
                      {candidate.scoreReasons.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 mt-2">
                          {candidate.scoreReasons.map((reason) => {
                            const warning = isWarningReason(reason);
                            return (
                              <span
                                key={reason}
                                className={`inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-medium border ${
                                  warning
                                    ? 'bg-rose-500/10 text-rose-300 border-rose-500/25'
                                    : 'bg-slate-950 text-slate-300 border-slate-800'
                                }`}
                              >
                                {reason}
                              </span>
                            );
                          })}
                        </div>
                      )}
                    </td>

                    {/* Diagnóstico Digital */}
                    <td className="py-3.5 px-3 align-top">
                      <div className="flex flex-col items-start gap-1">
                        <DiagnosticBadge
                          diagnostic={candidate.diagnostic}
                          isFreeSite={candidate.isFreeSite}
                          compact
                        />
                        {candidate.instagramHandle && (
                          <span className="text-[11px] font-mono text-amber-300/80">
                            {candidate.instagramHandle}
                          </span>
                        )}
                        {candidate.websiteUrl && (
                          <a
                            href={candidate.websiteUrl}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-[11px] font-mono text-slate-400 hover:text-slate-200 max-w-[200px] truncate"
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

                    {/* Contato / WhatsApp / Maps */}
                    <td className="py-3.5 px-3 align-top">
                      <div className="font-mono text-xs text-slate-200">
                        {formatBrazilPhone(candidate.phone)}
                      </div>
                      <div className="flex flex-wrap items-center gap-2 mt-1">
                        {noWhatsapp ? (
                          <span className="inline-flex items-center gap-1 text-[11px] text-rose-300">
                            <MessageCircleOff className="w-3 h-3" />
                            Sem WhatsApp
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 text-[11px] text-emerald-300">
                            <CheckCircle2 className="w-3 h-3" />
                            WhatsApp
                          </span>
                        )}
                        {candidate.isMobilePhone && (
                          <span className="inline-flex items-center gap-0.5 text-[10px] text-slate-400">
                            <Smartphone className="w-3 h-3" />
                            Celular
                          </span>
                        )}
                      </div>
                      <div className="inline-flex items-center gap-1 text-xs text-amber-300 mt-1">
                        {candidate.rating !== null ? (
                          <>
                            <Star className="w-3 h-3 fill-amber-400 text-amber-400" />
                            <span>{candidate.rating.toFixed(1)}</span>
                            <span className="text-slate-500">({candidate.reviewsCount})</span>
                          </>
                        ) : (
                          <span className="text-slate-500 text-[11px]">Sem avaliações</span>
                        )}
                      </div>
                    </td>

                    {/* Status */}
                    <td className="py-3.5 px-4 text-right align-top">
                      {candidate.alreadyQueued ? (
                        <span className="inline-flex items-center px-2.5 py-1 rounded-lg text-xs font-medium bg-sky-500/15 text-sky-300 border border-sky-500/30">
                          Já na Fila
                        </span>
                      ) : isClosed ? (
                        <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-rose-500/10 text-rose-300 border border-rose-500/25">
                          <AlertTriangle className="w-3 h-3" />
                          Fechado
                        </span>
                      ) : noWhatsapp ? (
                        <span className="inline-flex items-center px-2.5 py-1 rounded-lg text-xs font-medium bg-rose-500/10 text-rose-300 border border-rose-500/25">
                          Sem WhatsApp
                        </span>
                      ) : isIgnored ? (
                        <span className="inline-flex items-center px-2.5 py-1 rounded-lg text-xs font-medium bg-slate-800 text-slate-400 border border-slate-700">
                          Ignorado (tem site)
                        </span>
                      ) : candidate.temperature === 'quente' ? (
                        <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold bg-orange-500/15 text-orange-200 border border-orange-500/35">
                          <Flame className="w-3.5 h-3.5 text-orange-400" />
                          Quente p/ Disparo
                        </span>
                      ) : (
                        <span className="inline-flex items-center px-2.5 py-1 rounded-lg text-xs font-medium bg-emerald-500/12 text-emerald-300 border border-emerald-500/25">
                          Apto p/ Disparo
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}

              {filteredResults.length === 0 && (
                <tr>
                  <td colSpan={6} className="py-10 text-center text-sm text-slate-400">
                    {searchResults.length === 0
                      ? 'Preencha Cidade/Bairro e Nicho acima e clique em "Buscar Leads" para iniciar o garimpo ranqueado.'
                      : 'Nenhuma empresa encontrada com os filtros selecionados.'}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function TemperatureScoreBadge({
  score,
  temperature,
}: {
  score: number;
  temperature: LeadTemperature;
}) {
  const cfg =
    temperature === 'quente'
      ? {
          pill: 'bg-orange-500/15 text-orange-200 border-orange-500/35',
          bar: 'bg-gradient-to-r from-orange-500 to-rose-500',
          label: 'Quente',
          Icon: Flame,
          iconClass: 'text-orange-400',
        }
      : temperature === 'morno'
        ? {
            pill: 'bg-amber-500/12 text-amber-200 border-amber-500/30',
            bar: 'bg-amber-400',
            label: 'Morno',
            Icon: ThermometerSun,
            iconClass: 'text-amber-400',
          }
        : {
            pill: 'bg-sky-500/10 text-sky-300 border-sky-500/25',
            bar: 'bg-sky-400/70',
            label: 'Frio',
            Icon: Snowflake,
            iconClass: 'text-sky-400',
          };

  const Icon = cfg.Icon;

  return (
    <div className="space-y-1.5 w-28">
      <div className="flex items-center justify-between gap-1.5">
        <span
          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold border ${cfg.pill}`}
        >
          <Icon className={`w-3 h-3 ${cfg.iconClass}`} />
          {cfg.label}
        </span>
        <span className="font-mono text-xs font-bold text-white">{score}</span>
      </div>
      <div className="h-1.5 w-full rounded-full bg-slate-800 overflow-hidden">
        <div
          className={`h-full rounded-full transition-all ${cfg.bar}`}
          style={{ width: `${Math.max(4, Math.min(100, score))}%` }}
        />
      </div>
    </div>
  );
}

function FilterChip({
  active,
  onClick,
  label,
  tone = 'default',
}: {
  active: boolean;
  onClick: () => void;
  label: string;
  tone?: 'default' | 'hot' | 'warm' | 'cold';
}) {
  const activeStyle =
    tone === 'hot'
      ? 'bg-orange-500/20 text-orange-200 border-orange-500/40'
      : tone === 'warm'
        ? 'bg-amber-500/15 text-amber-200 border-amber-500/35'
        : tone === 'cold'
          ? 'bg-sky-500/15 text-sky-200 border-sky-500/35'
          : 'bg-slate-800 text-white border-slate-600';

  return (
    <button
      type="button"
      onClick={onClick}
      className={`px-3 py-1.5 rounded-xl text-xs font-medium border transition cursor-pointer ${
        active
          ? activeStyle
          : 'bg-slate-900/70 text-slate-400 border-slate-800 hover:text-slate-200'
      }`}
    >
      {label}
    </button>
  );
}
