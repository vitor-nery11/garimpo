import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  BookOpen,
  BrainCircuit,
  CheckCircle2,
  Clock,
  Flame,
  MessageSquareCode,
  Plus,
  Save,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { BrainTestChatModal } from '../components/BrainTestChatModal';
import { KnowledgeBasePanel } from '../components/brain/KnowledgeBasePanel';
import { useGarimpo } from '../context/GarimpoContext';
import { garimpoApi } from '../services/api';
import type { BrainConfig } from '../types/garimpo';

const TEMPLATE_VARIABLES = ['{nome_empresa}', '{cidade}', '{nicho}'] as const;

const ANTIBAN_PRESETS = [
  {
    id: 'warmup',
    label: 'Aquecimento',
    hint: '15/dia · 120–240s',
    maxDailyMessages: 15,
    minIntervalSec: 120,
    maxIntervalSec: 240,
  },
  {
    id: 'safe',
    label: 'Seguro (Recomendado)',
    hint: '35/dia · 90–240s',
    maxDailyMessages: 35,
    minIntervalSec: 90,
    maxIntervalSec: 240,
  },
  {
    id: 'moderate',
    label: 'Moderado',
    hint: '50/dia · 75–210s',
    maxDailyMessages: 50,
    minIntervalSec: 75,
    maxIntervalSec: 210,
  },
] as const;

const ACTIVE_ANTIBAN_SHIELDS = [
  {
    title: 'Freio de loop de bot / URA',
    detail: 'Silencia URA (2+ opções) sem setor comercial e pausa IA em erro de bot.',
  },
  {
    title: 'Saída imediata em recusa / opt-out',
    detail: 'Nunca insiste; envia 1 despedida educada (ou silêncio) e marca Sem interesse.',
  },
  {
    title: 'Disjuntor automático (Circuit Breaker)',
    detail: 'Pausa Disparos e Follow-up ao detectar queda do WhatsApp (0 leads na DLQ).',
  },
  {
    title: 'Espaçamento global & pausa de lote',
    detail: 'Mín. 45s entre qualquer envio + descanso de 12–18 min a cada 7 envios.',
  },
  {
    title: 'Digitação humanizada',
    detail: 'Status "digitando..." proporcional ao tamanho do texto (2,5s a 12s).',
  },
  {
    title: 'Validação 1-a-1 & trava de 7 dias',
    detail: 'Checa 1 WhatsApp por vez antes do disparo + bloqueia auto follow-up > 7 dias.',
  },
] as const;

export function BrainPage() {
  const { backendMode, authState, brainConfig, updateBrainConfig, refreshBrainConfig } = useGarimpo();
  const [brainTab, setBrainTab] = useState<'prompt' | 'rag'>('prompt');
  const [form, setForm] = useState<BrainConfig>(brainConfig);
  const [testModalOpen, setTestModalOpen] = useState(false);
  const [focusedTemplateId, setFocusedTemplateId] = useState<string>(
    brainConfig.templates[0]?.id ?? ''
  );

  const knowledgeCountQuery = useQuery({
    queryKey: ['knowledge'],
    queryFn: () => garimpoApi.listKnowledgeDocuments(),
    enabled: backendMode === 'api' && authState.authenticated,
    staleTime: 15000,
  });
  const activeRagCount = (knowledgeCountQuery.data ?? []).filter((d) => d.enabled).length;

  useEffect(() => {
    if (backendMode === 'api' && authState.authenticated) {
      void refreshBrainConfig();
    }
  }, [backendMode, authState.authenticated, refreshBrainConfig]);

  useEffect(() => {
    setForm(brainConfig);
  }, [brainConfig]);

  const insertVariable = (variable: string) => {
    const targetId = focusedTemplateId || form.templates[0]?.id;
    if (!targetId) return;
    setForm((prev) => ({
      ...prev,
      templates: prev.templates.map((tpl) =>
        tpl.id === targetId ? { ...tpl, content: `${tpl.content} ${variable}` } : tpl
      ),
    }));
  };

  const updateTemplate = (id: string, content: string) => {
    setForm((prev) => ({
      ...prev,
      templates: prev.templates.map((tpl) => (tpl.id === id ? { ...tpl, content } : tpl)),
    }));
  };

  const addTemplate = () => {
    if (form.templates.length >= 6) return;
    const newId = `tpl-${Date.now()}`;
    setForm((prev) => ({
      ...prev,
      templates: [
        ...prev.templates,
        {
          id: newId,
          label: `Variação ${prev.templates.length + 1}`,
          content:
            'Olá! Vi a {nome_empresa} em {cidade} e notei que vocês atuam com {nicho}. Podemos conversar rápido sobre como captar mais clientes no Google?',
        },
      ],
    }));
    setFocusedTemplateId(newId);
  };

  const removeTemplate = (id: string) => {
    if (form.templates.length <= 1) return;
    setForm((prev) => ({
      ...prev,
      templates: prev.templates.filter((tpl) => tpl.id !== id),
    }));
  };

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    const minSec = Math.max(15, form.minIntervalSec);
    const maxSec = Math.max(minSec, form.maxIntervalSec);
    updateBrainConfig({
      ...form,
      minIntervalSec: minSec,
      maxIntervalSec: maxSec,
    });
  };

  const safetyAssessment =
    form.minIntervalSec >= 90 && form.maxDailyMessages <= 40 && form.templates.length >= 3
      ? {
          level: 'low' as const,
          label: 'Risco baixo',
          hint: 'Cadência conservadora recomendada para evitar bloqueios.',
          badgeClass: 'bg-[#1F3329] text-[#7CC49A]',
        }
      : form.minIntervalSec >= 60 && form.maxDailyMessages <= 65 && form.templates.length >= 2
        ? {
            level: 'medium' as const,
            label: 'Risco moderado',
            hint: 'Recomendado apenas para chips aquecidos. Para maior segurança, use ≤ 40/dia e ≥ 90s.',
            badgeClass: 'bg-[#392E1E] text-[#E9B96E]',
          }
        : {
            level: 'high' as const,
            label: 'Risco alto',
            hint: 'Volume alto ou intervalo muito curto aumenta muito a chance de bloqueio no WhatsApp.',
            badgeClass: 'bg-[#3B2322] text-[#F19A96]',
          };

  const applyAntiBanPreset = (preset: (typeof ANTIBAN_PRESETS)[number]) => {
    setForm((prev) => ({
      ...prev,
      maxDailyMessages: preset.maxDailyMessages,
      minIntervalSec: preset.minIntervalSec,
      maxIntervalSec: preset.maxIntervalSec,
    }));
  };

  const previewTemplate =
    form.templates.find((t) => t.id === focusedTemplateId) ?? form.templates[0];
  const renderedPreview = (previewTemplate?.content ?? '')
    .replaceAll('{nome_empresa}', 'Clínica Odonto Sorriso Vivo')
    .replaceAll('{cidade}', 'São Paulo')
    .replaceAll('{nicho}', 'Clínica Odontológica');

  return (
    <>
      <div className="space-y-6">
        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-4 border-b border-[#2B2B2B]">
          <div>
            <h2 className="text-[26px] font-semibold tracking-[-0.02em] text-[#EFEFEF] leading-tight">
              Cérebro da IA
            </h2>
            <p className="text-[13.5px] text-[#9B9A97] mt-1">
              Prompt comercial, Base de Conhecimento (RAG) e blindagens anti-ban.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 self-start sm:self-auto">
            <button
              type="button"
              onClick={() => setTestModalOpen(true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-[#202020] hover:bg-[#2A2A2A] text-[#DFDFDD] border border-[#2F2F2F] font-medium text-xs transition-colors cursor-pointer"
            >
              <MessageSquareCode className="w-3.5 h-3.5 text-[#C09EEB]" />
              Testar modelo
            </button>

            {brainTab === 'prompt' && (
              <button
                type="submit"
                form="brain-config-form"
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-[#EBEBEB] hover:bg-white text-[#191919] font-medium text-xs transition-colors cursor-pointer"
              >
                <Save className="w-3.5 h-3.5" />
                Salvar alterações
              </button>
            )}
          </div>
        </div>

        {/* Clean Notion View Switcher */}
        <div className="flex flex-wrap items-center gap-1.5 border-b border-[#262626] pb-3">
          <button
            type="button"
            onClick={() => setBrainTab('prompt')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors cursor-pointer ${
              brainTab === 'prompt'
                ? 'bg-white/[0.11] text-[#EFEFEF] border border-[#3E3E3E]'
                : 'bg-transparent text-[#9B9A97] border border-transparent hover:bg-white/[0.04] hover:text-[#EFEFEF]'
            }`}
          >
            <BrainCircuit className="w-3.5 h-3.5 text-[#C09EEB]" />
            Prompt & Anti-Ban
          </button>

          <button
            type="button"
            onClick={() => setBrainTab('rag')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors cursor-pointer ${
              brainTab === 'rag'
                ? 'bg-white/[0.11] text-[#EFEFEF] border border-[#3E3E3E]'
                : 'bg-transparent text-[#9B9A97] border border-transparent hover:bg-white/[0.04] hover:text-[#EFEFEF]'
            }`}
          >
            <BookOpen className="w-3.5 h-3.5 text-[#7BB5E8]" />
            Base de Conhecimento (RAG)
            <span className="px-1.5 py-0.5 rounded bg-white/[0.08] font-mono text-[10.5px] text-[#DFDFDD]">
              {activeRagCount}
            </span>
          </button>
        </div>

        {brainTab === 'rag' ? (
          <KnowledgeBasePanel />
        ) : (
        <form id="brain-config-form" onSubmit={handleSave} className="space-y-6">

        <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
          {/* Left: Prompt & Persona */}
          <div className="xl:col-span-6 space-y-4 rounded-lg bg-[#202020] border border-[#2C2C2C] p-5">
            <div className="flex items-center gap-2.5 pb-3 border-b border-[#2B2B2B]">
              <BrainCircuit className="w-4 h-4 text-[#C09EEB] shrink-0" />
              <div>
                <h3 className="text-sm font-semibold text-[#EFEFEF]">
                  Prompt & Persona
                </h3>
                <p className="text-xs text-[#8A8985]">
                  Como a IA conversa, contorna objeções e decide chamar você.
                </p>
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="block text-xs text-[#9B9A97]">
                Tom & apresentação
              </label>
              <textarea
                rows={3}
                value={form.personaPrompt}
                onChange={(e) => setForm({ ...form, personaPrompt: e.target.value })}
                className="w-full p-3 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13.5px] text-[#E6E6E5] leading-relaxed focus:outline-none focus:border-[#525252]"
              />
            </div>

            <div className="space-y-1.5">
              <label className="block text-xs text-[#9B9A97]">
                Proposta de valor
              </label>
              <textarea
                rows={3}
                value={form.problemSolved}
                onChange={(e) => setForm({ ...form, problemSolved: e.target.value })}
                className="w-full p-3 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13.5px] text-[#E6E6E5] leading-relaxed focus:outline-none focus:border-[#525252]"
              />
            </div>

            <div className="space-y-1.5">
              <label className="block text-xs text-[#9B9A97]">
                Objeções comuns & respostas
              </label>
              <textarea
                rows={4}
                value={form.commonObjections}
                onChange={(e) => setForm({ ...form, commonObjections: e.target.value })}
                className="w-full p-3 rounded-md bg-[#191919] border border-[#2F2F2F] text-xs font-mono text-[#E6E6E5] leading-relaxed focus:outline-none focus:border-[#525252]"
              />
            </div>

            <div className="space-y-1.5">
              <label className="flex items-center gap-1.5 text-xs text-[#E9B96E]">
                <Flame className="w-3.5 h-3.5" />
                Gatilhos de transbordo
              </label>
              <textarea
                rows={2}
                value={form.handoffTriggers}
                onChange={(e) => setForm({ ...form, handoffTriggers: e.target.value })}
                placeholder="Ex: preço, orçamento, quanto custa, reunião, ligar..."
                className="w-full p-3 rounded-md bg-[#191919] border border-[#3B3226] text-[13.5px] text-[#E6E6E5] focus:outline-none focus:border-[#6B573C]"
              />
            </div>
          </div>

          {/* Right: Anti-Ban + Message Templates */}
          <div className="xl:col-span-6 space-y-5">
            {/* Anti-Ban */}
            <div className="rounded-lg bg-[#202020] border border-[#2C2C2C] p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[#2B2B2B]">
                <div className="flex items-center gap-2.5">
                  <ShieldCheck className="w-4 h-4 text-[#7CC49A] shrink-0" />
                  <div>
                    <h3 className="text-sm font-semibold text-[#EFEFEF]">
                      Regras anti-ban
                    </h3>
                    <p className="text-xs text-[#8A8985]">
                      Janela comercial, cota diária e intervalo aleatório.
                    </p>
                  </div>
                </div>

                <span
                  className={`px-2 py-0.5 rounded text-[11px] font-medium ${safetyAssessment.badgeClass}`}
                >
                  {safetyAssessment.label}
                </span>
              </div>

              {/* Quick Safety Presets */}
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] text-[#8A8985]">Perfis rápidos de cadência</span>
                  <span className="text-[11px] text-[#6F6E69]">Clique e salve para aplicar</span>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  {ANTIBAN_PRESETS.map((preset) => {
                    const isSelected =
                      form.maxDailyMessages === preset.maxDailyMessages &&
                      form.minIntervalSec === preset.minIntervalSec &&
                      form.maxIntervalSec === preset.maxIntervalSec;
                    return (
                      <button
                        key={preset.id}
                        type="button"
                        onClick={() => applyAntiBanPreset(preset)}
                        className={`text-left px-2.5 py-2 rounded-md border transition-colors cursor-pointer ${
                          isSelected
                            ? 'bg-white/[0.08] border-[#4A4A4A] text-[#EFEFEF]'
                            : 'bg-[#191919] border-[#2C2C2C] text-[#B4B4B2] hover:border-[#3F3F3F] hover:text-[#EFEFEF]'
                        }`}
                      >
                        <div className="text-xs font-medium leading-tight">{preset.label}</div>
                        <div className="text-[11px] font-mono text-[#7F7E7A] mt-0.5">
                          {preset.hint}
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label className="flex items-center gap-1.5 text-xs text-[#9B9A97]">
                    <Clock className="w-3 h-3" /> Início da janela
                  </label>
                  <input
                    type="time"
                    value={form.allowedStartTime}
                    onChange={(e) =>
                      setForm({ ...form, allowedStartTime: e.target.value })
                    }
                    className="w-full px-3 py-1.5 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13px] font-mono text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
                  />
                </div>

                <div className="space-y-1">
                  <label className="flex items-center gap-1.5 text-xs text-[#9B9A97]">
                    <Clock className="w-3 h-3" /> Fim da janela
                  </label>
                  <input
                    type="time"
                    value={form.allowedEndTime}
                    onChange={(e) => setForm({ ...form, allowedEndTime: e.target.value })}
                    className="w-full px-3 py-1.5 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13px] font-mono text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
                  />
                </div>

                <div className="space-y-1">
                  <label className="block text-xs text-[#9B9A97]">
                    Máximo de disparos / dia
                  </label>
                  <input
                    type="number"
                    min={5}
                    max={500}
                    value={form.maxDailyMessages}
                    onChange={(e) =>
                      setForm({ ...form, maxDailyMessages: Number(e.target.value) })
                    }
                    className="w-full px-3 py-1.5 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13px] font-mono text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
                  />
                </div>

                <div className="grid grid-cols-2 gap-2">
                  <div className="space-y-1">
                    <label className="block text-xs text-[#9B9A97]">Mín (s)</label>
                    <input
                      type="number"
                      min={15}
                      max={600}
                      value={form.minIntervalSec}
                      onChange={(e) =>
                        setForm({ ...form, minIntervalSec: Number(e.target.value) })
                      }
                      className="w-full px-3 py-1.5 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13px] font-mono text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="block text-xs text-[#9B9A97]">Máx (s)</label>
                    <input
                      type="number"
                      min={20}
                      max={900}
                      value={form.maxIntervalSec}
                      onChange={(e) =>
                        setForm({ ...form, maxIntervalSec: Number(e.target.value) })
                      }
                      className="w-full px-3 py-1.5 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13px] font-mono text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
                    />
                  </div>
                </div>
              </div>

              {safetyAssessment.level !== 'low' && (
                <div
                  className={`rounded-md px-3 py-2 text-xs flex items-start gap-2 border ${
                    safetyAssessment.level === 'high'
                      ? 'bg-[#261B1A] border-[#472B29] text-[#F19A96]'
                      : 'bg-[#241E15] border-[#47381F] text-[#E9B96E]'
                  }`}
                >
                  <ShieldAlert className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                  <span>{safetyAssessment.hint}</span>
                </div>
              )}

              {/* Active Anti-Ban v2 Shields Checklist */}
              <div className="pt-3 border-t border-[#2B2B2B] space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-[#DFDFDD]">
                    Blindagens Anti-Ban v2 ativas ({ACTIVE_ANTIBAN_SHIELDS.length})
                  </span>
                  <span className="inline-flex items-center gap-1 text-[10.5px] font-mono text-[#7CC49A] bg-[#1F3329] px-2 py-0.5 rounded">
                    <CheckCircle2 className="w-3 h-3" />
                    Automático no Worker & IA
                  </span>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {ACTIVE_ANTIBAN_SHIELDS.map((shield) => (
                    <div
                      key={shield.title}
                      className="rounded-md bg-[#191919] border border-[#2B2B2B] px-2.5 py-2 space-y-0.5"
                    >
                      <div className="flex items-center gap-1.5 text-[11.5px] font-medium text-[#EFEFEF]">
                        <span className="w-1.5 h-1.5 rounded-full bg-[#4DAB9A] shrink-0" />
                        <span className="truncate">{shield.title}</span>
                      </div>
                      <p className="text-[11px] text-[#8A8985] leading-snug pl-3">
                        {shield.detail}
                      </p>
                    </div>
                  ))}
                </div>
              </div>
            </div>

            {/* Opening Variations */}
            <div className="rounded-lg bg-[#202020] border border-[#2C2C2C] p-5 space-y-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[#2B2B2B]">
                <div>
                  <h3 className="text-sm font-semibold text-[#EFEFEF]">
                    Variações da 1ª mensagem ({form.templates.length})
                  </h3>
                  <p className="text-xs text-[#8A8985]">
                    Alternadas automaticamente entre os disparos.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={addTemplate}
                  disabled={form.templates.length >= 6}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-white/[0.06] hover:bg-white/[0.11] disabled:opacity-40 text-xs font-medium text-[#EFEFEF] transition-colors cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" /> Novo modelo
                </button>
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] text-[#6F6E69] mr-1">Variáveis:</span>
                {TEMPLATE_VARIABLES.map((v) => (
                  <button
                    key={v}
                    type="button"
                    onClick={() => insertVariable(v)}
                    className="px-2 py-0.5 rounded bg-[#2A2A2A] hover:bg-[#333333] text-[#DFDFDD] font-mono text-[11px] transition-colors cursor-pointer"
                  >
                    + {v}
                  </button>
                ))}
              </div>

              <div className="space-y-2.5">
                {form.templates.map((tpl, idx) => (
                  <div
                    key={tpl.id}
                    className={`rounded-md border p-3 space-y-1.5 transition-colors ${
                      focusedTemplateId === tpl.id
                        ? 'bg-[#191919] border-[#4A4A4A]'
                        : 'bg-[#191919] border-[#2B2B2B]'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11.5px] font-medium text-[#9B9A97]">
                        Modelo #{idx + 1}
                      </span>
                      {form.templates.length > 1 && (
                        <button
                          type="button"
                          onClick={() => removeTemplate(tpl.id)}
                          className="text-[#6F6E69] hover:text-[#F19A96] transition-colors cursor-pointer"
                          title="Remover modelo"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                    <textarea
                      rows={3}
                      value={tpl.content}
                      onFocus={() => setFocusedTemplateId(tpl.id)}
                      onChange={(e) => updateTemplate(tpl.id, e.target.value)}
                      className="w-full bg-transparent text-xs text-[#DFDFDD] leading-relaxed focus:outline-none resize-none"
                    />
                  </div>
                ))}
              </div>

              {previewTemplate && (
                <div className="rounded-md bg-[#191919] border border-[#2B2B2B] p-3 space-y-1">
                  <div className="flex items-center gap-1.5 text-[11px] font-medium text-[#7BB5E8]">
                    <Sparkles className="w-3 h-3" />
                    Prévia com exemplo
                  </div>
                  <p className="text-xs text-[#B4B4B2] leading-relaxed">
                    {renderedPreview}
                  </p>
                </div>
              )}
            </div>
          </div>
        </div>
        </form>
        )}
      </div>

      <BrainTestChatModal
        open={testModalOpen}
        onClose={() => setTestModalOpen(false)}
        brain={form}
      />
    </>
  );
}
