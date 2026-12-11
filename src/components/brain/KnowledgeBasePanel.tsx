import { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  BookOpen,
  Check,
  Edit3,
  Loader2,
  Plus,
  Search,
  Sparkles,
  Tag,
  Trash2,
  X,
} from 'lucide-react';
import { useGarimpo } from '../../context/GarimpoContext';
import { garimpoApi } from '../../services/api';
import type {
  KnowledgeCategory,
  KnowledgeDocument,
  KnowledgeSearchHit,
} from '../../types/garimpo';

const CATEGORY_META: Record<
  KnowledgeCategory,
  { label: string; badgeClass: string }
> = {
  objecao: {
    label: 'Objeção',
    badgeClass: 'bg-[#3D281D] text-[#F2A36B]',
  },
  case: {
    label: 'Playbook / Case',
    badgeClass: 'bg-[#1F3329] text-[#7CC49A]',
  },
  servico: {
    label: 'Serviço / Oferta',
    badgeClass: 'bg-[#1E2D3D] text-[#7BB5E8]',
  },
  faq: {
    label: 'FAQ',
    badgeClass: 'bg-[#262626] text-[#DFDFDD]',
  },
  conversa_vencedora: {
    label: 'Conversa vencedora',
    badgeClass: 'bg-[#2F243B] text-[#C09EEB]',
  },
};

const CATEGORIES: KnowledgeCategory[] = [
  'objecao',
  'case',
  'servico',
  'faq',
  'conversa_vencedora',
];

const NICHE_SUGGESTIONS = [
  '',
  'Clínica Odontológica',
  'Advocacia',
  'Oficina Mecânica',
  'Clínica de Estética',
  'Imobiliária',
];

interface EditorState {
  id: string | null;
  title: string;
  category: KnowledgeCategory;
  nicheTag: string;
  content: string;
}

const EMPTY_EDITOR: EditorState = {
  id: null,
  title: '',
  category: 'objecao',
  nicheTag: '',
  content: '',
};

export function KnowledgeBasePanel() {
  const { backendMode, authState, pushToast } = useGarimpo();
  const queryClient = useQueryClient();
  const apiReady = backendMode === 'api' && authState.authenticated;

  const docsQuery = useQuery({
    queryKey: ['knowledge'],
    queryFn: () => garimpoApi.listKnowledgeDocuments(),
    enabled: apiReady,
    staleTime: 10000,
  });

  const [demoDocs, setDemoDocs] = useState<KnowledgeDocument[]>([]);
  const docs = apiReady ? (docsQuery.data ?? []) : demoDocs;

  const [categoryFilter, setCategoryFilter] = useState<'all' | KnowledgeCategory>('all');
  const [textFilter, setTextFilter] = useState('');
  const [editorOpen, setEditorOpen] = useState(false);
  const [editor, setEditor] = useState<EditorState>(EMPTY_EDITOR);
  const [saving, setSaving] = useState(false);
  const [seeding, setSeeding] = useState(false);

  // Live RAG Search Tester
  const [testQuery, setTestQuery] = useState('');
  const [testNiche, setTestNiche] = useState('Clínica Odontológica');
  const [searchingRag, setSearchingRag] = useState(false);
  const [ragHits, setRagHits] = useState<KnowledgeSearchHit[] | null>(null);

  const filteredDocs = useMemo(() => {
    const q = textFilter.trim().toLowerCase();
    return docs.filter((d) => {
      if (categoryFilter !== 'all' && d.category !== categoryFilter) return false;
      if (q) {
        const hay = `${d.title} ${d.nicheTag} ${d.content}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [docs, categoryFilter, textFilter]);

  const activeDocsCount = useMemo(() => docs.filter((d) => d.enabled).length, [docs]);
  const totalChunks = useMemo(
    () => docs.reduce((acc, d) => acc + (d.chunkCount || 0), 0),
    [docs]
  );

  const openCreateForm = () => {
    setEditor(EMPTY_EDITOR);
    setEditorOpen(true);
  };

  const openEditForm = (doc: KnowledgeDocument) => {
    setEditor({
      id: doc.id,
      title: doc.title,
      category: doc.category,
      nicheTag: doc.nicheTag,
      content: doc.content,
    });
    setEditorOpen(true);
  };

  const handleSaveDoc = async (e: React.FormEvent) => {
    e.preventDefault();
    if (editor.title.trim().length < 3 || editor.content.trim().length < 10) {
      pushToast(
        'Preencha título e conteúdo',
        'O título precisa de pelo menos 3 caracteres e o conteúdo de 10.',
        'warning'
      );
      return;
    }

    setSaving(true);
    try {
      if (apiReady) {
        if (editor.id) {
          await garimpoApi.updateKnowledgeDocument(editor.id, {
            title: editor.title,
            category: editor.category,
            nicheTag: editor.nicheTag,
            content: editor.content,
          });
          pushToast('Conhecimento atualizado', 'Trechos reindexados para o RAG.', 'success');
        } else {
          await garimpoApi.createKnowledgeDocument({
            title: editor.title,
            category: editor.category,
            nicheTag: editor.nicheTag,
            content: editor.content,
          });
          pushToast(
            'Adicionado à Base RAG',
            'A IA SDR já pode consultar este conteúdo nas próximas conversas.',
            'success'
          );
        }
        await queryClient.invalidateQueries({ queryKey: ['knowledge'] });
      } else {
        const now = new Date().toISOString();
        if (editor.id) {
          setDemoDocs((prev) =>
            prev.map((d) =>
              d.id === editor.id
                ? {
                    ...d,
                    title: editor.title.trim(),
                    category: editor.category,
                    nicheTag: editor.nicheTag.trim(),
                    content: editor.content.trim(),
                    updatedAt: now,
                  }
                : d
            )
          );
        } else {
          setDemoDocs((prev) => [
            {
              id: `demo-rag-${Date.now()}`,
              title: editor.title.trim(),
              category: editor.category,
              nicheTag: editor.nicheTag.trim(),
              content: editor.content.trim(),
              enabled: true,
              chunkCount: 1,
              embeddingModel: 'lexical',
              createdAt: now,
              updatedAt: now,
            },
            ...prev,
          ]);
        }
      }
      setEditorOpen(false);
      setEditor(EMPTY_EDITOR);
    } catch (err) {
      pushToast(
        'Erro ao salvar conhecimento',
        err instanceof Error ? err.message : 'Tente novamente.',
        'warning'
      );
    } finally {
      setSaving(false);
    }
  };

  const handleToggleDoc = async (doc: KnowledgeDocument) => {
    if (apiReady) {
      try {
        await garimpoApi.toggleKnowledgeDocument(doc.id);
        await queryClient.invalidateQueries({ queryKey: ['knowledge'] });
      } catch (err) {
        pushToast(
          'Erro ao alternar status',
          err instanceof Error ? err.message : 'Tente novamente.',
          'warning'
        );
      }
      return;
    }
    setDemoDocs((prev) =>
      prev.map((d) => (d.id === doc.id ? { ...d, enabled: !d.enabled } : d))
    );
  };

  const handleDeleteDoc = async (doc: KnowledgeDocument) => {
    if (apiReady) {
      try {
        await garimpoApi.deleteKnowledgeDocument(doc.id);
        await queryClient.invalidateQueries({ queryKey: ['knowledge'] });
        pushToast('Removido da Base RAG', doc.title, 'info');
      } catch (err) {
        pushToast(
          'Erro ao excluir documento',
          err instanceof Error ? err.message : 'Tente novamente.',
          'warning'
        );
      }
      return;
    }
    setDemoDocs((prev) => prev.filter((d) => d.id !== doc.id));
  };

  const handleSeedDefaults = async () => {
    if (!apiReady) {
      pushToast('Disponível com backend conectado', 'Conecte a API para carregar modelos.', 'info');
      return;
    }
    setSeeding(true);
    try {
      const res = await garimpoApi.seedDefaultKnowledge();
      await queryClient.invalidateQueries({ queryKey: ['knowledge'] });
      pushToast(
        res.createdCount > 0
          ? `${res.createdCount} modelo(s) carregado(s) no RAG`
          : 'Modelos iniciais já estavam carregados',
        'Você pode editar, pausar ou adicionar novos materiais por nicho.',
        res.createdCount > 0 ? 'success' : 'info'
      );
    } catch (err) {
      pushToast(
        'Erro ao carregar modelos iniciais',
        err instanceof Error ? err.message : 'Tente novamente.',
        'warning'
      );
    } finally {
      setSeeding(false);
    }
  };

  const handleTestRagSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (testQuery.trim().length < 2) return;
    if (!apiReady) {
      pushToast('Teste RAG requer API conectada', 'Inicie o backend para testar.', 'info');
      return;
    }
    setSearchingRag(true);
    try {
      const hits = await garimpoApi.searchKnowledgeBase(testQuery.trim(), testNiche.trim(), 3);
      setRagHits(hits);
    } catch (err) {
      pushToast(
        'Erro ao consultar RAG',
        err instanceof Error ? err.message : 'Tente novamente.',
        'warning'
      );
    } finally {
      setSearchingRag(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Top KPI + Actions Bar */}
      <div className="rounded-lg bg-[#202020] border border-[#2C2C2C] p-4 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <BookOpen className="w-4 h-4 text-[#C09EEB]" />
            <h3 className="text-sm font-semibold text-[#EFEFEF]">
              Base de Conhecimento da IA (RAG Híbrido)
            </h3>
            <span className="px-2 py-0.5 rounded bg-white/[0.07] font-mono text-[11px] text-[#DFDFDD]">
              {activeDocsCount} ativo(s) · {totalChunks} trecho(s)
            </span>
          </div>
          <p className="text-xs text-[#8A8985]">
            A cada resposta do lead no WhatsApp, a IA busca automaticamente os 3 trechos mais
            relevantes para o nicho e a dúvida do cliente (sem inflar o prompt).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <button
            type="button"
            disabled={seeding}
            onClick={() => void handleSeedDefaults()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-[#191919] hover:bg-[#2A2A2A] disabled:opacity-50 border border-[#323232] text-xs font-medium text-[#DFDFDD] transition-colors cursor-pointer"
          >
            {seeding ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Sparkles className="w-3.5 h-3.5 text-[#E9B96E]" />
            )}
            Carregar modelos iniciais
          </button>

          <button
            type="button"
            onClick={openCreateForm}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-[#EBEBEB] hover:bg-white text-[#191919] font-medium text-xs transition-colors cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            Novo conhecimento
          </button>
        </div>
      </div>

      {/* Create / Edit Knowledge Card Form */}
      {editorOpen && (
        <form
          onSubmit={(e) => void handleSaveDoc(e)}
          className="rounded-lg bg-[#202020] border border-[#3E3E3E] p-5 space-y-3.5"
        >
          <div className="flex items-center justify-between gap-2 pb-2.5 border-b border-[#2B2B2B]">
            <h4 className="text-sm font-semibold text-[#EFEFEF]">
              {editor.id ? 'Editar conhecimento' : 'Novo documento na Base RAG'}
            </h4>
            <button
              type="button"
              onClick={() => {
                setEditorOpen(false);
                setEditor(EMPTY_EDITOR);
              }}
              className="p-1 rounded text-[#8A8985] hover:text-[#EFEFEF] hover:bg-white/[0.06] cursor-pointer"
              aria-label="Fechar editor"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
            <div className="md:col-span-5 space-y-1">
              <label className="block text-xs text-[#9B9A97]">Título</label>
              <input
                type="text"
                value={editor.title}
                onChange={(e) => setEditor({ ...editor, title: e.target.value })}
                placeholder="Ex: Objeção sobre tráfego pago / Google Meu Negócio"
                className="w-full px-3 py-2 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13px] text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252]"
              />
            </div>

            <div className="md:col-span-3 space-y-1">
              <label className="block text-xs text-[#9B9A97]">Categoria</label>
              <select
                value={editor.category}
                onChange={(e) =>
                  setEditor({ ...editor, category: e.target.value as KnowledgeCategory })
                }
                className="w-full px-3 py-2 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13px] text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
              >
                {CATEGORIES.map((cat) => (
                  <option key={cat} value={cat}>
                    {CATEGORY_META[cat].label}
                  </option>
                ))}
              </select>
            </div>

            <div className="md:col-span-4 space-y-1">
              <label className="block text-xs text-[#9B9A97]">
                Nicho alvo <span className="text-[#6F6E69]">(vazio = Geral)</span>
              </label>
              <input
                type="text"
                list="rag-niche-suggestions"
                value={editor.nicheTag}
                onChange={(e) => setEditor({ ...editor, nicheTag: e.target.value })}
                placeholder="Ex: Clínica Odontológica ou deixe vazio"
                className="w-full px-3 py-2 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13px] text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252]"
              />
              <datalist id="rag-niche-suggestions">
                {NICHE_SUGGESTIONS.filter(Boolean).map((n) => (
                  <option key={n} value={n} />
                ))}
              </datalist>
            </div>
          </div>

          <div className="space-y-1">
            <label className="block text-xs text-[#9B9A97]">
              Conteúdo / argumentos / case (será dividido e indexado automaticamente)
            </label>
            <textarea
              rows={5}
              value={editor.content}
              onChange={(e) => setEditor({ ...editor, content: e.target.value })}
              placeholder="Escreva como a IA deve responder, fatos reais do seu serviço, argumentos do nicho ou exemplo de conversa..."
              className="w-full p-3 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13px] text-[#E6E6E5] leading-relaxed focus:outline-none focus:border-[#525252]"
            />
          </div>

          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => {
                setEditorOpen(false);
                setEditor(EMPTY_EDITOR);
              }}
              className="px-3 py-1.5 rounded-md text-xs text-[#9B9A97] hover:text-[#EFEFEF] hover:bg-white/[0.05] cursor-pointer"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-[#EBEBEB] hover:bg-white disabled:opacity-50 text-[#191919] font-medium text-xs transition-colors cursor-pointer"
            >
              {saving ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Check className="w-3.5 h-3.5" />
              )}
              {editor.id ? 'Salvar e reindexar' : 'Indexar na base RAG'}
            </button>
          </div>
        </form>
      )}

      {/* Live RAG Retrieval Tester */}
      <form
        onSubmit={(e) => void handleTestRagSearch(e)}
        className="rounded-lg bg-[#202020] border border-[#2C2C2C] p-4 space-y-3"
      >
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-medium text-[#DFDFDD] flex items-center gap-1.5">
            <Search className="w-3.5 h-3.5 text-[#7BB5E8]" />
            Testar busca RAG ao vivo
          </span>
          <span className="text-[11px] text-[#6F6E69]">
            Simule uma mensagem do cliente para ver quais trechos a IA puxa
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5">
          <input
            type="text"
            value={testQuery}
            onChange={(e) => setTestQuery(e.target.value)}
            placeholder="Ex: já recebemos pacientes pelo Google Meu Negócio e Instagram, site não converte"
            className="md:col-span-7 px-3 py-1.5 rounded-md bg-[#191919] border border-[#2F2F2F] text-xs text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252]"
          />
          <input
            type="text"
            value={testNiche}
            onChange={(e) => setTestNiche(e.target.value)}
            placeholder="Nicho do lead (ex: Clínica Odontológica)"
            className="md:col-span-3 px-3 py-1.5 rounded-md bg-[#191919] border border-[#2F2F2F] text-xs text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252]"
          />
          <button
            type="submit"
            disabled={searchingRag || testQuery.trim().length < 2}
            className="md:col-span-2 inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-md bg-white/[0.08] hover:bg-white/[0.15] disabled:opacity-40 text-xs font-medium text-[#EFEFEF] transition-colors cursor-pointer"
          >
            {searchingRag ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Search className="w-3.5 h-3.5" />
            )}
            Simular RAG
          </button>
        </div>

        {ragHits !== null && (
          <div className="space-y-2 pt-1">
            {ragHits.length === 0 ? (
              <p className="text-xs text-[#7F7E7A]">
                Nenhum trecho atingiu relevância mínima para essa mensagem (a IA responderia usando
                apenas o prompt padrão).
              </p>
            ) : (
              ragHits.map((hit) => (
                <div
                  key={`${hit.documentId}-${hit.score}`}
                  className="rounded-md bg-[#191919] border border-[#2E2E2E] p-3 space-y-1"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="text-xs font-medium text-[#EFEFEF] truncate">
                        {hit.title}
                      </span>
                      <span className="px-1.5 py-0.5 rounded bg-[#262626] text-[10.5px] text-[#9B9A97]">
                        {hit.nicheTag || 'Geral'}
                      </span>
                    </div>
                    <span className="font-mono text-[11px] px-1.5 py-0.5 rounded bg-[#1F3329] text-[#7CC49A]">
                      {Math.round(hit.score * 100)}% · {hit.matchMode}
                    </span>
                  </div>
                  <p className="text-xs text-[#B4B4B2] leading-relaxed line-clamp-3 whitespace-pre-line">
                    {hit.content}
                  </p>
                </div>
              ))
            )}
          </div>
        )}
      </form>

      {/* Filter Bar + Knowledge Cards List */}
      <div className="space-y-3">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-2.5">
          <div className="flex flex-wrap items-center gap-1">
            <button
              type="button"
              onClick={() => setCategoryFilter('all')}
              className={`px-2.5 py-1 rounded text-xs transition-colors cursor-pointer ${
                categoryFilter === 'all'
                  ? 'bg-white/[0.11] text-[#EFEFEF] font-medium'
                  : 'text-[#8A8985] hover:text-[#DFDFDD] hover:bg-white/[0.04]'
              }`}
            >
              Todos ({docs.length})
            </button>
            {CATEGORIES.map((cat) => {
              const count = docs.filter((d) => d.category === cat).length;
              return (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setCategoryFilter(cat)}
                  className={`px-2.5 py-1 rounded text-xs transition-colors cursor-pointer ${
                    categoryFilter === cat
                      ? 'bg-white/[0.11] text-[#EFEFEF] font-medium'
                      : 'text-[#8A8985] hover:text-[#DFDFDD] hover:bg-white/[0.04]'
                  }`}
                >
                  {CATEGORY_META[cat].label} ({count})
                </button>
              );
            })}
          </div>

          <div className="relative w-full lg:w-64">
            <Search className="w-3.5 h-3.5 text-[#6F6E69] absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={textFilter}
              onChange={(e) => setTextFilter(e.target.value)}
              placeholder="Filtrar base de conhecimento..."
              className="w-full pl-8 pr-2.5 py-1.5 rounded-md bg-[#202020] border border-[#2F2F2F] text-xs text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252]"
            />
          </div>
        </div>

        {filteredDocs.length === 0 ? (
          <div className="rounded-lg border border-[#2B2B2B] bg-[#202020] px-6 py-10 text-center space-y-3">
            <p className="text-[13px] text-[#9B9A97]">
              {docs.length === 0
                ? 'Sua Base de Conhecimento (RAG) ainda está vazia.'
                : 'Nenhum documento encontrado com os filtros selecionados.'}
            </p>
            {docs.length === 0 && (
              <div className="flex flex-wrap items-center justify-center gap-2">
                <button
                  type="button"
                  onClick={() => void handleSeedDefaults()}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-white/[0.08] hover:bg-white/[0.14] text-xs font-medium text-[#EFEFEF] cursor-pointer"
                >
                  <Sparkles className="w-3.5 h-3.5 text-[#E9B96E]" />
                  Carregar 4 modelos prontos
                </button>
                <button
                  type="button"
                  onClick={openCreateForm}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-[#EBEBEB] hover:bg-white text-xs font-medium text-[#191919] cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Criar do zero
                </button>
              </div>
            )}
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
            {filteredDocs.map((doc) => {
              const meta = CATEGORY_META[doc.category] ?? CATEGORY_META.objecao;
              return (
                <div
                  key={doc.id}
                  className={`rounded-lg border p-4 flex flex-col justify-between gap-3 transition-colors ${
                    doc.enabled
                      ? 'bg-[#202020] border-[#2C2C2C] hover:border-[#3D3D3D]'
                      : 'bg-[#1B1B1B] border-[#262626] opacity-65'
                  }`}
                >
                  <div className="space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <h4 className="text-[13.5px] font-semibold text-[#EFEFEF] leading-snug">
                        {doc.title}
                      </h4>
                      <button
                        type="button"
                        onClick={() => void handleToggleDoc(doc)}
                        className={`px-2 py-0.5 rounded text-[10.5px] font-medium shrink-0 cursor-pointer transition-colors ${
                          doc.enabled
                            ? 'bg-[#1F3329] text-[#7CC49A]'
                            : 'bg-[#2A2A2A] text-[#8A8985]'
                        }`}
                      >
                        {doc.enabled ? 'Ativo' : 'Pausado'}
                      </button>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                      <span className={`px-1.5 py-0.5 rounded font-medium ${meta.badgeClass}`}>
                        {meta.label}
                      </span>
                      <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-[#282828] text-[#B4B4B2]">
                        <Tag className="w-2.5 h-2.5" />
                        {doc.nicheTag || 'Geral (todos os nichos)'}
                      </span>
                      <span className="px-1.5 py-0.5 rounded bg-[#191919] text-[#7F7E7A] font-mono">
                        {doc.chunkCount} trecho(s) ·{' '}
                        {doc.embeddingModel === 'lexical' ? 'lexical' : 'vetorial+lexical'}
                      </span>
                    </div>

                    <p className="text-xs text-[#B4B4B2] leading-relaxed whitespace-pre-line line-clamp-4">
                      {doc.content}
                    </p>
                  </div>

                  <div className="flex items-center justify-end gap-1.5 pt-2 border-t border-[#2A2A2A]">
                    <button
                      type="button"
                      onClick={() => openEditForm(doc)}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11.5px] text-[#9B9A97] hover:text-[#EFEFEF] hover:bg-white/[0.06] cursor-pointer"
                    >
                      <Edit3 className="w-3 h-3" />
                      Editar
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDeleteDoc(doc)}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11.5px] text-[#8A8985] hover:text-[#F19A96] hover:bg-[#3B2322]/50 cursor-pointer"
                    >
                      <Trash2 className="w-3 h-3" />
                      Excluir
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
