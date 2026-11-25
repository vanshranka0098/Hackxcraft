import { MapPinOff } from 'lucide-react';
import { MODULE_LABELS, SEVERITY_STYLES } from '@/components/map/mapStyles';
import type { EventEnvelope } from '@/types/event';

interface EventFeedListProps {
  events: EventEnvelope[];
  selectedEventId: string | null;
  isLoading: boolean;
  error: Error | null;
  onSelectEvent: (event: EventEnvelope) => void;
}

export function EventFeedList({
  events,
  selectedEventId,
  isLoading,
  error,
  onSelectEvent,
}: EventFeedListProps) {
  return (
    <section className="flex flex-col overflow-hidden rounded-lg border border-slate-800 bg-slate-900">
      <div className="flex items-center justify-between border-b border-slate-800 px-4 py-3">
        <h2 className="text-sm font-semibold text-white">
          Live Event Feed ({events.length})
        </h2>
      </div>

      <div className="flex-1 space-y-2 overflow-y-auto p-4">
        {isLoading && <p className="text-sm text-slate-400">Loading events...</p>}
        {error && (
          <p className="text-sm text-rose-400">
            Failed to load events: {error.message}
          </p>
        )}
        {!isLoading && !error && events.length === 0 && (
          <p className="text-sm text-slate-400">No events match active layers.</p>
        )}

        {events.map((ev) => {
          const isSelected = ev.event_id === selectedEventId;
          const sevStyle = SEVERITY_STYLES[ev.severity];

          return (
            <button
              key={ev.event_id}
              type="button"
              onClick={() => onSelectEvent(ev)}
              className={`w-full rounded-md border p-3 text-left text-sm transition-colors ${
                isSelected
                  ? 'border-sky-500 bg-sky-950/40'
                  : 'border-slate-800 bg-slate-950/60 hover:border-slate-700'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="truncate font-medium text-sky-300">
                  {ev.event_type}
                </span>
                <span
                  className={`rounded border px-2 py-0.5 text-[10px] font-semibold uppercase ${sevStyle.badgeClass}`}
                >
                  {ev.severity}
                </span>
              </div>

              <div className="mt-1 flex items-center justify-between text-xs text-slate-400">
                <span>
                  {ev.device.bus_id} &middot; {MODULE_LABELS[ev.source.module]}
                </span>
                {ev.location === null && (
                  <span
                    title="GPS unavailable"
                    className="inline-flex items-center gap-1 text-amber-400"
                  >
                    <MapPinOff className="h-3 w-3" />
                    No GPS
                  </span>
                )}
              </div>

              <div className="mt-1 flex items-center justify-between text-xs text-slate-300">
                <span>Confidence: {(ev.confidence * 100).toFixed(0)}%</span>
                <span className="text-[11px] text-slate-500">
                  {new Date(ev.event_time).toLocaleTimeString()}
                </span>
              </div>
            </button>
          );
        })}
      </div>
    </section>
  );
}
