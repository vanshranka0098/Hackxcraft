import { useEffect, type ReactNode } from 'react';
import { MapContainer, TileLayer, useMap } from 'react-leaflet';
import { DEFAULT_MAP_CENTER, DEFAULT_MAP_ZOOM } from '@/config/mapFeatures';
import type { EventEnvelope } from '@/types/event';

interface MapSelectionControllerProps {
  selectedEvent: EventEnvelope | null;
}

/**
 * Flies to the selected event without resetting the user's pan/zoom
 * when live polling updates the events list.
 */
function MapSelectionController({ selectedEvent }: MapSelectionControllerProps) {
  const map = useMap();

  useEffect(() => {
    if (!selectedEvent?.location) return;
    map.flyTo(
      [selectedEvent.location.latitude, selectedEvent.location.longitude],
      Math.max(map.getZoom(), 15),
      { duration: 0.6 }
    );
  }, [map, selectedEvent]);

  return null;
}

interface MapViewProps {
  selectedEvent?: EventEnvelope | null;
  children?: ReactNode;
}

export function MapView({ selectedEvent = null, children }: MapViewProps) {
  return (
    <MapContainer
      center={DEFAULT_MAP_CENTER}
      zoom={DEFAULT_MAP_ZOOM}
      className="h-full w-full"
    >
      <TileLayer
        attribution="&copy; OpenStreetMap contributors"
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <MapSelectionController selectedEvent={selectedEvent} />
      {children}
    </MapContainer>
  );
}
