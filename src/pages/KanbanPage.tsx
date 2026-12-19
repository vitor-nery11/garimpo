import { useMemo, useState } from 'react';
import {
  AlertTriangle,
  BadgeCheck,
  Bot,
  CalendarCheck,
  Clock,
  GripVertical,
  MessageSquare,
  PauseCircle,
  RotateCcw,
  Search,
} from 'lucide-react';
import { DiagnosticBadge } from '../components/DiagnosticBadge';
import { useGarimpo } from '../context/GarimpoContext';
import type { FunnelStage, Lead } from '../types/garimpo';

interface KanbanColumnDef {
  id: FunnelStage;
  title: string;
  subtitle: string;
  pillClass: string;
  dotClass: string;
}

const KANBAN_COLUMNS: KanbanColumnDef[] = [
  {
    id: 'na_fila',
    title: 'Na fila',
    subtitle: 'Aguardando disparo',
    pillClass: 'bg-[#2B2B2B] text-[#DFDFDD]',
    dotClass: 'bg-[#8A8985]',
  },
  {
    id: 'abordado',
    title: 'Abordado',
    subtitle: '1ª msg enviada',
    pillClass: 'bg-[#1E2D3D] text-[#7BB5E8]',
    dotClass: 'bg-[#7BB5E8]',
  },
  {
    id: 'em_conversa_ia',
    title: 'Em conversa (IA)',
    subtitle: 'Qualificando',
    pillClass: 'bg-[#2E243B] text-[#C09EEB]',
    dotClass: 'bg-[#C09EEB]',
  },
  {
    id: 'assumir_conversa',
    title: 'Assumir conversa',
    subtitle: 'Lead quente pausado',
    pillClass: 'bg-[#3D281D] text-[#F2A36B]',
    dotClass: 'bg-[#F2A36B]',
  },
  {
    id: 'proposta_fechado',
    title: 'Proposta / Fechado',
    subtitle: 'Negociação ou ganho',
    pillClass: 'bg-[#1F3329] text-[#7CC49A]',
    dotClass: 'bg-[#7CC49A]',
  },
  {
    id: 'sem_interesse',
    title: 'Sem interesse',
    subtitle: 'Encerrado',
    pillClass: 'bg-[#3B2322] text-[#F19A96]',
    dotClass: 'bg-[#E16F64]',
  },
];

function formatElapsed(minutes: number, stage: FunnelStage): string {
  if (stage === 'na_fila' || minutes === 0) return 'Na fila';
  if (minutes < 60) return `há ${minutes}m`;
  const hours = Math.floor(minutes / 60);
  const rem = minutes % 60;
  return rem > 0 ? `há ${hours}h ${rem}m` : `há ${hours}h`;
}

export function KanbanPage() {
  const { leads, moveLeadStage, retryLeadDispatch, openLeadInChat, pushToast } = useGarimpo();
  const [searchQuery, setSearchQuery] = useState('');
  const [quickFilter, setQuickFilter] = useState<'all' | 'errors' | 'paused' | 'meetings'>('all');
  const [showClosedColumn, setShowClosedColumn] = useState(false);
  const [draggedLeadId, setDraggedLeadId] = useState<string | null>(null);
  const [dragOverStage, setDragOverStage] = useState<FunnelStage | null>(null);

  const funnelStats = useMemo(() => {
    const assumir = leads.filter((l) => l.stage === 'assumir_conversa').length;
    const meetings = leads.filter((l) => Boolean(l.meetingScheduled)).length;
    const errors = leads.filter((l) => Boolean(l.dispatchError)).length;
    const closedLeads = leads.filter((l) => l.stage === 'proposta_fechado' || l.dealClosed);
    const closedValue = closedLeads.reduce((acc, l) => acc + (l.dealValue ?? 0), 0);
    const closedColTotal = leads
      .filter((l) => l.stage === 'proposta_fechado')
      .reduce((acc, l) => acc + (l.dealValue ?? 0), 0);
    const dismissedCount = leads.filter((l) => l.stage === 'sem_interesse').length;
    return {
      assumir,
      meetings,
      errors,
      closedCount: leads.filter((l) => Boolean(l.dealClosed)).length,
      closedValue,
      closedColTotal,
      dismissedCount,
    };
  }, [leads]);

  const filteredLeads = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return leads.filter((l) => {
      if (quickFilter === 'errors' && !l.dispatchError) return false;
      if (quickFilter === 'paused' && l.aiActive) return false;
      if (quickFilter === 'meetings' && !l.meetingScheduled) return false;
      if (!q) return true;
      return (
        l.companyName.toLowerCase().includes(q) ||
        l.niche.toLowerCase().includes(q) ||
        l.city.toLowerCase().includes(q)
      );
    });
  }, [leads, searchQuery, quickFilter]);

  const visibleColumns = useMemo(
    () =>
      showClosedColumn
        ? KANBAN_COLUMNS
        : KANBAN_COLUMNS.filter((c) => c.id !== 'sem_interesse'),
    [showClosedColumn]
  );

  const handleDrop = (targetStage: FunnelStage) => {
    if (!draggedLeadId) return;
    const lead = leads.find((l) => l.id === draggedLeadId);
    if (lead && lead.stage !== targetStage) {
      moveLeadStage(draggedLeadId, targetStage);
      const colTitle = KANBAN_COLUMNS.find((c) => c.id === targetStage)?.title ?? targetStage;
      pushToast(`Lead movido para "${colTitle}"`, lead.companyName, 'info');
    }
    setDraggedLeadId(null);
    setDragOverStage(null);
  };

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="space-y-3 pb-4 border-b border-[#2B2B2B]">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
          <div>
            <h2 className="text-[26px] font-semibold tracking-[-0.02em] text-[#EFEFEF] leading-tight">
              Funil de Vendas
            </h2>
            <p className="text-[13.5px] text-[#9B9A97] mt-1">
              Arraste os cards entre colunas ou clique no nome da empresa para abrir a conversa.
            </p>
          </div>

          <div className="relative w-full sm:w-64">
            <Search className="w-3.5 h-3.5 text-[#6F6E69] absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Filtrar empresa, nicho ou cidade..."
              className="w-full pl-8 pr-3 py-1.5 rounded-md bg-[#202020] border border-[#2F2F2F] text-[13px] text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252]"
            />
          </div>
        </div>

        {/* Quick Summary + One-Click Filters */}
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-[#202020] border border-[#2C2C2C] text-[#B4B4B2]">
              <span className="w-1.5 h-1.5 rounded-full bg-[#F2A36B]" />
              Assumir agora:{' '}
              <strong className="font-mono text-[#F2A36B]">{funnelStats.assumir}</strong>
            </span>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-[#202020] border border-[#2C2C2C] text-[#B4B4B2]">
              <CalendarCheck className="w-3.5 h-3.5 text-[#7BB5E8]" />
              Reuniões:{' '}
              <strong className="font-mono text-[#EFEFEF]">{funnelStats.meetings}</strong>
            </span>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-[#202020] border border-[#2C2C2C] text-[#B4B4B2]">
              <BadgeCheck className="w-3.5 h-3.5 text-[#7CC49A]" />
              Fechados:{' '}
              <strong className="font-mono text-[#7CC49A]">
                {funnelStats.closedCount}
                {funnelStats.closedValue > 0
                  ? ` · R$ ${funnelStats.closedValue.toLocaleString('pt-BR')}`
                  : ''}
              </strong>
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                { id: 'all', label: 'Todos' },
                { id: 'meetings', label: 'Reuniões' },
                { id: 'paused', label: 'IA pausada' },
                ...(funnelStats.errors > 0
                  ? [{ id: 'errors' as const, label: `Com erro (${funnelStats.errors})` }]
                  : []),
              ] as Array<{ id: 'all' | 'errors' | 'paused' | 'meetings'; label: string }>
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setQuickFilter(opt.id)}
                className={`px-2.5 py-1 rounded-md border text-[11.5px] transition-colors cursor-pointer ${
                  quickFilter === opt.id
                    ? opt.id === 'errors'
                      ? 'bg-[#3B2322] border-[#6E3D39] text-[#F19A96]'
                      : 'bg-white/[0.1] border-[#444444] text-[#EFEFEF]'
                    : 'bg-[#1E1E1E] border-[#2C2C2C] text-[#8A8985] hover:text-[#EFEFEF]'
                }`}
              >
                {opt.label}
              </button>
            ))}

            <button
              type="button"
              onClick={() => setShowClosedColumn((v) => !v)}
              className={`px-2.5 py-1 rounded-md border text-[11.5px] transition-colors cursor-pointer ${
                showClosedColumn
                  ? 'bg-[#3B2322]/60 border-[#5B3432] text-[#F19A96]'
                  : 'bg-[#1E1E1E] border-[#2C2C2C] text-[#8A8985] hover:text-[#EFEFEF]'
              }`}
            >
              Encerrados ({funnelStats.dismissedCount})
            </button>
          </div>
        </div>
      </div>

      {/* Notion Board View */}
      <div className="flex gap-3.5 overflow-x-auto pb-4 items-start">
        {visibleColumns.map((col) => {
          const colLeads = filteredLeads.filter((l) => l.stage === col.id);
          const isDropTarget = dragOverStage === col.id;
          const isHotAttention = col.id === 'assumir_conversa' && colLeads.length > 0;

          return (
            <div
              key={col.id}
              onDragOver={(e) => {
                e.preventDefault();
                if (dragOverStage !== col.id) setDragOverStage(col.id);
              }}
              onDragLeave={() => {
                if (dragOverStage === col.id) setDragOverStage(null);
              }}
              onDrop={(e) => {
                e.preventDefault();
                handleDrop(col.id);
              }}
              className={`w-72 shrink-0 rounded-lg border transition-colors flex flex-col max-h-[calc(100vh-14.5rem)] ${
                isDropTarget
                  ? 'border-[#525252] bg-[#242424]'
                  : isHotAttention
                    ? 'border-[#5E3E2A] bg-[#221D1A]'
                    : 'border-transparent bg-[#1E1E1E]'
              }`}
            >
              {/* Notion Column Header */}
              <div className="px-3 pt-3 pb-2.5 flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  <span
                    className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-xs font-medium truncate ${col.pillClass}`}
                  >
                    <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${col.dotClass}`} />
                    <span className="truncate">{col.title}</span>
                  </span>
                  <span className="text-xs font-mono text-[#6F6E69]">
                    {colLeads.length}
                  </span>
                </div>
                {col.id === 'proposta_fechado' && funnelStats.closedColTotal > 0 && (
                  <span className="text-[11px] font-mono text-[#7CC49A] shrink-0">
                    R$ {funnelStats.closedColTotal.toLocaleString('pt-BR')}
                  </span>
                )}
              </div>

              {/* Cards List */}
              <div className="px-2 pb-2.5 space-y-2 overflow-y-auto flex-1 min-h-[120px]">
                {colLeads.length === 0 ? (
                  <div className="rounded-md border border-dashed border-[#2F2F2F] py-6 px-3 text-center text-xs text-[#6F6E69]">
                    {col.subtitle}
                  </div>
                ) : (
                  colLeads.map((lead) => (
                    <KanbanCard
                      key={lead.id}
                      lead={lead}
                      isDragging={draggedLeadId === lead.id}
                      onDragStart={() => setDraggedLeadId(lead.id)}
                      onDragEnd={() => {
                        setDraggedLeadId(null);
                        setDragOverStage(null);
                      }}
                      onOpenChat={() => openLeadInChat(lead.id)}
                      onRetryDispatch={() => void retryLeadDispatch(lead.id)}
                      onStageSelect={(nextStage) => moveLeadStage(lead.id, nextStage)}
                    />
                  ))
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function KanbanCard({
  lead,
  isDragging,
  onDragStart,
  onDragEnd,
  onOpenChat,
  onRetryDispatch,
  onStageSelect,
}: {
  lead: Lead;
  isDragging: boolean;
  onDragStart: () => void;
  onDragEnd: () => void;
  onOpenChat: () => void;
  onRetryDispatch: () => void;
  onStageSelect: (stage: FunnelStage) => void;
}) {
  return (
    <div
      draggable
      onDragStart={onDragStart}
      onDragEnd={onDragEnd}
      className={`group rounded-md bg-[#252525] border border-[#303030] hover:border-[#404040] hover:bg-[#282828] p-3 space-y-2.5 cursor-grab active:cursor-grabbing transition-colors ${
        isDragging ? 'opacity-40' : ''
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onOpenChat();
            }}
            className="text-left text-[13.5px] font-medium text-[#EFEFEF] hover:text-white hover:underline leading-snug truncate block w-full cursor-pointer"
            title="Abrir conversa"
          >
            {lead.companyName}
          </button>
          <p className="text-xs text-[#8A8985] truncate mt-0.5">
            {lead.niche} · {lead.city}
          </p>
        </div>
        <GripVertical className="w-3.5 h-3.5 text-[#555552] group-hover:text-[#9B9A97] shrink-0 mt-0.5" />
      </div>

      {lead.stage === 'assumir_conversa' && lead.handoffSummary && (
        <p className="text-[11.5px] text-[#E9C298] bg-[#2E2219] border border-[#4D3424] rounded px-2 py-1.5 line-clamp-2 leading-snug">
          {lead.handoffSummary}
        </p>
      )}

      <div className="flex flex-wrap items-center gap-1.5">
        <DiagnosticBadge diagnostic={lead.diagnostic} compact />
        <span
          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium ${
            lead.aiActive
              ? 'bg-[#2E243B] text-[#C09EEB]'
              : 'bg-[#2F2F2F] text-[#9B9A97]'
          }`}
        >
          {lead.aiActive ? (
            <>
              <Bot className="w-3 h-3" /> IA ativa
            </>
          ) : (
            <>
              <PauseCircle className="w-3 h-3 text-[#E9B96E]" /> IA pausada
            </>
          )}
        </span>
        {lead.meetingScheduled && (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-[#1E2D3D] text-[#7BB5E8]">
            <CalendarCheck className="w-3 h-3" /> Reunião
          </span>
        )}
        {lead.dealClosed && (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-[#1F3329] text-[#7CC49A]">
            <BadgeCheck className="w-3 h-3" />
            {lead.dealValue ? `R$ ${lead.dealValue.toLocaleString('pt-BR')}` : 'Fechado'}
          </span>
        )}
      </div>

      {lead.dispatchError && (
        <div className="rounded bg-[#3B2322]/70 border border-[#593330] px-2 py-1.5 flex items-center justify-between gap-2">
          <span
            className="inline-flex items-center gap-1 text-[11px] text-[#F19A96] truncate"
            title={lead.dispatchError}
          >
            <AlertTriangle className="w-3 h-3 shrink-0" />
            Erro no disparo ({lead.dispatchAttempts ?? 3}x)
          </span>
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onRetryDispatch();
            }}
            className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-white/10 hover:bg-white/20 text-[10px] text-[#EFEFEF] shrink-0 cursor-pointer"
          >
            <RotateCcw className="w-2.5 h-2.5" />
            Reenviar
          </button>
        </div>
      )}

      <div className="pt-2 border-t border-[#303030] flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1 text-[11px] font-mono text-[#7F7E7A]">
          <Clock className="w-3 h-3" />
          {formatElapsed(lead.lastMessageMinutesAgo, lead.stage)}
        </span>

        <div className="flex items-center gap-1">
          <select
            value={lead.stage}
            onChange={(e) => onStageSelect(e.target.value as FunnelStage)}
            onClick={(e) => e.stopPropagation()}
            aria-label={`Mover ${lead.companyName} para coluna`}
            className="opacity-0 group-hover:opacity-100 focus-within:opacity-100 transition-opacity bg-[#1E1E1E] border border-[#333333] text-[11px] text-[#B4B4B2] rounded px-1.5 py-0.5 focus:outline-none focus:border-[#525252] max-w-[92px]"
          >
            {KANBAN_COLUMNS.map((c) => (
              <option key={c.id} value={c.id}>
                {c.title}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={onOpenChat}
            title="Abrir conversa"
            className="p-1 rounded bg-[#1E1E1E] hover:bg-white/[0.08] text-[#9B9A97] hover:text-[#EFEFEF] border border-[#333333] transition-colors cursor-pointer"
          >
            <MessageSquare className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}
