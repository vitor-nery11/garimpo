import { useCallback, useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { garimpoApi } from '../services/api';
import type {
  BackendMode,
  DailyStats,
  DismissedProspect,
  Lead,
  ProspectingCandidate,
  ProspectingJobProgress,
  ProspectingSearchHistoryItem,
  ProspectingSearchOptions,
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
  const [searchHistory, setSearchHistory] = useState<ProspectingSearchHistoryItem[]>(() =>
    loadFromStorage<ProspectingSearchHistoryItem[]>(STORAGE_KEYS.history, [])
  );
  const [blacklist, setBlacklist] = useState<DismissedProspect[]>(() =>
    loadFromStorage<DismissedProspect[]>(STORAGE_KEYS.blacklist, [])
  );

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

  const runProspectingSearch = useCallback(
    (
      city: string,
      niche: string,
      limit: number,
      options?: ProspectingSearchOptions
    ) => {
      const onlyHot = Boolean(options?.onlyHot);
      const auditWebsites = options?.auditWebsites ?? true;
      setIsSearching(true);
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
            });
            setSearchProgress(job);

            // Poll job status cleanly until completed or failed
            let finalJob = job;
            const startedAt = Date.now();
            while (
              finalJob.status === 'pending' ||
              finalJob.status === 'running'
            ) {
              if (Date.now() - startedAt > 260000) {
                throw new Error('Tempo limite excedido no job de prospecção.');
              }
              await new Promise((resolve) => window.setTimeout(resolve, 1200));
              finalJob = await garimpoApi.getProspectingJob(job.jobId);
              setSearchProgress(finalJob);
            }

            if (finalJob.status === 'failed') {
              throw new Error(finalJob.error || 'Falha ao executar busca.');
            }

            const results = finalJob.results ?? [];
            setSearchResults(results);
            recordSearchHistory(city, niche, limit, onlyHot, results);
            void queryClient.invalidateQueries({ queryKey: ['dashboard'] });

            const hotCount = results.filter(
              (r) => !r.alreadyQueued && r.temperature === 'quente'
            ).length;
            pushToast(
              'Prospecção concluída',
              `${results.length} empresas analisadas (${hotCount} leads quentes prontos para fechar).`,
              'success'
            );
          } catch (err) {
            pushToast(
              'Erro na prospecção',
              err instanceof Error ? err.message : 'Falha ao consultar o servidor.',
              'warning'
            );
          } finally {
            setIsSearching(false);
            window.setTimeout(() => setSearchProgress(null), 2500);
          }
        })();
        return;
      }

      // Offline Demo fallback
      window.setTimeout(() => {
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
    (candidateIds: string[]) => {
      const selected = searchResults.filter(
        (c) => candidateIds.includes(c.id) && !c.alreadyQueued
      );
      if (selected.length === 0) return;

      if (backendMode === 'api') {
        void (async () => {
          try {
            const res = await garimpoApi.enqueueProspects(selected);
            setSearchResults((prev) =>
              prev.map((c) =>
                candidateIds.includes(c.id) ? { ...c, alreadyQueued: true } : c
              )
            );
            await Promise.all([
              queryClient.invalidateQueries({ queryKey: ['leads'] }),
              queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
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
    searchHistory,
    clearSearchHistory,
    blacklist,
    setBlacklist,
    dismissCandidate,
    restoreBlacklisted,
    runProspectingSearch,
    sendCandidatesToQueue,
  };
}
