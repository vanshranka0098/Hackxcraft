'use client'

import { useEffect, useState } from 'react'
import { CalendarDays, MapPin } from 'lucide-react'

interface DashboardTopbarProps {
  city?: string
  onCityChange?: (city: string) => void
  className?: string
}

export function DashboardTopbar({
  city = 'Ahmedabad',
  onCityChange,
  className = '',
}: DashboardTopbarProps) {
  const [mounted, setMounted] = useState(false)
  const [timeString, setTimeString] = useState('')

  useEffect(() => {
    setMounted(true)
    const updateTime = () => {
      const now = new Date()
      const formattedDate = now.toLocaleDateString('en-US', {
        month: 'short',
        day: 'numeric',
        year: 'numeric',
      })
      const formattedTime = now.toLocaleTimeString('en-US', {
        hour: 'numeric',
        minute: '2-digit',
        hour12: true,
      })
      setTimeString(`${formattedDate} ${formattedTime}`)
    }

    updateTime()
    const timer = setInterval(updateTime, 1000)
    return () => clearInterval(timer)
  }, [])

  return (
    <header className={`topbar ${className}`.trim()}>
      <div className="city-badge" role="region" aria-label="Selected city">
        <MapPin aria-hidden="true" />
        {onCityChange ? (
          <select
            aria-label="Selected City"
            value={city}
            onChange={(e) => onCityChange(e.target.value)}
          >
            <option value="Ahmedabad">Ahmedabad</option>
            <option value="Surat">Surat</option>
            <option value="Vadodara">Vadodara</option>
            <option value="Rajkot">Rajkot</option>
          </select>
        ) : (
          <span>{city}</span>
        )}
      </div>

      <div className="real-date-time" role="status" aria-label="Real date and time">
        <CalendarDays aria-hidden="true" />
        <span>{mounted ? timeString : 'Current date & time'}</span>
      </div>
    </header>
  )
}
