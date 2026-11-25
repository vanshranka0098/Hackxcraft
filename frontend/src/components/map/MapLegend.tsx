import { SEVERITY_STYLES } from '@/components/map/mapStyles';
import type { Severity } from '@/types/event';

const SEVERITIES: Severity[] = ['critical', 'high', 'medium', 'low', 'info'];

export function MapLegend() {
  return (
    <div className="pointer-events-auto flex flex-wrap items-center gap-3 rounded-lg border border-slate-700/80 bg-slate-900/90 px-3 py-2 text-[11px] text-slate-200 shadow-lg backdrop-blur">
      {SEVERITIES.map((sev) => (
        <span key={sev} className="flex items-center gap-1.5">
          <span
            className="inline-block h-2.5 w-2.5 rounded-full"
            style={{ backgroundColor: SEVERITY_STYLES[sev].fillColor }}
          />
          {SEVERITY_STYLES[sev].label}
        </span>
      ))}
    </div>
  );
}
