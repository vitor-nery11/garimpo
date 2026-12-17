import asyncio
from dataclasses import dataclass
import logging
import math
import re
import unicodedata

from google import genai
from google.genai import types as genai_types
from openai import AsyncOpenAI
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.models.knowledge import KnowledgeChunk, KnowledgeDocument
from app.models.lead import Lead

logger = logging.getLogger('garimpo.rag')

PT_STOPWORDS: frozenset[str] = frozenset(
    {
        'a', 'o', 'e', 'de', 'da', 'do', 'das', 'dos', 'em', 'no', 'na', 'nos', 'nas',
        'um', 'uma', 'uns', 'umas', 'por', 'para', 'pra', 'pro', 'com', 'sem', 'que',
        'se', 'ao', 'aos', 'as', 'os', 'ou', 'mas', 'mais', 'muito', 'muita', 'ja',
        'foi', 'ser', 'sao', 'esta', 'estao', 'este', 'esta', 'esse', 'essa', 'isso',
        'isto', 'aqui', 'ali', 'la', 'como', 'quando', 'onde', 'qual', 'quais', 'quem',
        'meu', 'minha', 'nosso', 'nossa', 'seu', 'sua', 'seus', 'suas', 'voce', 'voces',
        'ele', 'ela', 'eles', 'elas', 'nos', 'eu', 'me', 'te', 'lhe', 'ola', 'oi', 'bom',
        'dia', 'boa', 'tarde', 'noite', 'tudo', 'bem', 'obrigado', 'obrigada', 'sobre',
        'pelo', 'pela', 'pelos', 'pelas', 'ate', 'entre', 'tambem', 'so', 'apenas',
        'ter', 'tem', 'temos', 'tenho', 'pode', 'podemos', 'fazer', 'faz', 'vai', 'vamos',
    }
)

DEFAULT_KNOWLEDGE_SEEDS: list[dict[str, str]] = [
    {
        'title': 'Quem somos: Virtus Solutions (Software, Sites, IA e Automações)',
        'category': 'servico',
        'niche_tag': '',
        'content': (
            'Identidade da Virtus Solutions (use quando perguntarem quem somos ou o que fazemos):\n'
            '- A Virtus Solutions é uma empresa de tecnologia e desenvolvimento de software focada em '
            'crescimento comercial e eficiência operacional para empresas de serviços e negócios locais.\n'
            '- Nossos 4 pilares de atuação:\n'
            '  1) Sites e Páginas de Alta Conversão: presença profissional no Google com páginas rápidas, '
            'foco em autoridade, filtro de curiosos e botão direto para o WhatsApp.\n'
            '  2) Sistemas Web sob Medida: painéis de gestão, CRMs personalizados, portais do cliente e '
            'ferramentas internas quando planilhas ou sistemas genéricos não dão mais conta.\n'
            '  3) Inteligência Artificial Aplicada: assistentes e agentes de IA treinados nas regras do '
            'negócio para qualificação, triagem inteligente e atendimento consultivo.\n'
            '  4) Automações e Integrações: automação de WhatsApp, agendamentos, follow-ups, avisos e '
            'integração entre ferramentas para eliminar tarefas manuais repetitivas.\n'
            '- Regra na conversa: nunca despeje uma lista longa sem o cliente pedir. Responda em 1–2 frases '
            'curtas conectando os serviços à dor específica do cliente (ex.: captação no Google ou excesso '
            'de atendimento manual).'
        ),
    },
    {
        'title': 'FAQ: Como responder "O que vocês fazem?" e "Já temos site"',
        'category': 'faq',
        'niche_tag': '',
        'content': (
            'Respostas rápidas e consultivas sobre o portfólio da Virtus Solutions:\n'
            '- Se perguntarem "quem é você / o que vocês fazem?": responda de forma direta que somos da '
            'Virtus Solutions, empresa de desenvolvimento de software especializada em sites de alta '
            'conversão, sistemas sob medida, automações e IA, e devolva com 1 pergunta leve sobre o '
            'momento atual do cliente.\n'
            '- Se responderem "já temos site": valide ("Que ótimo que já têm presença estruturada!") e '
            'abra os outros pilares sem insistir em site: pergunte se a parte de atendimento no WhatsApp, '
            'follow-ups e controle interno já roda automatizada ou se ainda consome muito tempo manual da equipe.\n'
            '- Se demonstrarem interesse em sistema, automação ou agente de IA: confirme que desenvolvemos '
            'sob medida para o fluxo da empresa, pergunte qual gargalo querem resolver primeiro e acione o '
            'transbordo para atendimento humano.'
        ),
    },
    {
        'title': 'Oferta 1 (Agenda): Página + Agendamento Online + Lembrete WhatsApp',
        'category': 'servico',
        'niche_tag': '',
        'content': (
            'Oferta principal para negócios movidos a agenda (Dentistas, Estética, Salões, Barbearias, '
            'Fisioterapeutas, Psicólogos e Nutricionistas):\n'
            '- Vendemos RESULTADO, não "site": Página profissional + Agendamento online + Confirmação e '
            'lembrete automático no WhatsApp um dia antes (menos horário vazio, menos faltas sem avisar '
            'e atendimento automático mesmo à noite ou no domingo).\n'
            '- Faixa de referência (uso interno — não enviar tabela solta no 1º contato nem dar preço fechado '
            'no bot sem entender a dor): implantação entre R$ 1.200 e R$ 2.500 (50% início / 50% entrega) '
            '+ mensalidade de R$ 100 a R$ 300 para suporte, ajustes e automação.\n'
            '- Regra anti-ban e de foco: cada nicho recebe UMA oferta só. Nunca prometa vídeo ou rascunho '
            'já pronto na primeira mensagem automatizada; ofereça montar uma prévia sem compromisso e '
            'transborde para humano assim que o cliente aceitar.'
        ),
    },
    {
        'title': 'Playbook: Serviços Técnicos, Estética, Autônomos e Arquitetura',
        'category': 'case',
        'niche_tag': '',
        'content': (
            'Ângulos de dor e oferta certa por segmento:\n'
            '- Estética, Salões e Barbearias (Oferta 1 — Agenda): foco em quem chama fora do horário '
            '(à noite/domingo) e buracos na agenda por falta sem avisar.\n'
            '- Fisioterapeutas, Psicólogos e Nutricionistas (Oferta 1 — Agenda): autônomos que respondem '
            'tudo sozinhos; foco em economizar tempo marcando/remarcando consultas no WhatsApp.\n'
            '- Prestadores de Serviço Técnico — ar-condicionado, elétrica, reformas, dedetização, chaveiro, '
            'desentupidora (Oferta 2 — Orçamento): cliente busca no Google com urgência; página com galeria '
            'de serviços realizados e botão/formulário de orçamento direto no WhatsApp.\n'
            '- Arquitetos, Engenheiros e Designers (Oferta 2 — Portfólio): projetos hoje espalhados no '
            'Instagram; portfólio em link único por categoria para enviar em propostas de alto ticket.\n'
            '- Contabilidade (Oferta 2 — Autoridade): página objetiva com serviços (abertura, impostos, '
            'folha) sem promessas exageradas.'
        ),
    },
    {
        'title': 'Objeção: "Já tenho Instagram e Google Meu Negócio"',
        'category': 'objecao',
        'niche_tag': '',
        'content': (
            'Quando o cliente diz que já recebe contatos pelo Instagram ou Google Meu Negócio e acha '
            'que um site não converteria porque as pessoas não têm tempo para ler:\n'
            '- Concorde 100%: ninguém hoje lê site institucional longo cheio de texto.\n'
            '- Explique em 1 frase que não propomos um "site textão", mas sim uma página rápida de '
            'alta conversão (1 tela limpa), pensada para passar credibilidade imediata, tirar as '
            'dúvidas básicas antes do clique e levar o cliente mais qualificado direto para o WhatsApp.\n'
            '- Se o cliente já roda tráfego pago, reforce que a página filtra curiosos e evita a '
            'equipe perder tempo respondendo as mesmas dúvidas o dia todo.'
        ),
    },
    {
        'title': 'Como funciona nossa Prévia sem Compromisso (Abordagem A)',
        'category': 'servico',
        'niche_tag': '',
        'content': (
            'Única oferta permitida pela IA antes do transbordo humano (fechamento da prévia):\n'
            '- Ofereça montar uma prévia visual sem compromisso da solução alinhada à dor que o lead confirmou, '
            'seguindo este modelo em vez de "Faz sentido?": "Posso montar uma prévia da página para a [empresa], '
            'com seus serviços, depoimentos e um botão direto pro WhatsApp com respostas automáticas e agendamento. '
            'Sem compromisso: você só dá uma olhada e, se gostar, a gente separa uns 30 minutinhos pra eu te mostrar '
            'como funciona. Posso preparar?".\n'
            '- O cliente não paga nada para ver a prévia e não assume compromisso.\n'
            '- NUNCA diga que um vídeo ou rascunho já está pronto se não estiver, nem prometa envio de vídeo/PDF. '
            'Se o lead aceitar a prévia ("pode preparar", "pode sim", "pode fazer"), transferir '
            'imediatamente para atendimento humano.'
        ),
    },
    {
        'title': 'Playbook: Clínicas Odontológicas e Saúde',
        'category': 'case',
        'niche_tag': 'Clínica Odontológica',
        'content': (
            'Dores reais em clínicas odontológicas e consultórios (aprofundar antes de prescrever solução):\n'
            '- Dor de dúvidas repetitivas ("precisamos tirar dúvidas"): pergunte qual dúvida mais aparece '
            '(preço, convênio ou detalhes de implante/lente/aparelho) e conecte página clara com diferenciais + '
            'triagem/respostas automáticas no WhatsApp para filtrar curiosos.\n'
            '- Dor de faltas e agenda manual ("tem horário amanhã?", buracos na agenda): conecte agendamento '
            'online com confirmação e lembrete automático um dia antes no WhatsApp.\n'
            '- Qualificação importante: entender com quem falamos (dono/dentista ou recepção), quantos '
            'profissionais atendem e quem responde mensagens à noite/fora do horário.'
        ),
    },
    {
        'title': 'Playbook: Escritórios de Advocacia (Ética OAB)',
        'category': 'case',
        'niche_tag': 'Advocacia',
        'content': (
            'Cuidados e argumentos fortes para advogados e escritórios jurídicos (Provimento 205/2021 da OAB):\n'
            '- Conteúdo estritamente informativo e sóbrio: apresente o profissional, inscrição na OAB, '
            'áreas de atuação e contato — sem tom mercantilista.\n'
            '- NUNCA prometa "mais clientes", "ganho de causa" ou resultado garantido, nem use símbolos/logo da OAB.\n'
            '- Deixe claro que o advogado revisa e aprova todo o conteúdo antes de ir ao ar.\n'
            '- Oferta focada (Oferta 2): página institucional sóbria e rápida no Google que reforça '
            'credibilidade para quem pesquisa o nome do escritório antes de chamar no WhatsApp.'
        ),
    },
    {
        'title': 'FAQ: "Você é robô?" e Pedido de Atendimento Humano',
        'category': 'faq',
        'niche_tag': '',
        'content': (
            'Transparência sobre identidade virtual (Rebeca, assistente virtual da Virtus Solutions):\n'
            '- Se perguntarem "você é robô?", "é IA?", "é pessoa de verdade?", "tô falando com máquina?" ou "é bot?": '
            'responda com transparência e simpatia: "Sou a Rebeca, assistente virtual da Virtus Solutions. Cuido do '
            'primeiro contato e, se você preferir falar com alguém da equipe, é só me dizer que eu chamo. Posso continuar '
            'te explicando por aqui?"\n'
            '- Se o cliente insistir ("quero falar com uma pessoa", "passa pra um atendente"): não tente reverter. '
            'Responda de forma acolhedora que vai chamar alguém da equipe e já repassar o contexto para ele não '
            'precisar repetir, e acione transferir_para_humano imediatamente.'
        ),
    },
    {
        'title': 'Objeção: "Já tenho agência" e "Agora não / mês que vem"',
        'category': 'objecao',
        'niche_tag': '',
        'content': (
            'Como conduzir objeções de parceiro atual e de timing sem pressionar:\n'
            '- "Já tenho agência / social media / empresa de marketing": valide ("Que bom, ter parceiro ajuda muito!") '
            'e faça 1 pergunta de escopo: "A agência cuida só do Instagram e dos anúncios, ou também do site e do '
            'atendimento no WhatsApp? A gente costuma complementar o que a agência faz, não substituir."\n'
            '  * Se responder "só redes sociais / anúncios": conecte a parte aberta oferecendo a prévia sem compromisso '
            '("Posso montar uma prévia da página pra vocês, sem compromisso: você só dá uma olhada e, se gostar, '
            'a gente separa uns 30 minutinhos pra eu te mostrar como funciona. Posso preparar?").\n'
            '  * Se responder "cuida de tudo": recue com elegância ("Então vocês estão bem cobertos! Posso deixar meu '
            'contato caso algo mude? Se um dia fizer sentido, é só chamar.").\n'
            '- "Agora não / estou sem tempo / talvez depois / mês que vem": não force nem insista. '
            'Pergunte com leveza: "Sem problema! Quando seria melhor eu te chamar: daqui a umas duas semanas ou no '
            'mês que vem?". Quando o cliente indicar o período, confirme ("Combinado, te chamo [data]. Até lá!").'
        ),
    },
    {
        'title': 'FAQ: Preço, Orçamento e Horário de Retorno da Equipe',
        'category': 'faq',
        'niche_tag': '',
        'content': (
            'Como responder quando o cliente perguntar "quanto custa?", "qual o valor?", "preço", "orçamento" ou "é caro?":\n'
            '- Nunca chute ou invente preço fechado sem o diagnóstico completo.\n'
            '- Em horário comercial (08:30 às 18:00): diga "Boa pergunta! O valor depende do que vocês precisam, então '
            'vou chamar alguém da equipe pra te passar certinho. Ele te responde por aqui ainda hoje, tudo bem?" e '
            'acione transferir_para_humano passando no resumo tudo o que o cliente já contou.\n'
            '- Fora do horário comercial (após 18:00 ou fim de semana): diga "Boa pergunta! O valor depende do que '
            'vocês precisam, então vou pedir pra alguém da equipe te passar certinho. Como já é fora do horário, '
            'respondemos amanhã a partir das 08:30. Pode ser?" e acione transferir_para_humano com o contexto.'
        ),
    },
    {
        'title': 'Playbook: Passar pela Recepcionista / Secretária (Gatekeeper)',
        'category': 'objecao',
        'niche_tag': '',
        'content': (
            'Gatilhos de recepcionista/atendente: "bom dia, sou a Ana/Eduarda/Amanda, como posso ajudar?", '
            '"seria plano ou particular?", "qual procedimento deseja agendar?", "deseja marcar consulta?", '
            '"vou passar pro responsável", "pode mandar por aqui que eu encaminho".\n'
            '- NUNCA faça pitch comercial para a secretária — ela não decide compra e vê pitch como incômodo.\n'
            '- Passo 1 (Pedir o decisor ou encaminhamento): "Oi [Nome], obrigado pelo retorno. Na verdade não é '
            'agendamento — montei uma análise rápida de como vocês estão aparecendo no Google aqui na cidade e '
            'queria direcionar pro doutor/responsável. Qual o nome dele ou você consegue encaminhar se eu mandar '
            'um resumo curtinho de 3 linhas aqui?"\n'
            '- Passo 2 (Quando ela aceitar encaminhar): mande um texto pronto para encaminhar, sem emojis, '
            'endereçado ao dono/responsável, citando a avaliação real no Google (se houver), o ponto de melhoria '
            '(sem site oficial / WhatsApp manual) e propondo enviar uma prévia gratuita sem compromisso.\n'
            '- Se ela passar o contato/WhatsApp direto do responsável, agradeça e acione transferir_para_humano '
            'registrando o nome e número do decisor no resumo.'
        ),
    },
]


@dataclass
class RetrievedChunk:
    document_id: str
    title: str
    category: str
    niche_tag: str
    content: str
    score: float
    match_mode: str = 'lexical'

    def to_source_dict(self) -> dict[str, object]:
        return {
            'document_id': self.document_id,
            'title': self.title,
            'category': self.category,
            'niche_tag': self.niche_tag,
            'score': round(self.score, 3),
            'match_mode': self.match_mode,
        }


def normalize_text(text: str) -> str:
    clean = unicodedata.normalize('NFKD', text or '')
    clean = ''.join(ch for ch in clean if not unicodedata.combining(ch))
    return re.sub(r'\s+', ' ', clean.lower()).strip()


def _light_stem_pt(word: str) -> str:
    """Lightweight Portuguese suffix normalization so related terms match reliably."""
    if len(word) <= 4:
        return word
    for suffix in (
        'amentos', 'imento', 'acoes', 'icoes', 'mente', 'logia', 'logico', 'logica',
        'istas', 'ismos', 'adores', 'adoras', 'acoes', 'soes', 'eira', 'eiro',
        'ados', 'adas', 'idos', 'idas', 'ando', 'endo', 'indo',
        'oes', 'aes', 'ais', 'eis', 'ois', 'ns',
        'ado', 'ada', 'ido', 'ida', 'ar', 'er', 'ir', 'es', 'os', 'as', 's',
    ):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def extract_keywords(text: str) -> list[str]:
    norm = normalize_text(text)
    raw_tokens = re.findall(r'[a-z0-9]{2,}', norm)
    keywords: set[str] = set()
    for tok in raw_tokens:
        if tok in PT_STOPWORDS:
            continue
        keywords.add(tok)
        stem = _light_stem_pt(tok)
        if len(stem) >= 4:
            keywords.add(stem)
    return sorted(keywords)


def chunk_text(text: str, *, max_chars: int = 560, overlap: int = 80) -> list[str]:
    """Split long documents on paragraph/sentence boundaries while keeping short cards intact."""
    cleaned = re.sub(r'\n{3,}', '\n\n', (text or '').strip())
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    paragraphs = [p.strip() for p in cleaned.split('\n\n') if p.strip()]
    chunks: list[str] = []
    current = ''

    for para in paragraphs:
        if not current:
            current = para
        elif len(current) + 2 + len(para) <= max_chars:
            current = f'{current}\n\n{para}'
        else:
            chunks.append(current)
            tail = current[-overlap:].strip() if overlap > 0 else ''
            current = f'{tail}\n{para}'.strip() if tail and len(para) < max_chars else para

        # Split oversized single paragraph by sentences/words
        while len(current) > max_chars:
            cut = current.rfind('. ', 0, max_chars)
            if cut < max_chars // 2:
                cut = current.rfind(' ', 0, max_chars)
            if cut <= 0:
                cut = max_chars
            piece = current[: cut + 1].strip()
            if piece:
                chunks.append(piece)
            rest_start = max(0, cut + 1 - overlap)
            current = current[rest_start:].strip()
            if len(current) <= max_chars:
                break

    if current:
        chunks.append(current)
    return chunks


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for a, b in zip(vec_a, vec_b):
        dot += a * b
        norm_a += a * a
        norm_b += b * b
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (math.sqrt(norm_a) * math.sqrt(norm_b))))


def _lexical_similarity(query_tokens: set[str], chunk_tokens: set[str]) -> float:
    if not query_tokens or not chunk_tokens:
        return 0.0
    overlap = len(query_tokens & chunk_tokens)
    if overlap == 0:
        return 0.0
    # Recall-oriented F-measure: rewards covering query intent without penalizing rich chunks
    query_cov = overlap / len(query_tokens)
    chunk_cov = overlap / max(6, len(chunk_tokens))
    return min(1.0, 0.75 * query_cov + 0.25 * chunk_cov)


def _niche_affinity_adjustment(doc_niche: str, lead_niche: str) -> float:
    doc_norm = normalize_text(doc_niche)
    lead_norm = normalize_text(lead_niche)
    if not doc_norm:
        # General knowledge applies cleanly to all niches
        return 0.05
    if not lead_norm:
        return 0.0

    if doc_norm in lead_norm or lead_norm in doc_norm:
        return 0.24

    doc_kw = set(extract_keywords(doc_norm))
    lead_kw = set(extract_keywords(lead_norm))
    if doc_kw and lead_kw and (doc_kw & lead_kw):
        return 0.22

    # Specific playbook for an unrelated niche (e.g. OAB/Advocacia during Dental chat)
    return -0.25


async def embed_texts(
    texts: list[str],
    *,
    provider: str = 'gemini',
    api_key: str = '',
) -> tuple[list[list[float]] | None, str]:
    """Generate semantic embeddings via Gemini or OpenAI, falling back cleanly to lexical mode."""
    if not texts or provider == 'groq':
        return None, 'lexical'

    settings = get_settings()
    effective_key = (api_key or '').strip() or (
        settings.gemini_api_key if provider == 'gemini' else settings.openai_api_key
    )
    if not effective_key:
        return None, 'lexical'

    if provider == 'openai':
        try:
            client = AsyncOpenAI(api_key=effective_key)
            resp = await asyncio.wait_for(
                client.embeddings.create(model='text-embedding-3-small', input=texts),
                timeout=6.0,
            )
            vectors = [list(item.embedding) for item in resp.data]
            if len(vectors) == len(texts):
                return vectors, 'openai:text-embedding-3-small'
        except Exception as exc:
            logger.warning(
                'Embedding OpenAI indisponível (%s) — usando fallback lexical.', exc
            )
        return None, 'lexical'

    # Gemini embeddings with fast fallback
    try:
        client = genai.Client(
            api_key=effective_key,
            http_options=genai_types.HttpOptions(
                timeout=6000,
                retry_options=genai_types.HttpRetryOptions(attempts=1),
            ),
        )
        for emb_model in ('gemini-embedding-001', 'text-embedding-004'):
            try:
                resp = await asyncio.wait_for(
                    client.aio.models.embed_content(model=emb_model, contents=texts),
                    timeout=6.0,
                )
                embeddings_obj = getattr(resp, 'embeddings', None) or []
                vectors = [
                    list(getattr(e, 'values', []) or []) for e in embeddings_obj
                ]
                if len(vectors) == len(texts) and all(vectors):
                    return vectors, f'gemini:{emb_model}'
            except Exception as inner_exc:
                logger.debug('Gemini embedding %s falhou: %s', emb_model, inner_exc)
                continue
    except Exception as exc:
        logger.warning(
            'Embedding Gemini indisponível (%s) — usando fallback lexical.', exc
        )

    return None, 'lexical'


async def index_document_chunks(
    db: AsyncSession,
    doc: KnowledgeDocument,
    *,
    provider: str = 'gemini',
    api_key: str = '',
) -> KnowledgeDocument:
    """Chunk a document, compute keywords + optional embeddings, and persist chunks."""
    await db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.document_id == doc.id))

    pieces = chunk_text(doc.content)
    # Prepend title & niche context into embedding input so retrieval knows document topic
    embed_inputs = [
        f'{doc.title} ({doc.niche_tag or "Geral"}): {piece}' for piece in pieces
    ]
    vectors, model_used = await embed_texts(
        embed_inputs, provider=provider, api_key=api_key
    )

    for idx, piece in enumerate(pieces):
        kw = extract_keywords(f'{doc.title} {doc.niche_tag} {piece}')
        vec = vectors[idx] if vectors and idx < len(vectors) else None
        db.add(
            KnowledgeChunk(
                document_id=doc.id,
                chunk_index=idx,
                content=piece,
                embedding=vec,
                token_set=kw,
            )
        )

    doc.chunk_count = len(pieces)
    doc.embedding_model = model_used
    await db.flush()
    return doc


async def retrieve_relevant_chunks(
    db: AsyncSession,
    *,
    query: str,
    niche: str = '',
    provider: str = 'gemini',
    api_key: str = '',
    top_k: int = 3,
    min_score: float = 0.16,
) -> list[RetrievedChunk]:
    """Hybrid RAG retrieval: semantic cosine similarity + Portuguese lexical overlap + niche affinity."""
    clean_query = (query or '').strip()
    if not clean_query:
        return []

    res = await db.execute(
        select(KnowledgeDocument)
        .options(selectinload(KnowledgeDocument.chunks))
        .where(KnowledgeDocument.enabled.is_(True))
    )
    docs = list(res.scalars().all())
    if not docs:
        return []

    has_semantic_chunks = any(
        bool(chunk.embedding) for doc in docs for chunk in doc.chunks
    )
    query_vec: list[float] | None = None
    if has_semantic_chunks:
        enriched_query = f'{niche}: {clean_query}' if niche else clean_query
        vecs, _ = await embed_texts([enriched_query], provider=provider, api_key=api_key)
        if vecs:
            query_vec = vecs[0]

    query_tokens = set(extract_keywords(f'{clean_query} {niche}'))
    scored: list[RetrievedChunk] = []

    for doc in docs:
        niche_adj = _niche_affinity_adjustment(doc.niche_tag, niche)
        for chunk in doc.chunks:
            chunk_tokens = set(chunk.token_set or extract_keywords(chunk.content))
            lex = _lexical_similarity(query_tokens, chunk_tokens)

            if (
                query_vec is not None
                and chunk.embedding
                and len(chunk.embedding) == len(query_vec)
            ):
                sem = _cosine_similarity(query_vec, chunk.embedding)
                raw_score = 0.62 * sem + 0.38 * lex
                mode = 'hybrid'
            else:
                raw_score = lex
                mode = 'lexical'

            # Only apply positive niche boost when there is at least minimal topical match
            # (or semantic match), avoiding pulling unrelated docs solely because niche matched
            effective_niche = (
                niche_adj
                if niche_adj < 0 or raw_score >= 0.08
                else niche_adj * 0.25
            )
            final_score = max(0.0, min(1.0, raw_score + effective_niche))

            if final_score >= min_score:
                scored.append(
                    RetrievedChunk(
                        document_id=doc.id,
                        title=doc.title,
                        category=doc.category,
                        niche_tag=doc.niche_tag,
                        content=chunk.content,
                        score=final_score,
                        match_mode=mode,
                    )
                )

    scored.sort(key=lambda item: item.score, reverse=True)

    # Deduplicate by document_id first so top_k surfaces diverse knowledge entries
    selected: list[RetrievedChunk] = []
    seen_docs: set[str] = set()
    for item in scored:
        if item.document_id in seen_docs:
            continue
        selected.append(item)
        seen_docs.add(item.document_id)
        if len(selected) >= top_k:
            break

    return selected


def format_lead_conversation_for_rag(lead: Lead) -> tuple[str, str]:
    """Convert a real winning lead conversation into a clean, reusable RAG playbook entry."""
    lines: list[str] = [
        f'Referência de conversa real bem-sucedida no nicho {lead.niche} ({lead.diagnostic}):',
        '',
    ]
    for msg in sorted(lead.messages, key=lambda m: m.created_at):
        text = (msg.text or '').strip()
        if not text:
            continue
        # Strip phone numbers to keep knowledge base anonymized
        text = re.sub(r'\b(?:\+?55\s?)?(?:\(?\d{2}\)?\s?)?\d{4,5}-?\d{4}\b', '[telefone]', text)
        role_label = (
            'Cliente'
            if msg.sender == 'lead'
            else ('Consultor (Humano)' if msg.sender == 'user' else 'IA SDR')
        )
        lines.append(f'{role_label}: {text}')

    title = f'Conversa vencedora · {lead.niche} ({lead.company_name})'
    return title, '\n'.join(lines)
