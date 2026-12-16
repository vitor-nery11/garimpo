from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.lead import BrainSettings, ConnectionSettings

DEFAULT_TEMPLATES = [
    {
        'id': 'tpl-1',
        'label': 'Variação 1 — Abertura Rebeca (Tom Neutro)',
        'content': (
            'Olá! Aqui é a Rebeca, assistente virtual da Virtus Solutions. Vi a {nome_empresa} aqui '
            'em {cidade} no Google. Hoje a maioria dos clientes chega por indicação e Instagram mesmo?'
        ),
    },
    {
        'id': 'tpl-2',
        'label': 'Variação 2 — Atendimento & Dúvidas no WhatsApp',
        'content': (
            'Oi, pessoal da {nome_empresa}! Aqui é a Rebeca, assistente virtual da Virtus Solutions. '
            'Estava olhando opções de {nicho} em {cidade} no Google e vi o perfil de vocês. Hoje quem '
            'chama aí já agenda direto ou a equipe gasta bastante tempo respondendo dúvidas básicas?'
        ),
    },
    {
        'id': 'tpl-3',
        'label': 'Variação 3 — Faltas e Horários Fora do Expediente',
        'content': (
            'Olá, equipe da {nome_empresa}! Aqui é a Rebeca, assistente virtual da Virtus Solutions. '
            'Vi o trabalho de vocês em {cidade}. Pergunta rápida: hoje quando alguém chama à noite ou '
            'falta sem avisar, como vocês lidam com isso na agenda?'
        ),
    },
]


DEFAULT_FOLLOWUP_TEMPLATES = [
    {
        'id': 'fu-1',
        'label': 'Lembrete 1 — Subir mensagem (leve, dia seguinte)',
        'content': (
            'Oi! Passando só pra subir minha mensagem acima — sei que a rotina na {nome_empresa} '
            'é corrida. Faz sentido trocarmos uma ideia rápida ou prefere deixar pra depois?'
        ),
    },
    {
        'id': 'fu-2',
        'label': 'Lembrete 2 — Encerramento elegante (Break-up)',
        'content': (
            'Olá! Só passando pra encerrar o ciclo por aqui e não tomar mais o tempo de vocês. '
            'Se em algum momento fizer sentido ver aquela prévia pro perfil no Google sem compromisso, '
            'é só dar um toque. Ótima semana!'
        ),
    },
]


async def get_or_create_brain_settings(db: AsyncSession) -> BrainSettings:
    result = await db.execute(select(BrainSettings).where(BrainSettings.id == 1))
    brain = result.scalar_one_or_none()
    if brain is None:
        brain = BrainSettings(
            id=1,
            persona_prompt=(
                'Você é a Rebeca, assistente virtual da Virtus Solutions (desenvolvimento de software, sistemas '
                'sob medida, sites de alta conversão, IA e automações), cuidando do primeiro contato no WhatsApp '
                'pelo método de Fechamento Invertido. Se perguntarem se você é robô/IA, confirme com simpatia '
                'e transparência e ofereça chamar alguém da equipe (Vitor) se preferirem. Nunca empurre venda, '
                'nunca use preenchimentos genéricos ("Entendo, que ótimo") e nunca prescreva solução antes de '
                'aprofundar a dor real. Qualifique com leveza (quem decide, porte, cobertura à noite) e, ao ofertar '
                'a prévia sem compromisso, convide para olhar sem pressa e separar uns 30 minutinhos se gostar, '
                'fechando com "Posso preparar?" — jamais com "Faz sentido?".'
            ),
            problem_solved=(
                'Ajudamos negócios locais e empresas de serviços a vender mais e ganhar eficiência '
                'operacional com desenvolvimento de software e duas ofertas focadas (uma por nicho): '
                '1) Página Profissional + Agendamento Online + Confirmação e Lembrete Automático no WhatsApp '
                '(menos faltas e agenda cheia para clínicas, saúde, estética e barbearias); '
                '2) Página Profissional / Portfólio de Alta Conversão no Google + sistemas sob medida e '
                'automações de atendimento para escritórios, serviços técnicos e arquitetura.'
            ),
            common_objections=(
                '- "Já tenho site": Valide na hora ("Que ótimo que já têm um site estruturado!") e abra os '
                'outros pilares da Virtus Solutions: pergunte se o atendimento no WhatsApp, agendamento ou '
                'gestão interna já rodam com automação/IA ou se ainda dependem de trabalho manual.\n'
                '- "Já tenho Instagram / já recebo por indicação": Espelhe e valide ("Que bom que já gira bem assim!"). '
                'Depois pergunte sem pressionar: "E quem ainda não conhece vocês e pesquisa no Google hoje, '
                'acaba encontrando vocês ou indo direto para o concorrente?"\n'
                '- "Já faço tráfego pago / tenho gestor de tráfego": Valide o investimento ("Excelente, sinal que já pensam em escala!"). '
                'Nunca concorra com o gestor de tráfego — posicione a página rápida como uma aliada para fazer os anúncios dele '
                'converterem melhor e filtrar curiosos antes do WhatsApp.\n'
                '- "Site não converte / ninguém lê / querem algo rápido": Concorde imediatamente ("Concordo 100%, '
                'site institucional cheio de texto ninguém lê mesmo"). Diferencie em 1 frase: uma página rápida de 1 tela '
                'une a credibilidade que você citou com respostas diretas e botão pro WhatsApp — e ofereça a prévia sem '
                'compromisso (você só dá uma olhada e, se gostar, separamos uns 30 minutinhos para mostrar como funciona).\n'
                '- "Não tenho tempo agora": Tire a pressão ("Faz total sentido, correria de empresa é assim mesmo"). '
                'Explique que você pode montar uma prévia sem compromisso sem tomar o tempo da equipe: eles só dão uma '
                'olhada e, se gostarem, depois separam uns 30 minutinhos para ver funcionando.\n'
                '- "Agenda cheia / não preciso agora": Aplique recuo tático ("Excelente sinal! Se a demanda já está '
                'no limite, realmente talvez nem faça sentido mexer nisso agora — vocês querem manter assim ou '
                'buscam clientes de ticket maior?").\n'
                '- "Quanto custa / É caro?": Não dê preço fechado no bot nem tente justificar preço; valide o '
                'interesse e acione o transbordo humano resumindo a dor que o lead citou.'
            ),
            handoff_triggers=(
                'preço, valor, quanto custa, orçamento, proposta, reunião, ligar, '
                'falar com alguém, como funciona o pagamento, prazo de entrega, '
                'pode fazer, pode montar, pode preparar, pode mandar, me manda hoje, '
                'prefiro amanhã, faz a prévia, quero ver a prévia, topo sim'
            ),
            templates=DEFAULT_TEMPLATES,
            allowed_start_time='08:30',
            allowed_end_time='18:00',
            max_daily_messages=60,
            min_interval_sec=60,
            max_interval_sec=240,
            followup_enabled=False,
            followup_next_day=True,
            followup_delay_hours=24,
            max_followups=2,
            followup_auto_no_interest=False,
            followup_templates=DEFAULT_FOLLOWUP_TEMPLATES,
        )
        db.add(brain)
        await db.commit()
        await db.refresh(brain)
    elif not brain.followup_templates:
        brain.followup_templates = DEFAULT_FOLLOWUP_TEMPLATES
        await db.commit()
        await db.refresh(brain)
    return brain


async def get_or_create_connection_settings(db: AsyncSession) -> ConnectionSettings:
    settings = get_settings()
    result = await db.execute(select(ConnectionSettings).where(ConnectionSettings.id == 1))
    conn = result.scalar_one_or_none()
    if conn is None:
        conn = ConnectionSettings(
            id=1,
            alert_phone=settings.alert_whatsapp_phone or '5573988323477',
            search_provider='playwright',
            search_api_key='',
            ai_provider='gemini',
            ai_api_key=settings.gemini_api_key,
        )
        db.add(conn)
        await db.commit()
        await db.refresh(conn)
    return conn


def is_within_business_hours(start_hhmm: str, end_hhmm: str, tz_name: str = 'America/Sao_Paulo') -> bool:
    try:
        now = datetime.now(ZoneInfo(tz_name))
        sh, sm = map(int, start_hhmm.split(':'))
        eh, em = map(int, end_hhmm.split(':'))
        current_min = now.hour * 60 + now.minute
        start_min = sh * 60 + sm
        end_min = eh * 60 + em
        return start_min <= current_min <= end_min
    except Exception:
        return True
