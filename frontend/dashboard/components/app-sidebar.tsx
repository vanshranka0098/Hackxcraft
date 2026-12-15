'use client'

import Link from 'next/link'
import { motion, useReducedMotion } from 'motion/react'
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

export function AppSidebar({
  activeItem,
  backendOffline = false,
}: {
  activeItem: string
  backendOffline?: boolean
}) {
  const prefersReducedMotion = useReducedMotion()

  return (
    <aside className="sidebar">
      <div className="brand-lockup">
        <div className="brand-mark"><Road aria-hidden="true" /><span>AI</span></div>
        <div><strong>MARGDARSHAK</strong><small>Road Safety Sensor AI</small></div>
      </div>
      <nav className="side-nav" aria-label="Main navigation">
        {navigation.map(({ label, icon: Icon, href }) => {
          const isActive = activeItem === label
          return (
            <motion.div
              key={label}
              whileHover={prefersReducedMotion ? undefined : { scale: 1.005 }}
              whileTap={prefersReducedMotion ? undefined : { scale: 0.995 }}
            >
              <Link
                href={href}
                title={label}
                className={`nav-item ${isActive ? 'is-active' : ''}`}
                aria-current={isActive ? 'page' : undefined}
              >
                <Icon aria-hidden="true" /><span>{label}</span>
              </Link>
            </motion.div>
          )
        })}
      </nav>
      <div className={`sidebar-footer ${backendOffline ? 'is-mock' : ''}`} role="status">
        <span className="online-dot" aria-hidden="true" />
        <span>{backendOffline ? 'Backend offline (fallback data)' : 'All systems operational'}</span>
      </div>
    </aside>
  )
}
