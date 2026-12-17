import { AlertTriangle, ArrowDown, ArrowRight } from 'lucide-react';
import type { DailyStats } from '../../types/garimpo';

export interface FunnelStageMetric {
  id: 'novo' | 'contatado' | 'qualificado' | 'reuniao' | 'proposta' | 'fechado';
  label: string;
  count: number;
  pctOfTotal: number;
  barWidthPct: number;
  dotColor: string;
  barClass: string;
  conversionFromPrev: number | null;
  dropFromPrev: number;
  lossPctFromPrev: number | null;
  isBiggestDrop: boolean;
}

export interface SalesFunnelAnalysis {
  steps: FunnelStageMetric[];
  overallConversionPct: number;
  biggestDropTransition: {
    fromLabel: string;
    toLabel: string;
    lostCount: number;
    lossPct: number;
  } | null;
}

export function buildSalesFunnelAnalysis(stats: DailyStats): SalesFunnelAnalysis {
  const rawStages = [
    {
      id: 'novo' as const,
      label: 'Novo',
      count: Math.max(0, stats.totalLeads),
      dotColor: 'bg-[#9B9A97]',
      barClass: 'bg-[#3A3A38] border-[#4E4E4B]',
    },
    {
      id: 'contatado' as const,
      label: 'Contatado',
      count: Math.max(0, stats.contactedLeadsCount),
      dotColor: 'bg-[#7BB5E8]',
      barClass: 'bg-[#1E344A] border-[#315578]',
    },
    {
      id: 'qualificado' as const,
      label: 'Qualificado',
      count: Math.max(0, stats.qualifiedLeadsCount),
      dotColor: 'bg-[#C09EEB]',
      barClass: 'bg-[#35264A] border-[#543B75]',
    },
    {
      id: 'reuniao' as const,
      label: 'Reunião',
      count: Math.max(0, stats.meetingsScheduledCount),
      dotColor: 'bg-[#E9B96E]',
      barClass: 'bg-[#42331C] border-[#69502B]',
    },
    {
      id: 'proposta' as const,
      label: 'Proposta',
      count: Math.max(0, stats.proposalLeadsCount),
      dotColor: 'bg-[#F2A36B]',
      barClass: 'bg-[#452A1B] border-[#6E4129]',
    },
    {
      id: 'fechado' as const,
      label: 'Fechado',
      count: Math.max(0, stats.closedDealsCount),
      dotColor: 'bg-[#7CC49A]',
      barClass: 'bg-[#1D3B2C] border-[#2E6147]',
    },
  ];

  const baseTotal = rawStages[0].count;
  const maxCount = Math.max(1, ...rawStages.map((s) => s.count));

  let biggestDropIdx = -1;
  let biggestDropCount = 0;

  for (let i = 1; i < rawStages.length; i += 1) {
    const prev = rawStages[i - 1].count;
    const curr = rawStages[i].count;
    const lost = Math.max(0, prev - curr);
    if (prev > 0 && lost > biggestDropCount) {
      biggestDropCount = lost;
      biggestDropIdx = i;
    }
  }

  const steps: FunnelStageMetric[] = rawStages.map((stage, idx) => {
    const prevCount = idx > 0 ? rawStages[idx - 1].count : stage.count;
    const conversionFromPrev =
      idx === 0
        ? null
        : prevCount > 0
          ? Math.min(100, Math.round((stage.count / prevCount) * 100))
          : null;
    const dropFromPrev = idx === 0 ? 0 : Math.max(0, prevCount - stage.count);
    const lossPctFromPrev =
      idx === 0 || prevCount <= 0
        ? null
        : Math.max(0, Math.round(((prevCount - stage.count) / prevCount) * 100));

    return {
      ...stage,
      pctOfTotal: baseTotal > 0 ? Math.min(100, Math.round((stage.count / baseTotal) * 100)) : 0,
      barWidthPct:
        stage.count <= 0
          ? 0
          : Math.max(10, Math.round((stage.count / maxCount) * 100)),
      conversionFromPrev,
      dropFromPrev,
      lossPctFromPrev,
      isBiggestDrop: idx === biggestDropIdx && biggestDropCount > 0,
    };
  });

  const biggestDropTransition =
    biggestDropIdx > 0 && biggestDropCount > 0
      ? {
          fromLabel: rawStages[biggestDropIdx - 1].label,
          toLabel: rawStages[biggestDropIdx].label,
          lostCount: biggestDropCount,
          lossPct:
            rawStages[biggestDropIdx - 1].count > 0
              ? Math.round((biggestDropCount / rawStages[biggestDropIdx - 1].count) * 100)
              : 0,
        }
      : null;

  return {
    steps,
    overallConversionPct:
      baseTotal > 0
        ? Math.min(100, Math.round((rawStages[rawStages.length - 1].count / baseTotal) * 100))
        : 0,
    biggestDropTransition,
  };
}

export function SalesFunnelChart({
  stats,
  onOpenKanban,
}: {
  stats: DailyStats;
  onOpenKanban: () => void;
}) {
  const analysis = buildSalesFunnelAnalysis(stats);

  return (
    <div className="lg:col-span-2 rounded-lg bg-[#202020] border border-[#2C2C2C] p-5 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold text-[#EFEFEF]">Funil de vendas</h3>
            <span className="px-2 py-0.5 rounded bg-[#191919] border border-[#2F2F2F] text-[11px] font-mono text-[#9B9A97]">
              Conversão final: {analysis.overallConversionPct}%
            </span>
          </div>
          <p className="text-xs text-[#8A8985] mt-0.5">
            Novo → Contatado → Qualificado → Reunião → Proposta → Fechado
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {analysis.biggestDropTransition && (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-[#332319] border border-[#523624] text-[11px] text-[#F2A36B]">
              <AlertTriangle className="w-3 h-3 shrink-0" />
              Maior perda: {analysis.biggestDropTransition.fromLabel} →{' '}
              {analysis.biggestDropTransition.toLabel} (-
              {analysis.biggestDropTransition.lostCount} ·{' '}
              {analysis.biggestDropTransition.lossPct}%)
            </span>
          )}

          <button
            type="button"
            onClick={onOpenKanban}
            className="text-xs text-[#9B9A97] hover:text-[#EFEFEF] inline-flex items-center gap-1 transition-colors cursor-pointer"
          >
            Abrir Kanban <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Funnel Visualization */}
      <div className="space-y-1.5 pt-1" role="region" aria-label="Gráfico de funil de vendas">
        {analysis.steps.map((step, idx) => (
          <div key={step.id}>
            {idx > 0 && (
              <div className="grid grid-cols-12 items-center gap-2 py-1 text-[11px]">
                <div className="col-span-3 sm:col-span-2" />
                <div className="col-span-9 sm:col-span-10 flex items-center justify-center">
                  <div
                    className={`inline-flex flex-wrap items-center gap-1.5 px-2.5 py-0.5 rounded-full border font-mono text-[10.5px] ${
                      step.isBiggestDrop
                        ? 'bg-[#332319] border-[#593A27] text-[#F2A36B]'
                        : 'bg-[#191919] border-[#2A2A2A] text-[#8A8985]'
                    }`}
                  >
                    <ArrowDown className="w-2.5 h-2.5 shrink-0" />
                    <span>
                      {step.conversionFromPrev === null
                        ? 'Sem etapa anterior'
                        : `${step.conversionFromPrev}% conversão`}
                    </span>
                    {step.lossPctFromPrev !== null && step.dropFromPrev > 0 && (
                      <span className="opacity-85">
                        · -{step.dropFromPrev} ({step.lossPctFromPrev}% perda)
                      </span>
                    )}
                    {step.isBiggestDrop && (
                      <span className="font-sans font-semibold text-[#F2A36B]">
                        · Gargalo
                      </span>
                    )}
                  </div>
                </div>
              </div>
            )}

            <div className="grid grid-cols-12 items-center gap-3">
              {/* Stage Label */}
              <div className="col-span-4 sm:col-span-3 flex items-center gap-2 min-w-0">
                <span className={`w-2 h-2 rounded-full shrink-0 ${step.dotColor}`} />
                <span className="text-xs font-medium text-[#DFDFDD] truncate">
                  {step.label}
                </span>
              </div>

              {/* Centered Proportional Funnel Bar */}
              <div className="col-span-6 sm:col-span-7">
                <div className="h-8 rounded-md bg-[#181818] border border-[#262626] px-1.5 flex items-center justify-center overflow-hidden">
                  {step.count > 0 ? (
                    <div
                      className={`h-6 rounded border flex items-center justify-center px-2.5 transition-all duration-300 ${step.barClass}`}
                      style={{ width: `${step.barWidthPct}%` }}
                    >
                      <span className="text-[11px] font-mono font-semibold text-[#EFEFEF] whitespace-nowrap">
                        {step.count}
                      </span>
                    </div>
                  ) : (
                    <span className="text-[11px] font-mono text-[#5B5A56]">0</span>
                  )}
                </div>
              </div>

              {/* Count & % of Total */}
              <div className="col-span-2 text-right font-mono">
                <div className="text-xs font-semibold text-[#EFEFEF] leading-none">
                  {step.count}
                </div>
                <div className="text-[10px] text-[#7F7E7A] mt-0.5">{step.pctOfTotal}%</div>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
