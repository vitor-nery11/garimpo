import { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Bot,
  ExternalLink,
  Flame,
  Loader2,
  MessageSquare,
  Phone,
  RotateCcw,
  Send,
  Smartphone,
  Sparkles,
  Trash2,
  User,
  X,
} from 'lucide-react';
import { useGarimpo } from '../context/GarimpoContext';
import { garimpoApi } from '../services/api';
import type { BrainConfig, SiteDiagnostic } from '../types/garimpo';
import {
  FRAGMENTED_BURST_SAMPLE,
  normalizeDigits,
  nowLabel,
  QUICK_LEAD_REPLIES,
  renderOpeningMessage,
  type SimMessage,
  type SimulatorMode,
} from './brain/brainTestPresets';

export function BrainTestChatModal({
  open,
  onClose,
  brain,
}: {
  open: boolean;
  onClose: () => void;
  brain: BrainConfig;
}) {
  const {
    backendMode,
    connectionConfig,
    leads,
    openLeadInChat,
    pushToast,
    retryApiConnection,
  } = useGarimpo();

  const [mode, setMode] = useState<SimulatorMode>('screen');
  const [testProvider, setTestProvider] = useState<'default' | 'gemini' | 'groq'>('default');
  const [companyName, setCompanyName] = useState('Clínica Odonto Sorriso Vivo');
  const [niche, setNiche] = useState('Clínica Odontológica');
  const [city, setCity] = useState('São Paulo');
  const [diagnostic, setDiagnostic] = useState<SiteDiagnostic>('so_instagram');
  const [targetService, setTargetService] = useState<
    | 'geral'
    | 'site'
    | 'agendamento_whatsapp'
    | 'triagem_ia'
    | 'automacao_sistema'
  >('geral');

  const [messages, setMessages] = useState<SimMessage[]>([]);
  const [draft, setDraft] = useState('');
  const [isThinking, setIsThinking] = useState(false);
  const [handedOff, setHandedOff] = useState(false);
  const [engineBadge, setEngineBadge] = useState<string>('Aguardando envio');
  const [errorText, setErrorText] = useState<string | null>(null);
  const [burstMode, setBurstMode] = useState(false);
  const [pendingBurstSeconds, setPendingBurstSeconds] = useState<number>(0);

  const [waTargetPhone, setWaTargetPhone] = useState(
    connectionConfig.alertPhone || '5573988323477'
  );
  const [isSendingWaTest, setIsSendingWaTest] = useState(false);
  const [isDeletingWaLead, setIsDeletingWaLead] = useState(false);
  const [waTestLeadId, setWaTestLeadId] = useState<string | null>(null);
  const [waError, setWaError] = useState<string | null>(null);

  const endRef = useRef<HTMLDivElement | null>(null);
  const messagesRef = useRef<SimMessage[]>([]);
  const burstTimerRef = useRef<number | null>(null);
  const burstTickRef = useRef<number | null>(null);

  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);

  const clearBurstTimers = () => {
    if (burstTimerRef.current !== null) {
      window.clearTimeout(burstTimerRef.current);
      burstTimerRef.current = null;
    }
    if (burstTickRef.current !== null) {
      window.clearInterval(burstTickRef.current);
      burstTickRef.current = null;
    }
    setPendingBurstSeconds(0);
  };

  const [resolvedOpening, setResolvedOpening] = useState<string>(() =>
    renderOpeningMessage(brain, companyName, city, niche)
  );
  const openingPreview = resolvedOpening;

  const liveWaLead = useMemo(() => {
    if (waTestLeadId) {
      const byId = leads.find((l) => l.id === waTestLeadId);
      if (byId) return byId;
    }
    const targetDigits = normalizeDigits(waTargetPhone);
    if (targetDigits.length < 8) return null;
    const tail = targetDigits.slice(-8);
    return leads.find((l) => normalizeDigits(l.phone).endsWith(tail)) ?? null;
  }, [leads, waTestLeadId, waTargetPhone]);

  const applyOpeningText = (text: string) => {
    setResolvedOpening(text);
    setMessages((prev) => {
      if (prev.length === 1 && prev[0].sender === 'ai') {
        return [{ ...prev[0], text }];
      }
      return prev;
    });
  };

  const resetConversation = (
    nextCompany = companyName,
    nextCity = city,
    nextNiche = niche,
    nextDiag = diagnostic,
    nextService = targetService
  ) => {
    clearBurstTimers();
    const fallbackOpening = renderOpeningMessage(brain, nextCompany, nextCity, nextNiche);
    setResolvedOpening(fallbackOpening);
    setMessages([
      {
        id: `sim-init-${Date.now()}`,
        sender: 'ai',
        text: fallbackOpening,
        timeLabel: nowLabel(),
      },
    ]);
    setHandedOff(false);
    setErrorText(null);
    setDraft('');
    setEngineBadge(backendMode === 'api' ? 'Pronto (API)' : 'Simulação Local');

    if (backendMode === 'api') {
      void garimpoApi
        .testBrainOpening({
          company_name: nextCompany.trim() || 'Empresa Teste',
          niche: nextNiche.trim() || 'Serviços Locais',
          city: nextCity.trim() || 'São Paulo',
          diagnostic: nextDiag,
          target_service: nextService,
          templates: brain.templates,
        })
        .then((res) => {
          if (res?.opening_message) {
            applyOpeningText(res.opening_message);
          }
        })
        .catch(() => {
          // Keep fallbackOpening
        });
    }
  };

  useEffect(() => {
    if (open) {
      resetConversation();
      setWaTargetPhone(connectionConfig.alertPhone || '5573988323477');
      setWaError(null);
    } else {
      clearBurstTimers();
    }
    return () => clearBurstTimers();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, brain.templates[0]?.content]);

  useEffect(() => {
    if (!open || mode !== 'screen') return;
    if (messagesRef.current.length !== 1 || messagesRef.current[0]?.sender !== 'ai') return;
    const t = window.setTimeout(() => {
      resetConversation(companyName, city, niche, diagnostic);
    }, 250);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [companyName, niche, city, diagnostic]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages.length, isThinking, liveWaLead?.messages.length, mode]);

  if (!open) return null;

  const evaluateHistory = async (historyToEvaluate: SimMessage[]) => {
    clearBurstTimers();
    if (isThinking) return;
    setErrorText(null);
    setIsThinking(true);

    try {
      const apiHistory = historyToEvaluate
        .filter(
          (m): m is SimMessage & { sender: 'lead' | 'ai' } =>
            m.sender === 'lead' || m.sender === 'ai'
        )
        .map((m) => ({ sender: m.sender, text: m.text }));

      let useApi = backendMode === 'api';
      if (!useApi) {
        try {
          await garimpoApi.health();
          useApi = true;
        } catch {
          useApi = false;
        }
      }

      if (useApi) {
        const res = await garimpoApi.testBrainChat({
          company_name: companyName.trim() || 'Empresa Teste',
          niche: niche.trim() || 'Serviços Locais',
          city: city.trim() || 'São Paulo',
          diagnostic,
          persona_prompt: brain.personaPrompt,
          problem_solved: brain.problemSolved,
          common_objections: brain.commonObjections,
          handoff_triggers: brain.handoffTriggers,
          target_service: targetService,
          messages: apiHistory,
          ...(testProvider !== 'default' ? { ai_provider: testProvider } : {}),
        });

        setEngineBadge(
          res.provider_used === 'offline_heuristic'
            ? 'Heurística Local'
            : `${res.provider_used.toUpperCase()} · ${res.model_used}`
        );

        if (res.action === 'handoff') {
          setHandedOff(true);
          setMessages((prev) => [
            ...prev,
            {
              id: `sim-handoff-${Date.now()}`,
              sender: 'handoff',
              text:
                res.handoff_summary ||
                'A IA identificou intenção comercial e acionou o transbordo para atendimento humano.',
              reason: res.reason,
              timeLabel: nowLabel(),
            },
          ]);
        } else if (res.action === 'wrong_channel') {
          setHandedOff(true);
          setMessages((prev) => [
            ...prev,
            {
              id: `sim-wrong-${Date.now()}`,
              sender: 'wrong_channel',
              text:
                res.handoff_summary ||
                'A recepção/bot informou que este número não trata demandas comerciais.',
              alternativeChannel: res.alternative_channel,
              timeLabel: nowLabel(),
            },
          ]);
        } else if (res.action === 'close_polite') {
          setHandedOff(true);
          setMessages((prev) => [
            ...prev,
            {
              id: `sim-close-${Date.now()}`,
              sender: 'ai',
              text: res.reply_text
                ? `${res.reply_text}\n\n[Anti-Ban: conversa encerrada automaticamente e lead movido para "Sem interesse".]`
                : '[Anti-Ban: opt-out explícito detectado — silêncio imediato e lead movido para "Sem interesse".]',
              timeLabel: nowLabel(),
            },
          ]);
        } else if (res.action === 'ignore') {
          const isBotLoop = res.reason === 'bot_loop_or_deadend_ivr';
          if (isBotLoop) setHandedOff(true);
          setMessages((prev) => [
            ...prev,
            {
              id: `sim-ignore-${Date.now()}`,
              sender: 'ai',
              text: isBotLoop
                ? '[Anti-Ban: loop de bot/URA sem saída detectado — silêncio imediato e IA pausada neste contato.]'
                : '[Silêncio automático: mensagem de ausência/fila detectada — a IA continua ativa aguardando um humano responder.]',
              timeLabel: nowLabel(),
            },
          ]);
        } else if (res.reply_text) {
          setMessages((prev) => [
            ...prev,
            {
              id: `sim-ai-${Date.now()}`,
              sender: 'ai',
              text: res.reply_text as string,
              timeLabel: nowLabel(),
              ragSources: res.rag_sources,
            },
          ]);
        }
      } else {
        await new Promise((r) => setTimeout(r, 450));
        setEngineBadge('Simulação Local');
        const triggers = brain.handoffTriggers
          .split(',')
          .map((t) => t.trim().toLowerCase())
          .filter(Boolean);
        const recentLeadBurst: string[] = [];
        for (let i = historyToEvaluate.length - 1; i >= 0; i -= 1) {
          if (historyToEvaluate[i].sender === 'lead') {
            recentLeadBurst.unshift(historyToEvaluate[i].text);
          } else {
            break;
          }
        }
        const lower = recentLeadBurst.join(' ').toLowerCase();
        if (triggers.some((t) => lower.includes(t))) {
          setHandedOff(true);
          setMessages((prev) => [
            ...prev,
            {
              id: `sim-handoff-${Date.now()}`,
              sender: 'handoff',
              text: `${companyName} acionou um gatilho de transbordo na mensagem simulada.`,
              reason: 'gatilho_local',
              timeLabel: nowLabel(),
            },
          ]);
        } else {
          setMessages((prev) => [
            ...prev,
            {
              id: `sim-ai-${Date.now()}`,
              sender: 'ai',
              text: `Posso montar uma prévia da página para ${companyName}, com seus serviços, depoimentos e um botão direto pro WhatsApp com respostas automáticas e agendamento. Sem compromisso: você só dá uma olhada e, se gostar, a gente separa uns 30 minutinhos pra eu te mostrar como funciona. Posso preparar?`,
              timeLabel: nowLabel(),
            },
          ]);
        }
      }
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : 'Não foi possível obter resposta do modelo.';
      setErrorText(msg);
    } finally {
      setIsThinking(false);
    }
  };

  const sendLeadMessage = async (textToSend: string, forceImmediate = false) => {
    const trimmed = textToSend.trim();
    if (!trimmed || isThinking) return;

    setErrorText(null);
    const userMsg: SimMessage = {
      id: `sim-lead-${Date.now()}-${Math.random().toString(36).slice(2, 5)}`,
      sender: 'lead',
      text: trimmed,
      timeLabel: nowLabel(),
    };

    const nextHistory = [...messagesRef.current, userMsg];
    messagesRef.current = nextHistory;
    setMessages(nextHistory);
    setDraft('');

    if (burstMode && !forceImmediate) {
      clearBurstTimers();
      setPendingBurstSeconds(15);
      burstTickRef.current = window.setInterval(() => {
        setPendingBurstSeconds((prev) => (prev > 1 ? prev - 1 : 0));
      }, 1000);
      burstTimerRef.current = window.setTimeout(() => {
        void evaluateHistory(messagesRef.current);
      }, 15000);
      return;
    }

    await evaluateHistory(nextHistory);
  };

  const sendFragmentedSample = async () => {
    if (isThinking || handedOff) return;
    clearBurstTimers();
    const ts = nowLabel();
    const burstMsgs: SimMessage[] = FRAGMENTED_BURST_SAMPLE.map((text, idx) => ({
      id: `sim-burst-${Date.now()}-${idx}`,
      sender: 'lead',
      text,
      timeLabel: ts,
    }));
    const nextHistory = [...messagesRef.current, ...burstMsgs];
    messagesRef.current = nextHistory;
    setMessages(nextHistory);
    await evaluateHistory(nextHistory);
  };

  const handleStartWhatsAppTest = async () => {
    setWaError(null);
    setIsSendingWaTest(true);
    try {
      const res = await garimpoApi.testBrainWhatsApp({
        phone: waTargetPhone.trim() || undefined,
        company_name: companyName.trim() || 'Empresa Teste',
        niche: niche.trim() || 'Serviços Locais',
        city: city.trim() || 'São Paulo',
        diagnostic,
        persona_prompt: brain.personaPrompt,
        problem_solved: brain.problemSolved,
        common_objections: brain.commonObjections,
        handoff_triggers: brain.handoffTriggers,
        opening_message: openingPreview,
      });
      setWaTestLeadId(res.lead_id);
      pushToast(
        'Teste real iniciado no seu WhatsApp!',
        `1ª mensagem enviada para +${res.phone}. Responda pelo celular para conversar com a IA.`,
        'success'
      );
      void retryApiConnection();
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : 'Não foi possível disparar no WhatsApp.';
      setWaError(msg);
    } finally {
      setIsSendingWaTest(false);
    }
  };

  const handleDeleteWaTestLead = async () => {
    if (!liveWaLead) return;
    setIsDeletingWaLead(true);
    try {
      await garimpoApi.deleteLead(liveWaLead.id);
      setWaTestLeadId(null);
      pushToast('Lead de teste removido', 'Kanban e Chat limpos novamente.', 'info');
      void retryApiConnection();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Erro ao remover lead de teste.';
      setWaError(msg);
    } finally {
      setIsDeletingWaLead(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-3 sm:p-6">
      <div className="w-full max-w-3xl rounded-lg bg-[#202020] border border-[#333333] shadow-2xl shadow-black/60 flex flex-col max-h-[90vh] overflow-hidden">
        {/* Header */}
        <div className="px-5 py-3.5 border-b border-[#2B2B2B] flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            {mode === 'screen' ? (
              <Bot className="w-4 h-4 text-[#C09EEB] shrink-0" />
            ) : (
              <Smartphone className="w-4 h-4 text-[#7CC49A] shrink-0" />
            )}
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-sm font-semibold text-[#EFEFEF]">
                  Testar modelo — Cérebro da IA
                </h3>
                {mode === 'screen' && (
                  <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-[#2E243B] text-[#C09EEB]">
                    {engineBadge}
                  </span>
                )}
              </div>
              <p className="text-xs text-[#8A8985] truncate">
                {mode === 'screen'
                  ? 'Simule um cliente real usando o prompt atual do editor.'
                  : 'Envie a 1ª mensagem para seu número pessoal e converse ao vivo.'}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            {mode === 'screen' && (
              <button
                type="button"
                onClick={() => resetConversation()}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-white/[0.06] hover:bg-white/[0.1] text-xs text-[#DFDFDD] transition-colors cursor-pointer"
                title="Reiniciar conversa"
              >
                <RotateCcw className="w-3 h-3" />
                Reiniciar
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-md text-[#8A8985] hover:text-[#EFEFEF] hover:bg-white/[0.06] transition-colors cursor-pointer"
              aria-label="Fechar simulador"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Mode Tabs & AI Provider Selector */}
        <div className="px-5 py-2 border-b border-[#2B2B2B] flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setMode('screen')}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium transition-colors cursor-pointer ${
                mode === 'screen'
                  ? 'bg-white/[0.09] text-[#EFEFEF]'
                  : 'text-[#8A8985] hover:text-[#EFEFEF] hover:bg-white/[0.04]'
              }`}
            >
              <MessageSquare className="w-3.5 h-3.5" />
              Chat simulado
            </button>

            <button
              type="button"
              onClick={() => setMode('whatsapp')}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium transition-colors cursor-pointer ${
                mode === 'whatsapp'
                  ? 'bg-white/[0.09] text-[#EFEFEF]'
                  : 'text-[#8A8985] hover:text-[#EFEFEF] hover:bg-white/[0.04]'
              }`}
            >
              <Smartphone className="w-3.5 h-3.5" />
              Testar no WhatsApp ({connectionConfig.alertPhone || 'Alerta pessoal'})
            </button>
          </div>

          {mode === 'screen' && (
            <div
              className="inline-flex items-center gap-1 p-0.5 rounded-md bg-[#191919] border border-[#2F2F2F]"
              role="group"
              aria-label="API de IA para o teste"
            >
              <span className="px-1.5 text-[11px] text-[#8A8985]">API:</span>
              {(
                [
                  {
                    id: 'default',
                    label: `Padrão (${
                      connectionConfig.aiProvider === 'groq'
                        ? 'Groq'
                        : connectionConfig.aiProvider === 'openai'
                          ? 'OpenAI'
                          : 'Gemini'
                    })`,
                  },
                  { id: 'gemini', label: 'Gemini' },
                  { id: 'groq', label: 'Groq' },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setTestProvider(opt.id)}
                  className={`px-2 py-1 rounded text-[11px] font-medium transition-colors cursor-pointer ${
                    testProvider === opt.id
                      ? 'bg-[#2C2C2C] text-[#EFEFEF] shadow-sm'
                      : 'text-[#8A8985] hover:text-[#EFEFEF]'
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Profile Bar */}
        <div className="px-5 py-2.5 border-b border-[#2B2B2B] bg-[#1C1C1C] grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2">
          <input
            type="text"
            value={companyName}
            onChange={(e) => setCompanyName(e.target.value)}
            placeholder="Nome da empresa teste"
            className="px-2.5 py-1.5 rounded-md bg-[#191919] border border-[#2F2F2F] text-xs text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
          />
          <input
            type="text"
            value={niche}
            onChange={(e) => setNiche(e.target.value)}
            placeholder="Nicho"
            className="px-2.5 py-1.5 rounded-md bg-[#191919] border border-[#2F2F2F] text-xs text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
          />
          <input
            type="text"
            value={city}
            onChange={(e) => setCity(e.target.value)}
            placeholder="Cidade"
            className="px-2.5 py-1.5 rounded-md bg-[#191919] border border-[#2F2F2F] text-xs text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
          />
          <select
            value={diagnostic}
            onChange={(e) => setDiagnostic(e.target.value as SiteDiagnostic)}
            className="px-2.5 py-1.5 rounded-md bg-[#191919] border border-[#2F2F2F] text-xs text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
            aria-label="Diagnóstico do site"
          >
            <option value="sem_site">Sem site</option>
            <option value="so_instagram">Só Instagram / Bio</option>
            <option value="possui_site">Possui site</option>
          </select>
          <select
            value={targetService}
            onChange={(e) => {
              const nextService = e.target.value as
                | 'geral'
                | 'site'
                | 'agendamento_whatsapp'
                | 'triagem_ia'
                | 'automacao_sistema';
              setTargetService(nextService);
              resetConversation(companyName, city, niche, diagnostic, nextService);
            }}
            className="px-2.5 py-1.5 rounded-md bg-[#191919] border border-[#2F2F2F] text-xs text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
            aria-label="Serviço-alvo do teste"
          >
            <option value="geral">Serviço: Auto</option>
            <option value="site">Site / Página Google</option>
            <option value="agendamento_whatsapp">Agendamento + Lembrete</option>
            <option value="triagem_ia">Atendente / Triagem IA</option>
            <option value="automacao_sistema">Automação / Sistema</option>
          </select>
        </div>

        {mode === 'screen' ? (
          <>
            <div className="flex-1 overflow-y-auto p-5 space-y-3 bg-[#191919] min-h-[300px]">
              {messages.map((msg) => {
                if (msg.sender === 'handoff') {
                  return (
                    <div
                      key={msg.id}
                      className="rounded-lg border border-[#473924] bg-[#26211B] p-3.5 space-y-1.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#E9B96E]">
                          <Flame className="w-3.5 h-3.5" />
                          transferir_para_humano() acionada
                        </span>
                        <span className="text-[10px] font-mono text-[#8A8985]">
                          {msg.timeLabel}
                        </span>
                      </div>
                      <p className="text-[13px] text-[#EFEFEF] leading-relaxed">{msg.text}</p>
                      <div className="flex flex-wrap items-center gap-2 pt-0.5 text-[11px] text-[#9B9A97]">
                        {msg.reason && (
                          <span className="px-1.5 py-0.5 rounded bg-[#392E1E] text-[#E9B96E] font-mono">
                            motivo: {msg.reason}
                          </span>
                        )}
                        <span>
                          Em produção: pausa a IA e alerta{' '}
                          <strong className="font-mono text-[#DFDFDD]">
                            {connectionConfig.alertPhone || 'seu WhatsApp'}
                          </strong>
                          .
                        </span>
                      </div>
                    </div>
                  );
                }

                if (msg.sender === 'wrong_channel') {
                  return (
                    <div
                      key={msg.id}
                      className="rounded-lg border border-[#2C3F52] bg-[#1C242D] p-3.5 space-y-1.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#7BB5E8]">
                          <AlertTriangle className="w-3.5 h-3.5" />
                          alertar_canal_inadequado() acionada
                        </span>
                        <span className="text-[10px] font-mono text-[#8A8985]">
                          {msg.timeLabel}
                        </span>
                      </div>
                      <p className="text-[13px] text-[#EFEFEF] leading-relaxed">{msg.text}</p>
                      <div className="flex flex-wrap items-center gap-2 pt-0.5 text-[11px] text-[#9B9A97]">
                        {msg.alternativeChannel && (
                          <span className="px-1.5 py-0.5 rounded bg-[#1E2D3D] text-[#7BB5E8] font-mono">
                            canal: {msg.alternativeChannel}
                          </span>
                        )}
                        <span>
                          Em produção: pausa a IA e envia alerta para{' '}
                          <strong className="font-mono text-[#DFDFDD]">
                            {connectionConfig.alertPhone || 'seu WhatsApp'}
                          </strong>
                          .
                        </span>
                      </div>
                    </div>
                  );
                }

                const isLead = msg.sender === 'lead';
                return (
                  <div
                    key={msg.id}
                    className={`flex ${isLead ? 'justify-end' : 'justify-start'}`}
                  >
                    <div
                      className={`max-w-[82%] rounded-lg px-3.5 py-2.5 border ${
                        isLead
                          ? 'bg-[#1D2A24] border-[#2B3F35] text-[#E6E6E5]'
                          : 'bg-[#241E2B] border-[#352C40] text-[#E6E6E5]'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-3 mb-1">
                        <span
                          className={`inline-flex items-center gap-1 text-[10.5px] font-medium ${
                            isLead ? 'text-[#7CC49A]' : 'text-[#C09EEB]'
                          }`}
                        >
                          {isLead ? (
                            <>
                              <User className="w-3 h-3" /> Você (cliente)
                            </>
                          ) : (
                            <>
                              <Bot className="w-3 h-3" /> IA SDR
                            </>
                          )}
                        </span>
                        <span className="text-[10px] font-mono text-[#6F6E69]">
                          {msg.timeLabel}
                        </span>
                      </div>
                      <p className="text-[13.5px] leading-relaxed whitespace-pre-wrap">
                        {msg.text}
                      </p>
                      {!isLead && msg.ragSources && msg.ragSources.length > 0 && (
                        <div className="flex flex-wrap items-center gap-1 mt-2 pt-1.5 border-t border-white/[0.06]">
                          <span className="text-[10px] text-[#8A8985]">RAG:</span>
                          {msg.ragSources.map((src) => (
                            <span
                              key={src.document_id}
                              className="px-1.5 py-0.5 rounded bg-white/[0.06] text-[10px] font-mono text-[#7BB5E8]"
                            >
                              {src.title} ({Math.round(src.score * 100)}%)
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}

              {isThinking && (
                <div className="flex justify-start">
                  <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-md bg-[#241E2B] border border-[#352C40] text-xs text-[#C09EEB]">
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    Gerando resposta...
                  </div>
                </div>
              )}

              {errorText && (
                <div className="rounded-md border border-[#472B29] bg-[#261B1A] px-3 py-2 text-xs text-[#F19A96]">
                  {errorText}
                </div>
              )}

              <div ref={endRef} />
            </div>

            <div className="p-3.5 border-t border-[#2B2B2B] bg-[#202020] space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="inline-flex items-center gap-1 text-[11px] text-[#7F7E7A] mr-0.5">
                    <Sparkles className="w-3 h-3 text-[#C09EEB]" />
                    Testes:
                  </span>
                  <button
                    type="button"
                    disabled={isThinking || handedOff}
                    onClick={() => void sendFragmentedSample()}
                    className="px-2 py-1 rounded bg-[#2E243B] hover:bg-[#3A2D4A] disabled:opacity-40 text-[11px] text-[#C09EEB] transition-colors cursor-pointer"
                  >
                    8 msgs picotadas (real)
                  </button>
                  {QUICK_LEAD_REPLIES.map((promptText, idx) => (
                    <button
                      key={idx}
                      type="button"
                      disabled={isThinking || handedOff}
                      onClick={() => void sendLeadMessage(promptText, true)}
                      className="px-2 py-1 rounded bg-[#191919] hover:bg-[#2A2A2A] disabled:opacity-40 text-[11px] text-[#B4B4B2] border border-[#2F2F2F] transition-colors cursor-pointer"
                    >
                      {promptText.length > 36 ? `${promptText.slice(0, 36)}...` : promptText}
                    </button>
                  ))}
                </div>

                <label className="inline-flex items-center gap-1.5 text-[11px] text-[#9B9A97] cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={burstMode}
                    onChange={(e) => {
                      setBurstMode(e.target.checked);
                      if (!e.target.checked) clearBurstTimers();
                    }}
                    className="w-3.5 h-3.5 rounded accent-[#EBEBEB] cursor-pointer"
                  />
                  Modo picotado (agrupa 15s)
                </label>
              </div>

              {pendingBurstSeconds > 0 && (
                <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-md bg-[#191919] border border-[#2F2F2F] text-[11px] text-[#9B9A97]">
                  <span>
                    Agrupando mensagens picotadas — IA responderá tudo junto em{' '}
                    <strong className="font-mono text-[#EFEFEF]">{pendingBurstSeconds}s</strong>...
                  </span>
                  <button
                    type="button"
                    onClick={() => void evaluateHistory(messagesRef.current)}
                    className="px-2 py-0.5 rounded bg-white/[0.08] hover:bg-white/[0.14] text-[#EFEFEF] font-medium cursor-pointer"
                  >
                    Responder agora
                  </button>
                </div>
              )}

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void sendLeadMessage(draft);
                }}
                className="flex items-center gap-2"
              >
                <input
                  type="text"
                  value={draft}
                  disabled={isThinking || handedOff}
                  onChange={(e) => setDraft(e.target.value)}
                  placeholder={
                    handedOff
                      ? 'IA pausada após transbordo. Clique em "Reiniciar" para testar novamente.'
                      : burstMode
                        ? 'Envie várias mensagens curtas em sequência (a IA aguarda 15s e responde tudo junto)...'
                        : 'Digite como o dono da empresa respondendo no WhatsApp...'
                  }
                  className="flex-1 px-3 py-2 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13.5px] text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252] disabled:opacity-50"
                />
                <button
                  type="submit"
                  disabled={!draft.trim() || isThinking || handedOff}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md bg-[#EBEBEB] hover:bg-white disabled:bg-[#2A2A2A] disabled:text-[#6F6E69] text-[#191919] font-medium text-xs transition-colors cursor-pointer"
                >
                  <Send className="w-3.5 h-3.5" />
                  Enviar
                </button>
              </form>
            </div>
          </>
        ) : (
          <div className="flex-1 overflow-y-auto p-5 space-y-4 bg-[#191919] min-h-[380px]">
            <div className="rounded-lg bg-[#202020] border border-[#2C2C2C] p-4 space-y-3">
              <div>
                <h4 className="text-sm font-semibold text-[#EFEFEF]">
                  Conversa real via WhatsApp
                </h4>
                <p className="text-xs text-[#8A8985] mt-0.5">
                  Dispara a 1ª mensagem para seu número pessoal e deixa a IA responder pelo Worker + Webhook (debounce ~10s).
                </p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-12 gap-2.5 items-end">
                <div className="sm:col-span-7 space-y-1">
                  <label className="flex items-center gap-1.5 text-[11px] text-[#9B9A97]">
                    <Phone className="w-3 h-3" /> Número pessoal para teste
                  </label>
                  <input
                    type="text"
                    value={waTargetPhone}
                    onChange={(e) => setWaTargetPhone(e.target.value)}
                    placeholder="5573988323477"
                    className="w-full px-3 py-1.5 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13px] font-mono text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
                  />
                </div>
                <div className="sm:col-span-5">
                  <button
                    type="button"
                    disabled={isSendingWaTest || !waTargetPhone.trim()}
                    onClick={() => void handleStartWhatsAppTest()}
                    className="w-full inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-md bg-[#EBEBEB] hover:bg-white disabled:opacity-50 text-[#191919] font-medium text-xs transition-colors cursor-pointer"
                  >
                    {isSendingWaTest ? (
                      <>
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        Disparando...
                      </>
                    ) : (
                      <>
                        <Send className="w-3.5 h-3.5" />
                        {liveWaLead ? 'Reiniciar teste' : 'Iniciar teste'}
                      </>
                    )}
                  </button>
                </div>
              </div>

              <div className="rounded-md bg-[#191919] border border-[#2B2B2B] p-3 space-y-1">
                <span className="text-[10.5px] text-[#7F7E7A]">
                  1ª mensagem para +{normalizeDigits(waTargetPhone) || '...'}:
                </span>
                <p className="text-xs text-[#DFDFDD] leading-relaxed">{openingPreview}</p>
              </div>

              {waError && (
                <div className="rounded-md border border-[#472B29] bg-[#261B1A] px-3 py-2 text-xs text-[#F19A96]">
                  {waError}
                </div>
              )}
            </div>

            {liveWaLead ? (
              <div className="rounded-lg bg-[#202020] border border-[#2C2C2C] overflow-hidden">
                <div className="px-4 py-2.5 border-b border-[#2B2B2B] flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`w-1.5 h-1.5 rounded-full ${
                        liveWaLead.aiActive ? 'bg-[#4DAB9A]' : 'bg-[#DFAB01]'
                      }`}
                    />
                    <span className="text-xs font-medium text-[#EFEFEF]">
                      Espelho ao vivo ({liveWaLead.messages.length})
                    </span>
                    <span className="text-[11px] px-1.5 py-0.5 rounded bg-[#2A2A2A] text-[#9B9A97]">
                      {liveWaLead.aiActive ? 'IA ativa' : 'IA pausada'}
                    </span>
                  </div>

                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        onClose();
                        openLeadInChat(liveWaLead.id);
                      }}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded bg-white/[0.06] hover:bg-white/[0.11] text-[11px] text-[#DFDFDD] cursor-pointer"
                    >
                      Abrir no chat <ExternalLink className="w-3 h-3" />
                    </button>
                    <button
                      type="button"
                      disabled={isDeletingWaLead}
                      onClick={() => void handleDeleteWaTestLead()}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded bg-[#3B2322] hover:bg-[#492B2A] text-[11px] text-[#F19A96] cursor-pointer"
                    >
                      <Trash2 className="w-3 h-3" />
                      Limpar
                    </button>
                  </div>
                </div>

                <div className="p-4 space-y-2.5 max-h-64 overflow-y-auto bg-[#191919]">
                  {liveWaLead.handoffSummary && (
                    <div className="rounded-md border border-[#473924] bg-[#26211B] p-3 text-xs text-[#EFEFEF]">
                      <div className="font-medium text-[#E9B96E] flex items-center gap-1 mb-1">
                        <Flame className="w-3.5 h-3.5" /> Transbordo acionado
                      </div>
                      {liveWaLead.handoffSummary}
                    </div>
                  )}

                  {liveWaLead.messages.map((m) => {
                    const isLead = m.sender === 'lead';
                    return (
                      <div
                        key={m.id}
                        className={`flex ${isLead ? 'justify-end' : 'justify-start'}`}
                      >
                        <div
                          className={`max-w-[85%] rounded-md px-3 py-2 text-xs border ${
                            isLead
                              ? 'bg-[#1D2A24] border-[#2B3F35] text-[#E6E6E5]'
                              : 'bg-[#241E2B] border-[#352C40] text-[#E6E6E5]'
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2 text-[10px] text-[#8A8985] mb-0.5">
                            <span>{isLead ? 'Você (WhatsApp)' : 'IA SDR'}</span>
                            <span className="font-mono">{m.timeLabel}</span>
                          </div>
                          <p className="whitespace-pre-wrap leading-relaxed">{m.text}</p>
                        </div>
                      </div>
                    );
                  })}
                  <div ref={endRef} />
                </div>
              </div>
            ) : (
              <div className="rounded-lg border border-dashed border-[#2F2F2F] p-6 text-center text-xs text-[#7F7E7A]">
                Clique em <strong className="text-[#DFDFDD]">Iniciar teste</strong> acima e responda pelo celular para acompanhar a conversa ao vivo.
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
