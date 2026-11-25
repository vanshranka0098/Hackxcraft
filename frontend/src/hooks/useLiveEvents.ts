import { useQuery } from '@tanstack/react-query';
import { DEFAULT_POLL_INTERVAL_MS } from '@/config/mapFeatures';
import { fetchDevices, fetchEvents } from '@/services/api';
import type { EventFilters } from '@/types/event';

interface UseLiveEventsOptions {
  filters?: EventFilters;
  liveEnabled?: boolean;
  pollIntervalMs?: number;
}

/**
 * Polls events from the API service and keeps the map/feed synchronized in real time.
 * Ready to be swapped or augmented with a WebSocket subscription when the backend adds one.
 */
export function useLiveEvents({
  filters = {},
  liveEnabled = true,
  pollIntervalMs = DEFAULT_POLL_INTERVAL_MS,
}: UseLiveEventsOptions = {}) {
  return useQuery({
    queryKey: ['events', filters],
    queryFn: () => fetchEvents(filters),
    refetchInterval: liveEnabled ? pollIntervalMs : false,
  });
}

/**
 * Polls connected bus/camera devices for the optional Live Camera / Bus layer.
 */
export function useLiveDevices(liveEnabled = true, pollIntervalMs = DEFAULT_POLL_INTERVAL_MS) {
  return useQuery({
    queryKey: ['devices'],
    queryFn: fetchDevices,
    refetchInterval: liveEnabled ? pollIntervalMs : false,
  });
}
