import { useMemo, useState } from 'react';
import {
  AlertTriangle,
  Ban,
  Calendar,
  ChevronDown,
  ChevronUp,
  Clock,
  Download,
  ExternalLink,
  MapPin,
  MessageCircle,
  RotateCcw,
  Search,
  Send,
} from 'lucide-react';
import type {
  DismissedProspect,
  FunnelStage,
  Lead,
  ProspectingRunItem,
} from '../../types/garimpo';
import { DiagnosticBadge } from '../DiagnosticBadge';

export function toLocalDateKey(iso?: string | null): string {
  if (!iso) return '';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return '';
  const y = dt.getFullYear();
  const m = String(dt.getMonth() + 1).padStart(2, '0');
  const d = String(dt.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function getTodayLocalDateKey(refDate = new Date()): string {
  const y = refDate.getFullYear();
  const m = String(refDate.getMonth() + 1).padStart(2, '0');
  const d = String(refDate.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

function getYesterdayLocalDateKey(refDate = new Date()): string {
  const dt = new Date(refDate);
  dt.setDate(dt.getDate() - 1);
  return getTodayLocalDateKey(dt);
}

function formatDayPillLabel(dateKey: string, todayKey: string, yesterdayKey: string): string {
  if (dateKey === todayKey) return 'Hoje';
  if (dateKey === yesterdayKey) return 'Ontem';
  const [y, m, d] = dateKey.split('-');
  if (!y || !m || !d) return dateKey;
  return `${d}/${m}`;
}

function formatFullDayHeading(dateKey: string, todayKey: string, yesterdayKey: string): string {
  const [y, m, d] = dateKey.split('-').map(Number);
  if (!y || !m || !d) return dateKey;
  const dt = new Date(y, m - 1, d);
  const formatted = dt.toLocaleDateString('pt-BR', {
    weekday: 'long',
    day: '2-digit',
    month: 'long',
  });
  const cap = formatted.charAt(0).toUpperCase() + formatted.slice(1);
  if (dateKey === todayKey) return `Hoje · ${cap}`;
  if (dateKey === yesterdayKey) return `Ontem · ${cap}`;
  return cap;
}

function formatHourMinute(iso?: string | null): string {
  if (!iso) return '--:--';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return '--:--';
  return dt.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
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

const STAGE_META: Record<
  FunnelStage,
  { label: string; className: string }
> = {
  na_fila: {
    label: 'Na fila',
    className: 'bg-[#262626] text-[#B4B4B2]',
  },
  abordado: {
    label: 'Abordado',
    className: 'bg-[#1E2D3D] text-[#7BB5E8]',
  },
  em_conversa_ia: {
    label: 'Conversa IA',
    className: 'bg-[#2F243B] text-[#C09EEB]',
  },
  assumir_conversa: {
    label: 'Assumir (Quente)',
    className: 'bg-[#3D281D] text-[#F2A36B]',
  },
  proposta_fechado: {
    label: 'Fechado',
    className: 'bg-[#1F3329] text-[#7CC49A]',
  },
  sem_interesse: {
    label: 'Sem interesse',
    className: 'bg-[#2B2525] text-[#9B9A97]',
  },
};

type DayStatusFilter =
  | 'all'
  | 'na_fila'
  | 'abordado'
  | 'active_chat'
  | 'sem_interesse'
  | 'dismissed';

interface DailyProspectingHistoryPanelProps {
  leads: Lead[];
  runs: ProspectingRunItem[];
  blacklist: DismissedProspect[];
  onOpenChat: (leadId: string) => void;
  onRestoreBlacklisted: (itemId: string) => Promise<void>;
  onSearchAgain: (city: string, niche: string, limit: number) => void;
}

export function DailyProspectingHistoryPanel({
  leads,
  runs,
  blacklist,
  onOpenChat,
  onRestoreBlacklisted,
  onSearchAgain,
}: DailyProspectingHistoryPanelProps) {
  const todayKey = useMemo(() => getTodayLocalDateKey(), []);
  const yesterdayKey = useMemo(() => getYesterdayLocalDateKey(), []);

  const [selectedDay, setSelectedDay] = useState<string>(todayKey);
  const [statusFilter, setStatusFilter] = useState<DayStatusFilter>('all');
  const [territoryFilter, setTerritoryFilter] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [showRuns, setShowRuns] = useState<boolean>(false);

  const isLast7Days = selectedDay === '__last7__';
  const last7Keys = useMemo(() => {
    const keys = new Set<string>();
    for (let i = 0; i < 7; i += 1) {
      const dt = new Date();
      dt.setDate(dt.getDate() - i);
      keys.add(getTodayLocalDateKey(dt));
    }
    return keys;
  }, []);

  const matchesSelectedPeriod = (iso?: string | null) => {
    const key = toLocalDateKey(iso);
    if (!key) return false;
    return isLast7Days ? last7Keys.has(key) : key === selectedDay;
  };

  // Collect all active dates and counts across leads, runs, and dismissed
  const dayCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const l of leads) {
      const k = toLocalDateKey(l.createdAt);
      if (k) counts.set(k, (counts.get(k) ?? 0) + 1);
    }
    for (const b of blacklist) {
      const k = toLocalDateKey(b.createdAt);
      if (k) counts.set(k, (counts.get(k) ?? 0) + 1);
    }
    for (const r of runs) {
      const k = toLocalDateKey(r.createdAt);
      if (k && !counts.has(k)) counts.set(k, 0);
    }
    return counts;
  }, [leads, blacklist, runs]);

  const quickDayKeys = useMemo(() => {
    const keys = new Set<string>([todayKey, yesterdayKey]);
    const sortedActive = Array.from(dayCounts.keys()).sort((a, b) => b.localeCompare(a));
    for (const k of sortedActive) {
      if (keys.size >= 7) break;
      keys.add(k);
    }
    if (selectedDay && selectedDay !== '__last7__') keys.add(selectedDay);
    return Array.from(keys).sort((a, b) => b.localeCompare(a));
  }, [dayCounts, selectedDay, todayKey, yesterdayKey]);

  const dayLeads = useMemo(
    () =>
      leads
        .filter((l) => matchesSelectedPeriod(l.createdAt))
        .sort((a, b) => (b.createdAt ?? '').localeCompare(a.createdAt ?? '')),
    [leads, selectedDay, isLast7Days, last7Keys]
  );

  const dayRuns = useMemo(
    () =>
      runs
        .filter((r) => matchesSelectedPeriod(r.createdAt))
        .sort((a, b) => b.createdAt.localeCompare(a.createdAt)),
    [runs, selectedDay, isLast7Days, last7Keys]
  );

  const dayDismissed = useMemo(
    () =>
      blacklist
        .filter((b) => matchesSelectedPeriod(b.createdAt))
        .sort((a, b) => b.createdAt.localeCompare(a.createdAt)),
    [blacklist, selectedDay, isLast7Days, last7Keys]
  );

  const dayTerritories = useMemo(() => {
    const set = new Set<string>();
    for (const l of dayLeads) {
      set.add(`${l.city} · ${l.niche}`);
    }
    return Array.from(set).sort((a, b) => a.localeCompare(b));
  }, [dayLeads]);

  const stats = useMemo(() => {
    const dispatched = dayLeads.filter((l) => l.stage !== 'na_fila').length;
    const activeChat = dayLeads.filter(
      (l) =>
        l.stage === 'em_conversa_ia' ||
        l.stage === 'assumir_conversa' ||
        l.stage === 'proposta_fechado'
    ).length;
    const naFila = dayLeads.filter((l) => l.stage === 'na_fila').length;
    const abordado = dayLeads.filter((l) => l.stage === 'abordado').length;
    const semInteresse = dayLeads.filter((l) => l.stage === 'sem_interesse').length;
    const replyRate = dispatched > 0 ? Math.round((activeChat / dispatched) * 100) : 0;
    return {
      totalLeads: dayLeads.length,
      dispatched,
      activeChat,
      replyRate,
      naFila,
      abordado,
      semInteresse,
      runsCount: dayRuns.length,
      dismissedCount: dayDismissed.length,
    };
  }, [dayLeads, dayRuns.length, dayDismissed.length]);

  const filteredLeads = useMemo(() => {
    if (statusFilter === 'dismissed') return [];
    const q = searchQuery.trim().toLowerCase();
    return dayLeads.filter((l) => {
      if (statusFilter === 'na_fila' && l.stage !== 'na_fila') return false;
      if (statusFilter === 'abordado' && l.stage !== 'abordado') return false;
      if (
        statusFilter === 'active_chat' &&
        l.stage !== 'em_conversa_ia' &&
        l.stage !== 'assumir_conversa' &&
        l.stage !== 'proposta_fechado'
      ) {
        return false;
      }
      if (statusFilter === 'sem_interesse' && l.stage !== 'sem_interesse') return false;

      if (territoryFilter !== 'all' && `${l.city} · ${l.niche}` !== territoryFilter) {
        return false;
      }
      if (q) {
        const hay = `${l.companyName} ${l.niche} ${l.city} ${l.neighborhood} ${l.phone}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [dayLeads, statusFilter, territoryFilter, searchQuery]);

  const filteredDismissed = useMemo(() => {
    if (statusFilter !== 'all' && statusFilter !== 'dismissed') return [];
    if (territoryFilter !== 'all') return [];
    const q = searchQuery.trim().toLowerCase();
    return dayDismissed.filter((b) => {
      if (!q) return true;
      return `${b.companyName} ${b.phone} ${b.reason}`.toLowerCase().includes(q);
    });
  }, [dayDismissed, statusFilter, territoryFilter, searchQuery]);

  const handleChangeDay = (nextDay: string) => {
    setSelectedDay(nextDay);
    setTerritoryFilter('all');
    setStatusFilter('all');
  };

  const handleExportCsv = () => {
    const escapeCsv = (val: string | number | null | undefined) => {
      const s = String(val ?? '');
      return `"${s.replace(/"/g, '""')}"`;
    };
    const headers = [
      'Empresa',
      'Nicho',
      'Cidade',
      'Bairro',
      'Telefone',
      'Estagio',
      'Diagnostico',
      'CriadoEm',
    ];
    const rows = filteredLeads.map((l) =>
      [
        l.companyName,
        l.niche,
        l.city,
        l.neighborhood,
        l.phone,
        STAGE_META[l.stage]?.label || l.stage,
        l.diagnostic,
        l.createdAt || '',
      ]
        .map(escapeCsv)
        .join(',')
    );
    const csvContent = '\uFEFF' + [headers.join(','), ...rows].join('\r\n');
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    const label = isLast7Days ? 'ultimos_7_dias' : selectedDay;
    link.download = `garimpo_historico_${label}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-5">
      {/* Day Selector Bar */}
      <div className="rounded-lg bg-[#202020] border border-[#2C2C2C] p-3.5 flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="inline-flex items-center gap-1.5 text-xs text-[#8A8985] mr-1">
            <Calendar className="w-3.5 h-3.5" />
            Período:
          </span>
          <button
            type="button"
            onClick={() => handleChangeDay('__last7__')}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium transition-colors cursor-pointer ${
              isLast7Days
                ? 'bg-[#EBEBEB] text-[#191919]'
                : 'bg-[#191919] text-[#B4B4B2] border border-[#2E2E2E] hover:text-[#EFEFEF] hover:border-[#3F3F3F]'
            }`}
          >
            <span>7 dias</span>
          </button>
          {quickDayKeys.map((key) => {
            const active = key === selectedDay;
            const count = dayCounts.get(key) ?? 0;
            return (
              <button
                key={key}
                type="button"
                onClick={() => handleChangeDay(key)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium transition-colors cursor-pointer ${
                  active
                    ? 'bg-[#EBEBEB] text-[#191919]'
                    : 'bg-[#191919] text-[#B4B4B2] border border-[#2E2E2E] hover:text-[#EFEFEF] hover:border-[#3F3F3F]'
                }`}
              >
                <span>{formatDayPillLabel(key, todayKey, yesterdayKey)}</span>
                <span
                  className={`font-mono text-[10.5px] px-1 rounded ${
                    active ? 'bg-black/15 text-[#191919]' : 'bg-white/[0.06] text-[#8A8985]'
                  }`}
                >
                  {count}
                </span>
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2 self-start lg:self-auto">
          <label className="text-[11.5px] text-[#8A8985]" htmlFor="daily-history-date">
            Escolher data:
          </label>
          <input
            id="daily-history-date"
            type="date"
            value={isLast7Days ? todayKey : selectedDay}
            max={todayKey}
            onChange={(e) => {
              if (e.target.value) handleChangeDay(e.target.value);
            }}
            className="px-2.5 py-1 rounded-md bg-[#191919] border border-[#323232] text-xs font-mono text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
          />
        </div>
      </div>

      {/* Selected Period Heading + Clickable Compact KPIs */}
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-[#EFEFEF]">
            {isLast7Days
              ? 'Últimos 7 dias'
              : formatFullDayHeading(selectedDay, todayKey, yesterdayKey)}
          </h3>
          <div className="flex items-center gap-2.5">
            <span className="text-xs text-[#8A8985] font-mono">
              {stats.totalLeads + stats.dismissedCount} registro(s)
            </span>
            <button
              type="button"
              onClick={handleExportCsv}
              disabled={filteredLeads.length === 0}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-[#202020] hover:bg-[#2A2A2A] disabled:opacity-40 border border-[#323232] text-xs text-[#EFEFEF] transition-colors cursor-pointer"
            >
              <Download className="w-3.5 h-3.5" />
              Exportar CSV
            </button>
          </div>
        </div>

        <div className="grid grid-cols-2 lg:grid-cols-4 gap-2.5">
          <button
            type="button"
            onClick={() => setStatusFilter('all')}
            className={`text-left rounded-lg border p-3 transition-colors cursor-pointer ${
              statusFilter === 'all'
                ? 'bg-[#262626] border-[#4A4A4A]'
                : 'bg-[#202020] border-[#2C2C2C] hover:border-[#3F3F3F]'
            }`}
          >
            <p className="text-[11.5px] text-[#8A8985]">Prospectados</p>
            <p className="text-xl font-semibold text-[#EFEFEF] mt-0.5 font-mono">
              {stats.totalLeads}
            </p>
          </button>

          <button
            type="button"
            onClick={() => setStatusFilter('abordado')}
            className={`text-left rounded-lg border p-3 transition-colors cursor-pointer ${
              statusFilter === 'abordado'
                ? 'bg-[#1D2835] border-[#4B79A1]'
                : 'bg-[#202020] border-[#2C2C2C] hover:border-[#3F3F3F]'
            }`}
          >
            <p className="text-[11.5px] text-[#8A8985]">Enviados</p>
            <p className="text-xl font-semibold text-[#7BB5E8] mt-0.5 font-mono">
              {stats.dispatched}
            </p>
          </button>

          <button
            type="button"
            onClick={() => setStatusFilter('active_chat')}
            className={`text-left rounded-lg border p-3 transition-colors cursor-pointer ${
              statusFilter === 'active_chat'
                ? 'bg-[#1D2D25] border-[#4D8B68]'
                : 'bg-[#202020] border-[#2C2C2C] hover:border-[#3F3F3F]'
            }`}
          >
            <p className="text-[11.5px] text-[#8A8985]">Responderam</p>
            <p className="text-xl font-semibold text-[#7CC49A] mt-0.5 font-mono">
              {stats.activeChat}
              <span className="text-xs text-[#9B9A97] ml-1.5 font-normal">
                ({stats.replyRate}%)
              </span>
            </p>
          </button>

          <button
            type="button"
            onClick={() => setStatusFilter('dismissed')}
            className={`text-left rounded-lg border p-3 transition-colors cursor-pointer ${
              statusFilter === 'dismissed'
                ? 'bg-[#2E2424] border-[#5C3D3D]'
                : 'bg-[#202020] border-[#2C2C2C] hover:border-[#3F3F3F]'
            }`}
          >
            <p className="text-[11.5px] text-[#8A8985]">Descartados</p>
            <p className="text-xl font-semibold text-[#9B9A97] mt-0.5 font-mono">
              {stats.dismissedCount}
            </p>
          </button>
        </div>
      </div>

      {/* Collapsible Searches Executed on Selected Period */}
      {dayRuns.length > 0 && (
        <div className="rounded-lg bg-[#202020] border border-[#2C2C2C] overflow-hidden">
          <button
            type="button"
            onClick={() => setShowRuns((v) => !v)}
            className="w-full px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs text-[#DFDFDD] hover:bg-white/[0.03] transition-colors cursor-pointer"
          >
            <span className="font-medium">
              Buscas feitas neste período ({dayRuns.length})
            </span>
            {showRuns ? (
              <ChevronUp className="w-3.5 h-3.5 text-[#8A8985]" />
            ) : (
              <ChevronDown className="w-3.5 h-3.5 text-[#8A8985]" />
            )}
          </button>
          {showRuns && (
            <div className="px-3.5 pb-3.5 pt-1 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-2 border-t border-[#2A2A2A]">
              {dayRuns.map((run) => (
                <div
                  key={run.id}
                  className="rounded-md bg-[#191919] border border-[#2C2C2C] px-3 py-2.5 flex items-center justify-between gap-2"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5 text-xs font-medium text-[#EFEFEF] truncate">
                      <MapPin className="w-3 h-3 text-[#7CC49A] shrink-0" />
                      <span className="truncate">
                        {run.niche} · {run.city}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 mt-1 text-[11px] text-[#8A8985] font-mono">
                      <span className="inline-flex items-center gap-1">
                        <Clock className="w-3 h-3" />
                        {formatHourMinute(run.createdAt)}
                      </span>
                      <span className="text-[#DFDFDD]">{run.newFound} novos</span>
                      {run.skippedContacted > 0 && (
                        <span>{run.skippedContacted} já conhecidos</span>
                      )}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => onSearchAgain(run.city, run.niche, run.requestedLimit)}
                    className="px-2 py-1 rounded bg-white/[0.07] hover:bg-white/[0.14] text-[11px] font-medium text-[#EFEFEF] shrink-0 transition-colors cursor-pointer"
                  >
                    Buscar mais
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Daily Prospected Places Table */}
      <div className="rounded-lg border border-[#2B2B2B] bg-[#191919] overflow-hidden">
        {/* Table Filter Toolbar */}
        <div className="px-4 py-3 border-b border-[#2B2B2B] bg-[#202020] flex flex-col xl:flex-row xl:items-center justify-between gap-2.5">
          <div className="flex flex-wrap items-center gap-1">
            {(
              [
                {
                  id: 'all',
                  label: 'Todos',
                  count: stats.totalLeads + stats.dismissedCount,
                },
                { id: 'na_fila', label: 'Na fila', count: stats.naFila },
                { id: 'abordado', label: 'Abordados', count: stats.abordado },
                { id: 'active_chat', label: 'Responderam', count: stats.activeChat },
                { id: 'sem_interesse', label: 'Sem interesse', count: stats.semInteresse },
                { id: 'dismissed', label: 'Descartados', count: stats.dismissedCount },
              ] as Array<{ id: DayStatusFilter; label: string; count: number }>
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setStatusFilter(tab.id)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs transition-colors cursor-pointer ${
                  statusFilter === tab.id
                    ? 'bg-white/[0.11] text-[#EFEFEF] font-medium'
                    : 'text-[#8A8985] hover:text-[#DFDFDD] hover:bg-white/[0.04]'
                }`}
              >
                <span>{tab.label}</span>
                <span className="font-mono text-[10.5px] opacity-75">{tab.count}</span>
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {dayTerritories.length > 1 && (
              <select
                value={territoryFilter}
                onChange={(e) => setTerritoryFilter(e.target.value)}
                aria-label="Filtrar por cidade e nicho"
                className="bg-[#191919] border border-[#323232] rounded-md px-2.5 py-1.5 text-xs text-[#DFDFDD] focus:outline-none focus:border-[#525252]"
              >
                <option value="all">Todas as regiões ({dayTerritories.length})</option>
                {dayTerritories.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
            )}

            <div className="relative w-full sm:w-56">
              <Search className="w-3.5 h-3.5 text-[#6F6E69] absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Filtrar empresa, bairro..."
                className="w-full pl-8 pr-2.5 py-1.5 rounded-md bg-[#191919] border border-[#323232] text-xs text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252]"
              />
            </div>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[#2B2B2B] bg-[#1C1C1C] text-[11.5px] font-medium text-[#8A8985]">
                <th className="py-2.5 px-4 w-20">Hora</th>
                <th className="py-2.5 px-3">Local prospectado</th>
                <th className="py-2.5 px-3">Diagnóstico</th>
                <th className="py-2.5 px-3">Telefone</th>
                <th className="py-2.5 px-3">Status no funil</th>
                <th className="py-2.5 px-4 text-right">Ação</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#262626] text-[13px]">
              {filteredLeads.map((lead) => {
                const stageMeta = STAGE_META[lead.stage] ?? STAGE_META.na_fila;
                const mapsHref = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(
                  `${lead.companyName} ${lead.city}`
                )}`;
                return (
                  <tr key={lead.id} className="hover:bg-white/[0.025] transition-colors">
                    <td className="py-3 px-4 font-mono text-xs text-[#8A8985] whitespace-nowrap">
                      {formatHourMinute(lead.createdAt)}
                    </td>
                    <td className="py-3 px-3">
                      <div className="flex items-center gap-1.5">
                        <span className="font-medium text-[#EFEFEF]">{lead.companyName}</span>
                        <a
                          href={mapsHref}
                          target="_blank"
                          rel="noreferrer"
                          title="Abrir no Google Maps"
                          className="text-[#6F6E69] hover:text-[#EFEFEF] transition-colors"
                        >
                          <ExternalLink className="w-3 h-3" />
                        </a>
                      </div>
                      <div className="text-xs text-[#8A8985] mt-0.5">
                        {lead.niche}
                        {lead.neighborhood
                          ? ` · ${lead.neighborhood}, ${lead.city}`
                          : ` · ${lead.city}`}
                      </div>
                    </td>
                    <td className="py-3 px-3">
                      <DiagnosticBadge diagnostic={lead.diagnostic} compact />
                    </td>
                    <td className="py-3 px-3 whitespace-nowrap">
                      <div className="inline-flex items-center gap-1.5 font-mono text-xs text-[#DFDFDD]">
                        <span>{formatBrazilPhone(lead.phone)}</span>
                        <a
                          href={`https://wa.me/${lead.phone}`}
                          target="_blank"
                          rel="noreferrer"
                          title="Abrir no WhatsApp"
                          className="text-[#6F6E69] hover:text-[#7CC49A] transition-colors"
                        >
                          <MessageCircle className="w-3.5 h-3.5" />
                        </a>
                      </div>
                    </td>
                    <td className="py-3 px-3 whitespace-nowrap">
                      {lead.dispatchError ? (
                        <span
                          className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-[#3B2322] text-[#F19A96]"
                          title={lead.dispatchError}
                        >
                          <AlertTriangle className="w-3 h-3" />
                          Erro de envio (DLQ)
                        </span>
                      ) : (
                        <span
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium ${stageMeta.className}`}
                        >
                          {lead.stage === 'abordado' && <Send className="w-3 h-3" />}
                          {stageMeta.label}
                        </span>
                      )}
                    </td>
                    <td className="py-3 px-4 text-right whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => onOpenChat(lead.id)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-white/[0.07] hover:bg-white/[0.14] text-xs font-medium text-[#EFEFEF] transition-colors cursor-pointer"
                      >
                        <MessageCircle className="w-3 h-3" />
                        Abrir chat
                      </button>
                    </td>
                  </tr>
                );
              })}

              {filteredDismissed.map((item) => (
                <tr
                  key={`dismissed-${item.id}`}
                  className="bg-[#181616]/60 hover:bg-white/[0.02] transition-colors"
                >
                  <td className="py-3 px-4 font-mono text-xs text-[#7F7E7A] whitespace-nowrap">
                    {formatHourMinute(item.createdAt)}
                  </td>
                  <td className="py-3 px-3">
                    <span className="font-medium text-[#B4B4B2]">{item.companyName}</span>
                    {item.reason && (
                      <div className="text-xs text-[#7F7E7A] mt-0.5">{item.reason}</div>
                    )}
                  </td>
                  <td className="py-3 px-3 text-xs text-[#6F6E69]">—</td>
                  <td className="py-3 px-3 font-mono text-xs text-[#8A8985] whitespace-nowrap">
                    {formatBrazilPhone(item.phone)}
                  </td>
                  <td className="py-3 px-3 whitespace-nowrap">
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-[#2C2020] text-[#E19A96]">
                      <Ban className="w-3 h-3" />
                      Descartado
                    </span>
                  </td>
                  <td className="py-3 px-4 text-right whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => void onRestoreBlacklisted(item.id)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-white/[0.06] hover:bg-white/[0.12] text-xs text-[#B4B4B2] hover:text-[#EFEFEF] transition-colors cursor-pointer"
                    >
                      <RotateCcw className="w-3 h-3" />
                      Restaurar
                    </button>
                  </td>
                </tr>
              ))}

              {filteredLeads.length === 0 && filteredDismissed.length === 0 && (
                <tr>
                  <td colSpan={6} className="py-12 text-center text-[13px] text-[#7F7E7A]">
                    {stats.totalLeads === 0 && stats.dismissedCount === 0
                      ? 'Nenhum local foi prospectado nesta data. Escolha outro dia acima ou faça uma nova busca.'
                      : 'Nenhum local encontrado com os filtros aplicados.'}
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
