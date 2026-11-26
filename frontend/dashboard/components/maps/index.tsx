'use client'

import dynamic from 'next/dynamic'
import type { LeafletCityMapProps } from './LeafletCityMap'

const DynamicLeafletCityMap = dynamic(
  () => import('./LeafletCityMap').then((mod) => mod.LeafletCityMap),
  {
    ssr: false,
    loading: () => (
      <div className="map-canvas map-loading-state">
        Loading interactive map…
      </div>
    ),
  }
)

export function ProjectCityMap(props: LeafletCityMapProps) {
  return <DynamicLeafletCityMap {...props} />
}

export type { LeafletCityMapProps, MapVariant } from './LeafletCityMap'
