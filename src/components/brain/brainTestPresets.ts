import type { BrainConfig, RagSourceBadge } from '../../types/garimpo';

export type SimulatorMode = 'screen' | 'whatsapp';

export interface SimMessage {
  id: string;
  sender: 'ai' | 'lead' | 'handoff' | 'wrong_channel';
  text: string;
  timeLabel: string;
  reason?: string | null;
  alternativeChannel?: string | null;
  ragSources?: RagSourceBadge[];
}

export const QUICK_LEAD_REPLIES = [
  'Oi, já temos Instagram e recebemos clientes por lá. Pra que site?',
  '*Ana:* Olá! No momento, não consigo atender a esse tipo de mensagem por aqui. Este canal é destinado ao atendimento odontológico da clínica. 😊',
  'Olá, no momento já temos uma empresa responsável pelo marketing e site, agradeço o contato.',
  'Olá! Escolha uma opção:\n1 - Clínica\n2 - Laboratório',
  'Gostei da ideia! Quanto custa e qual o prazo para entregar?',
  'Pode me mandar uma proposta ou ligar hoje à tarde?',
];

export const FRAGMENTED_BURST_SAMPLE = [
  'Temos gestor de tráfego',
  'Já pensamos, mas recebemos muitos cliente no WhatsApp direto do Google meu negócio',
  'Um site institucional creio que não converteria com tanta facilidade quanto a página do Google',
  'Passaria uma credibilidade organizacional',
  'Mas em relação a conversão... creio que não.',
  'Hoje as pessoas andam sem tempo',
  'Sem tempo pra ler',
  'Pra prestar atenção e querem algo rápido',
];

export function nowLabel(): string {
  return new Date().toLocaleTimeString('pt-BR', {
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function renderOpeningMessage(
  brain: BrainConfig,
  companyName: string,
  city: string,
  niche: string
): string {
  const firstTemplate =
    brain.templates[0]?.content ||
    'Olá! Tudo bem? Aqui é o Vitor, da Virtus Solutions. Vi a {nome_empresa} em {cidade} no Google e notei que o atendimento de {nicho} vai direto pro WhatsApp/Instagram. Hoje vocês já usam agendamento automático ou tiram dúvidas e marcam manualmente?';
  return firstTemplate
    .replaceAll('{nome_empresa}', companyName)
    .replaceAll('{cidade}', city)
    .replaceAll('{nicho}', niche);
}

export function normalizeDigits(phone: string): string {
  return phone.replace(/\D+/g, '');
}
