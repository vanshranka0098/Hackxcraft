import { Layers, Pause, Play, Radio } from 'lucide-react';
import { MAP_FEATURES } from '@/config/mapFeatures';
import { MODULE_LABELS } from '@/components/map/mapStyles';
import type { ModuleName } from '@/types/event';

interface MapLayerControlsProps {
  visibleModules: Record<ModuleName, boolean>;
  onToggleModule: (module: ModuleName) => void;
  clustered: boolean;
  onToggleCluster: () => void;
  showLiveBuses: boolean;
  onToggleLiveBuses: () => void;
  livePolling: boolean;
  onToggleLivePolling: () => void;
}

/**
 * Optional floating map controls. Each control respects MAP_FEATURES flags
 * and can be removed independently without affecting MapView.
 */
export function MapLayerControls({
  visibleModules,
  onToggleModule,
  clustered,
  onToggleCluster,
  showLiveBuses,
  onToggleLiveBuses,
  livePolling,
  onToggleLivePolling,
}: MapLayerControlsProps) {
  return (
    <div className="pointer-events-auto flex flex-col gap-2 rounded-lg border border-slate-700/80 bg-slate-900/90 p-3 text-xs text-slate-100 shadow-lg backdrop-blur">
      {MAP_FEATURES.enableLivePolling && (
        <button
          type="button"
          onClick={onToggleLivePolling}
          className={`flex items-center justify-between gap-2 rounded px-2.5 py-1.5 font-medium transition-colors ${
            livePolling
              ? 'bg-emerald-500/20 text-emerald-300'
              : 'bg-slate-800 text-slate-300'
          }`}
        >
          <span className="flex items-center gap-1.5">
            <Radio className="h-3.5 w-3.5" />
            {livePolling ? 'Live Sync ON' : 'Live Sync Paused'}
          </span>
          {livePolling ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3" />}
        </button>
      )}

      {MAP_FEATURES.enableModuleLayers && (
        <div className="space-y-1 border-t border-slate-800 pt-2">
          <div className="flex items-center gap-1.5 font-semibold text-slate-300">
            <Layers className="h-3.5 w-3.5" />
            <span>Layers</span>
          </div>
          {(Object.keys(MODULE_LABELS) as ModuleName[]).map((mod) => (
            <label
              key={mod}
              className="flex cursor-pointer items-center gap-2 text-slate-200"
            >
              <input
                type="checkbox"
                checked={visibleModules[mod]}
                onChange={() => onToggleModule(mod)}
                className="rounded border-slate-600 bg-slate-800 text-sky-500"
              />
              <span>{MODULE_LABELS[mod]}</span>
            </label>
          ))}
        </div>
      )}

      {(MAP_FEATURES.enableClustering || MAP_FEATURES.enableLiveCameraLayer) && (
        <div className="space-y-1 border-t border-slate-800 pt-2">
          {MAP_FEATURES.enableClustering && (
            <label className="flex cursor-pointer items-center gap-2 text-slate-200">
              <input
                type="checkbox"
                checked={clustered}
                onChange={onToggleCluster}
                className="rounded border-slate-600 bg-slate-800 text-sky-500"
              />
              <span>Cluster Markers</span>
            </label>
          )}
          {MAP_FEATURES.enableLiveCameraLayer && (
            <label className="flex cursor-pointer items-center gap-2 text-slate-200">
              <input
                type="checkbox"
                checked={showLiveBuses}
                onChange={onToggleLiveBuses}
                className="rounded border-slate-600 bg-slate-800 text-sky-500"
              />
              <span>Live Buses / Cameras</span>
            </label>
          )}
        </div>
      )}
    </div>
  );
}
