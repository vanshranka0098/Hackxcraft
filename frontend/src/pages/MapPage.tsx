import { useQuery } from '@tanstack/react-query';
import { MapContainer, Marker, Popup, TileLayer } from 'react-leaflet';
import { fetchEvents } from '@/services/api';
import { useFilterStore } from '@/hooks/useFilterStore';

const DEFAULT_CENTER: [number, number] = [21.1702, 72.8311];

export function MapPage() {
  const { eventType, severity, busId, minConfidence } = useFilterStore();

  const { data, isLoading, error } = useQuery({
    queryKey: ['events', { eventType, severity, busId, minConfidence }],
    queryFn: () =>
      fetchEvents({
        event_type: eventType || undefined,
        severity: severity || undefined,
        bus_id: busId || undefined,
        min_confidence: minConfidence || undefined,
      }),
  });

  const events = data?.items ?? [];

  return (
    <div className="grid h-[calc(100vh-8rem)] grid-cols-1 gap-4 lg:grid-cols-3">
      <section className="overflow-hidden rounded-lg border border-slate-800 bg-slate-900 lg:col-span-2">
        <MapContainer center={DEFAULT_CENTER} zoom={12} className="h-full w-full">
          <TileLayer
            attribution="&copy; OpenStreetMap contributors"
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          />
          {events
            .filter((ev) => ev.location !== null)
            .map((ev) => (
              <Marker
                key={ev.event_id}
                position={[ev.location!.latitude, ev.location!.longitude]}
              >
                <Popup>
                  <div className="text-xs text-slate-900">
                    <p className="font-semibold">{ev.event_type}</p>
                    <p>Bus: {ev.device.bus_id}</p>
                    <p>Severity: {ev.severity}</p>
                    <p>Confidence: {(ev.confidence * 100).toFixed(0)}%</p>
                  </div>
                </Popup>
              </Marker>
            ))}
        </MapContainer>
      </section>

      <section className="flex flex-col overflow-hidden rounded-lg border border-slate-800 bg-slate-900">
        <div className="border-b border-slate-800 px-4 py-3">
          <h2 className="text-sm font-semibold text-white">
            Live Event Feed ({events.length})
          </h2>
        </div>

        <div className="flex-1 space-y-2 overflow-y-auto p-4">
          {isLoading && <p className="text-sm text-slate-400">Loading events...</p>}
          {error && (
            <p className="text-sm text-rose-400">
              Failed to load events: {(error as Error).message}
            </p>
          )}
          {events.map((ev) => (
            <article
              key={ev.event_id}
              className="rounded-md border border-slate-800 bg-slate-950/60 p-3 text-sm"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-sky-300">{ev.event_type}</span>
                <span className="rounded bg-slate-800 px-2 py-0.5 text-xs uppercase text-slate-200">
                  {ev.severity}
                </span>
              </div>
              <p className="mt-1 text-xs text-slate-400">
                {ev.device.bus_id} &middot; {new Date(ev.event_time).toLocaleString()}
              </p>
              <p className="mt-1 text-xs text-slate-300">
                Confidence: {(ev.confidence * 100).toFixed(0)}%
              </p>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}
