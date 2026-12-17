import { useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  BadgeCheck,
  CalendarCheck,
  Clock,
  DollarSign,
  Loader2,
  MessageCircle,
  Pause,
  Play,
  Plus,
  Radar,
  RotateCcw,
  Send,
  ShieldCheck,
  TrendingUp,
  UserCheck,
  Users,
} from 'lucide-react';
import { DiagnosticBadge } from '../components/DiagnosticBadge';
import { SalesFunnelChart } from '../components/dashboard/SalesFunnelChart';
import { formatCountdown } from '../components/Layout';
import { useGarimpo } from '../context/GarimpoContext';

const BRL_FORMATTER = new Intl.NumberFormat('pt-BR', {
  style: 'currency',
  currency: 'BRL',
});

function formatCurrencyBRL(value: number): string {
  return BRL_FORMATTER.format(Number.isFinite(value) ? value : 0);
}

export function DashboardPage() {
  const {
    leads,
    hotLeads,
    dailyStats,
    integrationErrors,
    responseRate,
    workerRunning,
    toggleWorker,
    nextDispatchSeconds,
    isWithinBusinessHours,
    brainConfig,
    connectionConfig,
    openLeadInChat,
    retryLeadDispatch,
    retryAllDlqLeads,
    setActiveTab,
  } = useGarimpo();

  const [recoveringDlq, setRecoveringDlq] = useState(false);

  const handleRecoverAllDlq = async () => {
    setRecoveringDlq(true);
    try {
      await retryAllDlqLeads();
    } finally {
      setRecoveringDlq(false);
    }
  };

  const failedLeads = leads.filter((l) => Boolean(l.dispatchError));
  const hasTelemetryAlerts =
    integrationErrors.failedDispatchesCount > 0 ||
    integrationErrors.aiErrorsToday > 0 ||
    integrationErrors.evolutionErrorsToday > 0;

  const workerActuallySending =
    workerRunning && isWithinBusinessHours && connectionConfig.whatsappConnected;

  const statusIndicator = !connectionConfig.whatsappConnected
    ? {
        label: 'WhatsApp desconectado',
        badge: 'bg-[#3B2322] text-[#F19A96]',
        dot: 'bg-[#E16F64]',
      }
    : !workerRunning
      ? {
          label: 'Pausado manualmente',
          badge: 'bg-[#392E1E] text-[#E9B96E]',
          dot: 'bg-[#DFAB01]',
        }
      : !isWithinBusinessHours
        ? {
            label: `Fora da janela (${brainConfig.allowedStartTime}–${brainConfig.allowedEndTime})`,
            badge: 'bg-[#392E1E] text-[#E9B96E]',
            dot: 'bg-[#DFAB01]',
          }
        : {
            label: `Próximo disparo em ${formatCountdown(nextDispatchSeconds)}`,
            badge: 'bg-[#1F3329] text-[#7CC49A]',
            dot: 'bg-[#4DAB9A]',
          };

  const dailyCapacityPct = Math.min(
    100,
    Math.round(
      (dailyStats.messagesSentToday / Math.max(1, brainConfig.maxDailyMessages)) * 100
    )
  );

  return (
    <div className="space-y-8">
      {/* Page Header */}
      <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4 pb-6 border-b border-[#2B2B2B]">
        <div>
          <h2 className="text-[26px] font-semibold tracking-[-0.02em] text-[#EFEFEF] leading-tight">
            Visão Geral
          </h2>
          <p className="text-[13.5px] text-[#9B9A97] mt-1">
            Ritmo da prospecção, cota anti-ban e leads prontos para fechamento.
          </p>
        </div>

        {/* Minimal Worker Control Bar */}
        <div className="flex flex-wrap items-center gap-2.5">
          <span
            className={`inline-flex items-center gap-2 px-2.5 py-1.5 rounded-md text-xs font-mono ${statusIndicator.badge}`}
          >
            <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${statusIndicator.dot}`} />
            {statusIndicator.label}
          </span>

          <span className="px-2.5 py-1.5 rounded-md bg-[#202020] border border-[#2F2F2F] text-xs font-mono text-[#9B9A97]">
            Cota {dailyStats.messagesSentToday}/{brainConfig.maxDailyMessages} ({dailyCapacityPct}%)
          </span>

          <button
            type="button"
            onClick={toggleWorker}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors cursor-pointer ${
              workerRunning
                ? 'bg-[#2A2A2A] hover:bg-[#343434] text-[#EFEFEF] border border-[#3A3A3A]'
                : 'bg-[#EBEBEB] hover:bg-white text-[#191919]'
            }`}
          >
            {workerRunning ? (
              <>
                <Pause className="w-3.5 h-3.5" />
                Pausar Worker
              </>
            ) : (
              <>
                <Play className="w-3.5 h-3.5" />
                Iniciar Worker
              </>
            )}
          </button>
        </div>
      </div>

      {/* Warning Callout if WhatsApp Disconnected */}
      {!connectionConfig.whatsappConnected && (
        <div className="rounded-lg border border-[#472B29] bg-[#261B1A] px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 text-[13px] text-[#F19A96]">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>
              WhatsApp desconectado. Os disparos automáticos permanecem pausados até o pareamento.
            </span>
          </div>
          <button
            type="button"
            onClick={() => setActiveTab('conexoes')}
            className="text-xs font-medium px-2.5 py-1.5 rounded-md bg-white/[0.08] hover:bg-white/[0.14] text-[#EFEFEF] transition-colors shrink-0 cursor-pointer"
          >
            Conectar WhatsApp
          </button>
        </div>
      )}

      {/* Integration Telemetry & DLQ Alert Callout */}
      {hasTelemetryAlerts && (
        <div className="rounded-lg border border-[#47381F] bg-[#241E15] px-4 py-3 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2 text-[13px] text-[#E9B96E]">
            <div className="flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span className="font-medium">Alertas de operação hoje</span>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
              {integrationErrors.failedDispatchesCount > 0 && (
                <span className="px-2 py-0.5 rounded bg-[#3B2322] text-[#F19A96]">
                  {integrationErrors.failedDispatchesCount} falha(s) de disparo (DLQ)
                </span>
              )}
              {integrationErrors.aiErrorsToday > 0 && (
                <span className="px-2 py-0.5 rounded bg-[#392E1E] text-[#E9B96E]">
                  {integrationErrors.aiErrorsToday} erro(s) IA
                </span>
              )}
              {integrationErrors.evolutionErrorsToday > 0 && (
                <span className="px-2 py-0.5 rounded bg-[#392E1E] text-[#E9B96E]">
                  {integrationErrors.evolutionErrorsToday} erro(s) WhatsApp
                </span>
              )}
            </div>
          </div>

          {failedLeads.length > 0 && (
            <div className="space-y-2">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs text-[#B4B4B2]">
                <span>
                  {failedLeads.length} lead(s) parado(s) na fila de erros (DLQ) após falha de envio.
                  Eles não foram perdidos — clique ao lado para devolver todos para &ldquo;Na Fila&rdquo;.
                </span>
                <button
                  type="button"
                  disabled={recoveringDlq}
                  onClick={() => void handleRecoverAllDlq()}
                  className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-md bg-[#EBEBEB] hover:bg-white disabled:opacity-50 text-[#191919] font-medium text-xs shrink-0 transition-colors cursor-pointer"
                >
                  {recoveringDlq ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <RotateCcw className="w-3.5 h-3.5" />
                  )}
                  Recuperar todos ({failedLeads.length}) para a fila
                </button>
              </div>
              <div className="divide-y divide-[#332A1C] rounded-md border border-[#332A1C] bg-[#1B1813]">
                {failedLeads.slice(0, 4).map((lead) => (
                  <div
                    key={lead.id}
                    className="px-3 py-2 flex items-center justify-between gap-3 text-xs"
                  >
                    <div className="min-w-0">
                      <span className="font-medium text-[#EFEFEF]">{lead.companyName}</span>
                      <span className="text-[#9B9A97] ml-2 truncate">{lead.dispatchError}</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => void retryLeadDispatch(lead.id)}
                      className="px-2.5 py-1 rounded bg-white/[0.08] hover:bg-white/[0.14] text-[#EFEFEF] shrink-0 cursor-pointer"
                    >
                      Tentar novamente
                    </button>
                  </div>
                ))}
                {failedLeads.length > 4 && (
                  <div className="px-3 py-1.5 text-[11px] text-[#8A8985]">
                    + {failedLeads.length - 4} outro(s) lead(s) aguardando recuperação em lote.
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* KPI Strip — 9 Indicadores Principais */}
      <section className="space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          <MetricCard
            title="Total de leads captados"
            value={String(dailyStats.totalLeads)}
            subtitle="Base total no sistema"
            icon={Users}
          />
          <MetricCard
            title="Leads captados hoje"
            value={String(dailyStats.leadsCapturedToday)}
            subtitle="Adicionados hoje no sistema"
            icon={Radar}
          />
          <MetricCard
            title="Leads contatados"
            value={String(dailyStats.contactedLeadsCount)}
            subtitle={`${dailyStats.messagesSentToday} msgs enviadas hoje`}
            icon={Send}
          />
          <MetricCard
            title="Leads não contatados"
            value={String(dailyStats.uncontactedLeadsCount)}
            subtitle="Aguardando disparo na fila"
            icon={Clock}
          />
          <MetricCard
            title="Resposta humana real"
            value={`${dailyStats.humanResponseRate ?? dailyStats.overallResponseRate}%`}
            subtitle={
              (dailyStats.botOnlyLeadsCount ?? 0) > 0
                ? `${dailyStats.humanRepliedLeadsCount ?? dailyStats.repliedLeadsCount} humanos · ${dailyStats.botOnlyLeadsCount} só bot/URA`
                : `${dailyStats.humanRepliedLeadsCount ?? dailyStats.repliedLeadsCount} responderam · hoje: ${responseRate}%`
            }
            icon={TrendingUp}
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
          <MetricCard
            title="Transferidos para humano"
            value={String(dailyStats.transferredToHumanCount)}
            subtitle={`${hotLeads.length} aguardando assumir agora`}
            icon={UserCheck}
            highlight={hotLeads.length > 0}
          />
          <MetricCard
            title="Reuniões agendadas"
            value={String(dailyStats.meetingsScheduledCount)}
            subtitle="Marcadas no chat ou funil"
            icon={CalendarCheck}
          />
          <MetricCard
            title="Fechamentos"
            value={String(dailyStats.closedDealsCount)}
            subtitle="Contratos fechados"
            icon={BadgeCheck}
          />
          <MetricCard
            title="Receita"
            value={formatCurrencyBRL(dailyStats.totalRevenue)}
            subtitle={
              dailyStats.closedDealsCount > 0
                ? `Ticket médio ${formatCurrencyBRL(dailyStats.totalRevenue / dailyStats.closedDealsCount)}`
                : 'Soma dos fechamentos'
            }
            icon={DollarSign}
          />
        </div>
      </section>

      {/* Urgency Callout Section */}
      <section className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <h3 className="text-[15px] font-semibold text-[#EFEFEF]">
              Fila de urgência
            </h3>
            <span className="px-1.5 py-0.5 rounded text-[11px] font-medium bg-[#3D281D] text-[#F2A36B] leading-none">
              {hotLeads.length}
            </span>
          </div>

          <button
            type="button"
            onClick={() => setActiveTab('chat')}
            className="inline-flex items-center gap-1 text-xs text-[#9B9A97] hover:text-[#EFEFEF] transition-colors cursor-pointer"
          >
            Ver todas as conversas <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>

        {hotLeads.length === 0 ? (
          <div className="rounded-lg border border-[#2B2B2B] bg-[#202020] px-5 py-8 text-center text-[13px] text-[#7F7E7A]">
            Nenhum lead aguardando transbordo agora. A IA continua conduzindo as conversas ativas.
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
            {hotLeads.slice(0, 3).map((lead) => {
              const lastMsg = lead.messages[lead.messages.length - 1];
              return (
                <div
                  key={lead.id}
                  className="rounded-lg bg-[#202020] border border-[#2F2F2F] hover:border-[#3E3E3E] p-4 flex flex-col justify-between gap-3 transition-colors"
                >
                  <div className="space-y-2.5">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <h4 className="font-medium text-sm text-[#EFEFEF] leading-snug truncate">
                          {lead.companyName}
                        </h4>
                        <p className="text-xs text-[#8A8985] truncate mt-0.5">
                          {lead.niche} · {lead.city}
                        </p>
                      </div>
                      <span className="inline-flex items-center gap-1 text-[11px] font-mono text-[#E9B96E] bg-[#392E1E] px-1.5 py-0.5 rounded shrink-0">
                        <Clock className="w-3 h-3" />
                        {lead.lastMessageMinutesAgo === 0
                          ? 'Agora'
                          : `${lead.lastMessageMinutesAgo}m`}
                      </span>
                    </div>

                    <DiagnosticBadge diagnostic={lead.diagnostic} compact />

                    <p className="text-xs text-[#B4B4B2] bg-[#191919] border border-[#2B2B2B] rounded-md p-2.5 line-clamp-2 leading-relaxed">
                      {lead.handoffSummary || lastMsg?.text || 'Lead solicitou contato.'}
                    </p>
                  </div>

                  <button
                    type="button"
                    onClick={() => openLeadInChat(lead.id)}
                    className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-md bg-[#EBEBEB] hover:bg-white text-[#191919] font-medium text-xs transition-colors cursor-pointer"
                  >
                    <MessageCircle className="w-3.5 h-3.5" />
                    Assumir conversa
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Sales Funnel Chart + Anti-Ban Block */}
      <section className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <SalesFunnelChart
          stats={dailyStats}
          onOpenKanban={() => setActiveTab('kanban')}
        />

        <div className="rounded-lg bg-[#202020] border border-[#2C2C2C] p-5 flex flex-col justify-between gap-4">
          <div className="space-y-2.5">
            <div className="flex items-center gap-2 text-xs font-medium text-[#7CC49A]">
              <ShieldCheck className="w-4 h-4" />
              Motor anti-ban ativo
            </div>
            <p className="text-[13px] text-[#DFDFDD] leading-relaxed">
              {workerActuallySending
                ? `Alternando automaticamente entre ${brainConfig.templates.length} variações de abertura.`
                : 'Fila aguardando janela comercial ou retomada do worker.'}
            </p>
            <div className="text-xs text-[#8A8985] space-y-1 font-mono pt-1">
              <div>
                Janela: {brainConfig.allowedStartTime} – {brainConfig.allowedEndTime}
              </div>
              <div>
                Cadência: {brainConfig.minIntervalSec}s a {brainConfig.maxIntervalSec}s
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={() => setActiveTab('prospeccao')}
            className="w-full inline-flex items-center justify-center gap-1.5 py-2 px-3 rounded-md bg-white/[0.06] hover:bg-white/[0.11] text-[#EFEFEF] text-xs font-medium border border-[#343434] transition-colors cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            Nova prospecção
          </button>
        </div>
      </section>
    </div>
  );
}

function MetricCard({
  title,
  value,
  subtitle,
  icon: Icon,
  highlight = false,
}: {
  title: string;
  value: string;
  subtitle: string;
  icon: typeof Radar;
  highlight?: boolean;
}) {
  return (
    <div className="rounded-lg bg-[#202020] border border-[#2C2C2C] p-4 flex flex-col justify-between gap-3">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs text-[#9B9A97] font-medium">{title}</span>
        <Icon
          className={`w-4 h-4 shrink-0 ${highlight ? 'text-[#F2A36B]' : 'text-[#6F6E69]'}`}
          strokeWidth={1.75}
        />
      </div>
      <div>
        <div
          className={`text-[28px] font-semibold tracking-tight leading-none ${
            highlight ? 'text-[#F2A36B]' : 'text-[#EFEFEF]'
          }`}
        >
          {value}
        </div>
        <p className="text-[11.5px] text-[#7F7E7A] mt-2">{subtitle}</p>
      </div>
    </div>
  );
}
