import '@testing-library/jest-dom/vitest';
import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LoginScreen } from '../components/LoginScreen';
import {
  buildSalesFunnelAnalysis,
  SalesFunnelChart,
} from '../components/dashboard/SalesFunnelChart';
import { BlacklistModal } from '../components/prospecting/BlacklistModal';
import { DailyProspectingHistoryPanel } from '../components/prospecting/DailyProspectingHistoryPanel';
import { TemperatureScoreBadge } from '../components/prospecting/ProspectingBadges';
import {
  normalizeTerritoryText,
  TerritoryCoveragePanel,
} from '../components/prospecting/TerritoryCoveragePanel';
import {
  mapApiFollowupOverview,
  mapApiIntegrationErrors,
  mapApiKnowledgeDocument,
  mapApiKnowledgeHit,
  mapApiLead,
} from '../services/api';
import { pathToTab, TAB_TO_PATH } from '../utils/storage';

describe('Garimpo frontend core', () => {
  it('maps URL paths to application tabs cleanly', () => {
    expect(pathToTab('/')).toBe('dashboard');
    expect(pathToTab('/prospeccao')).toBe('prospeccao');
    expect(pathToTab('/kanban')).toBe('kanban');
    expect(pathToTab('/followup')).toBe('followup');
    expect(pathToTab('/chat')).toBe('chat');
    expect(pathToTab('/chat/lead-123')).toBe('chat');
    expect(pathToTab('/cerebro')).toBe('cerebro');
    expect(pathToTab('/conexoes')).toBe('conexoes');
    expect(TAB_TO_PATH.prospeccao).toBe('/prospeccao');
  });

  it('maps DLQ dispatch errors and integration telemetry from backend DTOs', () => {
    const lead = mapApiLead({
      id: 'l-1',
      company_name: 'Escritório Teste',
      niche: 'Advocacia',
      city: 'Ilhéus',
      neighborhood: 'Centro',
      phone: '5573999990000',
      diagnostic: 'sem_site',
      stage: 'na_fila',
      ai_active: true,
      dispatch_error: 'Falha após 3 tentativas',
      dispatch_attempts: 4,
      created_at: new Date().toISOString(),
      messages: [],
    });

    expect(lead.dispatchError).toBe('Falha após 3 tentativas');
    expect(lead.dispatchAttempts).toBe(4);

    const errors = mapApiIntegrationErrors({
      ai_errors_today: 2,
      evolution_errors_today: 1,
      failed_dispatches_count: 3,
    });
    expect(errors).toEqual({
      aiErrorsToday: 2,
      evolutionErrorsToday: 1,
      failedDispatchesCount: 3,
    });
  });

  it('renders LoginScreen and invokes onLogin with credentials', async () => {
    const onLogin = vi.fn().mockResolvedValue(undefined);
    render(<LoginScreen onLogin={onLogin} />);

    fireEvent.change(screen.getByLabelText(/Usuário/i), { target: { value: 'vitor' } });
    fireEvent.change(screen.getByLabelText(/Senha/i), { target: { value: 'secret123' } });
    fireEvent.click(screen.getByRole('button', { name: /Entrar no Garimpo/i }));

    await waitFor(() => {
      expect(onLogin).toHaveBeenCalledWith('vitor', 'secret123');
    });
  });

  it('renders TemperatureScoreBadge and BlacklistModal restore flow', async () => {
    const onRestore = vi.fn().mockResolvedValue(undefined);
    const onClose = vi.fn();

    render(
      <>
        <TemperatureScoreBadge score={88} temperature="quente" />
        <BlacklistModal
          open
          blacklist={[
            {
              id: 'b-1',
              phone: '5573998887777',
              companyName: 'Clínica Ocultada',
              reason: 'Irrelevante',
              createdAt: new Date().toISOString(),
            },
          ]}
          formatPhone={(p) => p}
          onRestore={onRestore}
          onClose={onClose}
        />
      </>
    );

    expect(screen.getByText('Quente')).toBeInTheDocument();
    expect(screen.getByText('88')).toBeInTheDocument();
    expect(screen.getByText('Clínica Ocultada')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Restaurar/i }));
    await waitFor(() => {
      expect(onRestore).toHaveBeenCalledWith('b-1');
    });
  });

  it('normalizes territories and renders TerritoryCoveragePanel', () => {
    expect(normalizeTerritoryText('Ilhéus, BA', true)).toBe('ilheus');
    expect(normalizeTerritoryText('Vitoria da conquista - BA', true)).toBe(
      'vitoria da conquista'
    );

    const onSearchNew = vi.fn();
    const onOpenKanban = vi.fn();

    render(
      <TerritoryCoveragePanel
        coverage={{
          totalTerritories: 1,
          totalUniqueLeads: 21,
          totalDispatched: 20,
          totalDismissed: 4,
          territories: [
            {
              key: 'ilheus::escritorio de advocacia',
              city: 'Ilhéus, BA',
              niche: 'Escritório de Advocacia',
              cityNorm: 'ilheus',
              nicheNorm: 'escritorio de advocacia',
              totalLeads: 21,
              naFila: 1,
              abordado: 15,
              emConversaIa: 4,
              assumirConversa: 1,
              propostaFechado: 0,
              semInteresse: 0,
              dispatchedTotal: 20,
              repliedTotal: 5,
              searchesCount: 2,
              lastSearchedAt: new Date().toISOString(),
              lastDispatchedAt: new Date().toISOString(),
              exhausted: true,
              status: 'saturado',
              neighborhoods: ['Centro', 'Pontal'],
            },
          ],
        }}
        onSearchNewInTerritory={onSearchNew}
        onOpenKanban={onOpenKanban}
      />
    );

    expect(screen.getByText('Ilhéus, BA')).toBeInTheDocument();
    expect(screen.getByText('Saturado no Maps')).toBeInTheDocument();
    expect(screen.getByText('Pontal')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Buscar inéditos/i }));
    expect(onSearchNew).toHaveBeenCalledTimes(1);
  });

  it('maps follow-up overview DTOs cleanly', () => {
    const mapped = mapApiFollowupOverview({
      settings: {
        followup_enabled: true,
        followup_next_day: true,
        followup_delay_hours: 24,
        max_followups: 2,
        followup_auto_no_interest: false,
        followup_templates: [],
      },
      ready_count: 3,
      waiting_count: 1,
      queued_count: 0,
      completed_count: 2,
      candidates: [],
    });
    expect(mapped.settings.followupEnabled).toBe(true);
    expect(mapped.settings.followupNextDay).toBe(true);
    expect(mapped.readyCount).toBe(3);
  });

  it('renders DailyProspectingHistoryPanel and filters prospected places by day', () => {
    const todayIso = new Date().toISOString();
    const yesterdayDt = new Date();
    yesterdayDt.setDate(yesterdayDt.getDate() - 1);
    const yesterdayIso = yesterdayDt.toISOString();

    const onOpenChat = vi.fn();
    const onRestore = vi.fn().mockResolvedValue(undefined);
    const onSearchAgain = vi.fn();

    render(
      <DailyProspectingHistoryPanel
        leads={[
          {
            id: 'lead-today-1',
            companyName: 'Clínica Hoje Odonto',
            niche: 'Clínica Odontológica',
            city: 'Ilhéus',
            neighborhood: 'Centro',
            phone: '5573999001111',
            diagnostic: 'sem_site',
            stage: 'abordado',
            aiActive: true,
            lastMessageMinutesAgo: 5,
            createdAt: todayIso,
            messages: [],
          },
          {
            id: 'lead-yest-1',
            companyName: 'Escritório Ontem Advocacia',
            niche: 'Advocacia',
            city: 'Ilhéus',
            neighborhood: 'Pontal',
            phone: '5573999002222',
            diagnostic: 'so_instagram',
            stage: 'na_fila',
            aiActive: true,
            lastMessageMinutesAgo: 120,
            createdAt: yesterdayIso,
            messages: [],
          },
        ]}
        runs={[
          {
            id: 'run-1',
            city: 'Ilhéus',
            niche: 'Clínica Odontológica',
            requestedLimit: 40,
            onlyHot: false,
            totalFound: 18,
            newFound: 15,
            skippedContacted: 3,
            exhausted: false,
            createdAt: todayIso,
          },
        ]}
        blacklist={[]}
        onOpenChat={onOpenChat}
        onRestoreBlacklisted={onRestore}
        onSearchAgain={onSearchAgain}
      />
    );

    // Today's lead and run are visible by default, yesterday's is filtered out
    expect(screen.getByText('Clínica Hoje Odonto')).toBeInTheDocument();
    expect(screen.queryByText('Escritório Ontem Advocacia')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Abrir chat/i }));
    expect(onOpenChat).toHaveBeenCalledWith('lead-today-1');

    // Switching to "Ontem" reveals yesterday's prospected place
    fireEvent.click(screen.getByRole('button', { name: /Ontem/i }));
    expect(screen.getByText('Escritório Ontem Advocacia')).toBeInTheDocument();
    expect(screen.queryByText('Clínica Hoje Odonto')).not.toBeInTheDocument();
  });

  it('maps Knowledge Base (RAG) DTOs cleanly', () => {
    const now = new Date().toISOString();
    const doc = mapApiKnowledgeDocument({
      id: 'k-1',
      title: 'Playbook Odontologia',
      category: 'case',
      niche_tag: 'Clínica Odontológica',
      content: 'Conteúdo sobre implantes e autoridade.',
      source_lead_id: null,
      enabled: true,
      chunk_count: 1,
      embedding_model: 'gemini:gemini-embedding-001',
      created_at: now,
      updated_at: now,
    });
    expect(doc.nicheTag).toBe('Clínica Odontológica');
    expect(doc.chunkCount).toBe(1);

    const hit = mapApiKnowledgeHit({
      document_id: 'k-1',
      title: 'Playbook Odontologia',
      category: 'case',
      niche_tag: 'Clínica Odontológica',
      content: 'Conteúdo sobre implantes e autoridade.',
      score: 0.87,
      match_mode: 'hybrid',
    });
    expect(hit.documentId).toBe('k-1');
    expect(hit.matchMode).toBe('hybrid');
  });

  it('maps commercial meeting and closed deal revenue fields on leads', () => {
    const now = new Date().toISOString();
    const lead = mapApiLead({
      id: 'l-com-1',
      company_name: 'Clínica Estética Modelo',
      niche: 'Clínica de Estética',
      city: 'Feira de Santana, BA',
      neighborhood: 'Centro',
      phone: '5575999000123',
      diagnostic: 'so_instagram',
      stage: 'proposta_fechado',
      ai_active: false,
      meeting_scheduled: true,
      meeting_at: now,
      deal_closed: true,
      deal_value: 1950,
      created_at: now,
      messages: [],
    });

    expect(lead.meetingScheduled).toBe(true);
    expect(lead.meetingAt).toBe(now);
    expect(lead.dealClosed).toBe(true);
    expect(lead.dealValue).toBe(1950);
  });

  it('computes stage-to-stage funnel conversion and renders SalesFunnelChart with bottleneck', () => {
    const sampleStats = {
      leadsExtractedToday: 28,
      leadsCapturedToday: 28,
      totalLeads: 180,
      contactedLeadsCount: 173,
      uncontactedLeadsCount: 7,
      messagesSentToday: 28,
      repliesReceivedToday: 11,
      repliedLeadsCount: 54,
      overallResponseRate: 31,
      transferredToHumanCount: 12,
      qualifiedLeadsCount: 53,
      proposalLeadsCount: 4,
      meetingsScheduledCount: 8,
      closedDealsCount: 2,
      totalRevenue: 4000,
    };

    const analysis = buildSalesFunnelAnalysis(sampleStats);
    expect(analysis.steps.map((s) => s.label)).toEqual([
      'Novo',
      'Contatado',
      'Qualificado',
      'Reunião',
      'Proposta',
      'Fechado',
    ]);
    expect(analysis.steps[1].conversionFromPrev).toBe(96);
    expect(analysis.steps[2].conversionFromPrev).toBe(31);
    expect(analysis.biggestDropTransition?.fromLabel).toBe('Contatado');
    expect(analysis.biggestDropTransition?.toLabel).toBe('Qualificado');
    expect(analysis.biggestDropTransition?.lostCount).toBe(120);

    const onOpenKanban = vi.fn();
    render(<SalesFunnelChart stats={sampleStats} onOpenKanban={onOpenKanban} />);
    expect(screen.getByText('Funil de vendas')).toBeInTheDocument();
    expect(screen.getByText(/Maior perda: Contatado → Qualificado/i)).toBeInTheDocument();
    expect(screen.getByText(/96% conversão/i)).toBeInTheDocument();
    expect(screen.getByText(/31% conversão/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Abrir Kanban/i }));
    expect(onOpenKanban).toHaveBeenCalledTimes(1);
  });

  it('maps Follow-up v2 spaced cadence, reserved quota, AI draft, recovery rate, and scheduled return date', () => {
    const overview = mapApiFollowupOverview({
      settings: {
        followup_enabled: false,
        followup_next_day: true,
        followup_delay_hours: 24,
        max_followups: 3,
        followup_auto_no_interest: false,
        followup_cadence_days: [2, 5, 8],
        followup_daily_quota: 10,
        followup_window_start: '14:00',
        followup_window_end: '17:30',
        followup_ai_enabled: true,
        followup_templates: [],
      },
      ready_count: 4,
      waiting_count: 10,
      queued_count: 0,
      completed_count: 1,
      scheduled_count: 2,
      recovered_count: 3,
      recovery_rate: 25,
      followups_sent_today: 5,
      candidates: [
        {
          lead_id: 'lead-werner',
          company_name: 'Werner Odontologia',
          niche: 'Clínica Odontológica',
          city: 'Vitória da Conquista, BA',
          phone: '5577999000010',
          diagnostic: 'so_instagram',
          stage: 'em_conversa_ia',
          silence_reason: 'sumiu_conversa',
          status: 'waiting',
          followup_count: 0,
          max_followups: 3,
          next_step: 1,
          hours_since_last_outbound: 48,
          last_outbound_at: '2026-12-15T14:00:00Z',
          last_followup_at: null,
          next_followup_at: '2027-02-01T17:00:00Z',
          is_scheduled: true,
          last_message_text: 'Investimento só em fevereiro',
          preview_message: 'Oi! Retomando nossa conversa.',
        },
      ],
    });

    expect(overview.settings.followupCadenceDays).toEqual([2, 5, 8]);
    expect(overview.settings.followupDailyQuota).toBe(10);
    expect(overview.settings.followupWindowStart).toBe('14:00');
    expect(overview.settings.followupWindowEnd).toBe('17:30');
    expect(overview.settings.followupAiEnabled).toBe(true);
    expect(overview.scheduledCount).toBe(2);
    expect(overview.recoveredCount).toBe(3);
    expect(overview.recoveryRate).toBe(25);
    expect(overview.followupsSentToday).toBe(5);
    expect(overview.candidates[0].isScheduled).toBe(true);
    expect(overview.candidates[0].nextFollowupAt).toBe('2027-02-01T17:00:00Z');
  });
});
