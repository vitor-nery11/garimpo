import { useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Ban,
  Bot,
  CalendarClock,
  CheckCircle2,
  Clock,
  Loader2,
  MessageSquare,
  MessageSquareOff,
  Pause,
  Play,
  RotateCcw,
  Save,
  Search,
  Send,
  Settings2,
  Sparkles,
  TrendingUp,
  Wand2,
  X,
} from 'lucide-react';
import { DiagnosticBadge } from '../components/DiagnosticBadge';
import { useGarimpo } from '../context/GarimpoContext';
import { garimpoApi } from '../services/api';
import type {
  FollowupCandidate,
  FollowupSettings,
  FollowupStatus,
  SilenceReason,
} from '../types/garimpo';

const DEFAULT_SETTINGS: FollowupSettings = {
  followupEnabled: false,
  followupNextDay: true,
  followupDelayHours: 24,
  maxFollowups: 3,
  followupAutoNoInterest: false,
  followupCadenceDays: [2, 5, 8],
  followupDailyQuota: 10,
  followupWindowStart: '14:00',
  followupWindowEnd: '17:30',
  followupAiEnabled: true,
  followupTemplates: [],
};

const CADENCE_PRESETS: Array<{ label: string; value: string; days: number[] }> = [
  { label: 'D+2 / D+5 / D+8 (Recomendado)', value: '2,5,8', days: [2, 5, 8] },
  { label: 'D+2 / D+4 / D+7', value: '2,4,7', days: [2, 4, 7] },
  { label: 'D+1 / D+3 / D+6', value: '1,3,6', days: [1, 3, 6] },
  { label: 'Dia seguinte clássico (D+1)', value: '', days: [] },
];

function cadenceToKey(days: number[]): string {
  if (!days || days.length === 0) return '';
  return days.join(',');
}

function formatWaitDuration(hours: number): string {
  if (hours < 1) return `${Math.max(1, Math.round(hours * 60))}m`;
  if (hours < 24) return `${Math.round(hours)}h`;
  const days = Math.floor(hours / 24);
  const remHours = Math.round(hours % 24);
  return remHours > 0 ? `${days}d ${remHours}h` : `${days}d`;
}

function formatShortDate(iso: string): string {
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit', year: '2-digit' });
}

function addDaysIso(days: number): string {
  const dt = new Date();
  dt.setDate(dt.getDate() + days);
  dt.setHours(14, 0, 0, 0);
  return dt.toISOString();
}

function SilenceBadge({ reason }: { reason: SilenceReason }) {
  if (reason === 'so_bot') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-[#2E243B] text-[#C09EEB]">
        <Bot className="w-3 h-3" />
        Só robô respondeu
      </span>
    );
  }
  if (reason === 'sumiu_conversa') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-[#392E1E] text-[#E9B96E]">
        <Clock className="w-3 h-3" />
        Sumiu na conversa
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-[#2B2B2B] text-[#DFDFDD]">
      <MessageSquareOff className="w-3 h-3 text-[#9B9A97]" />
      Sem resposta
    </span>
  );
}

export function FollowupPage() {
  const { backendMode, openLeadInChat, pushToast } = useGarimpo();
  const queryClient = useQueryClient();

  const [statusFilter, setStatusFilter] = useState<'all' | 'scheduled' | FollowupStatus>('ready');
  const [silenceFilter, setSilenceFilter] = useState<'all' | SilenceReason>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [configOpen, setConfigOpen] = useState(false);
  const [savingSettings, setSavingSettings] = useState(false);
  const [sendingId, setSendingId] = useState<string | null>(null);
  const [enqueuingBatch, setEnqueuingBatch] = useState(false);

  // Per-lead AI contextual draft & inline schedule popover state
  const [generatingDraftId, setGeneratingDraftId] = useState<string | null>(null);
  const [customDrafts, setCustomDrafts] = useState<
    Record<string, { text: string; meta: string }>
  >({});
  const [schedulingLeadId, setSchedulingLeadId] = useState<string | null>(null);
  const [scheduleDateInput, setScheduleDateInput] = useState<string>('');
  const [savingScheduleId, setSavingScheduleId] = useState<string | null>(null);

  const followupsQuery = useQuery({
    queryKey: ['followups'],
    queryFn: () => garimpoApi.getFollowupsOverview(),
    enabled: backendMode === 'api',
    refetchInterval: 15000,
  });

  const overview = followupsQuery.data;
  const [draftSettings, setDraftSettings] = useState<FollowupSettings>(DEFAULT_SETTINGS);

  useEffect(() => {
    if (overview?.settings) {
      setDraftSettings(overview.settings);
    }
  }, [overview?.settings]);

  const candidates = overview?.candidates ?? [];

  const filteredCandidates = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const reasonPriority: Record<SilenceReason, number> = {
      sumiu_conversa: 0,
      sem_resposta: 1,
      so_bot: 2,
    };
    return candidates
      .filter((c) => {
        if (statusFilter === 'scheduled') {
          if (!c.isScheduled) return false;
        } else if (statusFilter !== 'all' && c.status !== statusFilter) {
          return false;
        }
        if (silenceFilter !== 'all' && c.silenceReason !== silenceFilter) return false;
        if (q) {
          const hay = `${c.companyName} ${c.niche} ${c.city} ${c.phone}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      })
      .sort(
        (a, b) =>
          (reasonPriority[a.silenceReason] ?? 9) - (reasonPriority[b.silenceReason] ?? 9)
      );
  }, [candidates, statusFilter, silenceFilter, searchQuery]);

  const selectableInView = useMemo(
    () => filteredCandidates.filter((c) => c.status === 'ready' || c.status === 'waiting'),
    [filteredCandidates]
  );

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const selectAllReady = () => {
    setSelectedIds(candidates.filter((c) => c.status === 'ready').map((c) => c.leadId));
  };

  const invalidateAll = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['followups'] }),
      queryClient.invalidateQueries({ queryKey: ['leads'] }),
      queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
    ]);
  };

  const handleSaveSettings = async (next: FollowupSettings, toastTitle?: string) => {
    setSavingSettings(true);
    try {
      const saved = await garimpoApi.updateFollowupSettings(next);
      setDraftSettings(saved);
      await queryClient.invalidateQueries({ queryKey: ['followups'] });
      pushToast(
        toastTitle || 'Configurações da esteira salvas',
        saved.followupEnabled
          ? 'Follow-up automático ativo dentro da janela configurada.'
          : 'Follow-up automático pausado (você ainda pode disparar manualmente).',
        'success'
      );
    } catch (err) {
      pushToast(
        'Erro ao salvar configurações',
        err instanceof Error ? err.message : 'Tente novamente.',
        'warning'
      );
    } finally {
      setSavingSettings(false);
    }
  };

  const handleToggleAuto = () => {
    const next = { ...draftSettings, followupEnabled: !draftSettings.followupEnabled };
    setDraftSettings(next);
    void handleSaveSettings(
      next,
      next.followupEnabled
        ? 'Esteira automática de Follow-up ativada'
        : 'Esteira automática pausada'
    );
  };

  const handleBatchEnqueue = async () => {
    if (selectedIds.length === 0) return;
    setEnqueuingBatch(true);
    try {
      const res = await garimpoApi.enqueueFollowupsBatch(selectedIds);
      setSelectedIds([]);
      await invalidateAll();
      pushToast(
        `${res.enqueued_count} lembretes enfileirados`,
        'O Worker enviará um por um respeitando a cadência anti-ban.',
        'success'
      );
    } catch (err) {
      pushToast(
        'Erro ao enfileirar lembretes',
        err instanceof Error ? err.message : 'Tente novamente.',
        'warning'
      );
    } finally {
      setEnqueuingBatch(false);
    }
  };

  const handleGenerateAiDraft = async (cand: FollowupCandidate) => {
    setGeneratingDraftId(cand.leadId);
    try {
      const res = await garimpoApi.generateFollowupAiDraft(cand.leadId);
      setCustomDrafts((prev) => ({
        ...prev,
        [cand.leadId]: {
          text: res.message_text,
          meta: `${res.provider_used} · ${res.model_used}`,
        },
      }));
      pushToast(
        'Rascunho contextual gerado',
        `Mensagem criada lendo o histórico de ${cand.companyName}.`,
        'success'
      );
    } catch (err) {
      pushToast(
        'Erro ao gerar mensagem com IA',
        err instanceof Error ? err.message : 'Tente novamente.',
        'warning'
      );
    } finally {
      setGeneratingDraftId(null);
    }
  };

  const handleScheduleDate = async (leadId: string, isoDate: string | null) => {
    setSavingScheduleId(leadId);
    try {
      await garimpoApi.scheduleLeadFollowup(leadId, isoDate);
      setSchedulingLeadId(null);
      setScheduleDateInput('');
      await invalidateAll();
      pushToast(
        isoDate ? 'Retorno agendado' : 'Agendamento removido',
        isoDate
          ? `Lead entrará pronto automaticamente em ${formatShortDate(isoDate)}.`
          : 'Lead voltou para a cadência padrão.',
        'success'
      );
    } catch (err) {
      pushToast(
        'Erro ao agendar retorno',
        err instanceof Error ? err.message : 'Tente novamente.',
        'warning'
      );
    } finally {
      setSavingScheduleId(null);
    }
  };

  const handleSendNow = async (cand: FollowupCandidate) => {
    setSendingId(cand.leadId);
    try {
      const overrideText = customDrafts[cand.leadId]?.text;
      await garimpoApi.sendFollowupNow(cand.leadId, overrideText);
      setSelectedIds((prev) => prev.filter((id) => id !== cand.leadId));
      setCustomDrafts((prev) => {
        const next = { ...prev };
        delete next[cand.leadId];
        return next;
      });
      await invalidateAll();
      pushToast(
        `Lembrete #${cand.nextStep} enviado`,
        `${cand.companyName} recebeu a mensagem no WhatsApp.`,
        'success'
      );
    } catch (err) {
      pushToast(
        'Falha ao enviar lembrete',
        err instanceof Error ? err.message : 'Verifique a conexão do WhatsApp.',
        'warning'
      );
    } finally {
      setSendingId(null);
    }
  };

  const handleDismiss = async (cand: FollowupCandidate) => {
    try {
      await garimpoApi.dismissFollowupLead(cand.leadId);
      setSelectedIds((prev) => prev.filter((id) => id !== cand.leadId));
      await invalidateAll();
      pushToast(
        'Classificado como Sem interesse',
        `${cand.companyName} foi removido da esteira de follow-up.`,
        'info'
      );
    } catch (err) {
      pushToast(
        'Erro ao classificar lead',
        err instanceof Error ? err.message : 'Tente novamente.',
        'warning'
      );
    }
  };

  const cadenceSummary =
    draftSettings.followupCadenceDays.length > 0
      ? draftSettings.followupCadenceDays.map((d) => `D+${d}`).join(' -> ')
      : 'Dia seguinte (D+1)';

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4 pb-5 border-b border-[#2B2B2B]">
        <div>
          <h2 className="text-[26px] font-semibold tracking-[-0.02em] text-[#EFEFEF] leading-tight">
            Esteira de Follow-up
          </h2>
          <p className="text-[13.5px] text-[#9B9A97] mt-1">
            Cadência espaçada ({cadenceSummary}), mensagens por nicho, contexto real com IA e agenda de retorno.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setConfigOpen((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium bg-[#202020] hover:bg-[#2A2A2A] text-[#DFDFDD] border border-[#323232] transition-colors cursor-pointer"
          >
            <Settings2 className="w-3.5 h-3.5 text-[#9B9A97]" />
            Regras & Templates
          </button>

          <button
            type="button"
            disabled={savingSettings || backendMode !== 'api'}
            onClick={handleToggleAuto}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors cursor-pointer disabled:opacity-50 ${
              draftSettings.followupEnabled
                ? 'bg-[#1F3329] hover:bg-[#264033] text-[#7CC49A] border border-[#2F5241]'
                : 'bg-[#EBEBEB] hover:bg-white text-[#191919]'
            }`}
          >
            {draftSettings.followupEnabled ? (
              <>
                <Pause className="w-3.5 h-3.5" />
                Automático: Ligado
              </>
            ) : (
              <>
                <Play className="w-3.5 h-3.5" />
                Ativar Automático
              </>
            )}
          </button>
        </div>
      </div>

      {/* Collapsible Follow-up Rules & Templates Editor */}
      {configOpen && (
        <div className="rounded-lg bg-[#202020] border border-[#2F2F2F] p-4 space-y-4">
          <div className="flex items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-semibold text-[#EFEFEF]">
                Regras da Esteira, Cota Reservada & IA Contextual
              </h3>
              <p className="text-xs text-[#8A8985]">
                Respeita janela de horário, cota reservada contra prospecção da manhã e intervalo anti-ban.
              </p>
            </div>
            <button
              type="button"
              disabled={savingSettings}
              onClick={() => void handleSaveSettings(draftSettings)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-[#EBEBEB] hover:bg-white text-[#191919] text-xs font-medium cursor-pointer disabled:opacity-50"
            >
              <Save className="w-3.5 h-3.5" />
              {savingSettings ? 'Salvando...' : 'Salvar regras'}
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="rounded-md bg-[#191919] border border-[#2D2D2D] p-3 space-y-1">
              <label className="block text-[11px] text-[#8A8985]">
                Cadência espaçada (dias)
              </label>
              <select
                value={cadenceToKey(draftSettings.followupCadenceDays)}
                onChange={(e) => {
                  const preset = CADENCE_PRESETS.find((p) => p.value === e.target.value);
                  setDraftSettings((prev) => ({
                    ...prev,
                    followupCadenceDays: preset ? preset.days : [],
                    maxFollowups:
                      preset && preset.days.length > 0
                        ? Math.max(prev.maxFollowups, preset.days.length)
                        : prev.maxFollowups,
                  }));
                }}
                className="w-full bg-[#242424] border border-[#343434] rounded px-2 py-1 text-xs text-[#EFEFEF]"
              >
                {CADENCE_PRESETS.map((p) => (
                  <option key={p.value || 'classic'} value={p.value}>
                    {p.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="rounded-md bg-[#191919] border border-[#2D2D2D] p-3 space-y-1">
              <label className="block text-[11px] text-[#8A8985]">
                Máximo de toques / lead
              </label>
              <select
                value={draftSettings.maxFollowups}
                onChange={(e) =>
                  setDraftSettings((prev) => ({
                    ...prev,
                    maxFollowups: Number(e.target.value),
                  }))
                }
                className="w-full bg-[#242424] border border-[#343434] rounded px-2 py-1 text-xs text-[#EFEFEF]"
              >
                <option value={1}>1 toque</option>
                <option value={2}>2 toques</option>
                <option value={3}>3 toques (Recomendado)</option>
                <option value={4}>4 toques</option>
              </select>
            </div>

            <div className="rounded-md bg-[#191919] border border-[#2D2D2D] p-3 space-y-1">
              <label className="block text-[11px] text-[#8A8985]">
                Cota reservada/dia (follow-up)
              </label>
              <input
                type="number"
                min={0}
                max={60}
                value={draftSettings.followupDailyQuota}
                onChange={(e) =>
                  setDraftSettings((prev) => ({
                    ...prev,
                    followupDailyQuota: Math.max(0, Number(e.target.value) || 0),
                  }))
                }
                className="w-full bg-[#242424] border border-[#343434] rounded px-2 py-1 text-xs text-[#EFEFEF] font-mono"
              />
              <p className="text-[10.5px] text-[#6F6E69]">
                0 = cota compartilhada; ex: 10 reserva 10 envios do limite diário.
              </p>
            </div>

            <div className="rounded-md bg-[#191919] border border-[#2D2D2D] p-3 space-y-1">
              <label className="block text-[11px] text-[#8A8985]">
                Janela dedicada de follow-up
              </label>
              <div className="flex items-center gap-1.5">
                <input
                  type="time"
                  value={draftSettings.followupWindowStart}
                  onChange={(e) =>
                    setDraftSettings((prev) => ({
                      ...prev,
                      followupWindowStart: e.target.value,
                    }))
                  }
                  className="flex-1 bg-[#242424] border border-[#343434] rounded px-1.5 py-1 text-xs text-[#EFEFEF] font-mono"
                />
                <span className="text-[11px] text-[#6F6E69]">até</span>
                <input
                  type="time"
                  value={draftSettings.followupWindowEnd}
                  onChange={(e) =>
                    setDraftSettings((prev) => ({
                      ...prev,
                      followupWindowEnd: e.target.value,
                    }))
                  }
                  className="flex-1 bg-[#242424] border border-[#343434] rounded px-1.5 py-1 text-xs text-[#EFEFEF] font-mono"
                />
              </div>
              <p className="text-[10.5px] text-[#6F6E69]">
                Vazio = usa o horário comercial geral.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <label className="rounded-md bg-[#191919] border border-[#2D2D2D] p-3 flex items-start gap-2.5 cursor-pointer">
              <input
                type="checkbox"
                checked={draftSettings.followupAiEnabled}
                onChange={(e) =>
                  setDraftSettings((prev) => ({
                    ...prev,
                    followupAiEnabled: e.target.checked,
                  }))
                }
                className="mt-0.5 accent-[#7BB5E8]"
              />
              <div>
                <div className="text-xs font-medium text-[#EFEFEF]">
                  IA contextual para "Sumiu na conversa"
                </div>
                <div className="text-[11px] text-[#8A8985] mt-0.5">
                  Lê o histórico real via Groq/Gemini e escreve um follow-up sob medida.
                </div>
              </div>
            </label>

            <label className="rounded-md bg-[#191919] border border-[#2D2D2D] p-3 flex items-start gap-2.5 cursor-pointer">
              <input
                type="checkbox"
                checked={draftSettings.followupNextDay}
                onChange={(e) =>
                  setDraftSettings((prev) => ({ ...prev, followupNextDay: e.target.checked }))
                }
                className="mt-0.5 accent-[#7CC49A]"
              />
              <div>
                <div className="text-xs font-medium text-[#EFEFEF]">
                  Nunca repetir no mesmo dia
                </div>
                <div className="text-[11px] text-[#8A8985] mt-0.5">
                  Evita dois disparos seguidos no mesmo dia para o mesmo lead.
                </div>
              </div>
            </label>

            <label className="rounded-md bg-[#191919] border border-[#2D2D2D] p-3 flex items-start gap-2.5 cursor-pointer">
              <input
                type="checkbox"
                checked={draftSettings.followupAutoNoInterest}
                onChange={(e) =>
                  setDraftSettings((prev) => ({
                    ...prev,
                    followupAutoNoInterest: e.target.checked,
                  }))
                }
                className="mt-0.5 accent-[#F2A36B]"
              />
              <div>
                <div className="text-xs font-medium text-[#EFEFEF]">
                  Auto "Sem interesse"
                </div>
                <div className="text-[11px] text-[#8A8985] mt-0.5">
                  Encerra automaticamente após o último toque sem retorno.
                </div>
              </div>
            </label>
          </div>

          {draftSettings.followupTemplates.length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
              {draftSettings.followupTemplates.map((tpl, idx) => (
                <div key={tpl.id} className="space-y-1">
                  <label className="block text-xs font-medium text-[#BDBDBA]">
                    {tpl.label}
                  </label>
                  <textarea
                    rows={3}
                    value={tpl.content}
                    onChange={(e) =>
                      setDraftSettings((prev) => ({
                        ...prev,
                        followupTemplates: prev.followupTemplates.map((item, i) =>
                          i === idx ? { ...item, content: e.target.value } : item
                        ),
                      }))
                    }
                    className="w-full rounded-md bg-[#191919] border border-[#303030] p-2.5 text-xs text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
                  />
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Status & Recovery KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
        <StatusCard
          active={statusFilter === 'ready'}
          onClick={() => setStatusFilter('ready')}
          label="Prontos hoje"
          value={overview?.readyCount ?? 0}
          accent="text-[#7CC49A]"
          hint={`Enviados hoje: ${overview?.followupsSentToday ?? 0}`}
        />
        <StatusCard
          active={statusFilter === 'queued'}
          onClick={() => setStatusFilter('queued')}
          label="Na fila anti-ban"
          value={overview?.queuedCount ?? 0}
          accent="text-[#7BB5E8]"
          hint="Saindo na cadência"
        />
        <StatusCard
          active={statusFilter === 'scheduled'}
          onClick={() => setStatusFilter('scheduled')}
          label="Data combinada"
          value={overview?.scheduledCount ?? 0}
          accent="text-[#C09EEB]"
          hint="Retornos agendados"
        />
        <StatusCard
          active={statusFilter === 'waiting'}
          onClick={() => setStatusFilter('waiting')}
          label="Aguardando prazo"
          value={overview?.waitingCount ?? 0}
          accent="text-[#E9B96E]"
          hint="Dentro da cadência"
        />
        <StatusCard
          active={statusFilter === 'completed'}
          onClick={() => setStatusFilter('completed')}
          label="Ciclo concluído"
          value={overview?.completedCount ?? 0}
          accent="text-[#9B9A97]"
          hint="Limite de toques atingido"
        />
        <div className="rounded-lg border border-[#2C2C2C] bg-[#202020] p-2.5 flex flex-col justify-between">
          <div className="flex items-center justify-between text-[11.5px] text-[#9B9A97]">
            <span>Recuperação</span>
            <TrendingUp className="w-3.5 h-3.5 text-[#7CC49A]" />
          </div>
          <p className="text-xl font-semibold font-mono mt-0.5 text-[#7CC49A]">
            {overview?.recoveryRate ?? 0}%
          </p>
          <p className="text-[10.5px] text-[#6F6E69] mt-0.5">
            {overview?.recoveredCount ?? 0} lead(s) responderam
          </p>
        </div>
      </div>

      {/* Action & Filter Toolbar */}
      <div className="rounded-lg bg-[#202020] border border-[#2C2C2C] overflow-hidden">
        <div className="px-4 py-3 border-b border-[#2B2B2B] flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {(['all', 'sumiu_conversa', 'sem_resposta', 'so_bot'] as const).map((key) => {
              const countForReason = candidates.filter((c) => {
                const matchesStatus =
                  statusFilter === 'all'
                    ? true
                    : statusFilter === 'scheduled'
                      ? c.isScheduled
                      : c.status === statusFilter;
                return matchesStatus && (key === 'all' || c.silenceReason === key);
              }).length;
              const labels: Record<typeof key, string> = {
                all: `Todos (${countForReason})`,
                sumiu_conversa: `Sumiu (${countForReason})`,
                sem_resposta: `Sem resposta (${countForReason})`,
                so_bot: `Só robô (${countForReason})`,
              };
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => setSilenceFilter(key)}
                  className={`px-2.5 py-1 rounded text-xs transition-colors cursor-pointer ${
                    silenceFilter === key
                      ? 'bg-white/[0.1] text-[#EFEFEF] font-medium'
                      : 'text-[#8A8985] hover:text-[#EFEFEF] hover:bg-white/[0.04]'
                  }`}
                >
                  {labels[key]}
                </button>
              );
            })}
            <button
              type="button"
              onClick={() => setStatusFilter('all')}
              className={`px-2.5 py-1 rounded text-xs transition-colors cursor-pointer ${
                statusFilter === 'all'
                  ? 'bg-white/[0.1] text-[#EFEFEF] font-medium'
                  : 'text-[#8A8985] hover:text-[#EFEFEF] hover:bg-white/[0.04]'
              }`}
            >
              Ver todos ({candidates.length})
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-[#6F6E69] absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Buscar empresa, nicho..."
                className="pl-8 pr-2.5 py-1 rounded-md bg-[#191919] border border-[#2F2F2F] text-xs text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252] w-48"
              />
            </div>
            {(overview?.readyCount ?? 0) > 0 && (
              <button
                type="button"
                onClick={selectAllReady}
                className="px-2.5 py-1 rounded bg-white/[0.06] hover:bg-white/[0.12] text-xs text-[#DFDFDD] cursor-pointer"
              >
                Selecionar prontos ({overview?.readyCount ?? 0})
              </button>
            )}
            <button
              type="button"
              disabled={selectedIds.length === 0 || enqueuingBatch}
              onClick={() => void handleBatchEnqueue()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-[#EBEBEB] hover:bg-white disabled:opacity-40 text-[#191919] text-xs font-medium transition-colors cursor-pointer"
            >
              {enqueuingBatch ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <RotateCcw className="w-3.5 h-3.5" />
              )}
              Enfileirar lembretes ({selectedIds.length})
            </button>
          </div>
        </div>

        {/* Leads List */}
        <div className="divide-y divide-[#282828]">
          {followupsQuery.isLoading ? (
            <div className="p-10 text-center text-xs text-[#7F7E7A] flex items-center justify-center gap-2">
              <Loader2 className="w-4 h-4 animate-spin" />
              Carregando esteira de follow-up...
            </div>
          ) : filteredCandidates.length === 0 ? (
            <div className="p-10 text-center space-y-1.5">
              <CheckCircle2 className="w-6 h-6 text-[#4DAB9A] mx-auto opacity-75" />
              <p className="text-sm font-medium text-[#DFDFDD]">
                Nenhum lead pendente nesse filtro
              </p>
              <p className="text-xs text-[#7F7E7A]">
                Os leads sem resposta entram automaticamente conforme a cadência ({cadenceSummary}) ou data combinada.
              </p>
            </div>
          ) : (
            filteredCandidates.map((cand) => {
              const isSelected = selectedIds.includes(cand.leadId);
              const canSelect = cand.status === 'ready' || cand.status === 'waiting';
              const isSending = sendingId === cand.leadId;
              const isGenerating = generatingDraftId === cand.leadId;
              const aiDraft = customDrafts[cand.leadId];
              const isScheduling = schedulingLeadId === cand.leadId;

              return (
                <div
                  key={cand.leadId}
                  className="p-4 hover:bg-white/[0.015] transition-colors flex flex-col lg:flex-row lg:items-start justify-between gap-4"
                >
                  <div className="flex items-start gap-3 min-w-0 flex-1">
                    <input
                      type="checkbox"
                      disabled={!canSelect}
                      checked={isSelected}
                      onChange={() => toggleSelect(cand.leadId)}
                      aria-label={`Selecionar ${cand.companyName}`}
                      className="mt-1 w-4 h-4 rounded accent-[#7CC49A] cursor-pointer disabled:opacity-30"
                    />

                    <div className="min-w-0 flex-1 space-y-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-[14px] font-medium text-[#EFEFEF] truncate">
                          {cand.companyName}
                        </span>
                        <DiagnosticBadge diagnostic={cand.diagnostic} compact />
                        <SilenceBadge reason={cand.silenceReason} />
                        {cand.nextFollowupAt && (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-[#2C223B] text-[#C8A6F5] border border-[#42325A]">
                            <CalendarClock className="w-3 h-3" />
                            Agendado p/ {formatShortDate(cand.nextFollowupAt)}
                          </span>
                        )}
                        <span className="px-2 py-0.5 rounded bg-[#262626] text-[11px] font-mono text-[#9B9A97]">
                          Toques: {cand.followupCount}/{cand.maxFollowups}
                        </span>
                        <span className="inline-flex items-center gap-1 text-[11px] font-mono text-[#8A8985]">
                          <Clock className="w-3 h-3" />
                          há {formatWaitDuration(cand.hoursSinceLastOutbound)}
                        </span>
                      </div>

                      <p className="text-xs text-[#7F7E7A]">
                        {cand.niche} · {cand.city}
                      </p>

                      {cand.status !== 'completed' && (
                        <div className="rounded-md bg-[#191919] border border-[#2C2C2C] px-3 py-2 space-y-1.5">
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-1.5 text-[11px] font-medium text-[#9ED4B4]">
                              <Sparkles className="w-3 h-3" />
                              {aiDraft
                                ? `Rascunho IA (${aiDraft.meta})`
                                : `Próxima mensagem (Toque #${cand.nextStep}):`}
                            </div>
                            {aiDraft && (
                              <button
                                type="button"
                                onClick={() =>
                                  setCustomDrafts((prev) => {
                                    const next = { ...prev };
                                    delete next[cand.leadId];
                                    return next;
                                  })
                                }
                                className="text-[11px] text-[#8A8985] hover:text-[#EFEFEF] inline-flex items-center gap-0.5 cursor-pointer"
                              >
                                <X className="w-3 h-3" />
                                Usar padrão
                              </button>
                            )}
                          </div>
                          {aiDraft ? (
                            <textarea
                              rows={3}
                              value={aiDraft.text}
                              onChange={(e) =>
                                setCustomDrafts((prev) => ({
                                  ...prev,
                                  [cand.leadId]: { ...aiDraft, text: e.target.value },
                                }))
                              }
                              className="w-full rounded bg-[#141414] border border-[#323232] p-2 text-xs text-[#EFEFEF] leading-relaxed focus:outline-none focus:border-[#525252]"
                            />
                          ) : (
                            <p className="text-xs text-[#D4D4D2] leading-relaxed">
                              {cand.previewMessage}
                            </p>
                          )}
                        </div>
                      )}

                      {isScheduling && (
                        <div className="rounded-md bg-[#1B1922] border border-[#382D4D] p-2.5 flex flex-wrap items-center gap-2">
                          <span className="text-[11px] font-medium text-[#C8A6F5]">
                            Agendar retorno:
                          </span>
                          <button
                            type="button"
                            disabled={savingScheduleId === cand.leadId}
                            onClick={() => void handleScheduleDate(cand.leadId, addDaysIso(7))}
                            className="px-2 py-1 rounded bg-[#282236] hover:bg-[#352C47] text-[11px] text-[#EFEFEF] cursor-pointer"
                          >
                            +7 dias
                          </button>
                          <button
                            type="button"
                            disabled={savingScheduleId === cand.leadId}
                            onClick={() => void handleScheduleDate(cand.leadId, addDaysIso(15))}
                            className="px-2 py-1 rounded bg-[#282236] hover:bg-[#352C47] text-[11px] text-[#EFEFEF] cursor-pointer"
                          >
                            +15 dias
                          </button>
                          <button
                            type="button"
                            disabled={savingScheduleId === cand.leadId}
                            onClick={() => void handleScheduleDate(cand.leadId, addDaysIso(30))}
                            className="px-2 py-1 rounded bg-[#282236] hover:bg-[#352C47] text-[11px] text-[#EFEFEF] cursor-pointer"
                          >
                            +1 mês
                          </button>
                          <input
                            type="date"
                            value={scheduleDateInput}
                            onChange={(e) => setScheduleDateInput(e.target.value)}
                            className="px-2 py-1 rounded bg-[#141414] border border-[#382D4D] text-[11px] text-[#EFEFEF]"
                          />
                          <button
                            type="button"
                            disabled={!scheduleDateInput || savingScheduleId === cand.leadId}
                            onClick={() =>
                              void handleScheduleDate(
                                cand.leadId,
                                new Date(`${scheduleDateInput}T14:00:00`).toISOString()
                              )
                            }
                            className="px-2 py-1 rounded bg-[#EBEBEB] hover:bg-white disabled:opacity-40 text-[#191919] text-[11px] font-medium cursor-pointer"
                          >
                            Salvar data
                          </button>
                          {cand.nextFollowupAt && (
                            <button
                              type="button"
                              disabled={savingScheduleId === cand.leadId}
                              onClick={() => void handleScheduleDate(cand.leadId, null)}
                              className="px-2 py-1 rounded bg-[#2A1D1D] text-[#F19A96] text-[11px] cursor-pointer"
                            >
                              Limpar data
                            </button>
                          )}
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5 shrink-0 pl-7 lg:pl-0">
                    {cand.status !== 'completed' && cand.status !== 'queued' && (
                      <>
                        <button
                          type="button"
                          disabled={isGenerating || backendMode !== 'api'}
                          onClick={() => void handleGenerateAiDraft(cand)}
                          title="Gerar mensagem personalizada com IA lendo o histórico da conversa"
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md bg-[#221D2D] hover:bg-[#2E2640] border border-[#3E3254] text-xs font-medium text-[#C8A6F5] transition-colors cursor-pointer disabled:opacity-50"
                        >
                          {isGenerating ? (
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          ) : (
                            <Wand2 className="w-3.5 h-3.5" />
                          )}
                          Gerar com IA
                        </button>

                        <button
                          type="button"
                          disabled={isSending}
                          onClick={() => void handleSendNow(cand)}
                          className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md bg-white/[0.08] hover:bg-white/[0.15] text-xs font-medium text-[#EFEFEF] transition-colors cursor-pointer disabled:opacity-50"
                        >
                          {isSending ? (
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          ) : (
                            <Send className="w-3.5 h-3.5" />
                          )}
                          Enviar agora
                        </button>
                      </>
                    )}

                    {cand.status === 'queued' && (
                      <span className="px-2.5 py-1.5 rounded-md bg-[#1E2D3D] text-[#7BB5E8] text-xs font-medium">
                        Na fila anti-ban
                      </span>
                    )}

                    <button
                      type="button"
                      onClick={() => {
                        setSchedulingLeadId(isScheduling ? null : cand.leadId);
                        setScheduleDateInput(
                          cand.nextFollowupAt ? cand.nextFollowupAt.slice(0, 10) : ''
                        );
                      }}
                      title="Agendar data combinada para retorno"
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md bg-[#191919] hover:bg-white/[0.08] border border-[#303030] text-xs text-[#C8A6F5] cursor-pointer"
                    >
                      <CalendarClock className="w-3.5 h-3.5" />
                      Agendar
                    </button>

                    <button
                      type="button"
                      onClick={() => openLeadInChat(cand.leadId)}
                      title="Abrir conversa"
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md bg-[#191919] hover:bg-white/[0.08] border border-[#303030] text-xs text-[#B4B4B2] hover:text-[#EFEFEF] cursor-pointer"
                    >
                      <MessageSquare className="w-3.5 h-3.5" />
                      Chat
                    </button>

                    <button
                      type="button"
                      onClick={() => void handleDismiss(cand)}
                      title="Classificar como Sem interesse"
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md bg-[#2A1D1D] hover:bg-[#3B2322] border border-[#472B29] text-xs text-[#F19A96] cursor-pointer"
                    >
                      <Ban className="w-3.5 h-3.5" />
                      Sem interesse
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>

        {selectableInView.length > 0 && selectedIds.length > 0 && (
          <div className="px-4 py-2.5 border-t border-[#2B2B2B] bg-[#1C1C1C] text-xs text-[#9B9A97] flex items-center justify-between">
            <span>{selectedIds.length} lead(s) selecionado(s) para reenvio</span>
            <button
              type="button"
              onClick={() => setSelectedIds([])}
              className="text-[#DFDFDD] hover:underline cursor-pointer"
            >
              Limpar seleção
            </button>
          </div>
        )}
      </div>
      {selectedIds.length > 0 && (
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
              disabled={enqueuingBatch}
              onClick={() => void handleBatchEnqueue()}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-[#EBEBEB] hover:bg-white disabled:opacity-50 text-[#191919] font-medium text-xs transition-colors cursor-pointer"
            >
              {enqueuingBatch ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <RotateCcw className="w-3.5 h-3.5" />
              )}
              Enfileirar lembretes
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function StatusCard({
  active,
  onClick,
  label,
  value,
  accent,
  hint,
}: {
  active: boolean;
  onClick: () => void;
  label: string;
  value: number;
  accent: string;
  hint: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`text-left rounded-lg border p-2.5 transition-colors cursor-pointer ${
        active
          ? 'bg-[#262626] border-[#4A4A4A]'
          : 'bg-[#202020] border-[#2C2C2C] hover:border-[#3A3A3A]'
      }`}
    >
      <p className="text-[11.5px] text-[#9B9A97]">{label}</p>
      <p className={`text-xl font-semibold font-mono mt-0.5 ${accent}`}>{value}</p>
      <p className="text-[10.5px] text-[#6F6E69] mt-0.5">{hint}</p>
    </button>
  );
}
