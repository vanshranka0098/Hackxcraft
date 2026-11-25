import { useLiveDevices } from '@/hooks/useLiveEvents';
import { FleetMap } from '@/maps';

export function DevicesPage() {
  const { data: devices = [], isLoading, error } = useLiveDevices();

  return (
    <div className="space-y-6">
      <div className="rounded-lg border border-slate-800 bg-slate-900 p-6">
        <h1 className="text-lg font-semibold text-white">
          Live Fleet &amp; Camera Locations
        </h1>
        <p className="mt-1 text-sm text-slate-400">
          Displays active bus positions, sync queue depth, and camera preview slots
          (`FleetMap`).
        </p>
        <div className="mt-4">
          <FleetMap devices={devices} className="h-[340px] w-full" />
        </div>
      </div>

      <div className="rounded-lg border border-slate-800 bg-slate-900 p-6">
        <h2 className="text-base font-semibold text-white">Fleet &amp; Device Status</h2>

        {isLoading && <p className="mt-4 text-sm text-slate-400">Loading devices...</p>}
        {error && (
          <p className="mt-4 text-sm text-rose-400">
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
                    <span className="rounded bg-emerald-500/15 px-2 py-0.5 text-xs text-emerald-300">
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
      </div>
    </div>
  );
}
