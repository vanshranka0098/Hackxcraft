'use client'

import { useEffect, type RefObject } from 'react'
import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'

let registered = false

export function useScrollSequence(containerRef: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const el = containerRef.current
    if (!el || typeof window === 'undefined') return
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return

    if (!registered) {
      gsap.registerPlugin(ScrollTrigger)
      registered = true
    }

    const ctx = gsap.context(() => {
      const stages = gsap.utils.toArray<HTMLElement>('[data-scroll-stage]')
      stages.forEach((stage) => {
        gsap.fromTo(
          stage,
          { opacity: 0.92, y: 12 },
          {
            opacity: 1,
            y: 0,
            duration: 0.22,
            ease: 'power2.out',
            scrollTrigger: {
              trigger: stage,
              start: 'top 92%',
              toggleActions: 'play none none none',
            },
          }
        )
      })
    }, el)

    return () => {
      ctx.revert()
    }
  }, [containerRef])
}
