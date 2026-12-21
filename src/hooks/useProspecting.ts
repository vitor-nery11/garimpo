import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { normalizeTerritoryText } from '../components/prospecting/TerritoryCoveragePanel';
import { garimpoApi } from '../services/api';
import type {
  BackendMode,
  DailyStats,
  DismissedProspect,
  LastSearchSummary,
  Lead,
  ProspectingCandidate,
  ProspectingJobProgress,
  ProspectingRunItem,
  ProspectingSearchHistoryItem,
  ProspectingSearchOptions,
  TerritoryCoverageItem,
  TerritoryCoverageSummary,
  ToastNotification,
} from '../types/garimpo';
import { generateDynamicCandidates } from '../utils/demoProspecting';
import { loadFromStorage, STORAGE_KEYS } from '../utils/storage';

interface UseProspectingArgs {
  backendMode: BackendMode;
  leads: Lead[];
  setDemoLeads: React.Dispatch<React.SetStateAction<Lead[]>>;
  setDemoStats: React.Dispatch<React.SetStateAction<DailyStats>>;
  pushToast: (
    title: string,
    description?: string,
    type?: ToastNotification['type']
  ) => void;
}

export function useProspecting({
  backendMode,
  leads,
  setDemoLeads,
  setDemoStats,
  pushToast,
}: UseProspectingArgs) {
  const queryClient = useQueryClient();

  const [searchResults, setSearchResults] = useState<ProspectingCandidate[]>(() =>
    loadFromStorage<ProspectingCandidate[]>(STORAGE_KEYS.searchResults, [])
  );
  const [isSearching, setIsSearching] = useState(false);
  const [searchProgress, setSearchProgress] = useState<ProspectingJobProgress | null>(null);
  const activeJobIdRef = useRef<string | null>(null);
  const searchCancelledRef = useRef<boolean>(false);
  const demoSearchTimerRef = useRef<number | null>(null);
  const [lastSearchSummary, setLastSearchSummary] = useState<LastSearchSummary | null>(null);
  const [searchHistory, setSearchHistory] = useState<ProspectingSearchHistoryItem[]>(() =>
    loadFromStorage<ProspectingSearchHistoryItem[]>(STORAGE_KEYS.history, [])
  );
  const [blacklist, setBlacklist] = useState<DismissedProspect[]>(() =>
    loadFromStorage<DismissedProspect[]>(STORAGE_KEYS.blacklist, [])
  );

  const coverageQuery = useQuery({
    queryKey: ['territory-coverage'],
    queryFn: () => garimpoApi.getTerritoryCoverage(),
    enabled: backendMode === 'api',
    staleTime: 10000,
  });

  const runsQuery = useQuery({
    queryKey: ['prospecting-runs'],
    queryFn: () => garimpoApi.listProspectingRuns(120),
    enabled: backendMode === 'api',
    staleTime: 10000,
  });

  const prospectingRuns: ProspectingRunItem[] = useMemo(() => {
    if (backendMode === 'api' && runsQuery.data) {
      return runsQuery.data;
    }
    return searchHistory.map((h) => ({
      id: h.id,
      city: h.city,
      niche: h.niche,
      requestedLimit: h.limit,
      onlyHot: h.onlyHot,
      totalFound: h.totalFound,
      newFound: h.totalFound,
      skippedContacted: 0,
      exhausted: false,
      createdAt: h.timestamp,
    }));
  }, [backendMode, runsQuery.data, searchHistory]);

  const territoryCoverage: TerritoryCoverageSummary = useMemo(() => {
    if (backendMode === 'api' && coverageQuery.data) {
      return coverageQuery.data;
    }
    // Demo fallback derived from local leads
    const map = new Map<string, TerritoryCoverageItem>();
    let totalDispatched = 0;
    for (const lead of leads) {
      const cityNorm = normalizeTerritoryText(lead.city, true) || 'desconhecida';
      const nicheNorm = normalizeTerritoryText(lead.niche) || 'geral';
      const key = `${cityNorm}::${nicheNorm}`;
      const existing = map.get(key) ?? {
        key,
        city: lead.city,
        niche: lead.niche,
        cityNorm,
        nicheNorm,
        totalLeads: 0,
        naFila: 0,
        abordado: 0,
        emConversaIa: 0,
        assumirConversa: 0,
        propostaFechado: 0,
        semInteresse: 0,
        dispatchedTotal: 0,
        repliedTotal: 0,
        searchesCount: 0,
        lastSearchedAt: null,
        lastDispatchedAt: null,
        exhausted: false,
        status: 'em_andamento',
        neighborhoods: [],
      };
      existing.totalLeads += 1;
      if (lead.stage === 'na_fila') existing.naFila += 1;
      if (lead.stage === 'abordado') existing.abordado += 1;
      if (lead.stage === 'em_conversa_ia') existing.emConversaIa += 1;
      if (lead.stage === 'assumir_conversa') existing.assumirConversa += 1;
      if (lead.stage === 'proposta_fechado') existing.propostaFechado += 1;
      if (lead.stage === 'sem_interesse') existing.semInteresse += 1;
      if (lead.stage !== 'na_fila') {
        existing.dispatchedTotal += 1;
        totalDispatched += 1;
      }
      if (
        lead.stage === 'em_conversa_ia' ||
        lead.stage === 'assumir_conversa' ||
        lead.stage === 'proposta_fechado'
      ) {
        existing.repliedTotal += 1;
      }
      if (lead.neighborhood && !existing.neighborhoods.includes(lead.neighborhood)) {
        existing.neighborhoods.push(lead.neighborhood);
      }
      map.set(key, existing);
    }
    const territories = Array.from(map.values()).sort(
      (a, b) => b.totalLeads - a.totalLeads
    );
    return {
      totalTerritories: territories.length,
      totalUniqueLeads: leads.length,
      totalDispatched,
      totalDismissed: blacklist.length,
      territories,
    };
  }, [backendMode, blacklist.length, coverageQuery.data, leads]);

  // Persist search results, history, and blacklist in localStorage
  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEYS.searchResults, JSON.stringify(searchResults));
    } catch {
      // Ignore quota errors
    }
  }, [searchResults]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEYS.history, JSON.stringify(searchHistory.slice(0, 15)));
    } catch {
      // Ignore quota errors
    }
  }, [searchHistory]);

  useEffect(() => {
    if (backendMode === 'demo') {
      try {
        localStorage.setItem(STORAGE_KEYS.blacklist, JSON.stringify(blacklist));
      } catch {
        // Ignore quota errors
      }
    }
  }, [blacklist, backendMode]);

  // Keep alreadyQueued flag in sync with leads list
  useEffect(() => {
    if (searchResults.length === 0 || leads.length === 0) return;
    const queuedTails = new Set(
      leads.map((l) => l.phone.replace(/\D/g, '').slice(-8)).filter(Boolean)
    );
    setSearchResults((prev) => {
      let changed = false;
      const next = prev.map((item) => {
        const tail = item.phone.replace(/\D/g, '').slice(-8);
        const nowQueued = Boolean(tail && queuedTails.has(tail));
        if (Boolean(item.alreadyQueued) !== nowQueued) {
          changed = true;
          return { ...item, alreadyQueued: nowQueued };
        }
        return item;
      });
      return changed ? next : prev;
    });
  }, [leads, searchResults.length]);

  const recordSearchHistory = useCallback(
    (
      city: string,
      niche: string,
      limit: number,
      onlyHot: boolean,
      results: ProspectingCandidate[]
    ) => {
      const hotFound = results.filter(
        (r) => !r.alreadyQueued && r.temperature === 'quente'
      ).length;
      const item: ProspectingSearchHistoryItem = {
        id: `hist-${Date.now()}`,
        city: city.trim(),
        niche: niche.trim(),
        limit,
        onlyHot,
        totalFound: results.length,
        hotFound,
        timestamp: new Date().toISOString(),
      };
      setSearchHistory((prev) => [item, ...prev].slice(0, 15));
    },
    []
  );

  const clearSearchHistory = useCallback(() => {
    setSearchHistory([]);
    try {
      localStorage.removeItem(STORAGE_KEYS.history);
    } catch {
      // Ignore
    }
  }, []);

  const dismissCandidate = useCallback(
    async (candidate: ProspectingCandidate, reason = 'Descartado na prospecção') => {
      setSearchResults((prev) => prev.filter((c) => c.id !== candidate.id));
      if (backendMode === 'api') {
        try {
          const entry = await garimpoApi.addToBlacklist(
            candidate.phone,
            candidate.companyName,
            reason
          );
          setBlacklist((prev) => [
            entry,
            ...prev.filter((item) => item.id !== entry.id && item.phone !== entry.phone),
          ]);
          pushToast(
            'Empresa ocultada',
            `${candidate.companyName} foi enviada para a blacklist e não aparecerá em buscas futuras.`,
            'info'
          );
        } catch (err) {
          pushToast(
            'Erro ao ocultar empresa',
            err instanceof Error ? err.message : 'Tente novamente.',
            'warning'
          );
        }
        return;
      }

      const localEntry: DismissedProspect = {
        id: `bl-${Date.now()}`,
        phone: candidate.phone,
        companyName: candidate.companyName,
        reason,
        createdAt: new Date().toISOString(),
      };
      setBlacklist((prev) => [localEntry, ...prev]);
      pushToast('Empresa ocultada (Demo)', candidate.companyName, 'info');
    },
    [backendMode, pushToast]
  );

  const restoreBlacklisted = useCallback(
    async (itemId: string) => {
      const target = blacklist.find((b) => b.id === itemId);
      setBlacklist((prev) => prev.filter((b) => b.id !== itemId));
      if (backendMode === 'api') {
        try {
          await garimpoApi.removeFromBlacklist(itemId);
          pushToast(
            'Removido da blacklist',
            target
              ? `${target.companyName} poderá aparecer novamente nas buscas.`
              : 'Registro restaurado.',
            'success'
          );
        } catch (err) {
          pushToast(
            'Erro ao restaurar da blacklist',
            err instanceof Error ? err.message : 'Tente novamente.',
            'warning'
          );
        }
      }
    },
    [backendMode, blacklist, pushToast]
  );

  const cancelProspectingSearch = useCallback(() => {
    searchCancelledRef.current = true;
    const jobId = activeJobIdRef.current;
    activeJobIdRef.current = null;

    if (demoSearchTimerRef.current !== null) {
      window.clearTimeout(demoSearchTimerRef.current);
      demoSearchTimerRef.current = null;
    }

    setIsSearching(false);
    setSearchProgress(null);

    if (backendMode === 'api' && jobId) {
      void garimpoApi.cancelProspectingJob(jobId).catch(() => {
        // Ignore if job already finished
      });
    }

    pushToast(
      'Busca interrompida',
      'A prospecção em andamento foi parada.',
      'info'
    );
  }, [backendMode, pushToast]);

  const runProspectingSearch = useCallback(
    (
      city: string,
      niche: string,
      limit: number,
      options?: ProspectingSearchOptions
    ) => {
      const onlyHot = Boolean(options?.onlyHot);
      const auditWebsites = options?.auditWebsites ?? true;
      const skipAlreadyContacted = options?.skipAlreadyContacted ?? true;
      const verifyWhatsapp = Boolean(options?.verifyWhatsapp);
      searchCancelledRef.current = false;
      activeJobIdRef.current = null;
      setIsSearching(true);
      setLastSearchSummary(null);
      setSearchProgress({
        jobId: 'init',
        status: 'running',
        progress: 5,
        step: 'init',
        message: `Iniciando garimpo de "${niche}" em ${city}...`,
        totalFound: 0,
      });

      if (backendMode === 'api') {
        void (async () => {
          try {
            const job = await garimpoApi.createProspectingJob(city, niche, limit, {
              onlyHot,
              auditWebsites,
              skipAlreadyContacted,
              verifyWhatsapp,
            });
            if (searchCancelledRef.current) {
              void garimpoApi.cancelProspectingJob(job.jobId).catch(() => {});
              return;
            }
            activeJobIdRef.current = job.jobId;
            setSearchProgress(job);

            // Poll job status cleanly until completed, failed, or cancelled
            let finalJob = job;
            const startedAt = Date.now();
            while (
              !searchCancelledRef.current &&
              (finalJob.status === 'pending' || finalJob.status === 'running')
            ) {
              if (Date.now() - startedAt > 260000) {
                throw new Error('Tempo limite excedido no job de prospecção.');
              }
              await new Promise((resolve) => window.setTimeout(resolve, 1200));
              if (searchCancelledRef.current) return;
              finalJob = await garimpoApi.getProspectingJob(job.jobId);
              if (searchCancelledRef.current) return;
              setSearchProgress(finalJob);
            }

            if (searchCancelledRef.current || finalJob.status === 'cancelled') {
              return;
            }

            if (finalJob.status === 'failed') {
              throw new Error(finalJob.error || 'Falha ao executar busca.');
            }

            const results = finalJob.results ?? [];
            const skippedAlreadyContacted = finalJob.skippedAlreadyContacted ?? 0;
            const exhausted = Boolean(finalJob.exhausted);
            setSearchResults(results);
            setLastSearchSummary({
              city: city.trim(),
              niche: niche.trim(),
              newFound: results.length,
              skippedAlreadyContacted,
              exhausted,
            });
            recordSearchHistory(city, niche, limit, onlyHot, results);
            void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
            void queryClient.invalidateQueries({ queryKey: ['territory-coverage'] });
            void queryClient.invalidateQueries({ queryKey: ['prospecting-runs'] });

            const hotCount = results.filter(
              (r) => !r.alreadyQueued && r.temperature === 'quente'
            ).length;
            if (results.length === 0 && skippedAlreadyContacted > 0) {
              pushToast(
                'Região/nicho já coberto nesta busca',
                `${skippedAlreadyContacted} locais já prospectados foram pulados e nenhum inédito restou. Tente um bairro específico ou outra cidade.`,
                'info'
              );
            } else {
              const skippedText =
                skippedAlreadyContacted > 0
                  ? ` (${skippedAlreadyContacted} já abordados pulados automaticamente)`
                  : '';
              pushToast(
                'Prospecção concluída',
                `${results.length} empresas inéditas analisadas · ${hotCount} quentes${skippedText}.`,
                'success'
              );
            }
          } catch (err) {
            if (searchCancelledRef.current) return;
            pushToast(
              'Erro na prospecção',
              err instanceof Error ? err.message : 'Falha ao consultar o servidor.',
              'warning'
            );
          } finally {
            activeJobIdRef.current = null;
            if (!searchCancelledRef.current) {
              setIsSearching(false);
              window.setTimeout(() => setSearchProgress(null), 2500);
            }
          }
        })();
        return;
      }

      // Offline Demo fallback
      demoSearchTimerRef.current = window.setTimeout(() => {
        demoSearchTimerRef.current = null;
        if (searchCancelledRef.current) return;
        const blacklistedPhones = new Set(
          blacklist.map((b) => b.phone.replace(/\D/g, '').slice(-8))
        );
        let generated = generateDynamicCandidates(city, niche, limit * 2, leads).filter(
          (c) => !blacklistedPhones.has(c.phone.replace(/\D/g, '').slice(-8))
        );
        if (onlyHot) {
          generated = generated.filter(
            (c) => !c.alreadyQueued && c.temperature === 'quente'
          );
        }
        generated = generated.slice(0, limit);
        setSearchResults(generated);
        recordSearchHistory(city, niche, limit, onlyHot, generated);
        setDemoStats((prev) => ({
          ...prev,
          leadsExtractedToday: prev.leadsExtractedToday + generated.length,
        }));
        setIsSearching(false);
        setSearchProgress(null);
        pushToast(
          'Prospecção concluída (Demo)',
          `${generated.length} empresas simuladas localmente.`,
          'success'
        );
      }, 650);
    },
    [backendMode, blacklist, leads, pushToast, queryClient, recordSearchHistory, setDemoStats]
  );

  const sendCandidatesToQueue = useCallback(
    (
      candidateIds: string[],
      targetService:
        | 'geral'
        | 'site'
        | 'agendamento_whatsapp'
        | 'triagem_ia'
        | 'automacao_sistema' = 'geral'
    ) => {
      const selected = searchResults.filter(
        (c) => candidateIds.includes(c.id) && !c.alreadyQueued
      );
      if (selected.length === 0) return;

      if (backendMode === 'api') {
        void (async () => {
          try {
            const res = await garimpoApi.enqueueProspects(selected, targetService);
            setSearchResults((prev) =>
              prev.map((c) =>
                candidateIds.includes(c.id) ? { ...c, alreadyQueued: true } : c
              )
            );
            await Promise.all([
              queryClient.invalidateQueries({ queryKey: ['leads'] }),
              queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
              queryClient.invalidateQueries({ queryKey: ['territory-coverage'] }),
            ]);
            pushToast(
              `${res.enqueued_count} leads enviados para a Fila`,
              res.skipped_duplicates > 0
                ? `${res.skipped_duplicates} duplicados ignorados automaticamente.`
                : 'O Worker iniciará os disparos dentro da cadência configurada.',
              'success'
            );
          } catch (err) {
            pushToast(
              'Erro ao enfileirar leads',
              err instanceof Error ? err.message : 'Tente novamente.',
              'warning'
            );
          }
        })();
        return;
      }

      const newLeads: Lead[] = selected.map((c, idx) => ({
        id: `lead-${Date.now()}-${idx}`,
        companyName: c.companyName,
        niche: c.niche,
        city: c.city,
        neighborhood: c.neighborhood,
        phone: c.phone,
        websiteUrl: c.websiteUrl,
        instagramHandle: c.instagramHandle,
        diagnostic: c.diagnostic,
        stage: 'na_fila',
        aiActive: true,
        lastMessageMinutesAgo: 0,
        createdAt: new Date().toISOString(),
        messages: [],
        rating: c.rating ?? undefined,
        reviewsCount: c.reviewsCount,
      }));
      setDemoLeads((prev) => [...newLeads, ...prev]);
      setSearchResults((prev) =>
        prev.map((c) =>
          candidateIds.includes(c.id) ? { ...c, alreadyQueued: true } : c
        )
      );
      pushToast(
        `${newLeads.length} leads adicionados à fila (Demo)`,
        'Simulação local atualizada.',
        'success'
      );
    },
    [backendMode, pushToast, queryClient, searchResults, setDemoLeads]
  );

  return {
    searchResults,
    isSearching,
    searchProgress,
    lastSearchSummary,
    territoryCoverage,
    prospectingRuns,
    searchHistory,
    clearSearchHistory,
    blacklist,
    setBlacklist,
    dismissCandidate,
    restoreBlacklisted,
    runProspectingSearch,
    cancelProspectingSearch,
    sendCandidatesToQueue,
  };
}
