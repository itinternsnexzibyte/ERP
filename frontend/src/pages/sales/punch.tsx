import { useQueryClient } from '@tanstack/react-query'
import { LocateFixed } from 'lucide-react'
import { useState } from 'react'
import { api, ApiError } from '@/lib/api'
import { qty, words } from '@/lib/format'
import { useMe } from '@/lib/session'
import { FormSheet } from '@/ui/form'
import { Btn, useToast } from '@/ui/kit'

/** Check in and check out, the same on My day and on Visits. Only the person visiting gets the buttons. */
export function usePunch() {
  const me = useMe(), client = useQueryClient(), toast = useToast(), [out, setOut] = useState<any>(null), [consent, setConsent] = useState<any>(null)
  const fix = (): Promise<any> => new Promise((ok) => { if (!me.consent || !navigator.geolocation) return ok({}); navigator.geolocation.getCurrentPosition((p) => ok({ lat: p.coords.latitude, lng: p.coords.longitude, accuracy: p.coords.accuracy }), () => ok({}), { enableHighAccuracy: true, timeout: 9000 }) })
  const enter = async (v: any, anyway = false) => { if (!me.consent && !anyway) return setConsent(v); const at = anyway ? {} : await fix(); try { const r = await api(`/visits/${v.id}/checkin`, at); toast(r.queued ? r.message : r.on_site === false ? `Checked in, ${qty(r.distance_m)} m from the address.` : r.on_site ? 'Checked in at the address.' : 'Checked in without a location.'); client.invalidateQueries() } catch (e) { if (e instanceof ApiError) toast(e.message, 'bad') } }
  const punch = (v: any) => v.user_id !== me.id ? null : v.status === 'planned' ? <Btn size="sm" tone="primary" onClick={() => enter(v)}><LocateFixed size={14} />Check in</Btn> : v.status === 'in_progress' ? <Btn size="sm" tone="primary" onClick={() => setOut(v)}>Check out</Btn> : null
  const sheets = <>
      <FormSheet open={!!consent} onClose={() => setConsent(null)} title="Share your location at check-in?" sub="Your position is saved only at the moment you check in and check out. It is not followed in between. Your manager can see it on the visit." label="Agree and check in" fields={[]} submit={async () => { await api('/me/location-consent', { agree: true }); me.consent = true; await enter(consent); client.invalidateQueries() }}>{() => <Btn onClick={async () => { const v = consent; setConsent(null); await enter(v, true) }}>Check in without a location</Btn>}</FormSheet>
      <FormSheet open={!!out} onClose={() => setOut(null)} title={`Check out from ${out?.party ?? ''}`} label="Check out" fields={[{ name: 'outcome', label: 'How did it go?', kind: 'select', required: true, options: ['interested', 'quotation_requested', 'order_received', 'follow_up', 'not_interested', 'not_met'].map((v) => ({ value: v, label: words(v) })) }, { name: 'fail_reason', label: 'Why was nobody met?', required: true, show: (v) => v.outcome === 'not_met' }, { name: 'notes', label: 'What was discussed', kind: 'textarea', required: true }, { name: 'feedback', label: 'What the customer said', kind: 'textarea', required: true, show: (v) => v.outcome !== 'not_met' }, { name: 'next_followup_on', label: 'Follow up on', kind: 'date', required: true }]} submit={async (v) => { const at = await fix(); const r = await api(`/visits/${out.id}/checkout`, { ...v, ...at }); client.invalidateQueries(); return { message: r.queued ? r.message : 'Visit saved.' } }} />
  </>
  return { punch, enter, leave: setOut, sheets }
}
