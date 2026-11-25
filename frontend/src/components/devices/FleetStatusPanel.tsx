import { useLiveDevices } from '@/hooks/useLiveEvents';
import type { DeviceSummary } from '@/types/event';

export interface FleetStatusPanelProps {
  /** Optional externally provided devices; auto-polls via useLiveDevices when omitted. */
  devices?: DeviceSummary[];
  className?: string;
}

const STATUS_BADGE: Record<DeviceSummary['status'], string> = {
  active: 'bg-emerald-500/15 text-emerald-300',
  degraded: 'bg-amber-500/15 text-amber-300',
  offline: 'bg-rose-500/15 text-rose-300',
};

/**
 * Self-contained Fleet & Device Health table ready to embed in any dashboard page.
 */
export function FleetStatusPanel({
  devices: externalDevices,
  className = '',
}: FleetStatusPanelProps) {
  const { data: liveDevices = [], isLoading, error } = useLiveDevices(
    externalDevices === undefined
  );
  const devices = externalDevices ?? liveDevices;

  return (
    <section
      className={`rounded-lg border border-slate-800 bg-slate-900 p-5 ${className}`}
    >
      <h2 className="text-base font-semibold text-white">
        Fleet &amp; Device Status ({devices.length})
      </h2>

      {externalDevices === undefined && isLoading && (
        <p className="mt-3 text-sm text-slate-400">Loading devices...</p>
      )}
      {externalDevices === undefined && error && (
        <p className="mt-3 text-sm text-rose-400">
          Failed to load devices: {(error as Error).message}
        </p>
      )}

      <div className="mt-4 overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-800 text-xs uppercase text-slate-400">
            <tr>
              <th className="py-2 pr-4">Bus ID</th>
              <th className="py-2 pr-4">Device ID</th>
              <th className="py-2 pr-4">Status</th>
              <th className="py-2 pr-4">Last Seen</th>
              <th className="py-2">Pending Queue</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800">
            {devices.map((device) => (
              <tr key={device.device_id}>
                <td className="py-2 pr-4 font-medium text-white">{device.bus_id}</td>
                <td className="py-2 pr-4 text-slate-300">{device.device_id}</td>
                <td className="py-2 pr-4">
                  <span
                    className={`rounded px-2 py-0.5 text-xs uppercase ${STATUS_BADGE[device.status]}`}
                  >
                    {device.status}
                  </span>
                </td>
                <td className="py-2 pr-4 text-slate-400">
                  {new Date(device.last_seen).toLocaleString()}
                </td>
                <td className="py-2 text-slate-300">
                  {device.pending_queue_count ?? 0}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
