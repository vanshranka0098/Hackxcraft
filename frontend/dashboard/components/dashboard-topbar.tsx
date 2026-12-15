'use client'

import { useEffect, useRef, useState } from 'react'
import { CalendarDays, ChevronDown, Clock, MapPin, Moon, RotateCcw, Sun } from 'lucide-react'

interface DashboardTopbarProps {
  city?: string
  onCityChange?: (city: string) => void
  dateRange?: string
  onDateRangeChange?: (range: string) => void
  className?: string
}

const DATE_PRESETS = ['Live (Today)', 'Last 24 Hours', 'Last 7 Days', 'Last 30 Days'] as const

export function DashboardTopbar({
  city = 'Gandhinagar',
  onCityChange,
  dateRange,
  onDateRangeChange,
  className = '',
}: DashboardTopbarProps) {
  const [mounted, setMounted] = useState(false)
  const [isDark, setIsDark] = useState(false)
  const [timeString, setTimeString] = useState('')
  const [liveClock, setLiveClock] = useState('')
  const [isOpen, setIsOpen] = useState(false)
  const [internalRange, setInternalRange] = useState<string>('Live (Today)')
  const [customDate, setCustomDate] = useState<string>('')
  const popoverRef = useRef<HTMLDivElement>(null)

  const activeRange = dateRange ?? internalRange

  useEffect(() => {
    setMounted(true)
    setIsDark(document.documentElement.classList.contains('dark'))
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
      const formattedWithSeconds = now.toLocaleTimeString('en-US', {
        hour: 'numeric',
        minute: '2-digit',
        second: '2-digit',
        hour12: true,
      })
      setTimeString(`${formattedDate} ${formattedTime}`)
      setLiveClock(`${formattedDate} · ${formattedWithSeconds}`)
    }

    updateTime()
    const timer = setInterval(updateTime, 1000)
    return () => clearInterval(timer)
  }, [])

  useEffect(() => {
    if (!isOpen) return
    const handlePointerDown = (event: MouseEvent) => {
      if (popoverRef.current && !popoverRef.current.contains(event.target as Node)) {
        setIsOpen(false)
      }
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setIsOpen(false)
    }
    document.addEventListener('mousedown', handlePointerDown)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('mousedown', handlePointerDown)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [isOpen])

  function selectRange(nextRange: string) {
    setCustomDate('')
    setInternalRange(nextRange)
    onDateRangeChange?.(nextRange)
    setIsOpen(false)
  }

  function handleCustomDateChange(isoDate: string) {
    setCustomDate(isoDate)
    if (!isoDate) return
    const parsed = new Date(`${isoDate}T00:00:00`)
    const label = Number.isNaN(parsed.getTime())
      ? isoDate
      : parsed.toLocaleDateString('en-US', {
          month: 'short',
          day: 'numeric',
          year: 'numeric',
        })
    setInternalRange(label)
    onDateRangeChange?.(label)
    setIsOpen(false)
  }

  const displayLabel = !mounted
    ? 'Current date & time'
    : activeRange === 'Live (Today)' && !customDate
      ? timeString
      : `${activeRange} · ${timeString.split(' ').slice(-2).join(' ')}`

  function toggleTheme() {
    const nextDark = !isDark
    setIsDark(nextDark)
    document.documentElement.classList.toggle('dark', nextDark)
    try {
      localStorage.setItem('margdarshak-theme', nextDark ? 'dark' : 'light')
    } catch {
      // ignore storage errors
    }
  }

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
            <option value="Gandhinagar">Gandhinagar (Mahatma Mandir)</option>
            <option value="Ahmedabad">Ahmedabad</option>
            <option value="Surat">Surat</option>
            <option value="Vadodara">Vadodara</option>
            <option value="Rajkot">Rajkot</option>
          </select>
        ) : (
          <span>{city}</span>
        )}
      </div>

      <div className="date-picker-wrap" ref={popoverRef}>
        <button
          type="button"
          className="real-date-time"
          aria-expanded={isOpen}
          aria-haspopup="dialog"
          aria-label="Select date or time range"
          onClick={() => setIsOpen((open) => !open)}
        >
          <CalendarDays aria-hidden="true" />
          <span>{displayLabel}</span>
          <ChevronDown className="date-chevron" aria-hidden="true" />
        </button>

        {isOpen && (
          <div className="date-picker-popover" role="dialog" aria-label="Date and time filter">
            <div className="date-popover-clock">
              <Clock aria-hidden="true" />
              <span>{liveClock || timeString}</span>
            </div>

            <div className="date-popover-section">
              <span className="date-popover-label">Time Window</span>
              <div className="date-preset-grid">
                {DATE_PRESETS.map((preset) => (
                  <button
                    key={preset}
                    type="button"
                    className={`date-preset-btn ${activeRange === preset && !customDate ? 'is-active' : ''}`}
                    onClick={() => selectRange(preset)}
                  >
                    {preset}
                  </button>
                ))}
              </div>
            </div>

            <label className="date-popover-custom">
              <span className="date-popover-label">Pick Specific Date</span>
              <input
                type="date"
                value={customDate}
                onChange={(e) => handleCustomDateChange(e.target.value)}
              />
            </label>

            {(activeRange !== 'Live (Today)' || customDate) && (
              <button
                type="button"
                className="date-reset-btn"
                onClick={() => selectRange('Live (Today)')}
              >
                <RotateCcw aria-hidden="true" />
                <span>Reset to Live</span>
              </button>
            )}
          </div>
        )}
      </div>

      <button
        type="button"
        className="theme-toggle-btn"
        onClick={toggleTheme}
        aria-label={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
        title={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
      >
        {isDark ? <Sun aria-hidden="true" /> : <Moon aria-hidden="true" />}
        <span>{mounted ? (isDark ? 'Light' : 'Dark') : 'Dark'}</span>
      </button>
    </header>
  )
}
