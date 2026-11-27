'use client'

import { useRef, useState, type MouseEvent, type ReactNode } from 'react'

export function SpotlightPlate({
  children,
  className = '',
}: {
  children: ReactNode
  className?: string
}) {
  const containerRef = useRef<HTMLDivElement>(null)
  const [position, setPosition] = useState({ x: 0, y: 0 })
  const [opacity, setOpacity] = useState(0)

  function handleMouseMove(e: MouseEvent<HTMLDivElement>) {
    if (!containerRef.current) return
    const rect = containerRef.current.getBoundingClientRect()
    setPosition({ x: e.clientX - rect.left, y: e.clientY - rect.top })
  }

  return (
    <div
      ref={containerRef}
      onMouseMove={handleMouseMove}
      onMouseEnter={() => setOpacity(1)}
      onMouseLeave={() => setOpacity(0)}
      className={`spotlight-plate ${className}`.trim()}
      style={
        {
          '--spot-x': `${position.x}px`,
          '--spot-y': `${position.y}px`,
          '--spot-opacity': opacity,
        } as React.CSSProperties
      }
    >
      <div className="spotlight-beam" aria-hidden="true" />
      <div className="spotlight-inner">{children}</div>
    </div>
  )
}
