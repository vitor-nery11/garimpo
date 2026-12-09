import '@testing-library/jest-dom/vitest';
import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LoginScreen } from '../components/LoginScreen';
import { BlacklistModal } from '../components/prospecting/BlacklistModal';
import { TemperatureScoreBadge } from '../components/prospecting/ProspectingBadges';
import { mapApiIntegrationErrors, mapApiLead } from '../services/api';
import { pathToTab, TAB_TO_PATH } from '../utils/storage';

describe('Garimpo frontend core', () => {
  it('maps URL paths to application tabs cleanly', () => {
    expect(pathToTab('/')).toBe('dashboard');
    expect(pathToTab('/prospeccao')).toBe('prospeccao');
    expect(pathToTab('/kanban')).toBe('kanban');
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
});
