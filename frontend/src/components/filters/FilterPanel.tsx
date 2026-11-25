import { Filter, RotateCcw } from 'lucide-react';
import { useFilterStore } from '@/hooks/useFilterStore';
import type { EventType, Severity } from '@/types/event';

const EVENT_TYPE_OPTIONS: { value: EventType; label: string }[] = [
  { value: 'road.pothole.detected', label: 'Road: Pothole' },
  { value: 'road.surface_damage.detected', label: 'Road: Surface Damage' },
  { value: 'road.zebra_crossing.faded', label: 'Road: Faded Zebra Crossing' },
  { value: 'road.zebra_crossing.possible_missing', label: 'Road: Possible Missing Crossing' },
  { value: 'road.waterlogging.detected', label: 'Road: Waterlogging' },
  { value: 'infrastructure.signboard.damaged', label: 'Infra: Damaged Signboard' },
  { value: 'infrastructure.signboard.possible_missing', label: 'Infra: Missing Signboard' },
  { value: 'infrastructure.divider.damaged', label: 'Infra: Damaged Divider' },
  { value: 'infrastructure.divider.possible_missing', label: 'Infra: Missing Divider' },
  { value: 'traffic.vehicle_count.summary', label: 'Traffic: Vehicle Count' },
  { value: 'traffic.congestion.possible', label: 'Traffic: Possible Congestion' },
  { value: 'safety.pedestrian_crossing_risk', label: 'Safety: Pedestrian Risk' },
  { value: 'incident.candidate', label: 'Incident: Candidate' },
  { value: 'vehicle.plate.read', label: 'ALPR: Plate Read' },
];

const SEVERITY_OPTIONS: { value: Severity; label: string }[] = [
  { value: 'critical', label: 'Critical' },
  { value: 'high', label: 'High' },
  { value: 'medium', label: 'Medium' },
  { value: 'low', label: 'Low' },
  { value: 'info', label: 'Info' },
];

function toDatetimeLocalValue(iso: string): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(
    d.getHours()
  )}:${pad(d.getMinutes())}`;
}

function toIsoOrEmpty(localValue: string): string {
  if (!localValue) return '';
  const d = new Date(localValue);
  return Number.isNaN(d.getTime()) ? '' : d.toISOString();
}

export interface FilterPanelProps {
  className?: string;
}

/**
 * Modular, self-contained Filter Panel connected to useFilterStore.
 * Drop into any dashboard page to filter maps and feeds automatically.
 */
export function FilterPanel({ className = '' }: FilterPanelProps) {
  const {
    eventType,
    severity,
    busId,
    minConfidence,
    fromTime,
    toTime,
    setEventType,
    setSeverity,
    setBusId,
    setMinConfidence,
    setFromTime,
    setToTime,
    resetFilters,
  } = useFilterStore();

  const activeCount = [
    eventType !== '',
    severity !== '',
    busId.trim() !== '',
    minConfidence > 0,
    fromTime !== '',
    toTime !== '',
  ].filter(Boolean).length;

  return (
    <section
      className={`rounded-lg border border-slate-800 bg-slate-900 p-4 text-xs text-slate-200 ${className}`}
    >
      <div className="mb-3 flex items-center justify-between">
        <div className="flex items-center gap-2 font-semibold text-white">
          <Filter className="h-4 w-4 text-sky-400" />
          <span>Event Filters</span>
          {activeCount > 0 && (
            <span className="rounded-full bg-sky-500/20 px-2 py-0.5 text-[10px] font-semibold text-sky-300">
              {activeCount} active
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={resetFilters}
          disabled={activeCount === 0}
          className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-medium text-slate-200 transition-colors hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <RotateCcw className="h-3 w-3" />
          Reset
        </button>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-6">
        <label className="flex flex-col gap-1">
          <span className="text-slate-400">Event Type</span>
          <select
            value={eventType}
            onChange={(e) => setEventType(e.target.value as EventType | '')}
            className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100 focus:border-sky-500 focus:outline-none"
          >
            <option value="">All types</option>
            {EVENT_TYPE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col gap-1">
          <span className="text-slate-400">Severity</span>
          <select
            value={severity}
            onChange={(e) => setSeverity(e.target.value as Severity | '')}
            className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100 focus:border-sky-500 focus:outline-none"
          >
            <option value="">All severities</option>
            {SEVERITY_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col gap-1">
          <span className="text-slate-400">Bus ID</span>
          <input
            type="text"
            value={busId}
            onChange={(e) => setBusId(e.target.value)}
            placeholder="e.g. BUS-102"
            className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
          />
        </label>

        <label className="flex flex-col gap-1">
          <span className="text-slate-400">
            Min Confidence ({Math.round(minConfidence * 100)}%)
          </span>
          <input
            type="range"
            min={0}
            max={100}
            step={5}
            value={Math.round(minConfidence * 100)}
            onChange={(e) => setMinConfidence(Number(e.target.value) / 100)}
            className="mt-1.5 accent-sky-500"
          />
        </label>

        <label className="flex flex-col gap-1">
          <span className="text-slate-400">From Time</span>
          <input
            type="datetime-local"
            value={toDatetimeLocalValue(fromTime)}
            onChange={(e) => setFromTime(toIsoOrEmpty(e.target.value))}
            className="rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-slate-100 focus:border-sky-500 focus:outline-none"
          />
        </label>

        <label className="flex flex-col gap-1">
          <span className="text-slate-400">To Time</span>
          <input
            type="datetime-local"
            value={toDatetimeLocalValue(toTime)}
            onChange={(e) => setToTime(toIsoOrEmpty(e.target.value))}
            className="rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-slate-100 focus:border-sky-500 focus:outline-none"
          />
        </label>
      </div>
    </section>
  );
}
