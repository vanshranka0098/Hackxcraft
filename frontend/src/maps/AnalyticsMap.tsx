import { DashboardMapPanel, type DashboardMapPanelProps } from '@/components/map';

export type AnalyticsMapProps = Omit<DashboardMapPanelProps, 'preset'>;

/**
 * Analytics & hotspot map:
 * focused on Road Defects and Traffic & Safety with marker clustering enabled.
 */
export function AnalyticsMap(props: AnalyticsMapProps) {
  return <DashboardMapPanel preset="analytics" {...props} />;
}
