import { Flame, Snowflake, ThermometerSun } from 'lucide-react';
import type { LeadTemperature } from '../../types/garimpo';

export function TemperatureScoreBadge({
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

export function FilterTab({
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
