import type {
  BrainConfig,
  ConnectionConfig,
  DailyStats,
  Lead,
  ProspectingCandidate,
} from '../types/garimpo';

export const INITIAL_DAILY_STATS: DailyStats = {
  leadsExtractedToday: 0,
  messagesSentToday: 0,
  repliesReceivedToday: 0,
};

export const INITIAL_LEADS: Lead[] = [];

export const PROSPECTING_CATALOG: ProspectingCandidate[] = [];

export const INITIAL_BRAIN_CONFIG: BrainConfig = {
  personaPrompt:
    'Você é um consultor de posicionamento digital da Garimpo Digital usando a técnica de Fechamento Invertido no WhatsApp. Nunca empurre venda nem faça pitch longo: conduza com perguntas curtas (máx. 3 linhas) para que o próprio dono do negócio verbalize a dor e conclua que faz sentido melhorar sua captação no Google. Se sentir resistência, tire a pressão com calma (recuo tático) em vez de insistir.',
  problemSolved:
    'Ajudamos negócios locais bem avaliados no Google Maps que ainda não têm site próprio (ou usam apenas Instagram, Linktree ou site gratuito) a capturar clientes que já pesquisam o serviço no Google prontos para chamar no WhatsApp — sem depender só de indicação ou redes sociais.',
  commonObjections:
    '- "Já tenho Instagram / já recebo por indicação": Espelhe e valide ("Que bom que já gira bem assim!"). Depois pergunte sem pressionar: "E quem ainda não conhece vocês e pesquisa no Google hoje, acaba encontrando vocês ou indo direto para o concorrente?"\n- "Já faço tráfego pago / tenho gestor de tráfego": Valide o investimento ("Excelente, sinal que já pensam em escala!"). Nunca concorra com o gestor de tráfego — posicione a página rápida como uma aliada para fazer os anúncios dele converterem melhor e filtrar curiosos antes do WhatsApp.\n- "Site não converte / ninguém lê / querem algo rápido": Concorde imediatamente ("Concordo 100%, site institucional cheio de texto ninguém lê mesmo"). Diferencie em 1 frase: uma página rápida de 1 tela une a credibilidade que você citou com respostas diretas e botão pro WhatsApp — e ofereça a prévia sem compromisso da presença digital da empresa + 5 minutinhos depois para mostrar.\n- "Não tenho tempo agora": Tire a pressão ("Faz total sentido, correria de empresa é assim mesmo"). Pergunte se prefere deixar para depois ou se faria diferença entregarmos tudo pronto em até 7 dias sem tomar o tempo da equipe.\n- "Agenda cheia / não preciso agora": Aplique recuo tático ("Excelente sinal! Se a demanda já está no limite, realmente talvez nem faça sentido mexer nisso agora — vocês querem manter assim ou buscam clientes de ticket maior?").\n- "Quanto custa / É caro?": Não dê preço fechado no bot nem tente justificar preço; valide o interesse e acione o transbordo humano resumindo a dor que o lead citou.',
  handoffTriggers:
    'preço, valor, quanto custa, orçamento, proposta, reunião, ligar, falar com alguém, como funciona o pagamento, prazo de entrega, pode fazer, pode montar, pode preparar, faz a prévia, quero ver a prévia, topo sim',
  templates: [
    {
      id: 'tpl-1',
      label: 'Variação 1 — Diagnóstico Google Maps',
      content:
        'Olá! Tudo bem? Vi a {nome_empresa} aqui em {cidade} e notei a avaliação muito boa de vocês no Google, mas sem site oficial ligado ao perfil. Hoje a maioria dos clientes chega por indicação e redes sociais mesmo?',
    },
    {
      id: 'tpl-2',
      label: 'Variação 2 — Espelho Instagram / Site Gratuito',
      content:
        'Oi, pessoal da {nome_empresa}! Estava olhando opções de {nicho} em {cidade} no Google e vi que o perfil de vocês direciona para Instagram/link externo. Vocês sentem que perdem parte de quem busca direto no Google ou hoje já conseguem captar esse público?',
    },
    {
      id: 'tpl-3',
      label: 'Variação 3 — Recuo Sem Pressão',
      content:
        'Olá, equipe da {nome_empresa}! Vi o trabalho de vocês em {cidade} — nota excelente no Maps. Pergunta rápida sem compromisso: hoje vocês têm interesse em atrair mais pedidos vindos do Google ou a agenda de {nicho} já está no limite?',
    },
  ],
  allowedStartTime: '08:30',
  allowedEndTime: '18:00',
  maxDailyMessages: 60,
  minIntervalSec: 60,
  maxIntervalSec: 240,
};

export const INITIAL_CONNECTION_CONFIG: ConnectionConfig = {
  whatsappConnected: false,
  whatsappPhone: '',
  whatsappDeviceName: 'garimpo_prospeccao',
  lastSyncAt: 'Não conectado',
  alertPhone: '5573988323477',
  searchProvider: 'playwright',
  searchApiKey: '',
  aiProvider: 'gemini',
  aiApiKey: '',
};
