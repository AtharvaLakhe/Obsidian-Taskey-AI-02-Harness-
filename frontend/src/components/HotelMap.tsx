import { useMemo } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { CircleMarker, MapContainer, Polyline, Popup, TileLayer, Tooltip } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import { MapPinOff, Route, X } from 'lucide-react'
import { useTaskey } from '../stores/useTaskey'
import { cx, money, prettyField } from '../lib/format'
import { EmptyState, Pill, SectionLabel } from './ui'
import type { Hotel } from '../types/contract'

type Located = Hotel & { lat: number; lon: number }

const hasCoords = (h: Hotel): h is Located => typeof h.lat === 'number' && typeof h.lon === 'number'

/** Nearest-neighbour order over the located candidates, from the selected pick. */
function nearestNeighbour(start: Located, rest: Located[]): Located[] {
  const remaining = [...rest]
  const order: Located[] = []
  let cursor = start
  while (remaining.length) {
    let bestIdx = 0
    let bestD = Infinity
    remaining.forEach((h, i) => {
      const d = (h.lat - cursor.lat) ** 2 + (h.lon - cursor.lon) ** 2
      if (d < bestD) {
        bestD = d
        bestIdx = i
      }
    })
    cursor = remaining[bestIdx]
    order.push(cursor)
    remaining.splice(bestIdx, 1)
  }
  return order
}

export function HotelMap() {
  const open = useTaskey((s) => s.mapOpen)
  const setOpen = useTaskey((s) => s.setMapOpen)
  const hotels = useTaskey((s) => s.hotels)
  const recommendations = useTaskey((s) => s.recommendations)
  const selectedHotelId = useTaskey((s) => s.selectedHotelId)
  const selectHotel = useTaskey((s) => s.selectHotel)
  const requirements = useTaskey((s) => s.requirements)

  const located = useMemo(() => hotels.filter((h) => h.score != null).filter(hasCoords), [hotels])
  const pickId = selectedHotelId ?? recommendations.best_overall?.id ?? located[0]?.id ?? null
  const pick = located.find((h) => h.id === pickId) ?? located[0] ?? null

  const center: [number, number] = pick
    ? [pick.lat, pick.lon]
    : located.length
      ? [located[0].lat, located[0].lon]
      : [51.5072, -0.1276]

  const route = useMemo(
    () => (pick ? nearestNeighbour(pick, located.filter((h) => h.id !== pick.id)) : []),
    [pick, located],
  )

  const attractions = (requirements.attractions as string[] | undefined) ?? []

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.25 }}
          className="fixed inset-0 z-90 flex items-center justify-center bg-bg/80 p-6 backdrop-blur-md"
          onClick={() => setOpen(false)}
        >
          <motion.div
            initial={{ scale: 0.97, y: 14 }}
            animate={{ scale: 1, y: 0 }}
            exit={{ scale: 0.97, y: 14 }}
            transition={{ duration: 0.3, ease: [0.3, 0, 0, 1] }}
            onClick={(e) => e.stopPropagation()}
            className="flex h-[78vh] w-full max-w-[1200px] overflow-hidden rounded-2xl border border-line-strong bg-surface/95 shadow-float"
          >
            {/* side rail */}
            <div className="flex w-[286px] shrink-0 flex-col border-r border-line">
              <div className="flex items-center gap-2 border-b border-line px-4 py-3.5">
                <SectionLabel>Geography</SectionLabel>
                <button
                  onClick={() => setOpen(false)}
                  className="ml-auto flex h-7 w-7 items-center justify-center rounded-lg text-muted transition-colors hover:bg-accent/5 hover:text-text lg:hidden"
                >
                  <X size={14} strokeWidth={2} />
                </button>
              </div>

              <div className="scroll-quiet flex-1 space-y-4 overflow-y-auto px-4 py-4">
                <div>
                  <SectionLabel className="mb-2">Candidates</SectionLabel>
                  <div className="space-y-1">
                    {located.map((h, i) => (
                      <button
                        key={h.id}
                        onClick={() => selectHotel(h.id)}
                        className={cx(
                          'flex w-full items-center gap-2.5 rounded-lg border px-2.5 py-2 text-left transition-colors',
                          h.id === pickId
                            ? 'border-accent/40 bg-accent/[0.07]'
                            : 'border-line hover:border-line-strong',
                        )}
                      >
                        <span
                          className={cx(
                            'tabnum flex h-5 w-5 shrink-0 items-center justify-center rounded-full border text-[9px]',
                            h.id === pickId
                              ? 'border-accent/50 bg-accent/15 text-accent'
                              : 'border-line text-muted',
                          )}
                        >
                          {i + 1}
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-[11.5px] text-text/90">{h.name}</span>
                          <span className="tabnum block text-[10px] text-muted">
                            {money(h.effective_total, h.currency)}
                          </span>
                        </span>
                      </button>
                    ))}
                    {located.length === 0 && (
                      <p className="text-[11px] text-muted">
                        No candidate carries coordinates yet.
                      </p>
                    )}
                  </div>
                </div>

                {attractions.length > 0 && (
                  <div>
                    <SectionLabel className="mb-2">Your destinations</SectionLabel>
                    <ul className="space-y-1">
                      {attractions.map((a) => (
                        <li
                          key={a}
                          className="flex items-center gap-2 rounded-lg border border-line px-2.5 py-1.5 text-[11px] text-muted/85"
                        >
                          <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-accent2" />
                          <span className="truncate">{a}</span>
                        </li>
                      ))}
                    </ul>
                    <p className="mt-2 text-[9.5px] leading-relaxed text-muted">
                      Providers publish distances, not coordinates, for these. They are listed rather
                      than pinned so nothing is placed on the map that Taskey did not measure.
                    </p>
                  </div>
                )}

                {pick?.distance_km && Object.keys(pick.distance_km).length > 0 && (
                  <div>
                    <SectionLabel className="mb-2">From the pick</SectionLabel>
                    <ul className="space-y-1">
                      {Object.entries(pick.distance_km).map(([k, v]) => (
                        <li key={k} className="flex items-baseline justify-between gap-2 text-[11px]">
                          <span className="truncate text-muted/80">{prettyField(k)}</span>
                          <span className="tabnum shrink-0 text-text/85">{v.toFixed(1)} km</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className="flex items-start gap-2 rounded-lg border border-line bg-bg/40 px-2.5 py-2">
                  <Route size={11} strokeWidth={2} className="mt-[2px] shrink-0 text-muted" />
                  <p className="text-[9.5px] leading-relaxed text-muted">
                    The dashed line is a nearest-neighbour straight-line order between candidates, not a
                    driven route.
                  </p>
                </div>
              </div>
            </div>

            {/* map */}
            <div className="relative flex-1">
              <button
                onClick={() => setOpen(false)}
                className="absolute right-3 top-3 z-[1000] hidden h-8 w-8 items-center justify-center rounded-lg border border-line-strong bg-elevated/90 text-muted backdrop-blur transition-colors hover:text-text lg:flex"
              >
                <X size={14} strokeWidth={2} />
              </button>

              {located.length === 0 ? (
                <EmptyState
                  icon={MapPinOff}
                  title="No mapped candidates yet"
                  body="Hotels appear on the map as soon as the Geographic agent resolves their coordinates."
                  className="h-full"
                />
              ) : (
                <MapContainer
                  center={center}
                  zoom={13}
                  scrollWheelZoom
                  className="h-full w-full"
                  attributionControl
                >
                  <TileLayer
                    url="https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png"
                    attribution='&copy; OpenStreetMap &copy; CARTO'
                  />

                  {route.length > 0 && pick && (
                    <Polyline
                      positions={[
                        [pick.lat, pick.lon],
                        ...route.map((h) => [h.lat, h.lon] as [number, number]),
                      ]}
                      pathOptions={{ color: '#5EEAD4', weight: 1.1, opacity: 0.45, dashArray: '3 7' }}
                    />
                  )}

                  {located.map((h) => {
                    const isPick = h.id === pickId
                    return (
                      <CircleMarker
                        key={h.id}
                        center={[h.lat, h.lon]}
                        radius={isPick ? 10 : 6}
                        pathOptions={{
                          color: isPick ? '#11695f' : '#94A3B8',
                          weight: isPick ? 2 : 1.2,
                          fillColor: isPick ? '#11695f' : '#10131B',
                          fillOpacity: isPick ? 0.45 : 0.75,
                        }}
                        eventHandlers={{ click: () => selectHotel(h.id) }}
                      >
                        <Tooltip direction="top" offset={[0, -8]} opacity={1}>
                          <span className="text-[11px]">{h.name}</span>
                        </Tooltip>
                        <Popup>
                          <div className="min-w-[170px]">
                            <div className="text-[12px] font-medium text-text">{h.name}</div>
                            <div className="mt-0.5 text-[10px] text-muted">{h.provider}</div>
                            <div className="tabnum mt-1.5 text-[12px] text-accent">
                              {money(h.effective_total, h.currency)}
                            </div>
                            {h.daily_travel_minutes != null && (
                              <div className="tabnum mt-0.5 text-[10px] text-muted">
                                {h.daily_travel_minutes.toFixed(0)} min/day travel
                              </div>
                            )}
                            {isPick && (
                              <div className="mt-1.5">
                                <Pill tone="accent">Current pick</Pill>
                              </div>
                            )}
                          </div>
                        </Popup>
                      </CircleMarker>
                    )
                  })}
                </MapContainer>
              )}
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}
