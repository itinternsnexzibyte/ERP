import L from 'leaflet'
import { LocateFixed, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Btn } from './kit'

const TILES = import.meta.env.VITE_MAP_TILES || 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'
export const HOME: [number, number] = [17.43, 78.44]

/** The background map. Tells the caller when the pictures cannot be loaded, instead of leaving a blank box. */
export function baseMap(el: HTMLElement, onBlocked: (bad: boolean) => void, options: L.MapOptions = {}) {
  const m = L.map(el, options).setView(HOME, 11)
  let good = false
  L.tileLayer(TILES, { maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' })
    .on('tileload', () => { good = true; onBlocked(false) }).on('tileerror', () => { if (!good) onBlocked(true) }).addTo(m)
  const o = new ResizeObserver(() => m.invalidateSize())
  o.observe(el)
  return { m, stop: () => { o.disconnect(); m.remove() } }
}
export const MapNote = ({ children }: { children: React.ReactNode }) => <p role="status" className="absolute inset-x-3 bottom-8 z-[500] rounded-xl px-4 py-3 text-[14px] font-medium" style={{ background: 'var(--raise)', boxShadow: 'var(--shadow-lg)' }}>{children}</p>
export const BLOCKED = 'The map pictures could not be loaded. Your network may be blocking openstreetmap.org. Try another network.'

const dot = () => { const s = document.createElement('span'); s.style.cssText = 'display:block;width:26px;height:26px;border-radius:50% 50% 50% 0;transform:rotate(-45deg);background:#1e3a34;border:4px solid #fff;box-shadow:0 4px 14px #0007'; return L.divIcon({ html: s, className: '', iconSize: [26, 26], iconAnchor: [13, 31] }) }

/** Tap the map to say where a place is. */
export default function PlacePicker({ lat, lng, onChange }: { lat: number | null; lng: number | null; onChange: (p: { lat: number | null; lng: number | null }) => void }) {
  const el = useRef<HTMLDivElement>(null), map = useRef<L.Map>(undefined), pin = useRef<L.Marker>(undefined), send = useRef(onChange), [blocked, setBlocked] = useState(false), [busy, setBusy] = useState(false), [note, setNote] = useState('')
  send.current = onChange
  const put = (p: L.LatLng) => { const w = p.wrap(); send.current({ lat: Number(w.lat.toFixed(6)), lng: Number(w.lng.toFixed(6)) }) }
  useEffect(() => { const { m, stop } = baseMap(el.current!, setBlocked); map.current = m; m.on('click', (e) => put(e.latlng)); return () => { stop(); pin.current = undefined } }, [])
  useEffect(() => {
    if (lat === null || lng === null || Math.abs(lat) > 90 || Math.abs(lng) > 180) { pin.current?.remove(); pin.current = undefined; return }
    if (pin.current) pin.current.setLatLng([lat, lng])
    else { pin.current = L.marker([lat, lng], { icon: dot(), draggable: true }).on('dragend', () => put(pin.current!.getLatLng())).addTo(map.current!); map.current!.setView([lat, lng], Math.max(map.current!.getZoom(), 15)) }
    if (!map.current!.getBounds().contains([lat, lng])) map.current!.setView([lat, lng], 15)
  }, [lat, lng])
  const here = () => {
    if (!navigator.geolocation) return setNote('This device cannot give its position. Tap the map instead.')
    setBusy(true); setNote('')
    navigator.geolocation.getCurrentPosition((p) => { setBusy(false); put(L.latLng(p.coords.latitude, p.coords.longitude)) }, () => { setBusy(false); setNote('Your position was not shared. Allow location in the browser, or tap the map.') }, { enableHighAccuracy: true, timeout: 9000 })
  }
  return (
    <div>
      <div className="relative isolate"><div ref={el} className="h-[260px] w-full" role="application" aria-label="Map to choose the location" />{blocked && <MapNote>{BLOCKED}</MapNote>}</div>
      <div className="mt-2 flex flex-wrap items-center gap-2"><Btn size="sm" onClick={here} disabled={busy}><LocateFixed size={14} />{busy ? 'Finding you' : 'I am there now'}</Btn>{lat !== null && <Btn size="sm" tone="ghost" onClick={() => onChange({ lat: null, lng: null })}><X size={14} />Clear</Btn>}<span className="faint text-[13px]">{note || 'Zoom in and tap the exact place. Drag the pin to correct it.'}</span></div>
    </div>
  )
}
