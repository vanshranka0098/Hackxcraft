import type { ModuleName, Severity } from '@/types/event';

export const SEVERITY_STYLES: Record<
  Severity,
  { color: string; fillColor: string; label: string; badgeClass: string }
> = {
  critical: {
    color: '#fecaca',
    fillColor: '#ef4444',
    label: 'Critical',
    badgeClass: 'bg-red-500/20 text-red-300 border-red-500/40',
  },
  high: {
    color: '#fed7aa',
    fillColor: '#f97316',
    label: 'High',
    badgeClass: 'bg-orange-500/20 text-orange-300 border-orange-500/40',
  },
  medium: {
    color: '#fde68a',
    fillColor: '#eab308',
    label: 'Medium',
    badgeClass: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
  },
  low: {
    color: '#bfdbfe',
    fillColor: '#3b82f6',
    label: 'Low',
    badgeClass: 'bg-blue-500/20 text-blue-300 border-blue-500/40',
  },
  info: {
    color: '#cbd5e1',
    fillColor: '#64748b',
    label: 'Info',
    badgeClass: 'bg-slate-500/20 text-slate-300 border-slate-500/40',
  },
};

export const MODULE_LABELS: Record<ModuleName, string> = {
  road_defect: 'Road Defects',
  traffic_safety: 'Traffic & Safety',
  infrastructure: 'Infrastructure',
  alpr: 'ALPR / OCR',
};
