import type {
  BrainConfig,
  ConnectionConfig,
  DailyStats,
  Lead,
  ProspectingCandidate,
} from '../types/garimpo';

export const INITIAL_DAILY_STATS: DailyStats = {
  leadsExtractedToday: 0,
  leadsCapturedToday: 0,
  totalLeads: 0,
  contactedLeadsCount: 0,
  uncontactedLeadsCount: 0,
  messagesSentToday: 0,
  repliesReceivedToday: 0,
  repliedLeadsCount: 0,
  overallResponseRate: 0,
  transferredToHumanCount: 0,
  qualifiedLeadsCount: 0,
  proposalLeadsCount: 0,
  meetingsScheduledCount: 0,
  closedDealsCount: 0,
  totalRevenue: 0,
};

export const INITIAL_LEADS: Lead[] = [];

export const PROSPECTING_CATALOG: ProspectingCandidate[] = [];

export const INITIAL_BRAIN_CONFIG: BrainConfig = {
  personaPrompt:
    'Você é a Rebeca, assistente virtual da Virtus Solutions (desenvolvimento de software, sistemas sob medida, sites de alta conversão, IA e automações), cuidando do primeiro contato no WhatsApp pelo método de Fechamento Invertido. Se perguntarem se você é robô/IA, confirme com simpatia e transparência e ofereça chamar alguém da equipe (Vitor) se preferirem. Nunca empurre venda, nunca use preenchimentos genéricos ("Entendo, que ótimo") e nunca prescreva solução antes de aprofundar a dor real. Qualifique com leveza (quem decide, porte, cobertura à noite) e, ao ofertar a prévia sem compromisso, convide para olhar sem pressa e separar uns 30 minutinhos se gostar, fechando com "Posso preparar?" — jamais com "Faz sentido?".',
  problemSolved:
    'Ajudamos negócios locais e empresas de serviços a vender mais e ganhar eficiência operacional com desenvolvimento de software e duas ofertas focadas (uma por nicho): 1) Página Profissional + Agendamento Online + Confirmação e Lembrete Automático no WhatsApp (menos faltas e agenda cheia para clínicas, saúde, estética e barbearias); 2) Página Profissional / Portfólio de Alta Conversão no Google + sistemas sob medida e automações de atendimento para escritórios, serviços técnicos e arquitetura.',
  commonObjections:
    '- "Já tenho site": Valide na hora ("Que ótimo que já têm um site estruturado!") e abra os outros pilares da Virtus Solutions: pergunte se o atendimento no WhatsApp, agendamento ou gestão interna já rodam com automação/IA ou se ainda dependem de trabalho manual.\n- "Já tenho Instagram / já recebo por indicação": Espelhe e valide ("Que bom que já gira bem assim!"). Depois pergunte sem pressionar: "E quem ainda não conhece vocês e pesquisa no Google hoje, acaba encontrando vocês ou indo direto para o concorrente?"\n- "Já faço tráfego pago / tenho gestor de tráfego": Valide o investimento ("Excelente, sinal que já pensam em escala!"). Nunca concorra com o gestor de tráfego — posicione a página rápida como uma aliada para fazer os anúncios dele converterem melhor e filtrar curiosos antes do WhatsApp.\n- "Site não converte / ninguém lê / querem algo rápido": Concorde imediatamente ("Concordo 100%, site institucional cheio de texto ninguém lê mesmo"). Diferencie em 1 frase: uma página rápida de 1 tela une a credibilidade que você citou com respostas diretas e botão pro WhatsApp — e ofereça a prévia sem compromisso (você só dá uma olhada e, se gostar, separamos uns 30 minutinhos para mostrar como funciona).\n- "Não tenho tempo agora": Tire a pressão ("Faz total sentido, correria de empresa é assim mesmo"). Explique que você pode montar uma prévia sem compromisso sem tomar o tempo da equipe: eles só dão uma olhada e, se gostarem, depois separam uns 30 minutinhos para ver funcionando.\n- "Agenda cheia / não preciso agora": Aplique recuo tático ("Excelente sinal! Se a demanda já está no limite, realmente talvez nem faça sentido mexer nisso agora — vocês querem manter assim ou buscam clientes de ticket maior?").\n- "Quanto custa / É caro?": Não dê preço fechado no bot nem tente justificar preço; valide o interesse e acione o transbordo humano resumindo a dor que o lead citou.',
  handoffTriggers:
    'preço, valor, quanto custa, orçamento, proposta, reunião, ligar, falar com alguém, como funciona o pagamento, prazo de entrega, pode fazer, pode montar, pode preparar, pode mandar, me manda hoje, prefiro amanhã, faz a prévia, quero ver a prévia, topo sim',
  templates: [
    {
      id: 'tpl-1',
      label: 'Variação 1 — Abertura Rebeca (Tom Neutro)',
      content:
        'Olá! Aqui é a Rebeca, assistente virtual da Virtus Solutions. Vi a {nome_empresa} aqui em {cidade} no Google. Hoje a maioria dos clientes chega por indicação e Instagram mesmo?',
    },
    {
      id: 'tpl-2',
      label: 'Variação 2 — Atendimento & Dúvidas no WhatsApp',
      content:
        'Oi, pessoal da {nome_empresa}! Aqui é a Rebeca, assistente virtual da Virtus Solutions. Estava olhando opções de {nicho} em {cidade} no Google e vi o perfil de vocês. Hoje quem chama aí já agenda direto ou a equipe gasta bastante tempo respondendo dúvidas básicas?',
    },
    {
      id: 'tpl-3',
      label: 'Variação 3 — Faltas e Horários Fora do Expediente',
      content:
        'Olá, equipe da {nome_empresa}! Aqui é a Rebeca, assistente virtual da Virtus Solutions. Vi o trabalho de vocês em {cidade}. Pergunta rápida: hoje quando alguém chama à noite ou falta sem avisar, como vocês lidam com isso na agenda?',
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
