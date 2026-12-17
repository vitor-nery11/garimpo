import { useEffect, useMemo, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import {
  BadgeCheck,
  BookOpen,
  Bot,
  CalendarCheck,
  CalendarClock,
  ExternalLink,
  Flame,
  Loader2,
  MapPin,
  MessageSquare,
  Phone,
  RefreshCw,
  Search,
  Send,
  Sparkles,
  Trash2,
  User,
} from 'lucide-react';
import { DiagnosticBadge } from '../components/DiagnosticBadge';
import { useGarimpo } from '../context/GarimpoContext';
import { garimpoApi } from '../services/api';
import type { FunnelStage } from '../types/garimpo';

type ChatFilterTab = 'precisam_de_mim' | 'ia_conversando' | 'todos';

const QUICK_REPLIES = [
  'Olá! Aqui é o Vitor, da Virtus Solutions. Vi que pediu mais detalhes — posso preparar uma prévia da página para vocês verem sem compromisso?',
  'Posso montar uma prévia da página com seus serviços, depoimentos e botão direto pro WhatsApp com respostas automáticas e agendamento. Sem compromisso: você só dá uma olhada e, se gostar, separamos uns 30 minutinhos pra eu te mostrar como funciona. Posso preparar?',
  'Se preferir, posso enviar o link da prévia aqui mesmo hoje pra vocês avaliarem com calma.',
];

function matchesFilterTab(
  lead: { stage: FunnelStage; aiActive: boolean },
  tab: ChatFilterTab
): boolean {
  if (tab === 'todos') return true;
  if (tab === 'precisam_de_mim') return lead.stage === 'assumir_conversa';
  return lead.aiActive && (lead.stage === 'em_conversa_ia' || lead.stage === 'abordado');
}

export function ChatPage() {
  const queryClient = useQueryClient();
  const {
    backendMode,
    leads,
    selectedChatLeadId,
    setSelectedChatLeadId,
    toggleLeadAi,
    updateLeadCommercial,
    sendManualMessage,
    deleteLead,
    moveLeadStage,
    syncWhatsAppHistory,
    pushToast,
  } = useGarimpo();

  const [filterTab, setFilterTab] = useState<ChatFilterTab>('precisam_de_mim');
  const [searchQuery, setSearchQuery] = useState('');
  const [draft, setDraft] = useState('');
  const [isSyncing, setIsSyncing] = useState(false);
  const [savingRagId, setSavingRagId] = useState<string | null>(null);
  const [dealValueInput, setDealValueInput] = useState('');
  const [meetingAtInput, setMeetingAtInput] = useState('');
  const [nextFollowupInput, setNextFollowupInput] = useState('');
  const [savingCommercial, setSavingCommercial] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const handleSaveToRag = async (leadId: string) => {
    if (backendMode !== 'api') {
      pushToast('Disponível com backend conectado', 'Conecte a API para indexar conversas.', 'info');
      return;
    }
    setSavingRagId(leadId);
    try {
      const doc = await garimpoApi.saveLeadToKnowledge(leadId);
      await queryClient.invalidateQueries({ queryKey: ['knowledge'] });
      pushToast(
        'Conversa salva na Base RAG!',
        `"${doc.title}" já está indexada para a IA usar como referência neste nicho.`,
        'success'
      );
    } catch (err) {
      pushToast(
        'Erro ao salvar conversa no RAG',
        err instanceof Error ? err.message : 'Tente novamente.',
        'warning'
      );
    } finally {
      setSavingRagId(null);
    }
  };
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const prevSelectedLeadIdRef = useRef<string | null>(selectedChatLeadId);

  const filteredContacts = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return leads.filter((lead) => {
      const matchesTab = matchesFilterTab(lead, filterTab);
      const matchesQuery =
        !q ||
        lead.companyName.toLowerCase().includes(q) ||
        lead.niche.toLowerCase().includes(q) ||
        lead.city.toLowerCase().includes(q);

      return matchesTab && matchesQuery;
    });
  }, [leads, filterTab, searchQuery]);

  const activeLead = useMemo(
    () =>
      filteredContacts.find((l) => l.id === selectedChatLeadId) ??
      leads.find((l) => l.id === selectedChatLeadId) ??
      filteredContacts[0] ??
      null,
    [leads, selectedChatLeadId, filteredContacts]
  );

  useEffect(() => {
    setDealValueInput(
      activeLead?.dealValue !== undefined && activeLead?.dealValue !== null
        ? String(activeLead.dealValue)
        : ''
    );
    setMeetingAtInput(
      activeLead?.meetingAt ? activeLead.meetingAt.slice(0, 16) : ''
    );
    setNextFollowupInput(
      activeLead?.nextFollowupAt ? activeLead.nextFollowupAt.slice(0, 10) : ''
    );
  }, [activeLead?.id, activeLead?.dealValue, activeLead?.meetingAt, activeLead?.nextFollowupAt]);

  // Only switch filterTab automatically when navigating externally to a different lead
  useEffect(() => {
    if (selectedChatLeadId === prevSelectedLeadIdRef.current) return;
    prevSelectedLeadIdRef.current = selectedChatLeadId;
    if (!selectedChatLeadId) return;
    const target = leads.find((l) => l.id === selectedChatLeadId);
    if (target && !matchesFilterTab(target, filterTab)) {
      setFilterTab('todos');
    }
  }, [selectedChatLeadId, leads, filterTab]);

  const handleSelectFilterTab = (nextTab: ChatFilterTab) => {
    setFilterTab(nextTab);
    const matching = leads.filter((l) => matchesFilterTab(l, nextTab));
    const currentStillMatches = matching.some((l) => l.id === selectedChatLeadId);
    if (!currentStillMatches) {
      const nextId = matching[0]?.id ?? null;
      prevSelectedLeadIdRef.current = nextId;
      setSelectedChatLeadId(nextId);
    }
  };

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [activeLead?.id, activeLead?.messages.length]);

  useEffect(() => {
    setConfirmDeleteId(null);
  }, [activeLead?.id]);

  const handleConfirmDelete = async (leadId: string) => {
    setDeletingId(leadId);
    try {
      await deleteLead(leadId);
      setConfirmDeleteId(null);
    } finally {
      setDeletingId(null);
    }
  };

  const counts = useMemo(
    () => ({
      precisam: leads.filter((l) => l.stage === 'assumir_conversa').length,
      ia: leads.filter(
        (l) => l.aiActive && (l.stage === 'em_conversa_ia' || l.stage === 'abordado')
      ).length,
      todos: leads.length,
    }),
    [leads]
  );

  const handleSend = (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeLead || !draft.trim()) return;
    sendManualMessage(activeLead.id, draft);
    setDraft('');
  };

  const handleSync = async () => {
    setIsSyncing(true);
    try {
      await syncWhatsAppHistory();
    } finally {
      setIsSyncing(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3 pb-4 border-b border-[#2B2B2B]">
        <div>
          <h2 className="text-[26px] font-semibold tracking-[-0.02em] text-[#EFEFEF] leading-tight">
            Conversas
          </h2>
          <p className="text-[13.5px] text-[#9B9A97] mt-1">
            Acompanhe as abordagens da IA e assuma o atendimento quando o lead esquentar.
          </p>
        </div>

        <button
          type="button"
          disabled={isSyncing}
          onClick={() => void handleSync()}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-[#202020] hover:bg-[#2A2A2A] disabled:opacity-50 border border-[#2F2F2F] text-xs font-medium text-[#DFDFDD] transition-colors cursor-pointer self-start sm:self-auto"
        >
          <RefreshCw className={`w-3.5 h-3.5 text-[#7CC49A] ${isSyncing ? 'animate-spin' : ''}`} />
          {isSyncing ? 'Sincronizando...' : 'Sincronizar WhatsApp'}
        </button>
      </div>

      {/* Clean 3-pane Notion Workspace */}
      <div className="rounded-lg bg-[#202020] border border-[#2C2C2C] overflow-hidden grid grid-cols-1 lg:grid-cols-12 min-h-[620px] lg:h-[calc(100vh-11.5rem)]">
        {/* Left: Contacts */}
        <div className="lg:col-span-3 border-b lg:border-b-0 lg:border-r border-[#2B2B2B] flex flex-col bg-[#1D1D1D] min-h-[260px] lg:min-h-0">
          <div className="p-2.5 border-b border-[#2B2B2B] space-y-2">
            <div className="grid grid-cols-3 gap-1 bg-[#191919] p-0.5 rounded-md border border-[#2B2B2B]">
              <button
                type="button"
                onClick={() => handleSelectFilterTab('precisam_de_mim')}
                className={`px-1.5 py-1 rounded text-[11px] font-medium transition-colors cursor-pointer truncate ${
                  filterTab === 'precisam_de_mim'
                    ? 'bg-[#3D281D] text-[#F2A36B]'
                    : 'text-[#8A8985] hover:text-[#EFEFEF]'
                }`}
              >
                Mim ({counts.precisam})
              </button>
              <button
                type="button"
                onClick={() => handleSelectFilterTab('ia_conversando')}
                className={`px-1.5 py-1 rounded text-[11px] font-medium transition-colors cursor-pointer truncate ${
                  filterTab === 'ia_conversando'
                    ? 'bg-[#2E243B] text-[#C09EEB]'
                    : 'text-[#8A8985] hover:text-[#EFEFEF]'
                }`}
              >
                IA ({counts.ia})
              </button>
              <button
                type="button"
                onClick={() => handleSelectFilterTab('todos')}
                className={`px-1.5 py-1 rounded text-[11px] font-medium transition-colors cursor-pointer truncate ${
                  filterTab === 'todos'
                    ? 'bg-white/[0.1] text-[#EFEFEF]'
                    : 'text-[#8A8985] hover:text-[#EFEFEF]'
                }`}
              >
                Todos ({counts.todos})
              </button>
            </div>

            <div className="relative">
              <Search className="w-3.5 h-3.5 text-[#6F6E69] absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Buscar conversa..."
                className="w-full pl-8 pr-2.5 py-1.5 rounded-md bg-[#191919] border border-[#2B2B2B] text-xs text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252]"
              />
            </div>
          </div>

          <div className="flex-1 overflow-y-auto divide-y divide-[#262626]">
            {filteredContacts.length === 0 ? (
              <div className="p-6 text-center text-xs text-[#6F6E69]">
                Nenhuma conversa neste filtro.
              </div>
            ) : (
              filteredContacts.map((lead) => {
                const isSelected = activeLead?.id === lead.id;
                const lastMsg = lead.messages[lead.messages.length - 1];
                const isHot = lead.stage === 'assumir_conversa';

                return (
                  <div
                    key={lead.id}
                    className={`group relative transition-colors flex items-start gap-2.5 px-3 py-2.5 ${
                      isSelected ? 'bg-white/[0.07]' : 'hover:bg-white/[0.035]'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => setSelectedChatLeadId(lead.id)}
                      className="flex-1 min-w-0 text-left cursor-pointer flex items-start gap-2.5"
                    >
                      <div
                        className={`w-8 h-8 rounded-md flex items-center justify-center shrink-0 text-[11px] font-semibold ${
                          isHot
                            ? 'bg-[#3D281D] text-[#F2A36B]'
                            : 'bg-[#2A2A2A] text-[#B4B4B2]'
                        }`}
                      >
                        {isHot ? (
                          <Flame className="w-3.5 h-3.5" />
                        ) : (
                          lead.companyName.slice(0, 2).toUpperCase()
                        )}
                      </div>

                      <div className="flex-1 min-w-0">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[13px] font-medium text-[#EFEFEF] truncate">
                            {lead.companyName}
                          </span>
                          <span className="text-[10px] font-mono text-[#6F6E69] shrink-0 group-hover:hidden">
                            {lastMsg?.timeLabel ?? 'Fila'}
                          </span>
                        </div>
                        <div className="text-[11.5px] text-[#8A8985] truncate mt-0.5">
                          {lastMsg
                            ? `${lastMsg.sender === 'ai' ? 'IA: ' : lastMsg.sender === 'user' ? 'Você: ' : ''}${lastMsg.text}`
                            : 'Aguardando 1º disparo'}
                        </div>
                        <div className="mt-1.5 flex items-center gap-1.5">
                          <span
                            className={`text-[10px] px-1.5 py-0.5 rounded font-medium leading-none ${
                              lead.aiActive
                                ? 'bg-[#2E243B] text-[#C09EEB]'
                                : 'bg-[#2A2A2A] text-[#8A8985]'
                            }`}
                          >
                            {lead.aiActive ? 'IA ativa' : 'IA pausada'}
                          </span>
                          <span className="text-[10.5px] text-[#6F6E69] truncate">
                            {lead.niche}
                          </span>
                        </div>
                      </div>
                    </button>

                    {confirmDeleteId === lead.id ? (
                      <div className="flex items-center gap-1 shrink-0 pt-0.5">
                        <button
                          type="button"
                          disabled={deletingId === lead.id}
                          onClick={() => void handleConfirmDelete(lead.id)}
                          className="px-1.5 py-0.5 rounded bg-[#4A2524] hover:bg-[#5E2D2C] text-[10px] font-medium text-[#F5B0AC] cursor-pointer disabled:opacity-50"
                        >
                          {deletingId === lead.id ? '...' : 'Apagar'}
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(null)}
                          className="px-1.5 py-0.5 rounded bg-[#2A2A2A] hover:bg-[#353535] text-[10px] text-[#9B9A97] cursor-pointer"
                        >
                          Não
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteId(lead.id)}
                        title={`Apagar ${lead.companyName}`}
                        aria-label={`Apagar ${lead.companyName}`}
                        className="opacity-0 group-hover:opacity-100 focus:opacity-100 p-1 rounded text-[#7F7E7A] hover:text-[#F19A96] hover:bg-[#3B2322]/70 transition-all cursor-pointer shrink-0"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </div>

        {/* Center: Messages */}
        <div className="lg:col-span-6 flex flex-col bg-[#191919] border-b lg:border-b-0 lg:border-r border-[#2B2B2B] min-h-[420px] lg:min-h-0">
          {activeLead ? (
            <>
              <div className="px-4 py-3 border-b border-[#2B2B2B] bg-[#202020] flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0">
                  <h3 className="text-sm font-semibold text-[#EFEFEF] truncate flex items-center gap-2">
                    {activeLead.companyName}
                    {activeLead.stage === 'assumir_conversa' && (
                      <span className="px-1.5 py-0.5 rounded text-[10px] font-medium bg-[#3D281D] text-[#F2A36B]">
                        Transbordo
                      </span>
                    )}
                  </h3>
                  <p className="text-xs text-[#8A8985] truncate mt-0.5">
                    {activeLead.niche} · {activeLead.city}
                    {activeLead.neighborhood ? ` (${activeLead.neighborhood})` : ''}
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => toggleLeadAi(activeLead.id)}
                    className={`inline-flex items-center gap-2 px-2.5 py-1.5 rounded-md border text-xs font-medium transition-colors cursor-pointer ${
                      activeLead.aiActive
                        ? 'bg-[#2E243B] text-[#C09EEB] border-[#3F3152]'
                        : 'bg-[#262626] text-[#9B9A97] border-[#333333] hover:text-[#EFEFEF]'
                    }`}
                  >
                    <span
                      className={`w-6 h-3.5 rounded-full relative transition-colors ${
                        activeLead.aiActive ? 'bg-[#9D7AD6]' : 'bg-[#4B4B4B]'
                      }`}
                    >
                      <span
                        className={`absolute top-0.5 w-2.5 h-2.5 rounded-full bg-white transition-all ${
                          activeLead.aiActive ? 'left-3' : 'left-0.5'
                        }`}
                      />
                    </span>
                    {activeLead.aiActive ? 'IA ativa' : 'IA pausada'}
                  </button>

                  {activeLead.messages.length > 0 && (
                    <button
                      type="button"
                      disabled={savingRagId === activeLead.id}
                      onClick={() => void handleSaveToRag(activeLead.id)}
                      title="Salvar esta conversa na Base de Conhecimento (RAG) como referência para a IA"
                      className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md bg-[#262626] hover:bg-[#323232] border border-[#353535] text-xs font-medium text-[#7BB5E8] transition-colors cursor-pointer disabled:opacity-50"
                    >
                      {savingRagId === activeLead.id ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <BookOpen className="w-3.5 h-3.5" />
                      )}
                      Salvar no RAG
                    </button>
                  )}

                  <a
                    href={`https://wa.me/${activeLead.phone}`}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md bg-[#EBEBEB] hover:bg-white text-[#191919] font-medium text-xs transition-colors"
                  >
                    WhatsApp
                    <ExternalLink className="w-3 h-3" />
                  </a>

                  {confirmDeleteId === activeLead.id ? (
                    <div className="inline-flex items-center gap-1">
                      <button
                        type="button"
                        disabled={deletingId === activeLead.id}
                        onClick={() => void handleConfirmDelete(activeLead.id)}
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md bg-[#4A2524] hover:bg-[#5E2D2C] border border-[#6E3533] text-xs font-medium text-[#F5B0AC] transition-colors cursor-pointer disabled:opacity-50"
                      >
                        {deletingId === activeLead.id ? (
                          <Loader2 className="w-3 h-3 animate-spin" />
                        ) : (
                          <Trash2 className="w-3 h-3" />
                        )}
                        Confirmar
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteId(null)}
                        className="px-2 py-1.5 rounded-md bg-[#262626] hover:bg-[#323232] text-xs text-[#9B9A97] cursor-pointer"
                      >
                        Cancelar
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setConfirmDeleteId(activeLead.id)}
                      title="Apagar contato e histórico"
                      aria-label="Apagar contato"
                      className="inline-flex items-center gap-1 px-2 py-1.5 rounded-md bg-[#262626] hover:bg-[#3B2322] border border-[#333333] hover:border-[#593330] text-xs text-[#9B9A97] hover:text-[#F19A96] transition-colors cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
              </div>

              {/* Message Feed */}
              <div className="flex-1 overflow-y-auto p-4 space-y-3">
                {activeLead.messages.length === 0 ? (
                  <div className="h-full flex flex-col items-center justify-center text-center text-[#7F7E7A] py-12">
                    <MessageSquare className="w-6 h-6 mb-2 text-[#555552]" />
                    <p className="text-sm font-medium text-[#9B9A97]">
                      Nenhuma mensagem ainda
                    </p>
                    <p className="text-xs text-[#6F6E69] mt-1 max-w-xs">
                      Este lead está na fila aguardando disparo ou pode ser abordado manualmente abaixo.
                    </p>
                  </div>
                ) : (
                  activeLead.messages.map((msg) => {
                    const isLead = msg.sender === 'lead';
                    const isAi = msg.sender === 'ai';

                    return (
                      <div
                        key={msg.id}
                        className={`flex ${isLead ? 'justify-start' : 'justify-end'}`}
                      >
                        <div
                          className={`max-w-[82%] rounded-lg px-3.5 py-2.5 border ${
                            isLead
                              ? 'bg-[#222222] border-[#2F2F2F] text-[#E6E6E5]'
                              : isAi
                                ? 'bg-[#241E2B] border-[#352C40] text-[#E6E6E5]'
                                : 'bg-[#1D2A24] border-[#2B3F35] text-[#E6E6E5]'
                          }`}
                        >
                          <div className="flex items-center justify-between gap-3 mb-1">
                            <span
                              className={`inline-flex items-center gap-1 text-[10.5px] font-medium ${
                                isLead
                                  ? 'text-[#9B9A97]'
                                  : isAi
                                    ? 'text-[#C09EEB]'
                                    : 'text-[#7CC49A]'
                              }`}
                            >
                              {isLead ? (
                                activeLead.companyName
                              ) : isAi ? (
                                <>
                                  <Bot className="w-3 h-3" /> IA SDR
                                </>
                              ) : (
                                <>
                                  <User className="w-3 h-3" /> Você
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
                        </div>
                      </div>
                    );
                  })
                )}
                <div ref={messagesEndRef} />
              </div>

              {/* Manual Reply Input */}
              <form
                onSubmit={handleSend}
                className="p-3 border-t border-[#2B2B2B] bg-[#202020] space-y-2"
              >
                {activeLead.aiActive && (
                  <p className="text-[11px] text-[#9B9A97] flex items-center gap-1.5 px-1">
                    <Bot className="w-3 h-3 text-[#C09EEB]" />
                    Ao enviar manualmente, a IA será pausada para este contato.
                  </p>
                )}
                <div className="flex items-center gap-2">
                  <input
                    type="text"
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    placeholder="Escreva uma resposta manual..."
                    className="flex-1 px-3 py-2 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13.5px] text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252]"
                  />
                  <button
                    type="submit"
                    disabled={!draft.trim()}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md bg-[#EBEBEB] hover:bg-white disabled:bg-[#2A2A2A] disabled:text-[#6F6E69] text-[#191919] font-medium text-xs transition-colors cursor-pointer"
                  >
                    <Send className="w-3.5 h-3.5" />
                    Enviar
                  </button>
                </div>
              </form>
            </>
          ) : (
            <div className="flex-1 flex items-center justify-center text-[#6F6E69] text-sm">
              Selecione uma conversa na lista lateral.
            </div>
          )}
        </div>

        {/* Right: Context Panel */}
        <div className="lg:col-span-3 bg-[#1D1D1D] p-4 flex flex-col gap-5 overflow-y-auto">
          {activeLead ? (
            <>
              <div className="space-y-2">
                <div className="flex items-center gap-1.5 text-xs font-medium text-[#E9B96E]">
                  <Sparkles className="w-3.5 h-3.5" />
                  Resumo do transbordo
                </div>
                <div className="rounded-md bg-[#26211B] border border-[#3B3226] p-3 text-xs text-[#DFDFDD] leading-relaxed">
                  {activeLead.handoffSummary ||
                    'Nenhum resumo gerado ainda. Quando a IA identificar interesse ou pedido de orçamento, o contexto aparecerá aqui.'}
                </div>
              </div>

              <div className="space-y-2.5 pt-3 border-t border-[#2B2B2B]">
                <h4 className="text-xs font-medium text-[#8A8985]">Dados do lead</h4>
                <DiagnosticBadge diagnostic={activeLead.diagnostic} compact />

                <div className="space-y-1.5 text-xs text-[#B4B4B2] pt-1">
                  <div className="flex items-center gap-2">
                    <Phone className="w-3.5 h-3.5 text-[#6F6E69] shrink-0" />
                    <span className="font-mono">+{activeLead.phone}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <MapPin className="w-3.5 h-3.5 text-[#6F6E69] shrink-0" />
                    <span>
                      {activeLead.neighborhood
                        ? `${activeLead.neighborhood}, ${activeLead.city}`
                        : activeLead.city}
                    </span>
                  </div>
                  {activeLead.instagramHandle && (
                    <div className="text-[#E9B96E] font-mono text-[11px]">
                      Instagram: {activeLead.instagramHandle}
                    </div>
                  )}
                </div>
              </div>

              <div className="space-y-2 pt-3 border-t border-[#2B2B2B]">
                <label className="block text-xs font-medium text-[#8A8985]">
                  Etapa no funil
                </label>
                <select
                  value={activeLead.stage}
                  onChange={(e) =>
                    moveLeadStage(activeLead.id, e.target.value as FunnelStage)
                  }
                  className="w-full px-2.5 py-1.5 rounded-md bg-[#191919] border border-[#2F2F2F] text-xs text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
                >
                  <option value="na_fila">Na fila</option>
                  <option value="abordado">Abordado</option>
                  <option value="em_conversa_ia">Em conversa (IA)</option>
                  <option value="assumir_conversa">Assumir conversa</option>
                  <option value="proposta_fechado">Proposta / Fechado</option>
                  <option value="sem_interesse">Sem interesse</option>
                </select>
              </div>

              <div className="space-y-2.5 pt-3 border-t border-[#2B2B2B]">
                <h4 className="text-xs font-medium text-[#8A8985]">Resultado comercial</h4>

                <button
                  type="button"
                  disabled={savingCommercial}
                  onClick={async () => {
                    setSavingCommercial(true);
                    try {
                      const nextMeeting = !activeLead.meetingScheduled;
                      await updateLeadCommercial(activeLead.id, {
                        meetingScheduled: nextMeeting,
                        meetingAt:
                          nextMeeting && meetingAtInput
                            ? new Date(meetingAtInput).toISOString()
                            : null,
                      });
                    } finally {
                      setSavingCommercial(false);
                    }
                  }}
                  className={`w-full flex items-center justify-between px-2.5 py-2 rounded-md border text-xs font-medium transition-colors cursor-pointer ${
                    activeLead.meetingScheduled
                      ? 'bg-[#1E2D3D] border-[#314D69] text-[#7BB5E8]'
                      : 'bg-[#191919] border-[#2F2F2F] text-[#B4B4B2] hover:text-[#EFEFEF]'
                  }`}
                >
                  <span className="inline-flex items-center gap-1.5">
                    <CalendarCheck className="w-3.5 h-3.5" />
                    Reunião agendada
                  </span>
                  <span>{activeLead.meetingScheduled ? 'Sim' : 'Marcar'}</span>
                </button>

                {activeLead.meetingScheduled && (
                  <div className="flex items-center gap-1.5">
                    <input
                      type="datetime-local"
                      value={meetingAtInput}
                      onChange={(e) => setMeetingAtInput(e.target.value)}
                      className="flex-1 px-2 py-1 rounded bg-[#191919] border border-[#2F2F2F] text-[11px] text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
                    />
                    <button
                      type="button"
                      disabled={savingCommercial || !meetingAtInput}
                      onClick={async () => {
                        setSavingCommercial(true);
                        try {
                          await updateLeadCommercial(activeLead.id, {
                            meetingScheduled: true,
                            meetingAt: new Date(meetingAtInput).toISOString(),
                          });
                        } finally {
                          setSavingCommercial(false);
                        }
                      }}
                      className="px-2 py-1 rounded bg-[#2A2A2A] hover:bg-[#343434] text-[11px] text-[#EFEFEF] cursor-pointer disabled:opacity-50"
                    >
                      OK
                    </button>
                  </div>
                )}

                <button
                  type="button"
                  disabled={savingCommercial}
                  onClick={async () => {
                    setSavingCommercial(true);
                    try {
                      const nextClosed = !activeLead.dealClosed;
                      const parsedVal = Number(dealValueInput.replace(',', '.'));
                      await updateLeadCommercial(activeLead.id, {
                        dealClosed: nextClosed,
                        ...(nextClosed && Number.isFinite(parsedVal) && parsedVal > 0
                          ? { dealValue: parsedVal }
                          : {}),
                      });
                    } finally {
                      setSavingCommercial(false);
                    }
                  }}
                  className={`w-full flex items-center justify-between px-2.5 py-2 rounded-md border text-xs font-medium transition-colors cursor-pointer ${
                    activeLead.dealClosed
                      ? 'bg-[#1F3329] border-[#2E523F] text-[#7CC49A]'
                      : 'bg-[#191919] border-[#2F2F2F] text-[#B4B4B2] hover:text-[#EFEFEF]'
                  }`}
                >
                  <span className="inline-flex items-center gap-1.5">
                    <BadgeCheck className="w-3.5 h-3.5" />
                    Venda fechada
                  </span>
                  <span>{activeLead.dealClosed ? 'Fechado' : 'Marcar'}</span>
                </button>

                <div className="flex items-center gap-1.5">
                  <div className="relative flex-1">
                    <span className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[11px] text-[#6F6E69]">
                      R$
                    </span>
                    <input
                      type="number"
                      min="0"
                      step="50"
                      value={dealValueInput}
                      onChange={(e) => setDealValueInput(e.target.value)}
                      placeholder="Valor do contrato"
                      className="w-full pl-8 pr-2 py-1.5 rounded bg-[#191919] border border-[#2F2F2F] text-xs text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252]"
                    />
                  </div>
                  <button
                    type="button"
                    disabled={savingCommercial || !dealValueInput.trim()}
                    onClick={async () => {
                      const parsed = Number(dealValueInput.replace(',', '.'));
                      if (!Number.isFinite(parsed) || parsed < 0) return;
                      setSavingCommercial(true);
                      try {
                        await updateLeadCommercial(activeLead.id, {
                          dealClosed: true,
                          dealValue: parsed,
                        });
                      } finally {
                        setSavingCommercial(false);
                      }
                    }}
                    className="px-2.5 py-1.5 rounded bg-[#EBEBEB] hover:bg-white disabled:opacity-40 text-[#191919] text-xs font-medium cursor-pointer"
                  >
                    Salvar
                  </button>
                </div>
              </div>

              <div className="space-y-2 pt-3 border-t border-[#2B2B2B]">
                <div className="flex items-center justify-between gap-2">
                  <h4 className="inline-flex items-center gap-1.5 text-xs font-medium text-[#C8A6F5]">
                    <CalendarClock className="w-3.5 h-3.5" />
                    Agendar retorno (Follow-up)
                  </h4>
                  {activeLead.nextFollowupAt && (
                    <button
                      type="button"
                      disabled={savingCommercial}
                      onClick={async () => {
                        setSavingCommercial(true);
                        try {
                          await updateLeadCommercial(activeLead.id, { nextFollowupAt: null });
                        } finally {
                          setSavingCommercial(false);
                        }
                      }}
                      className="text-[11px] text-[#F19A96] hover:underline cursor-pointer"
                    >
                      Limpar
                    </button>
                  )}
                </div>

                <div className="grid grid-cols-3 gap-1.5">
                  {[
                    { label: '+7 dias', days: 7 },
                    { label: '+15 dias', days: 15 },
                    { label: '+1 mês', days: 30 },
                  ].map((opt) => (
                    <button
                      key={opt.days}
                      type="button"
                      disabled={savingCommercial}
                      onClick={async () => {
                        const dt = new Date();
                        dt.setDate(dt.getDate() + opt.days);
                        dt.setHours(14, 0, 0, 0);
                        setSavingCommercial(true);
                        try {
                          await updateLeadCommercial(activeLead.id, {
                            nextFollowupAt: dt.toISOString(),
                          });
                        } finally {
                          setSavingCommercial(false);
                        }
                      }}
                      className="px-2 py-1 rounded bg-[#242030] hover:bg-[#312A42] border border-[#39304E] text-[11px] text-[#DFDFDD] cursor-pointer disabled:opacity-50"
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>

                <div className="flex items-center gap-1.5">
                  <input
                    type="date"
                    aria-label="Data de retorno do follow-up"
                    value={nextFollowupInput}
                    onChange={(e) => setNextFollowupInput(e.target.value)}
                    className="flex-1 px-2 py-1 rounded bg-[#191919] border border-[#2F2F2F] text-[11px] text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
                  />
                  <button
                    type="button"
                    disabled={savingCommercial || !nextFollowupInput}
                    onClick={async () => {
                      setSavingCommercial(true);
                      try {
                        await updateLeadCommercial(activeLead.id, {
                          nextFollowupAt: new Date(`${nextFollowupInput}T14:00:00`).toISOString(),
                        });
                      } finally {
                        setSavingCommercial(false);
                      }
                    }}
                    className="px-2.5 py-1 rounded bg-[#EBEBEB] hover:bg-white disabled:opacity-40 text-[#191919] text-[11px] font-medium cursor-pointer"
                  >
                    Agendar
                  </button>
                </div>

                {activeLead.nextFollowupAt && (
                  <p className="text-[11px] text-[#C8A6F5]">
                    Retorno marcado para{' '}
                    {new Date(activeLead.nextFollowupAt).toLocaleDateString('pt-BR')}.
                  </p>
                )}
              </div>

              <div className="space-y-2 pt-3 border-t border-[#2B2B2B]">
                <h4 className="text-xs font-medium text-[#8A8985]">Respostas rápidas</h4>
                <div className="space-y-1.5">
                  {QUICK_REPLIES.map((snippet, index) => (
                    <button
                      key={index}
                      type="button"
                      onClick={() => setDraft(snippet)}
                      className="w-full text-left p-2.5 rounded-md bg-[#242424] hover:bg-[#2C2C2C] border border-[#2F2F2F] text-[11.5px] text-[#B4B4B2] hover:text-[#EFEFEF] leading-snug transition-colors cursor-pointer"
                    >
                      {snippet}
                    </button>
                  ))}
                </div>
              </div>
            </>
          ) : (
            <div className="text-xs text-[#6F6E69]">Sem contexto selecionado.</div>
          )}
        </div>
      </div>
    </div>
  );
}
