import { useEffect, useRef } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { Route } from 'lucide-react'

type FleetJoinTarget = {
  target_type: string
  target_id: string
  target_label: string
  lat: number
  lon: number
  distance_km: number
  intercept_eta_min: number
  feasible_before_ttl: boolean
}

type SiblingVehicle = {
  vehicle_id: string
  lat: number
  lon: number
  route: string
}

type CorridorMapProps = {
  vehicleId: string
  lat?: number
  lon?: number
  recommendedDrops: string[]
  action: string
  doorOpen: boolean
  tempC?: number
  fleetJoin?: {
    needs_relief: boolean
    selected_target: FleetJoinTarget | null
    healthy_siblings: SiblingVehicle[]
  } | null
}

const CORRIDOR_ANCHORS: Record<
  string,
  {
    baseLat: number
    baseLon: number
    stops: Record<string, { lat: number; lon: number; label: string }>
  }
> = {
  'TRK-007': {
    baseLat: 26.9124,
    baseLon: 75.7873,
    stops: {
      CS1: { lat: 26.865, lon: 75.65, label: 'Cold Store CS1 (Bagru)' },
      'Drop A': { lat: 26.79, lon: 75.54, label: 'Drop A · Reagents' },
      'Drop B': { lat: 26.66, lon: 75.34, label: 'Drop B · Vaccine' },
      'Drop C': { lat: 26.55, lon: 74.98, label: 'Drop C · Cultures' },
      'Drop D': { lat: 26.45, lon: 74.64, label: 'Drop D · Insulin (Ajmer)' },
    },
  },
  'TRK-008': {
    baseLat: 26.8224,
    baseLon: 75.6073,
    stops: {
      CS1: { lat: 26.865, lon: 75.65, label: 'Cold Store CS1 (Bagru)' },
      'Drop A': { lat: 26.78, lon: 75.50, label: 'Drop A' },
      'Drop B': { lat: 26.72, lon: 75.38, label: 'Drop B' },
      'Drop C': { lat: 26.68, lon: 75.25, label: 'Drop C' },
      'Drop D': { lat: 26.64, lon: 75.15, label: 'Drop D (Dudu)' },
    },
  },
  'TRK-009': {
    baseLat: 18.5224,
    baseLon: 73.8573,
    stops: {
      CS1: { lat: 18.69, lon: 73.65, label: 'Cold Store CS-PUN' },
      'Drop A': { lat: 18.75, lon: 73.41, label: 'Drop A' },
      'Drop B': { lat: 18.88, lon: 73.22, label: 'Drop B' },
      'Drop C': { lat: 19.01, lon: 73.04, label: 'Drop C' },
      'Drop D': { lat: 19.08, lon: 72.88, label: 'Drop D (Mumbai)' },
    },
  },
}

export function LeafletCorridorMap({
  vehicleId,
  lat,
  lon,
  recommendedDrops,
  action,
  doorOpen,
  tempC,
  fleetJoin,
}: CorridorMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const mapRef = useRef<L.Map | null>(null)
  const layerRef = useRef<L.LayerGroup | null>(null)

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return
    const map = L.map(containerRef.current, {
      zoomControl: false,
      attributionControl: false,
      scrollWheelZoom: false,
    }).setView([26.75, 75.25], 8)

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 16,
    }).addTo(map)

    layerRef.current = L.layerGroup().addTo(map)
    mapRef.current = map

    return () => {
      map.remove()
      mapRef.current = null
      layerRef.current = null
    }
  }, [])

  useEffect(() => {
    const map = mapRef.current
    const layer = layerRef.current
    if (!map || !layer) return
    layer.clearLayers()

    const anchor = CORRIDOR_ANCHORS[vehicleId] || CORRIDOR_ANCHORS['TRK-007']
    const truckLat = lat ?? anchor.baseLat
    const truckLon = lon ?? anchor.baseLon

    const normalizedStops = recommendedDrops
      .map((d) => (d.includes('CS1') ? 'CS1' : d))
      .filter((k) => anchor.stops[k])

    const routeCoords: [number, number][] = [
      [truckLat, truckLon],
      ...normalizedStops.map((k) => [anchor.stops[k].lat, anchor.stops[k].lon] as [number, number]),
    ]

    if (routeCoords.length > 1) {
      L.polyline(routeCoords, {
        color: action === 'MONITOR' ? '#108b88' : '#c54b4b',
        weight: 3,
        dashArray: '6 5',
      }).addTo(layer)
    }

    // Plot cross-vehicle intercept line if fleet join picked a relief target
    if (fleetJoin?.needs_relief && fleetJoin.selected_target) {
      const target = fleetJoin.selected_target
      L.polyline(
        [
          [truckLat, truckLon],
          [target.lat, target.lon],
        ],
        {
          color: '#1b7a62',
          weight: 3,
          dashArray: '3 5',
        }
      ).addTo(layer)
    }

    // Plot live healthy sibling vehicles for cross-vehicle fleet visibility
    (fleetJoin?.healthy_siblings || []).forEach((sib) => {
      const sibIcon = L.divIcon({
        className: 'leaflet-truck-badge',
        html: `<div class="truck-pin healthy-sib">${sib.vehicle_id} (OK)</div>`,
        iconSize: [96, 22],
        iconAnchor: [48, 11],
      })
      L.marker([sib.lat, sib.lon], { icon: sibIcon }).addTo(layer)
    })

    Object.entries(anchor.stops).forEach(([key, pt]) => {
      const isCS = key === 'CS1'
      const isFirst = normalizedStops[0] === key
      const marker = L.circleMarker([pt.lat, pt.lon], {
        radius: isFirst ? 7 : 5,
        color: isCS ? '#377c60' : isFirst ? '#c54b4b' : '#108b88',
        fillColor: isCS ? '#dff2eb' : isFirst ? '#fbebea' : '#ffffff',
        fillOpacity: 1,
        weight: 2.2,
      })
      marker.bindTooltip(pt.label, { direction: 'top', offset: [0, -6] })
      marker.addTo(layer)
    })

    const truckIcon = L.divIcon({
      className: 'leaflet-truck-badge',
      html: `<div class="truck-pin ${doorOpen ? 'door-warn' : ''}">${vehicleId}${
        tempC !== undefined ? ` · ${tempC.toFixed(1)}°C` : ''
      }</div>`,
      iconSize: [110, 24],
      iconAnchor: [55, 12],
    })
    L.marker([truckLat, truckLon], { icon: truckIcon }).addTo(layer)

    if (routeCoords.length >= 2) {
      map.fitBounds(L.latLngBounds(routeCoords), { padding: [24, 24], maxZoom: 11 })
    }
  }, [vehicleId, lat, lon, recommendedDrops, action, doorOpen, tempC, fleetJoin])

  return (
    <div className="route-map">
      <div className="route-map-head">
        <span><Route size={12} /> LIVE FLEET &amp; CORRIDOR MAP</span>
        <b>{action}</b>
      </div>
      <div ref={containerRef} className="leaflet-box" aria-label="Interactive Leaflet route map" />
    </div>
  )
}
