import { DashboardMapPanel, type DashboardMapPanelProps } from '@/components/map';

export type FleetMapProps = Omit<DashboardMapPanelProps, 'preset'>;

/**
 * Fleet & Live Camera map:
 * shows active bus positions, sync queue depth, and camera preview slots without event clutter.
 */
export function FleetMap(props: FleetMapProps) {
  return <DashboardMapPanel preset="fleet" {...props} />;
}
