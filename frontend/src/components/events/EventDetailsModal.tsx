import { MapPin, ShieldAlert, X } from 'lucide-react';
import { MODULE_LABELS, SEVERITY_STYLES } from '@/components/map/mapStyles';
import type { EventEnvelope } from '@/types/event';

export interface EventDetailsModalProps {
  event: EventEnvelope | null;
  onClose: () => void;
}

/**
 * Self-contained modal for inspecting an EventEnvelope (telemetry, detections,
 * bounding boxes, privacy flags, and evidence references).
 * Plugs directly into `onInspectEvent` on OperationsMap / DashboardMapPanel.
 */
export function EventDetailsModal({ event, onClose }: EventDetailsModalProps) {
  if (!event) return null;

  const sevStyle = SEVERITY_STYLES[event.severity];

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Event Details"
      className="fixed inset-0 z-[1000] flex items-center justify-center bg-slate-950/75 p-4 backdrop-blur-sm"
    >
      <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-xl border border-slate-700 bg-slate-900 p-6 text-sm text-slate-200 shadow-2xl">
        <div className="flex items-start justify-between gap-4 border-b border-slate-800 pb-4">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-semibold text-white">
                {event.event_type}
              </h2>
              <span
                className={`rounded border px-2 py-0.5 text-[10px] font-semibold uppercase ${sevStyle.badgeClass}`}
              >
                {event.severity}
              </span>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              ID: <span className="font-mono text-slate-300">{event.event_id}</span>
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
            <h3 className="text-xs font-semibold uppercase text-slate-400">
              Device &amp; Model Provenance
            </h3>
            <dl className="mt-2 space-y-1 text-xs">
              <div className="flex justify-between">
                <dt className="text-slate-400">Bus / Device</dt>
                <dd className="text-slate-100">
                  {event.device.bus_id} ({event.device.device_id})
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-400">Camera</dt>
                <dd className="text-slate-100">{event.source.camera_id}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-400">Module</dt>
                <dd className="text-slate-100">{MODULE_LABELS[event.source.module]}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-400">Model</dt>
                <dd className="text-slate-100">
                  {event.source.model_name} v{event.source.model_version}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-400">Confidence</dt>
                <dd className="text-slate-100">
                  {(event.confidence * 100).toFixed(1)}%
                </dd>
              </div>
            </dl>
          </div>

          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase text-slate-400">
              <MapPin className="h-3.5 w-3.5" />
              Location &amp; Telemetry
            </h3>
            {event.location ? (
              <dl className="mt-2 space-y-1 text-xs">
                <div className="flex justify-between">
                  <dt className="text-slate-400">Coordinates</dt>
                  <dd className="font-mono text-slate-100">
                    {event.location.latitude.toFixed(5)},{' '}
                    {event.location.longitude.toFixed(5)}
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-slate-400">Accuracy</dt>
                  <dd className="text-slate-100">
                    {event.location.accuracy_m != null
                      ? `${event.location.accuracy_m} m`
                      : '—'}
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-slate-400">Speed</dt>
                  <dd className="text-slate-100">
                    {event.location.speed_kmh != null
                      ? `${event.location.speed_kmh} km/h`
                      : '—'}
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-slate-400">Heading</dt>
                  <dd className="text-slate-100">
                    {event.location.heading_deg != null
                      ? `${event.location.heading_deg}°`
                      : '—'}
                  </dd>
                </div>
              </dl>
            ) : (
              <p className="mt-2 text-xs text-amber-300">
                GPS fix unavailable for this observation (`location: null`).
              </p>
            )}
          </div>
        </div>

        <div className="mt-4 rounded-lg border border-slate-800 bg-slate-950/60 p-3">
          <h3 className="text-xs font-semibold uppercase text-slate-400">
            Detections ({event.detections.length})
          </h3>
          {event.detections.length === 0 ? (
            <p className="mt-2 text-xs text-slate-400">
              No individual bounding-box detections attached.
            </p>
          ) : (
            <div className="mt-2 space-y-2">
              {event.detections.map((det) => (
                <div
                  key={det.detection_id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800 bg-slate-900 px-3 py-2 text-xs"
                >
                  <div>
                    <span className="font-medium text-sky-300">{det.class_name}</span>
                    {det.track_id && (
                      <span className="ml-2 text-slate-500">({det.track_id})</span>
                    )}
                  </div>
                  <div className="text-slate-300">
                    {(det.confidence * 100).toFixed(0)}%
                    {det.bbox && (
                      <span className="ml-2 font-mono text-[11px] text-slate-400">
                        [{det.bbox.x.toFixed(2)}, {det.bbox.y.toFixed(2)},{' '}
                        {det.bbox.width.toFixed(2)}×{det.bbox.height.toFixed(2)}]
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs">
          <div className="flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 text-slate-400" />
            <span className="text-slate-300">
              Plate: {event.privacy.contains_license_plate ? 'Yes' : 'No'} &middot;
              Personal Data: {event.privacy.contains_personal_data ? 'Yes' : 'No'}
            </span>
          </div>
          <span className="text-slate-400">
            Evidence:{' '}
            {event.evidence.available
              ? event.evidence.image_ref ?? event.evidence.clip_ref ?? 'Available'
              : 'Metadata only'}
          </span>
        </div>
      </div>
    </div>
  );
}
