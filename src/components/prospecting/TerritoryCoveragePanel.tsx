import { useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  MapPin,
  Search,
  Send,
} from 'lucide-react';
import type {
  TerritoryCoverageItem,
  TerritoryCoverageSummary,
} from '../../types/garimpo';

function formatShortDate(iso: string | null): string {
  if (!iso) return '—';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return '—';
  return dt.toLocaleDateString('pt-BR', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function normalizeTerritoryText(value: string, stripState = false): string {
  let clean = (value || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
  if (stripState) {
    clean = clean.replace(/\s*[,\-/]\s*[a-z]{2}$/, '');
  }
  return clean.replace(/\s+/g, ' ').trim();
}

interface TerritoryCoveragePanelProps {
  coverage: TerritoryCoverageSummary;
  onSearchNewInTerritory: (item: TerritoryCoverageItem) => void;
  onOpenKanban: () => void;
}

export function TerritoryCoveragePanel({
  coverage,
  onSearchNewInTerritory,
  onOpenKanban,
}: TerritoryCoveragePanelProps) {
  const [query, setQuery] = useState('');

  const filtered = useMemo(() => {
    const q = normalizeTerritoryText(query);
    if (!q) return coverage.territories;
    return coverage.territories.filter(
      (t) =>
        t.cityNorm.includes(q) ||
        t.nicheNorm.includes(q) ||
        t.neighborhoods.some((nb) => normalizeTerritoryText(nb).includes(q))
    );
  }, [coverage.territories, query]);

  return (
    <div className="space-y-5">
      {/* KPI Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="rounded-lg bg-[#202020] border border-[#2C2C2C] p-3.5">
          <p className="text-xs text-[#8A8985]">Territórios (Cidade × Nicho)</p>
          <p className="text-2xl font-semibold text-[#EFEFEF] mt-1 font-mono">
            {coverage.totalTerritories}
          </p>
        </div>
        <div className="rounded-lg bg-[#202020] border border-[#2C2C2C] p-3.5">
          <p className="text-xs text-[#8A8985]">Empresas únicas no funil</p>
          <p className="text-2xl font-semibold text-[#EFEFEF] mt-1 font-mono">
            {coverage.totalUniqueLeads}
          </p>
        </div>
        <div className="rounded-lg bg-[#202020] border border-[#2C2C2C] p-3.5">
          <p className="text-xs text-[#8A8985]">Já abordadas (disparo feito)</p>
          <p className="text-2xl font-semibold text-[#7CC49A] mt-1 font-mono">
            {coverage.totalDispatched}
          </p>
        </div>
        <div className="rounded-lg bg-[#202020] border border-[#2C2C2C] p-3.5">
          <p className="text-xs text-[#8A8985]">Descartadas (blacklist)</p>
          <p className="text-2xl font-semibold text-[#9B9A97] mt-1 font-mono">
            {coverage.totalDismissed}
          </p>
        </div>
      </div>

      {/* Filter Bar */}
      <div className="rounded-lg bg-[#202020] border border-[#2C2C2C] overflow-hidden">
        <div className="px-4 py-3 border-b border-[#2B2B2B] flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-semibold text-[#EFEFEF]">
              Mapa de Locais já Prospectados e Disparados
            </h3>
            <p className="text-xs text-[#8A8985] mt-0.5">
              Controle quais cidades, nichos e bairros já foram trabalhados para evitar retrabalho.
            </p>
          </div>
          <div className="relative w-full sm:w-64">
            <Search className="w-3.5 h-3.5 text-[#6F6E69] absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filtrar cidade, nicho ou bairro..."
              className="w-full pl-8 pr-3 py-1.5 rounded-md bg-[#191919] border border-[#323232] text-xs text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252]"
            />
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[#2B2B2B] text-[11px] uppercase tracking-wider text-[#7F7E7A] bg-[#1C1C1C]">
                <th className="py-2.5 px-4 font-medium">Cidade & Nicho</th>
                <th className="py-2.5 px-3 font-medium">Status</th>
                <th className="py-2.5 px-3 font-medium text-right">No Funil</th>
                <th className="py-2.5 px-3 font-medium text-right">Disparados</th>
                <th className="py-2.5 px-3 font-medium text-right">Responderam</th>
                <th className="py-2.5 px-3 font-medium text-right">Quentes</th>
                <th className="py-2.5 px-3 font-medium">Último Disparo</th>
                <th className="py-2.5 px-4 font-medium text-right">Ações</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#282828] text-[13px]">
              {filtered.map((item) => (
                <tr key={item.key} className="hover:bg-white/[0.02] transition-colors">
                  <td className="py-3 px-4">
                    <div className="flex items-center gap-1.5 font-medium text-[#EFEFEF]">
                      <MapPin className="w-3.5 h-3.5 text-[#8A8985] shrink-0" />
                      <span>{item.city}</span>
                      <span className="text-[#5F5E59]">·</span>
                      <span className="text-[#D4D4D2]">{item.niche}</span>
                    </div>
                    {item.neighborhoods.length > 0 && (
                      <div className="flex flex-wrap gap-1 mt-1.5">
                        {item.neighborhoods.slice(0, 6).map((nb) => (
                          <span
                            key={nb}
                            className="px-1.5 py-0.5 rounded bg-[#282828] text-[10.5px] text-[#9B9A97]"
                          >
                            {nb}
                          </span>
                        ))}
                        {item.neighborhoods.length > 6 && (
                          <span className="text-[10.5px] text-[#6F6E69] px-1">
                            +{item.neighborhoods.length - 6} bairros
                          </span>
                        )}
                      </div>
                    )}
                  </td>
                  <td className="py-3 px-3 whitespace-nowrap">
                    {item.status === 'saturado' ? (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-[#392E1E] text-[#E9B96E]">
                        <AlertTriangle className="w-3 h-3" />
                        Saturado no Maps
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-[#1F3329] text-[#7CC49A]">
                        <CheckCircle2 className="w-3 h-3" />
                        Em andamento
                      </span>
                    )}
                  </td>
                  <td className="py-3 px-3 text-right font-mono text-[#EFEFEF]">
                    {item.totalLeads}
                  </td>
                  <td className="py-3 px-3 text-right font-mono text-[#7BB5E8]">
                    <span className="inline-flex items-center gap-1 justify-end">
                      <Send className="w-3 h-3 opacity-70" />
                      {item.dispatchedTotal}
                    </span>
                  </td>
                  <td className="py-3 px-3 text-right font-mono text-[#C09EEB]">
                    {item.repliedTotal}
                  </td>
                  <td className="py-3 px-3 text-right font-mono text-[#F2A36B]">
                    {item.assumirConversa}
                  </td>
                  <td className="py-3 px-3 text-xs font-mono text-[#8A8985] whitespace-nowrap">
                    {formatShortDate(item.lastDispatchedAt || item.lastSearchedAt)}
                  </td>
                  <td className="py-3 px-4 text-right whitespace-nowrap">
                    <div className="inline-flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => onSearchNewInTerritory(item)}
                        className="px-2.5 py-1 rounded bg-white/[0.07] hover:bg-white/[0.13] text-xs font-medium text-[#EFEFEF] transition-colors cursor-pointer"
                      >
                        Buscar inéditos
                      </button>
                      <button
                        type="button"
                        onClick={onOpenKanban}
                        title="Abrir no Kanban"
                        className="p-1.5 rounded bg-[#191919] hover:bg-white/[0.08] border border-[#303030] text-[#9B9A97] hover:text-[#EFEFEF] cursor-pointer"
                      >
                        <ArrowRight className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}

              {filtered.length === 0 && (
                <tr>
                  <td colSpan={8} className="py-10 text-center text-xs text-[#7F7E7A]">
                    Nenhum território prospectado encontrado com esse filtro.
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
