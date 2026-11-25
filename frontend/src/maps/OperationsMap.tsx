import { DashboardMapPanel, type DashboardMapPanelProps } from '@/components/map';

export type OperationsMapProps = Omit<DashboardMapPanelProps, 'preset'>;

/**
 * Full operational GIS map for the main Map & Live Feed page:
 * all 4 AI modules, clustering, live buses/cameras, controls, and legend.
 */
export function OperationsMap(props: OperationsMapProps) {
  return <DashboardMapPanel preset="operations" {...props} />;
}
