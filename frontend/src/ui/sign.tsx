import { useQueryClient } from '@tanstack/react-query'
import { PenLine } from 'lucide-react'
import { useRef, useState } from 'react'
import { api } from '@/lib/api'
import { Btn, problem, Sheet, useToast } from './kit'

/** The customer signs on the phone. The picture is kept with the paper's files and printed on its PDF. */
export function Sign({ entity, id, who }: { entity: string; id: number; who: string }) {
  const [open, set] = useState(false), [drawn, setDrawn] = useState(false), [busy, setBusy] = useState(false), box = useRef<HTMLCanvasElement>(null), last = useRef<[number, number] | null>(null), c = useQueryClient(), toast = useToast()
  const at = (e: React.PointerEvent): [number, number] => { const b = box.current!, r = b.getBoundingClientRect(); return [((e.clientX - r.left) * b.width) / r.width, ((e.clientY - r.top) * b.height) / r.height] }
  const move = (e: React.PointerEvent) => {
    if (!last.current) return
    const g = box.current!.getContext('2d')!, p = at(e)
    g.strokeStyle = '#081f5c'; g.lineWidth = 5; g.lineCap = g.lineJoin = 'round'
    g.beginPath(); g.moveTo(...last.current); g.lineTo(...p); g.stroke(); last.current = p; setDrawn(true)
  }
  const clear = () => { const b = box.current!; b.getContext('2d')!.clearRect(0, 0, b.width, b.height); setDrawn(false) }
  const save = async () => {
    setBusy(true)
    try {
      const pic = await new Promise<Blob | null>((ok) => box.current!.toBlob(ok, 'image/png')), b = new FormData()
      if (!pic) throw new Error('The signature could not be read. Please sign again.')
      b.append('entity', entity); b.append('id', String(id)); b.append('kind', 'Signature'); b.append('file', new File([pic], 'signature.png', { type: 'image/png' }))
      await api('/files', b); toast('Signature saved.'); c.invalidateQueries(); set(false); setDrawn(false)
    } catch (e) { toast(problem(e), 'bad') } finally { setBusy(false) }
  }
  return <>
    <Btn onClick={() => set(true)}><PenLine size={16} />Customer signs</Btn>
    <Sheet open={open} onClose={() => { set(false); setDrawn(false) }} title="Customer's signature" sub={`${who}. Sign inside the box. It is printed on the PDF.`} footer={<><Btn disabled={!drawn} onClick={clear}>Clear</Btn><Btn tone="primary" busy={busy} disabled={!drawn} onClick={save}>Save signature</Btn></>}>
      <canvas ref={box} width={900} height={380} aria-label="Signature box" className="mt-2 w-full touch-none rounded-2xl border rule" style={{ background: '#fff', cursor: 'crosshair' }}
        onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); last.current = at(e); move(e) }} onPointerMove={move} onPointerUp={() => (last.current = null)} onPointerCancel={() => (last.current = null)} />
    </Sheet>
  </>
}
