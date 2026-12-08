import { useEffect, useState } from 'react';
import {
  BrainCircuit,
  Clock,
  Flame,
  MessageSquareCode,
  Plus,
  Save,
  ShieldCheck,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { BrainTestChatModal } from '../components/BrainTestChatModal';
import { useGarimpo } from '../context/GarimpoContext';
import type { BrainConfig } from '../types/garimpo';

const TEMPLATE_VARIABLES = ['{nome_empresa}', '{cidade}', '{nicho}'] as const;

export function BrainPage() {
  const { brainConfig, updateBrainConfig } = useGarimpo();
  const [form, setForm] = useState<BrainConfig>(brainConfig);
  const [testModalOpen, setTestModalOpen] = useState(false);
  const [focusedTemplateId, setFocusedTemplateId] = useState<string>(
    brainConfig.templates[0]?.id ?? ''
  );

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
    form.minIntervalSec >= 60 && form.maxDailyMessages <= 80 && form.templates.length >= 3
      ? {
          label: 'Risco baixo',
          badgeClass: 'bg-[#1F3329] text-[#7CC49A]',
        }
      : form.minIntervalSec >= 30 && form.maxDailyMessages <= 120
        ? {
            label: 'Risco moderado',
            badgeClass: 'bg-[#392E1E] text-[#E9B96E]',
          }
        : {
            label: 'Risco alto',
            badgeClass: 'bg-[#3B2322] text-[#F19A96]',
          };

  const previewTemplate =
    form.templates.find((t) => t.id === focusedTemplateId) ?? form.templates[0];
  const renderedPreview = (previewTemplate?.content ?? '')
    .replaceAll('{nome_empresa}', 'Clínica Odonto Sorriso Vivo')
    .replaceAll('{cidade}', 'São Paulo')
    .replaceAll('{nicho}', 'Clínica Odontológica');

  return (
    <>
      <form onSubmit={handleSave} className="space-y-6">
        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-5 border-b border-[#2B2B2B]">
          <div>
            <h2 className="text-[26px] font-semibold tracking-[-0.02em] text-[#EFEFEF] leading-tight">
              Cérebro da IA
            </h2>
            <p className="text-[13.5px] text-[#9B9A97] mt-1">
              Prompt comercial, variações de abertura e regras de proteção anti-ban.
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

            <button
              type="submit"
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-[#EBEBEB] hover:bg-white text-[#191919] font-medium text-xs transition-colors cursor-pointer"
            >
              <Save className="w-3.5 h-3.5" />
              Salvar alterações
            </button>
          </div>
        </div>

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

      <BrainTestChatModal
        open={testModalOpen}
        onClose={() => setTestModalOpen(false)}
        brain={form}
      />
    </>
  );
}
