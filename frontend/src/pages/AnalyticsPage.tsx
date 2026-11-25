import { AnalyticsMap } from '@/maps';

export function AnalyticsPage() {
  return (
    <div className="space-y-6">
      <div className="rounded-lg border border-slate-800 bg-slate-900 p-6">
        <h1 className="text-lg font-semibold text-white">
          Traffic &amp; Road Condition Analytics
        </h1>
        <p className="mt-1 text-sm text-slate-400">
          Focused on Traffic &amp; Safety and Road Defect hotspots (`AnalyticsMap`).
        </p>

        <div className="mt-4">
          <AnalyticsMap className="h-[380px] w-full" />
        </div>
      </div>
    </div>
  );
}
