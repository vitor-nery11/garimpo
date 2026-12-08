import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  CheckSquare,
  ExternalLink,
  Flame,
  Loader2,
  MapPin,
  MessageCircleOff,
  Search,
  Send,
  Smartphone,
  Snowflake,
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
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-5 border-b border-[#2B2B2B]">
        <div>
          <h2 className="text-[26px] font-semibold tracking-[-0.02em] text-[#EFEFEF] leading-tight">
            Prospecção
          </h2>
          <p className="text-[13.5px] text-[#9B9A97] mt-1">
            Busque negócios locais ranqueados automaticamente do mais quente ao mais frio.
          </p>
        </div>

        <button
          type="button"
          onClick={() => setActiveTab('kanban')}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-[#9B9A97] hover:text-[#EFEFEF] px-3 py-1.5 rounded-md bg-[#202020] border border-[#2F2F2F] hover:border-[#3F3F3F] transition-colors self-start sm:self-auto cursor-pointer"
        >
          Ver fila no Kanban <ArrowRight className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* Search Form */}
      <form
        onSubmit={handleSubmit}
        className="rounded-lg bg-[#202020] border border-[#2C2C2C] p-4 space-y-3.5"
      >
        <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
          <div className="md:col-span-4 space-y-1">
            <label className="block text-xs text-[#9B9A97]">Cidade / Bairro</label>
            <div className="relative">
              <MapPin className="w-3.5 h-3.5 text-[#6F6E69] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={city}
                onChange={(e) => setCity(e.target.value)}
                placeholder="Ex: São Paulo, Moema"
                className="w-full pl-8 pr-3 py-2 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13.5px] text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252]"
              />
            </div>
          </div>

          <div className="md:col-span-4 space-y-1">
            <label className="block text-xs text-[#9B9A97]">Nicho de mercado</label>
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-[#6F6E69] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={niche}
                onChange={(e) => setNiche(e.target.value)}
                placeholder="Ex: clínica odontológica, oficina mecânica"
                className="w-full pl-8 pr-3 py-2 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13.5px] text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252]"
              />
            </div>
          </div>

          <div className="md:col-span-2 space-y-1">
            <label className="block text-xs text-[#9B9A97]">Limite</label>
            <select
              value={limit}
              onChange={(e) => setLimit(Number(e.target.value))}
              className="w-full px-3 py-2 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13.5px] text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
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
              className="w-full inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-md bg-[#EBEBEB] hover:bg-white disabled:opacity-50 text-[#191919] font-medium text-[13.5px] transition-colors cursor-pointer"
            >
              {isSearching ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  Buscando...
                </>
              ) : (
                <>
                  <Search className="w-3.5 h-3.5" />
                  Buscar leads
                </>
              )}
            </button>
          </div>
        </div>

        {/* Quick niches + score hint */}
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-2.5 pt-2.5 border-t border-[#2B2B2B]">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] text-[#6F6E69] mr-1">Sugestões:</span>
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

          <span className="text-[11.5px] text-[#7F7E7A]">
            Ranking 0–100: sem site / gratuito + boa nota + avaliações + WhatsApp ativo
          </span>
        </div>
      </form>

      {/* Notion Database Toolbar: Filters + Batch Actions */}
      <div className="flex flex-col gap-2.5">
        <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-2.5">
          {/* Temperature Tabs */}
          <div className="flex flex-wrap items-center gap-1">
            <FilterTab
              active={temperatureFilter === 'all'}
              onClick={() => setTemperatureFilter('all')}
              label={`Todos`}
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

          {/* Batch Actions */}
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={selectOnlyHot}
              disabled={counts.hotEligible === 0}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md bg-[#202020] hover:bg-[#2A2A2A] disabled:opacity-40 border border-[#2F2F2F] text-xs text-[#F2A36B] transition-colors cursor-pointer"
            >
              <Flame className="w-3.5 h-3.5" />
              Só quentes ({counts.hotEligible})
            </button>

            <button
              type="button"
              onClick={selectAllEligible}
              disabled={counts.allEligible === 0}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md bg-[#202020] hover:bg-[#2A2A2A] disabled:opacity-40 border border-[#2F2F2F] text-xs text-[#DFDFDD] transition-colors cursor-pointer"
            >
              <CheckSquare className="w-3.5 h-3.5 text-[#7CC49A]" />
              Elegíveis ({counts.allEligible})
            </button>

            <button
              type="button"
              onClick={() => setSelectedIds([])}
              className="px-2.5 py-1.5 rounded-md text-xs text-[#8A8985] hover:text-[#EFEFEF] hover:bg-white/[0.04] transition-colors cursor-pointer"
            >
              Limpar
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

        {/* Diagnostic Sub-filter */}
        <div className="flex flex-wrap items-center gap-1 text-xs">
          <span className="text-[11px] text-[#6F6E69] mr-1">Diagnóstico:</span>
          <FilterTab
            active={diagnosticFilter === 'all'}
            onClick={() => setDiagnosticFilter('all')}
            label="Todos"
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
            label="Instagram / Site gratuito"
            count={counts.so_instagram}
            dot="bg-[#DFAB01]"
            subtle
          />
          <FilterTab
            active={diagnosticFilter === 'possui_site'}
            onClick={() => setDiagnosticFilter('possui_site')}
            label="Possui site"
            count={counts.possui_site}
            dot="bg-[#4DAB9A]"
            subtle
          />
        </div>
      </div>

      {/* Notion Database Table */}
      <div className="rounded-lg border border-[#2B2B2B] bg-[#191919] overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[#2B2B2B] bg-[#202020] text-[12px] font-medium text-[#8A8985]">
                <th className="py-2.5 pl-4 pr-2 w-10" />
                <th className="py-2.5 px-3 w-32">Score</th>
                <th className="py-2.5 px-3">Empresa & sinais</th>
                <th className="py-2.5 px-3">Presença digital</th>
                <th className="py-2.5 px-3">Contato & Maps</th>
                <th className="py-2.5 px-4 text-right">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#262626] text-[13.5px]">
              {filteredResults.map((candidate) => {
                const eligible = isCandidateEligible(candidate);
                const isIgnored = candidate.diagnostic === 'possui_site';
                const isClosed = candidate.businessStatus === 'closed';
                const noWhatsapp = candidate.hasWhatsapp === false;
                const isChecked = selectedIds.includes(candidate.id);

                return (
                  <tr
                    key={candidate.id}
                    className={`transition-colors ${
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
                      <div className="font-medium text-[#EFEFEF] leading-snug">
                        {candidate.companyName}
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
                            return (
                              <span
                                key={reason}
                                className={`inline-flex items-center px-1.5 py-0.5 rounded text-[11px] ${
                                  warning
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
                      <div className="font-mono text-xs text-[#DFDFDD]">
                        {formatBrazilPhone(candidate.phone)}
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
          pill: 'bg-[#3D281D] text-[#F2A36B]',
          bar: 'bg-[#F2A36B]',
          label: 'Quente',
          Icon: Flame,
        }
      : temperature === 'morno'
        ? {
            pill: 'bg-[#392E1E] text-[#E9B96E]',
            bar: 'bg-[#E9B96E]',
            label: 'Morno',
            Icon: ThermometerSun,
          }
        : {
            pill: 'bg-[#1E2D3D] text-[#7BB5E8]',
            bar: 'bg-[#7BB5E8]',
            label: 'Frio',
            Icon: Snowflake,
          };

  const Icon = cfg.Icon;

  return (
    <div className="space-y-1.5 w-24">
      <div className="flex items-center justify-between gap-1">
        <span
          className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[11px] font-medium leading-none ${cfg.pill}`}
        >
          <Icon className="w-3 h-3" />
          {cfg.label}
        </span>
        <span className="font-mono text-xs font-medium text-[#EFEFEF]">{score}</span>
      </div>
      <div className="h-1 w-full rounded-full bg-[#2B2B2B] overflow-hidden">
        <div
          className={`h-full rounded-full ${cfg.bar}`}
          style={{ width: `${Math.max(4, Math.min(100, score))}%` }}
        />
      </div>
    </div>
  );
}

function FilterTab({
  active,
  onClick,
  label,
  count,
  dot,
  subtle = false,
}: {
  active: boolean;
  onClick: () => void;
  label: string;
  count: number;
  dot?: string;
  subtle?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs transition-colors cursor-pointer ${
        active
          ? 'bg-white/[0.09] text-[#EFEFEF] font-medium'
          : subtle
            ? 'text-[#7F7E7A] hover:text-[#DFDFDD] hover:bg-white/[0.04]'
            : 'text-[#9B9A97] hover:text-[#EFEFEF] hover:bg-white/[0.04]'
      }`}
    >
      {dot && <span className={`w-1.5 h-1.5 rounded-full ${dot}`} />}
      <span>{label}</span>
      <span className="text-[11px] text-[#6F6E69] font-mono">{count}</span>
    </button>
  );
}
