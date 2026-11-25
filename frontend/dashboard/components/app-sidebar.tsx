import Link from 'next/link'
import {
  Bus,
  CarFront,
  FileChartColumn,
  FileClock,
  LayoutDashboard,
  Road,
} from 'lucide-react'

const navigation = [
  { label: 'Dashboard', icon: LayoutDashboard, href: '/' },
  { label: 'Road Conditions', icon: Road, href: '/road-conditions' },
  { label: 'Traffic & Congestion', icon: CarFront, href: '/traffic-congestion' },
  { label: 'Reports', icon: FileChartColumn, href: '/reports' },
  { label: 'Work Order', icon: FileClock, href: '/work-order' },
  { label: 'Fleet', icon: Bus, href: '/fleet' },
]

export function AppSidebar({ activeItem }: { activeItem: string }) {
  return (
    <aside className="sidebar">
      <div className="brand-lockup">
        <div className="brand-mark"><Road /><span>AI</span></div>
        <div><strong>MARGDARSHAK</strong><small>Road Safety Sensor AI</small></div>
      </div>
      <nav className="side-nav" aria-label="Main navigation">
        {navigation.map(({ label, icon: Icon, href }) => href ? (
          <Link key={label} href={href} className={`nav-item ${activeItem === label ? 'is-active' : ''}`} aria-current={activeItem === label ? 'page' : undefined}>
            <Icon /><span>{label}</span>
          </Link>
        ) : (
          <button key={label} type="button" className="nav-item" aria-label={`${label} page coming soon`}>
            <Icon /><span>{label}</span>
          </button>
        ))}
      </nav>
      <div className="sidebar-footer"><span className="online-dot" /> All systems operational</div>
    </aside>
  )
}
