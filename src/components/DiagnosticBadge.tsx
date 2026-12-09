import type { SiteDiagnostic } from '../types/garimpo';

const DIAGNOSTIC_CONFIG: Record<
  SiteDiagnostic,
  { dotClass: string; badgeClass: string; label: string }
> = {
  sem_site: {
    dotClass: 'bg-[#E16F64]',
    badgeClass: 'bg-[#3B2322] text-[#F19A96]',
    label: 'Sem site',
  },
  so_instagram: {
    dotClass: 'bg-[#DFAB01]',
    badgeClass: 'bg-[#392E1E] text-[#E9B96E]',
    label: 'Só Instagram / Bio',
  },
  possui_site: {
    dotClass: 'bg-[#4DAB9A]',
    badgeClass: 'bg-[#1F3329] text-[#7CC49A]',
    label: 'Possui site',
  },
};

export function DiagnosticBadge({
  diagnostic,
  compact = false,
  isFreeSite = false,
  weakSite = false,
}: {
  diagnostic: SiteDiagnostic;
  compact?: boolean;
  isFreeSite?: boolean;
  weakSite?: boolean;
}) {
  const cfg =
    diagnostic === 'possui_site' && weakSite
      ? {
          dotClass: 'bg-[#F2A36B]',
          badgeClass: 'bg-[#3D281D] text-[#F2A36B]',
          label: 'Site fraco (redesign)',
        }
      : DIAGNOSTIC_CONFIG[diagnostic];

  const label =
    diagnostic === 'so_instagram' && isFreeSite
      ? 'Site gratuito'
      : cfg.label;

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded font-medium leading-none ${cfg.badgeClass} ${
        compact ? 'px-2 py-1 text-[11px]' : 'px-2.5 py-1 text-xs'
      }`}
    >
      <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${cfg.dotClass}`} />
      <span>{label}</span>
    </span>
  );
}
