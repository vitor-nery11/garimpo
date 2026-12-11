# Garimpo (Prospecção B2B Local + IA SDR com RAG + WhatsApp)

Plataforma web minimalista estilo Notion para **prospecção ativa de negócios locais**, qualificação automática com **IA SDR no WhatsApp** (Google Gemini / OpenAI via Evolution API) apoiada por **Base de Conhecimento (RAG Híbrido)**, **esteira de follow-up** e **motor Anti-Ban v2** com atualização em tempo real via **SSE**.

---

## Funcionalidades

- **Prospecção local com score, auditoria de sites e cancelamento real:** extrai empresas via Playwright (Google Maps), Google Places ou Serper, classifica presença digital (*Sem site*, *Só Instagram/site gratuito*, *Site fraco* ou *Possui site*), audita HTTPS/disponibilidade, permite parar buscas em andamento e ranqueia automaticamente do lead mais quente ao mais frio.
- **Histórico do Dia e Mapa de Territórios:** acompanhe exatamente quais locais já foram prospectados em cada data (com buscas persistidas no PostgreSQL), evite repetir contatos já abordados ou descartados (blacklist) e controle a saturação por `Cidade × Nicho`.
- **Base de Conhecimento (RAG Híbrido) por nicho:** cadastre objeções, playbooks, cases e FAQs no **Cérebro da IA** (ou promova conversas reais da aba **Conversas** com o botão **Salvar no RAG**, com anonimização automática de telefones). A cada resposta do lead, o sistema combina embeddings vetoriais + busca lexical com isolamento por nicho, injeta apenas os trechos relevantes e exibe as fontes usadas no simulador (**Testar modelo**).
- **IA SDR conversacional com debounce adaptativo:** agrupa mensagens picotadas enviadas em sequência antes de responder, conduz abordagem consultiva de fechamento invertido, aciona transbordo com alerta no WhatsApp para leads quentes e conta com simulador integrado no **Cérebro da IA**.
- **Blindagem Anti-Ban v2 e Workers independentes:** controle separado na barra lateral para **Disparos iniciais** e **Follow-up**, perfis rápidos de cadência (*Aquecimento*, *Seguro*, *Moderado*), espaçamento global mínimo (`45s`), pausa automática de lote (`12–18 min` a cada 7 envios), digitação proporcional (`2,5–12s`), validação de WhatsApp 1-a-1 antes do envio, freio de loop de bot/URA, saída educada em recusa/opt-out, **Circuit Breaker** automático e recuperação em lote da fila de erros (DLQ).
- **Esteira de Follow-up (D+1):** identifica leads abordados que ficaram sem resposta (ou receberam apenas auto-resposta de bot), gera lembretes com variações rotativas, aplica trava de 7 dias para evitar disparos antigos e permite disparo manual ou automático.
- **Funil Kanban, Central de Chat e Tempo Real (SSE):** movimentação de estágios, pausa automática da IA quando você responde manualmente, exclusão de contatos, sincronização de histórico do WhatsApp e atualizações instantâneas via **Server-Sent Events**.

---

## Stack

- **Front-end:** React 19, TypeScript, Vite 6, Tailwind CSS 4, React Router 7, TanStack Query 5, Lucide Icons
- **Back-end & Worker:** Python 3.12, FastAPI, SQLAlchemy (async), Alembic, httpx, Playwright
- **Banco, Fila & Tempo Real:** PostgreSQL 16, Redis 7 (filas FIFO, locks distribuídos, debounce, Circuit Breaker e Pub/Sub → SSE)
- **WhatsApp & IA:** Evolution API v2, Google Gemini SDK (`google-genai`, com fallback automático em `503`) e OpenAI SDK
- **Qualidade & CI:** Pytest, Vitest, Testing Library, GitHub Actions (`.github/workflows/ci.yml`)

---

## Como rodar localmente

### 1. Pré-requisitos
- Docker e Docker Compose
- Node.js 22+ e npm 10+
- Python 3.12+ *(opcional, apenas para rodar os testes do backend fora do Docker)*

### 2. Variáveis de ambiente
Copie o arquivo [`backend/.env.example`](backend/.env.example) para `backend/.env` e preencha suas chaves:

```env
# PostgreSQL & Redis (valores padrão do Docker Compose)
DATABASE_URL=postgresql+asyncpg://garimpo:garimpo_secret@localhost:5432/garimpo
REDIS_URL=redis://localhost:6379/0

# Evolution API (WhatsApp)
EVOLUTION_API_URL=http://localhost:8080
EVOLUTION_API_KEY=sua_chave_evolution
EVOLUTION_INSTANCE_NAME=garimpo_prospeccao
EVOLUTION_WEBHOOK_SECRET=

# Captação (opcional — Playwright funciona sem API key)
GOOGLE_PLACES_API_KEY=
SERPER_API_KEY=

# IA SDR (Google Gemini ou OpenAI)
GEMINI_API_KEY=sua_chave_do_google_ai_studio
OPENAI_API_KEY=

# Alertas e fuso horário
ALERT_WHATSAPP_PHONE=5573999999999
TIMEZONE=America/Sao_Paulo
```

> **Dica:** O arquivo `backend/.env` é ignorado pelo Git. Você também pode configurar ou atualizar as chaves diretamente pela tela **Conexões & Alertas** (armazenadas mascaradas na API). Se o backend estiver offline, o front-end entra automaticamente em **Modo Demo** local para navegação.

### 3. Subir a infraestrutura e o backend (Docker)
```bash
docker compose up -d --build
```
Esse comando inicia automaticamente:
- **PostgreSQL 16** (`127.0.0.1:5432`) e **Redis 7** (`127.0.0.1:6379`)
- **Evolution API v2** (`127.0.0.1:8080`)
- **Garimpo API** (`http://localhost:8000`) — executando `alembic upgrade head` automaticamente na inicialização
- **Garimpo Worker** — loops independentes de *Disparos iniciais*, *Follow-up* e *Debounce IA*

### 4. Instalar e iniciar o front-end
```bash
npm install
npm run dev
```
Acesse `http://localhost:5173`.

### 5. Conectar o WhatsApp e iniciar os disparos
1. Abra **Conexões & Alertas**, clique em **Gerar QR Code** e escaneie com o WhatsApp de prospecção.
2. Em **Cérebro da IA**, escolha um perfil de cadência (recomendado começar em **Aquecimento** ou **Seguro**), carregue ou personalize suas fichas na aba **Base de Conhecimento (RAG)** e valide no botão **Testar modelo**.
3. Em **Prospecção**, busque empresas por cidade/bairro e nicho e envie os melhores leads para a fila.
4. Na barra lateral, ative separadamente o worker de **Disparos iniciais** e/ou o worker de **Follow-up**.

---

## Scripts e comandos disponíveis

| Comando | Descrição |
| --- | --- |
| `npm run dev` | Inicia o servidor de desenvolvimento Vite (`http://localhost:5173`) |
| `npm run build` | Valida TypeScript (`tsc -b`) e gera o bundle de produção em `dist/` |
| `npm run preview` | Pré-visualiza o build de produção localmente |
| `npm run test` | Executa a suíte de testes unitários e de componentes no Vitest |
| `docker compose up -d --build` | Constrói e sobe PostgreSQL, Redis, Evolution API, API FastAPI e Worker |
| `docker compose logs -f api worker` | Acompanha os logs estruturados da API e dos Workers em tempo real |
| `cd backend && .venv/bin/pytest -v` | Executa todos os testes automatizados do backend (API, SDR, RAG, Follow-up e Anti-Ban) |

---

## Estrutura do projeto

```text
garimpo/
├── src/                        # Front-end React + TypeScript (Notion Dark UI)
│   ├── pages/                  # Dashboard, Prospecção, Kanban, Follow-up, Chat, Cérebro e Conexões
│   ├── components/             # Layout com workers separados, histórico diário, Base RAG, mapas e modais
│   ├── context/ & hooks/       # Estado global, TanStack Query e stream SSE em tempo real
│   └── services/api.ts         # Cliente HTTP tipado e mapeadores DTO
├── backend/
│   ├── app/
│   │   ├── api/routes/         # Endpoints REST (dashboard, prospecting, leads, followups, knowledge, settings, webhooks, events)
│   │   ├── services/
│   │   │   ├── prospecting/    # Scraping, normalização, auditoria de sites, score e cobertura territorial
│   │   │   ├── sdr/            # Prompting com RAG, guardas anti-ban (URA, loop de bot, recusa/opt-out) e fallback LLM
│   │   │   └── rag_service.py  # Chunking, embeddings Gemini/OpenAI, busca híbrida e isolamento por nicho
│   │   └── worker/             # Loops independentes (disparos iniciais, follow-up e debounce IA) + reconciliador
│   ├── alembic/                # Migrações versionadas do PostgreSQL
│   └── tests/                  # Suíte Pytest completa (25 testes cobrindo todo o pipeline)
├── docker-compose.yml          # Orquestração local completa (Postgres, Redis, Evolution, API e Worker)
└── .github/workflows/ci.yml    # Pipeline de CI (Pytest + Vitest + TypeScript/Vite build)
```
