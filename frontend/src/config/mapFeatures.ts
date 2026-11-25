import type { ModuleName } from '@/types/event';

/**
 * Toggleable feature flags for the GIS Map module.
 * Set any flag to false (or remove its component) without affecting other map features.
 */
export const MAP_FEATURES = {
  enableClustering: true,
  enableModuleLayers: true,
  enableLiveCameraLayer: true,
  enableLivePolling: true,
  enableLegend: true,
  enableFeedSync: true,
} as const;

export type MapPreset = 'operations' | 'analytics' | 'fleet';

export interface MapPresetConfig {
  showEvents: boolean;
  showLiveBuses: boolean;
  clustered: boolean;
  showControls: boolean;
  showLegend: boolean;
  modules: Record<ModuleName, boolean>;
}

/**
 * Per-page map presets so each dashboard page displays only what it requires.
 */
export const MAP_PRESETS: Record<MapPreset, MapPresetConfig> = {
  operations: {
    showEvents: true,
    showLiveBuses: true,
    clustered: true,
    showControls: true,
    showLegend: true,
    modules: {
      road_defect: true,
      traffic_safety: true,
      infrastructure: true,
      alpr: true,
    },
  },
  analytics: {
    showEvents: true,
    showLiveBuses: false,
    clustered: true,
    showControls: true,
    showLegend: true,
    modules: {
      road_defect: true,
      traffic_safety: true,
      infrastructure: false,
      alpr: false,
    },
  },
  fleet: {
    showEvents: false,
    showLiveBuses: true,
    clustered: false,
    showControls: false,
    showLegend: false,
    modules: {
      road_defect: false,
      traffic_safety: false,
      infrastructure: false,
      alpr: false,
    },
  },
};

export const DEFAULT_POLL_INTERVAL_MS = 10_000;
export const DEFAULT_MAP_CENTER: [number, number] = [21.1702, 72.8311];
export const DEFAULT_MAP_ZOOM = 13;
