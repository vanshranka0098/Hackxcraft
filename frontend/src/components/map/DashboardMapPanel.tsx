import { useMemo, useState } from 'react';
import { EventMarkersLayer } from '@/components/map/EventMarkersLayer';
import { LiveBusLayer } from '@/components/map/LiveBusLayer';
import { MapLayerControls } from '@/components/map/MapLayerControls';
import { MapLegend } from '@/components/map/MapLegend';
import { MapView } from '@/components/map/MapView';
import {
  MAP_FEATURES,
  MAP_PRESETS,
  type MapPreset,
} from '@/config/mapFeatures';
import { useFilterStore } from '@/hooks/useFilterStore';
import { useLiveDevices, useLiveEvents } from '@/hooks/useLiveEvents';
import type { DeviceSummary, EventEnvelope, ModuleName } from '@/types/event';

export interface DashboardMapPanelProps {
  /** Selects a tailored map configuration for the current dashboard page. */
  preset?: MapPreset;
  /** Optional externally provided events; auto-polls via useLiveEvents when omitted. */
  events?: EventEnvelope[];
  /** Optional externally provided devices; auto-polls via useLiveDevices when omitted. */
  devices?: DeviceSummary[];
  selectedEvent?: EventEnvelope | null;
  onSelectEvent?: (event: EventEnvelope) => void;
  /** Optional callback to open an Event Details modal from map marker popups. */
  onInspectEvent?: (event: EventEnvelope) => void;
  showEvents?: boolean;
  showControls?: boolean;
  showLegend?: boolean;
  initialModules?: Partial<Record<ModuleName, boolean>>;
  initialClustered?: boolean;
  initialShowLiveBuses?: boolean;
  className?: string;
}

/**
 * Reusable, self-contained GIS Map panel designed to embed cleanly into any
 * dashboard page with page-specific presets and overrides.
 */
export function DashboardMapPanel({
  preset = 'operations',
  events: externalEvents,
  devices: externalDevices,
  selectedEvent: controlledSelectedEvent,
  onSelectEvent,
  onInspectEvent,
  showEvents,
  showControls,
  showLegend,
  initialModules,
  initialClustered,
  initialShowLiveBuses,
  className = 'h-full min-h-[400px] w-full',
}: DashboardMapPanelProps) {
  const presetConfig = MAP_PRESETS[preset];
  const { eventType, severity, busId, minConfidence, fromTime, toTime } =
    useFilterStore();

  const [internalSelected, setInternalSelected] = useState<EventEnvelope | null>(null);
  const [visibleModules, setVisibleModules] = useState<Record<ModuleName, boolean>>({
    ...presetConfig.modules,
    ...initialModules,
  });
  const [clustered, setClustered] = useState<boolean>(
    initialClustered ?? (MAP_FEATURES.enableClustering && presetConfig.clustered)
  );
  const [showLiveBuses, setShowLiveBuses] = useState<boolean>(
    initialShowLiveBuses ??
      (MAP_FEATURES.enableLiveCameraLayer && presetConfig.showLiveBuses)
  );
  const [livePolling, setLivePolling] = useState<boolean>(MAP_FEATURES.enableLivePolling);

  const shouldRenderEvents = showEvents ?? presetConfig.showEvents;
  const shouldRenderControls = showControls ?? presetConfig.showControls;
  const shouldRenderLegend =
    showLegend ?? (MAP_FEATURES.enableLegend && presetConfig.showLegend);

  const selectedEvent =
    controlledSelectedEvent !== undefined ? controlledSelectedEvent : internalSelected;

  const handleSelectEvent = (event: EventEnvelope) => {
    if (controlledSelectedEvent === undefined) {
      setInternalSelected(event);
    }
    onSelectEvent?.(event);
  };

  const { data: liveEventsData } = useLiveEvents({
    filters: {
      event_type: eventType || undefined,
      severity: severity || undefined,
      bus_id: busId || undefined,
      min_confidence: minConfidence || undefined,
      from_time: fromTime || undefined,
      to_time: toTime || undefined,
    },
    liveEnabled: livePolling && shouldRenderEvents && externalEvents === undefined,
  });

  const { data: liveDevicesData = [] } = useLiveDevices(
    livePolling &&
      externalDevices === undefined &&
      MAP_FEATURES.enableLiveCameraLayer &&
      showLiveBuses
  );

  const rawEvents = externalEvents ?? liveEventsData?.items ?? [];
  const devices = externalDevices ?? liveDevicesData;

  const filteredEvents = useMemo(() => {
    if (!shouldRenderEvents) return [];
    if (!MAP_FEATURES.enableModuleLayers) return rawEvents;
    return rawEvents.filter((ev) => visibleModules[ev.source.module]);
  }, [rawEvents, visibleModules, shouldRenderEvents]);

  const handleToggleModule = (mod: ModuleName) => {
    setVisibleModules((prev) => ({ ...prev, [mod]: !prev[mod] }));
  };

  return (
    <div
      className={`relative overflow-hidden rounded-lg border border-slate-800 bg-slate-900 ${className}`}
    >
      <MapView selectedEvent={MAP_FEATURES.enableFeedSync ? selectedEvent : null}>
        {shouldRenderEvents && (
          <EventMarkersLayer
            events={filteredEvents}
            selectedEventId={selectedEvent?.event_id ?? null}
            clustered={MAP_FEATURES.enableClustering && clustered}
            onSelectEvent={handleSelectEvent}
            onInspectEvent={onInspectEvent}
          />
        )}
        {MAP_FEATURES.enableLiveCameraLayer && showLiveBuses && (
          <LiveBusLayer devices={devices} />
        )}
      </MapView>

      {shouldRenderControls && (
        <div className="pointer-events-none absolute right-3 top-3 z-[400]">
          <MapLayerControls
            visibleModules={visibleModules}
            onToggleModule={handleToggleModule}
            clustered={clustered}
            onToggleCluster={() => setClustered((v) => !v)}
            showLiveBuses={showLiveBuses}
            onToggleLiveBuses={() => setShowLiveBuses((v) => !v)}
            livePolling={livePolling}
            onToggleLivePolling={() => setLivePolling((v) => !v)}
          />
        </div>
      )}

      {shouldRenderLegend && (
        <div className="pointer-events-none absolute bottom-3 left-3 z-[400]">
          <MapLegend />
        </div>
      )}
    </div>
  );
}
