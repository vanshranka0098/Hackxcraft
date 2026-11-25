import { NavLink, Outlet } from 'react-router-dom';
import { BarChart3, Bus, MapPin } from 'lucide-react';
import { IS_MOCK_MODE } from '@/services/api';

const navItems = [
  { to: '/', label: 'GIS Map & Feed', icon: MapPin },
  { to: '/analytics', label: 'Traffic Analytics', icon: BarChart3 },
  { to: '/devices', label: 'Fleet Status', icon: Bus },
];

export function DashboardLayout() {
  return (
    <div className="flex min-h-screen flex-col bg-slate-950 text-slate-100">
      <header className="flex items-center justify-between border-b border-slate-800 bg-slate-900/90 px-6 py-3">
        <div className="flex items-center gap-3">
          <span className="text-lg font-semibold tracking-tight text-white">
            MargDarshak
          </span>
          <span className="rounded bg-slate-800 px-2 py-0.5 text-xs text-slate-300">
            Urban Intelligence
          </span>
          {IS_MOCK_MODE && (
            <span
              title="Backend API not connected; displaying flagged mock fixtures"
              className="rounded border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-xs font-medium text-amber-300"
            >
              MOCK DATA MODE
            </span>
          )}
        </div>

        <nav className="flex items-center gap-2">
          {navItems.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `flex items-center gap-2 rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-sky-600 text-white'
                    : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                }`
              }
            >
              <Icon className="h-4 w-4" />
              {label}
            </NavLink>
          ))}
        </nav>
      </header>

      <main className="flex-1 p-6">
        <Outlet />
      </main>
    </div>
  );
}
