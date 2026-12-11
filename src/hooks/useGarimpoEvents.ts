import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { garimpoApi } from '../services/api';

export interface GarimpoSseEvent {
  type: string;
  ts: number;
  data: Record<string, unknown>;
}

interface UseGarimpoEventsOptions {
  enabled: boolean;
  onEvent?: (event: GarimpoSseEvent) => void;
}

export function useGarimpoEvents({ enabled, onEvent }: UseGarimpoEventsOptions) {
  const queryClient = useQueryClient();
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    if (!enabled || typeof EventSource === 'undefined') {
      setConnected(false);
      return;
    }

    const url = garimpoApi.getEventsStreamUrl();
    const es = new EventSource(url);

    es.onopen = () => {
      setConnected(true);
    };

    es.onerror = () => {
      setConnected(false);
    };

    es.onmessage = (msg) => {
      try {
        const parsed = JSON.parse(msg.data) as GarimpoSseEvent;
        if (parsed.type === 'connected') {
          setConnected(true);
          return;
        }
        onEvent?.(parsed);

        if (
          parsed.type === 'message_received' ||
          parsed.type === 'message_sent' ||
          parsed.type === 'lead_dispatched' ||
          parsed.type === 'lead_handoff' ||
          parsed.type === 'lead_wrong_channel' ||
          parsed.type === 'lead_updated' ||
          parsed.type === 'lead_deleted' ||
          parsed.type === 'lead_requeued' ||
          parsed.type === 'dlq_recovered' ||
          parsed.type === 'leads_enqueued' ||
          parsed.type === 'dispatch_failed' ||
          parsed.type === 'whatsapp_synced' ||
          parsed.type === 'followup_sent' ||
          parsed.type === 'followups_enqueued' ||
          parsed.type === 'followup_settings_updated'
        ) {
          void queryClient.invalidateQueries({ queryKey: ['leads'] });
          void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
          void queryClient.invalidateQueries({ queryKey: ['territory-coverage'] });
          void queryClient.invalidateQueries({ queryKey: ['followups'] });
        } else if (parsed.type === 'prospecting_completed') {
          void queryClient.invalidateQueries({ queryKey: ['territory-coverage'] });
          void queryClient.invalidateQueries({ queryKey: ['prospecting-runs'] });
        } else if (
          parsed.type === 'worker_toggled' ||
          parsed.type === 'circuit_breaker_tripped'
        ) {
          void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
        } else if (parsed.type === 'knowledge_updated') {
          void queryClient.invalidateQueries({ queryKey: ['knowledge'] });
        }
      } catch {
        // Ignore malformed SSE frames
      }
    };

    return () => {
      es.close();
      setConnected(false);
    };
  }, [enabled, onEvent, queryClient]);

  return { sseConnected: connected };
}
