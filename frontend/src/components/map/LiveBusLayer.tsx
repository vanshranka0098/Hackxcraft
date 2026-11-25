import L from 'leaflet';
import { Marker, Popup } from 'react-leaflet';
import type { DeviceSummary } from '@/types/event';

interface LiveBusLayerProps {
  devices: DeviceSummary[];
}

function createBusIcon(status: DeviceSummary['status']) {
  const bg =
    status === 'active'
      ? 'bg-emerald-500'
      : status === 'degraded'
        ? 'bg-amber-500'
        : 'bg-slate-500';

  return L.divIcon({
    html: `<div class="flex h-6 items-center justify-center rounded-md border border-white ${bg} px-1.5 text-[10px] font-bold text-white shadow">BUS</div>`,
    className: '',
    iconSize: [34, 24],
    iconAnchor: [17, 12],
  });
}

/**
 * Optional map layer showing active buses & camera connection status.
 * Can be disabled via MAP_FEATURES.enableLiveCameraLayer or removed independently.
 */
export function LiveBusLayer({ devices }: LiveBusLayerProps) {
  const locatedDevices = devices.filter((d) => d.location != null);

  return (
    <>
      {locatedDevices.map((device) => (
        <Marker
          key={device.device_id}
          position={[device.location!.latitude, device.location!.longitude]}
          icon={createBusIcon(device.status)}
        >
          <Popup>
            <div className="min-w-[200px] space-y-1.5 text-xs text-slate-900">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold">{device.bus_id}</span>
                <span className="rounded bg-slate-200 px-1.5 py-0.5 text-[10px] font-semibold uppercase">
                  {device.status}
                </span>
              </div>
              <p className="text-slate-600">Device: {device.device_id}</p>
              <p className="text-slate-600">
                Queue: {device.pending_queue_count ?? 0} pending
              </p>
              <p className="text-[11px] text-slate-500">
                Last seen: {new Date(device.last_seen).toLocaleString()}
              </p>
              <div className="rounded border border-slate-200 bg-slate-50 p-2">
                <p className="font-medium text-slate-700">Camera Preview</p>
                {device.camera_preview_url ? (
                  <img
                    src={device.camera_preview_url}
                    alt={`Live camera for ${device.bus_id}`}
                    className="mt-1 h-24 w-full rounded object-cover"
                  />
                ) : (
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    No live stream connected (connect backend camera URL to preview).
                  </p>
                )}
              </div>
            </div>
          </Popup>
        </Marker>
      ))}
    </>
  );
}
