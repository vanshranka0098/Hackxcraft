import { useMemo, useState } from 'react';
import L from 'leaflet';
import { CircleMarker, Marker, Popup, useMap, useMapEvents } from 'react-leaflet';
import type { EventEnvelope } from '@/types/event';
import { MODULE_LABELS, SEVERITY_STYLES } from '@/components/map/mapStyles';

interface EventMarkersLayerProps {
  events: EventEnvelope[];
  selectedEventId: string | null;
  clustered?: boolean;
  onSelectEvent?: (event: EventEnvelope) => void;
  onInspectEvent?: (event: EventEnvelope) => void;
}

interface EventCluster {
  id: string;
  latitude: number;
  longitude: number;
  events: EventEnvelope[];
}

function clusterEventsByZoom(events: EventEnvelope[], zoom: number): EventCluster[] {
  const geoEvents = events.filter((ev) => ev.location !== null);
  // Grid size shrinks exponentially as zoom increases
  const gridDeg = 0.08 / Math.pow(2, Math.max(0, zoom - 10));
  const buckets = new Map<string, EventEnvelope[]>();

  for (const ev of geoEvents) {
    const lat = ev.location!.latitude;
    const lng = ev.location!.longitude;
    const key = `${Math.floor(lat / gridDeg)}:${Math.floor(lng / gridDeg)}`;
    const list = buckets.get(key) ?? [];
    list.push(ev);
    buckets.set(key, list);
  }

  const clusters: EventCluster[] = [];
  for (const [key, group] of buckets.entries()) {
    const avgLat =
      group.reduce((sum, item) => sum + item.location!.latitude, 0) / group.length;
    const avgLng =
      group.reduce((sum, item) => sum + item.location!.longitude, 0) / group.length;
    clusters.push({ id: key, latitude: avgLat, longitude: avgLng, events: group });
  }
  return clusters;
}

function createClusterIcon(count: number) {
  return L.divIcon({
    html: `<div class="flex h-8 w-8 items-center justify-center rounded-full border-2 border-white bg-sky-600 text-xs font-bold text-white shadow-md">${count}</div>`,
    className: '',
    iconSize: [32, 32],
    iconAnchor: [16, 16],
  });
}

function SingleEventMarker({
  event,
  isSelected,
  onSelectEvent,
  onInspectEvent,
}: {
  event: EventEnvelope;
  isSelected: boolean;
  onSelectEvent?: (event: EventEnvelope) => void;
  onInspectEvent?: (event: EventEnvelope) => void;
}) {
  const style = SEVERITY_STYLES[event.severity];
  const loc = event.location!;

  return (
    <CircleMarker
      center={[loc.latitude, loc.longitude]}
      radius={isSelected ? 11 : 8}
      pathOptions={{
        color: isSelected ? '#ffffff' : style.color,
        fillColor: style.fillColor,
        fillOpacity: 0.9,
        weight: isSelected ? 3 : 2,
      }}
      eventHandlers={{
        click: () => onSelectEvent?.(event),
      }}
    >
      <Popup>
        <div className="min-w-[190px] space-y-1 text-xs text-slate-900">
          <div className="flex items-center justify-between gap-2">
            <span className="font-semibold">{event.event_type}</span>
            <span className="rounded bg-slate-200 px-1.5 py-0.5 text-[10px] font-semibold uppercase">
              {event.severity}
            </span>
          </div>
          <p className="text-slate-600">
            Module: {MODULE_LABELS[event.source.module]}
          </p>
          <p>Bus: {event.device.bus_id}</p>
          <p>Confidence: {(event.confidence * 100).toFixed(0)}%</p>
          <p className="text-[11px] text-slate-500">
            {new Date(event.event_time).toLocaleString()}
          </p>
          {event.evidence.available && event.evidence.image_ref && (
            <p className="pt-1 text-[11px] font-medium text-sky-700">
              Evidence attached ({event.evidence.image_ref})
            </p>
          )}
          {onInspectEvent && (
            <button
              type="button"
              onClick={() => onInspectEvent(event)}
              className="mt-1.5 w-full rounded bg-sky-600 px-2 py-1 text-[11px] font-medium text-white hover:bg-sky-700"
            >
              View Details
            </button>
          )}
        </div>
      </Popup>
    </CircleMarker>
  );
}

export function EventMarkersLayer({
  events,
  selectedEventId,
  clustered = true,
  onSelectEvent,
  onInspectEvent,
}: EventMarkersLayerProps) {
  const map = useMap();
  const [zoom, setZoom] = useState(() => map.getZoom());

  useMapEvents({
    zoomend: () => setZoom(map.getZoom()),
  });

  const clusters = useMemo(() => {
    if (!clustered || zoom >= 16) {
      return events
        .filter((ev) => ev.location !== null)
        .map((ev) => ({
          id: ev.event_id,
          latitude: ev.location!.latitude,
          longitude: ev.location!.longitude,
          events: [ev],
        }));
    }
    return clusterEventsByZoom(events, zoom);
  }, [events, clustered, zoom]);

  return (
    <>
      {clusters.map((cluster) => {
        if (cluster.events.length === 1) {
          const single = cluster.events[0];
          return (
            <SingleEventMarker
              key={single.event_id}
              event={single}
              isSelected={single.event_id === selectedEventId}
              onSelectEvent={onSelectEvent}
              onInspectEvent={onInspectEvent}
            />
          );
        }

        return (
          <Marker
            key={cluster.id}
            position={[cluster.latitude, cluster.longitude]}
            icon={createClusterIcon(cluster.events.length)}
            eventHandlers={{
              click: () => {
                map.flyTo([cluster.latitude, cluster.longitude], Math.min(zoom + 2, 17), {
                  duration: 0.4,
                });
              },
            }}
          >
            <Popup>
              <div className="space-y-1 text-xs text-slate-900">
                <p className="font-semibold">
                  {cluster.events.length} nearby events
                </p>
                <p className="text-slate-600">Click cluster to zoom in</p>
              </div>
            </Popup>
          </Marker>
        );
      })}
    </>
  );
}
