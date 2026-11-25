import { useState } from 'react';
import { EventFeedList } from '@/components/feed/EventFeedList';
import { useFilterStore } from '@/hooks/useFilterStore';
import { useLiveEvents } from '@/hooks/useLiveEvents';
import { OperationsMap } from '@/maps';
import type { EventEnvelope } from '@/types/event';

export function MapPage() {
  const { eventType, severity, busId, minConfidence } = useFilterStore();
  const [selectedEvent, setSelectedEvent] = useState<EventEnvelope | null>(null);

  const { data, isLoading, error } = useLiveEvents({
    filters: {
      event_type: eventType || undefined,
      severity: severity || undefined,
      bus_id: busId || undefined,
      min_confidence: minConfidence || undefined,
    },
  });

  const events = data?.items ?? [];

  return (
    <div className="grid h-[calc(100vh-8rem)] grid-cols-1 gap-4 lg:grid-cols-3">
      <OperationsMap
        events={events}
        selectedEvent={selectedEvent}
        onSelectEvent={setSelectedEvent}
        className="h-full min-h-[420px] lg:col-span-2"
      />

      <EventFeedList
        events={events}
        selectedEventId={selectedEvent?.event_id ?? null}
        isLoading={isLoading}
        error={error as Error | null}
        onSelectEvent={setSelectedEvent}
      />
    </div>
  );
}
