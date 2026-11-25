import { useMemo } from 'react';
import {
  Bar,
  BarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { MODULE_LABELS, SEVERITY_STYLES } from '@/components/map/mapStyles';
import { useFilterStore } from '@/hooks/useFilterStore';
import { useLiveEvents } from '@/hooks/useLiveEvents';
import type { EventEnvelope, ModuleName, Severity } from '@/types/event';

export interface TrafficAnalyticsPanelProps {
  /** Optional externally provided events; auto-fetches via useLiveEvents when omitted. */
  events?: EventEnvelope[];
  className?: string;
}

/**
 * Self-contained analytics widget summarizing events by module and severity.
 * Reads from useFilterStore when using live queries.
 */
export function TrafficAnalyticsPanel({
  events: externalEvents,
  className = '',
}: TrafficAnalyticsPanelProps) {
  const { eventType, severity, busId, minConfidence, fromTime, toTime } =
    useFilterStore();

  const { data } = useLiveEvents({
    filters: {
      event_type: eventType || undefined,
      severity: severity || undefined,
      bus_id: busId || undefined,
      min_confidence: minConfidence || undefined,
      from_time: fromTime || undefined,
      to_time: toTime || undefined,
    },
    liveEnabled: externalEvents === undefined,
  });

  const events = externalEvents ?? data?.items ?? [];

  const moduleData = useMemo(() => {
    const counts: Record<ModuleName, number> = {
      road_defect: 0,
      traffic_safety: 0,
      infrastructure: 0,
      alpr: 0,
    };
    for (const ev of events) {
      counts[ev.source.module] = (counts[ev.source.module] ?? 0) + 1;
    }
    return (Object.keys(counts) as ModuleName[]).map((mod) => ({
      name: MODULE_LABELS[mod],
      count: counts[mod],
    }));
  }, [events]);

  const severityCounts = useMemo(() => {
    const counts: Record<Severity, number> = {
      critical: 0,
      high: 0,
      medium: 0,
      low: 0,
      info: 0,
    };
    for (const ev of events) {
      counts[ev.severity] = (counts[ev.severity] ?? 0) + 1;
    }
    return counts;
  }, [events]);

  return (
    <section
      className={`rounded-lg border border-slate-800 bg-slate-900 p-5 ${className}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-semibold text-white">
          Observation Breakdown ({events.length})
        </h2>
        <div className="flex flex-wrap gap-2">
          {(Object.keys(severityCounts) as Severity[]).map((sev) => (
            <span
              key={sev}
              className={`rounded border px-2 py-0.5 text-[11px] font-medium ${SEVERITY_STYLES[sev].badgeClass}`}
            >
              {SEVERITY_STYLES[sev].label}: {severityCounts[sev]}
            </span>
          ))}
        </div>
      </div>

      <div className="mt-4 h-56 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={moduleData}>
            <XAxis dataKey="name" stroke="#94a3b8" fontSize={12} />
            <YAxis stroke="#94a3b8" fontSize={12} allowDecimals={false} />
            <Tooltip
              contentStyle={{
                backgroundColor: '#0f172a',
                borderColor: '#334155',
                color: '#f8fafc',
                fontSize: '12px',
              }}
            />
            <Bar dataKey="count" fill="#38bdf8" radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </section>
  );
}
