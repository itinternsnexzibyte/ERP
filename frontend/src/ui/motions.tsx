import { useEffect, useRef, type CSSProperties, type ReactNode } from 'react'

/* A small moving scene for each dashboard, 240 by 120, showing the work it does. Lines take the text colour of the glass; --spark is the second colour.
   What is drawn is the finished scene, so it also reads with motion switched off. Each part gets its own frames on one shared clock of six seconds. */
const LOOP = 6000, POP = 'cubic-bezier(.2,1.4,.4,1)', EASE = 'cubic-bezier(.4,0,.2,1)'
const P = 'var(--spark)', C = 'currentColor', L = 'var(--line)', S = 'color-mix(in srgb, currentColor 20%, transparent)'
type F = Keyframe[]
/** Arrive at time t (0 to 1) from x, y; stay; leave with everything else. */
const come = (t: number, x = 0, y = 0, s = 1, r = 0): F => { const from = `translate(${x}px,${y}px) scale(${s}) rotate(${r}deg)`; return [{ offset: 0, opacity: 0, transform: from }, { offset: t, opacity: 0, transform: from, easing: POP }, { offset: t + 0.09, opacity: 1, transform: 'translate(0px,0px) scale(1) rotate(0deg)' }, { offset: 0.93, opacity: 1, transform: 'translate(0px,0px) scale(1) rotate(0deg)' }, { offset: 1, opacity: 0, transform: 'translate(0px,0px) scale(1) rotate(0deg)' }] }
const rise = (t: number): F => [{ offset: 0, transform: 'scaleY(0)' }, { offset: t, transform: 'scaleY(0)', easing: POP }, { offset: t + 0.13, transform: 'scaleY(1)' }, { offset: 0.93, transform: 'scaleY(1)', easing: EASE }, { offset: 1, transform: 'scaleY(0)' }]
const draw = (t: number, e: number): F => [{ offset: 0, strokeDashoffset: 1, opacity: 0 }, { offset: t, strokeDashoffset: 1, opacity: 0, easing: EASE }, { offset: t + 0.01, strokeDashoffset: 1, opacity: 1, easing: EASE }, { offset: e, strokeDashoffset: 0, opacity: 1 }, { offset: 0.93, strokeDashoffset: 0, opacity: 1 }, { offset: 1, strokeDashoffset: 0, opacity: 0 }]
/** A ring that spreads once, at each of the given times. */
const ping = (...ts: number[]): F => [{ offset: 0, opacity: 0, transform: 'scale(.3)' }, ...ts.flatMap((t) => [{ offset: t, opacity: 0, transform: 'scale(.3)' }, { offset: t + 0.005, opacity: 0.9, transform: 'scale(.3)', easing: 'ease-out' }, { offset: t + 0.12, opacity: 0, transform: 'scale(1.9)' }]), { offset: 1, opacity: 0, transform: 'scale(.3)' }]
const move = (...s: [number, string, number?][]): F => s.map(([offset, transform, opacity]) => ({ offset, transform, easing: EASE, ...(opacity === undefined ? {} : { opacity }) }))
const spin = (turns: number): F => [{ transform: 'rotate(0deg)' }, { transform: `rotate(${turns * 360}deg)` }]
const about = (x: number, y: number): CSSProperties => ({ transformBox: 'view-box', transformOrigin: `${x}px ${y}px` }) as CSSProperties
const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches

function A({ f, d = 1, style, children }: { f: F; d?: number; style?: CSSProperties; children: ReactNode }) {
  const ref = useRef<SVGGElement>(null)
  useEffect(() => {
    if (still()) return
    const a = ref.current!.animate(f, { duration: LOOP * d, iterations: Infinity })
    a.currentTime = Number(ref.current!.closest('svg')?.dataset.at ?? 0)
    return () => a.cancel()
  }, []) // eslint-disable-line react-hooks/exhaustive-deps
  return <g ref={ref} style={style}>{children}</g>
}
/** A line that draws itself. The dash settings are inherited from the group that is animated. */
const Line = ({ d, t, e, c = C, w = 3 }: { d: string; t: number; e: number; c?: string; w?: number }) => <A f={draw(t, e)} style={{ strokeDasharray: 1 }}><path d={d} pathLength={1} stroke={c} strokeWidth={w} /></A>
const Ring = ({ x, y, r = 9, at, c = P }: { x: number; y: number; r?: number; at: number[]; c?: string }) => <A f={ping(...at)} style={{ opacity: 0 }}><circle cx={x} cy={y} r={r} stroke={c} strokeWidth="2.5" /></A>
const Tick = ({ x, y, t, r = 8 }: { x: number; y: number; t: number; r?: number }) => <A f={come(t, 0, 0, 0)}><circle cx={x} cy={y} r={r} fill={P} stroke="none" /><path d={`M${x - r * 0.42} ${y}l${r * 0.32} ${r * 0.36} ${r * 0.56}-${r * 0.7}`} stroke={L} strokeWidth="2.4" /></A>
const Rupee = ({ x, y, s = 15, c = L }: { x: number; y: number; s?: number; c?: string }) => <text x={x} y={y} fontSize={s} fontWeight="800" textAnchor="middle" fill={c} stroke="none">₹</text>
const Box = ({ x, y, s = 20, on }: { x: number; y: number; s?: number; on?: boolean }) => <g><rect x={x} y={y} width={s} height={s} rx="3" fill={on ? P : S} stroke={on ? 'none' : C} /><path d={`M${x + s / 2} ${y}v${s * 0.36}`} stroke={on ? L : C} /></g>
const Floor = ({ y = 101 }: { y?: number }) => <path d={`M18 ${y}h204`} opacity=".45" />
const Gear = ({ x, y, r, turns }: { x: number; y: number; r: number; turns: number }) => <A f={spin(turns)}><circle cx={x} cy={y} r={r} fill={S} /><circle cx={x} cy={y} r={r + 4.5} strokeWidth="6.5" strokeLinecap="butt" pathLength="80" strokeDasharray="5 5" stroke={turns < 0 ? P : C} /></A>
const Person = ({ x, t }: { x: number; t: number }) => <A f={come(t, 0, 26, 0.6)}><circle cx={x} cy="50" r="10" fill={S} /><path d={`M${x - 17} 90a17 17 0 0 1 34 0z`} fill={S} /></A>

const SCENE: Record<string, ReactNode> = {
  owner: <>
    {[26, 42, 58].map((x, i) => <A key={x} f={move([0, 'scaleY(.35)'], [0.2 + i * 0.06, 'scaleY(1)'], [0.45, `scaleY(${0.5 + i * 0.12})`], [0.7 + i * 0.05, 'scaleY(.95)'], [1, 'scaleY(.35)'])} style={{ transformOrigin: 'bottom' }}><rect x={x} y={[62, 48, 34][i]} width="10" height={[36, 50, 64][i]} rx="3" fill={i === 1 ? P : S} stroke={i === 1 ? 'none' : C} /></A>)}
    <path d="M82 96a40 40 0 0 1 80 0" strokeWidth="8" opacity=".25" /><Line d="M82 96a40 40 0 0 1 68-28.5" t={0.04} e={0.4} c={P} w={8} />
    <A f={move([0, 'rotate(-135deg)'], [0.05, 'rotate(-135deg)'], [0.4, 'rotate(8deg)'], [0.47, 'rotate(-6deg)'], [0.54, 'rotate(0deg)'], [0.93, 'rotate(0deg)'], [1, 'rotate(-135deg)'])} style={about(122, 96)}><path d="M122 96l19-20" strokeWidth="4.5" /></A><circle cx="122" cy="96" r="6" fill={C} stroke="none" />
    <Line d="M176 84l13-15 11 7 19-30" t={0.3} e={0.62} w={4} /><A f={come(0.6, 0, 0, 0)}><circle cx="219" cy="46" r="5.5" fill={P} stroke="none" /></A><Ring x={219} y={46} at={[0.66, 0.8]} />
  </>,
  system: <>
    {[26, 52, 78].map((y, i) => <g key={y}><rect x="26" y={y} width="66" height="19" rx="5" fill={S} />{[0, 1].map((j) => <A key={j} d={0.25} f={[{ opacity: 1 }, { opacity: 0.2, offset: 0.3 + i * 0.1 + j * 0.2 }, { opacity: 1 }]}><circle cx={38 + j * 11} cy={y + 9.5} r="3.3" fill={P} stroke="none" /></A>)}<path d={`M64 ${y + 9.5}h18`} opacity=".6" /></g>)}
    <path d="M100 61h44" strokeDasharray="1 8" opacity=".6" />{[0, 1, 2].map((i) => <A key={i} d={0.3} f={move([0, `translateX(${-14 * i}px)`, 0], [0.15 + i * 0.12, 'translateX(0px)', 1], [0.75 + i * 0.12, 'translateX(40px)', 1], [1, 'translateX(46px)', 0])} style={{ opacity: 0 }}><circle cx="101" cy="61" r="4" fill={P} stroke="none" /></A>)}
    <A d={0.5} f={move([0, 'scale(1)'], [0.5, 'scale(1.06)'], [1, 'scale(1)'])}><path d="M186 22l30 11v24c0 20-13 34-30 42-17-8-30-22-30-42V33z" fill={S} /></A><Line d="M173 59l10 11 18-23" t={0.2} e={0.42} c={P} w={6} />
  </>,
  sales: <>
    <Floor />{[36, 68, 100, 132, 164].map((x, i) => <A key={x} f={rise(0.03 + i * 0.06)} style={{ transformOrigin: 'bottom' }}><rect x={x} y={101 - [18, 28, 24, 42, 56][i]} width="20" height={[18, 28, 24, 42, 56][i]} rx="3" fill={i === 4 ? P : S} stroke={i === 4 ? 'none' : C} /></A>)}
    <Line d="M40 70l34-14 32 6 34-24 38-22" t={0.34} e={0.58} w={4.5} /><A f={come(0.56, -10, 10, 0)}><path d="M166 12l16 3-6 15" strokeWidth="4.5" /></A>
    <A f={come(0.6, 0, 50, 0, -180)}><circle cx="208" cy="36" r="15" fill={P} stroke="none" /><Rupee x={208} y={42} s={17} /></A><Ring x={208} y={36} r={15} at={[0.68]} />
  </>,
  field: <>
    <path d="M20 40h200M20 74h200M70 14v92M126 14v92M182 14v92" opacity=".16" /><path d="M36 92c22-4 22-34 52-32s30 30 58 24 26-40 58-46" strokeDasharray="1 8" opacity=".55" />
    <Line d="M36 92c22-4 22-34 52-32s30 30 58 24 26-40 58-46" t={0.06} e={0.74} c={P} w={4} />
    {[[36, 92, 0.04], [88, 60, 0.26], [146, 84, 0.5], [204, 38, 0.76]].map(([x, y, t]) => <g key={x}><circle cx={x} cy={y} r="4.5" fill={C} stroke="none" /><Ring x={x} y={y} at={[t]} c={C} /></g>)}
    <A f={move([0, 'translate(-168px,54px)'], [0.05, 'translate(-168px,54px)'], [0.15, 'translate(-142px,18px)'], [0.25, 'translate(-116px,22px)'], [0.32, 'translate(-116px,22px)'], [0.41, 'translate(-86px,18px)'], [0.5, 'translate(-58px,46px)'], [0.57, 'translate(-58px,46px)'], [0.67, 'translate(-28px,4px)'], [0.76, 'translate(0px,0px)'], [0.93, 'translate(0px,0px)'], [1, 'translate(-168px,54px)'])}><path d="M204 36c-10-11-14-16-14-22a14 14 0 0 1 28 0c0 6-4 11-14 22z" fill={C} stroke="none" /><circle cx="204" cy="14" r="5" fill={L} stroke="none" /></A>
  </>,
  dealer: <>
    <Floor /><rect x="22" y="38" width="34" height="58" rx="6" fill={S} /><path d="M35 88h8" /><A f={move([0, 'scale(1)'], [0.06, 'scale(.8)'], [0.1, 'scale(1)'], [1, 'scale(1)'])}><rect x="29" y="60" width="20" height="11" rx="4" fill={P} stroke="none" /></A><Ring x={39} y={65} at={[0.08]} />
    {[0, 1, 2].map((i) => <A key={i} f={move([0, 'translate(0px,0px)', 0], [0.1 + i * 0.03, 'translate(0px,0px)', 1], [0.2 + i * 0.03, 'translate(22px,-12px)', 1], [0.28 + i * 0.03, 'translate(44px,0px)', 0], [1, 'translate(44px,0px)', 0])} style={{ opacity: 0 }}><circle cx="60" cy="56" r="3.5" fill={P} stroke="none" /></A>)}
    <path d="M102 50v51h66V50" fill={S} /><path d="M98 50l8-24h58l8 24a9.25 9.25 0 0 1-18.5 0 9.25 9.25 0 0 1-18.5 0 9.25 9.25 0 0 1-18.5 0 9.25 9.25 0 0 1-18.5 0z" fill={L} /><A f={move([0, 'scale(1)'], [0.3, 'scale(1)'], [0.34, 'scale(1.18)'], [0.4, 'scale(1)'], [1, 'scale(1)'])}><rect x="110" y="68" width="20" height="16" rx="2" fill={P} stroke="none" /></A>
    <A f={move([0, 'translateX(-52px)', 0], [0.4, 'translateX(-52px)', 0], [0.45, 'translateX(-50px)', 1], [0.62, 'translateX(0px)', 1], [0.93, 'translateX(0px)', 1], [1, 'translateX(14px)', 0])}><Box x={192} y={77} s={23} on /></A><path d="M142 101V70h16v31" fill={L} /><Tick x={204} y={58} t={0.64} r={10} />
  </>,
  marketing: <>
    <A d={0.25} f={move([0, 'rotate(0deg)'], [0.2, 'rotate(-7deg)'], [0.4, 'rotate(4deg)'], [0.6, 'rotate(-3deg)'], [1, 'rotate(0deg)'])} style={about(40, 62)}><path d="M28 50h18l38-22v66L46 72H28z" fill={S} /><path d="M40 72l6 26h12l-6-25" /></A>
    {[0, 1, 2].map((i) => <A key={i} d={0.25} f={[{ opacity: 0, transform: 'translateX(-8px)' }, { opacity: 1, offset: 0.25 + i * 0.18, transform: 'none' }, { opacity: 0, transform: 'translateX(5px)' }]}><path d={`M${94 + i * 10} ${50 - i * 7}q${7 + i * 3} ${11 + i * 7} 0 ${22 + i * 14}`} stroke={P} /></A>)}
    {[[190, 24, 0.12], [212, 58, 0.3], [184, 92, 0.48]].map(([x, y, t], i) => <g key={x}><A f={come(t, 110 - x, 60 - y, 0.1)}><path d={`M${x - 20} ${y - 11}h40a5 5 0 0 1 5 5v11a5 5 0 0 1-5 5h-27l-9 7v-7h-4a5 5 0 0 1-5-5V${y - 6}a5 5 0 0 1 5-5z`} transform={`translate(${x} ${y}) scale(.72) translate(${-x} ${-y})`} fill={i === 1 ? P : S} stroke={i === 1 ? 'none' : C} /><path d={`M${x - 9} ${y}h18`} stroke={i === 1 ? L : C} /></A><Ring x={x} y={y} r={13} at={[t + 0.09]} /></g>)}
  </>,
  purchase: <>
    <Floor y={106} /><A f={move([0, 'translateX(-160px)', 0], [0.02, 'translateX(-150px)', 1], [0.18, 'translateX(4px)', 1], [0.22, 'translateX(0px)', 1], [0.8, 'translateX(0px)', 1], [0.86, 'translateX(-8px)', 1], [0.99, 'translateX(160px)', 1], [1, 'translateX(160px)', 0])}>
      <path d="M68 38h14l12 46h58l13-36H86" strokeWidth="4" />{[104, 144].map((x) => <A key={x} f={spin(3)}><circle cx={x} cy="97" r="7" /><path d={`M${x} 90v14M${x - 7} 97h14`} strokeWidth="1.6" /></A>)}
      {[[97, 58, 0.26], [118, 58, 0.36], [139, 58, 0.46], [108, 38, 0.56], [129, 38, 0.64]].map(([x, y, t], i) => <A key={i} f={[{ offset: 0, opacity: 0, transform: `translateY(${-y}px)` }, { offset: t, opacity: 0, transform: `translateY(${-y}px) rotate(-25deg)`, easing: 'cubic-bezier(.5,0,.8,.6)' }, { offset: t + 0.07, opacity: 1, transform: 'translateY(0px)' }, { offset: t + 0.09, opacity: 1, transform: 'translateY(-5px)' }, { offset: t + 0.115, opacity: 1, transform: 'translateY(0px)' }, { offset: 1, opacity: 1, transform: 'translateY(0px)' }]}><rect x={x} y={y} width="18" height="18" rx="3" fill={i % 2 ? L : P} stroke={i % 2 ? C : 'none'} /></A>)}
      <Tick x={176} y={32} t={0.7} r={11} />
    </A>
  </>,
  accounts: <>
    <A f={come(0.01, 0, 40, 0.9)}><path d="M74 10h76l18 18v82H74z" fill={S} /><path d="M150 10v18h18" /></A>
    {[[88, 30, 34], [88, 46, 62], [88, 60, 48], [88, 74, 56]].map(([x, y, w], i) => <Line key={y} d={`M${x} ${y}h${w}`} t={0.12 + i * 0.08} e={0.19 + i * 0.08} w={i ? 3 : 5} />)}<Line d="M88 94h22" t={0.44} e={0.5} c={P} w={6} />
    <A f={[{ offset: 0, opacity: 0, transform: 'scale(3.4) rotate(18deg)' }, { offset: 0.55, opacity: 0, transform: 'scale(3.4) rotate(18deg)', easing: 'cubic-bezier(.7,0,1,.6)' }, { offset: 0.62, opacity: 1, transform: 'scale(.92) rotate(0deg)' }, { offset: 0.66, opacity: 1, transform: 'scale(1) rotate(0deg)' }, { offset: 0.93, opacity: 1, transform: 'scale(1) rotate(0deg)' }, { offset: 1, opacity: 0, transform: 'scale(1) rotate(0deg)' }]}><g transform="rotate(-10 164 82)"><rect x="126" y="66" width="76" height="31" rx="6" fill={P} stroke="none" /><text x="164" y="88.5" fontSize="21" fontWeight="800" letterSpacing="1" textAnchor="middle" fill={L} stroke="none">PAID</text></g></A><Ring x={164} y={82} r={30} at={[0.62]} />
  </>,
  bank: <>
    <Floor /><path d="M22 46l36-24 36 24z" fill={S} /><path d="M20 92h76" />{[34, 50, 66, 82].map((x) => <path key={x} d={`M${x} 53v32`} strokeWidth="4.5" />)}
    {[0, 1, 2, 3, 4].map((i) => { const y = 88 - i * 13, t = 0.05 + i * 0.12; return <A key={i} f={[{ offset: 0, opacity: 0, transform: `translate(-112px,${46 - y}px)` }, { offset: t, opacity: 0, transform: `translate(-112px,${46 - y}px)`, easing: 'cubic-bezier(.2,.6,.6,1)' }, { offset: t + 0.06, opacity: 1, transform: `translate(-54px,${6 - y}px) rotate(180deg)`, easing: 'cubic-bezier(.4,0,.8,.5)' }, { offset: t + 0.12, opacity: 1, transform: 'translate(0px,0px) rotate(360deg)' }, { offset: 0.93, opacity: 1, transform: 'translate(0px,0px) rotate(360deg)' }, { offset: 1, opacity: 0, transform: 'translate(0px,0px) rotate(360deg)' }]}><rect x="148" y={y} width="44" height="12" rx="6" fill={i % 2 ? L : P} stroke={i % 2 ? C : 'none'} /></A> })}
    <A f={come(0.7, 0, 16, 0)}><circle cx="170" cy="20" r="12" fill={C} stroke="none" /><Rupee x={170} y={25} /></A><Ring x={170} y={20} r={12} at={[0.78]} />
  </>,
  hr: <>
    {[54, 108, 162].map((x, i) => <g key={x}><Person x={x} t={0.03 + i * 0.09} /><Tick x={x + 14} y={36} t={0.36 + i * 0.12} r={9} /></g>)}
    <circle cx="206" cy="34" r="17" fill={S} /><A f={spin(1)} style={about(206, 34)}><path d="M206 34v-9" /></A><A f={spin(4)} style={about(206, 34)}><path d="M206 34v-12" stroke={P} strokeWidth="2.5" /></A><path d="M24 101h192" opacity=".45" />
  </>,
  performance: <>
    <Floor />{[[62, 32, 0.04], [148, 24, 0.12], [105, 48, 0.2]].map(([x, h, t], i) => <A key={x} f={rise(t)} style={{ transformOrigin: 'bottom' }}><rect x={x} y={101 - h} width="36" height={h} rx="3" fill={i === 2 ? P : S} stroke={i === 2 ? 'none' : C} /></A>)}
    <A f={come(0.36, 0, -60, 0.6, -30)}><path d="M111 14h24v12a12 12 0 0 1-24 0zM111 17h-7c0 9 4 12 8 12M135 17h7c0 9-4 12-8 12M123 38v7M114 47h18" fill={L} /></A><Ring x={123} y={26} r={20} at={[0.45]} />
    {[[70, 22, -1], [84, 6, -1], [164, 8, 1], [180, 26, 1], [96, 34, -1], [152, 34, 1]].map(([x, y], i) => <A key={i} f={[{ offset: 0, opacity: 0, transform: `translate(${123 - x}px,${26 - y}px) scale(0)` }, { offset: 0.45, opacity: 0, transform: `translate(${123 - x}px,${26 - y}px) scale(0)`, easing: 'cubic-bezier(.1,.8,.3,1)' }, { offset: 0.56, opacity: 1, transform: 'translate(0px,0px) scale(1) rotate(180deg)', easing: 'ease-in' }, { offset: 0.82, opacity: 0, transform: `translate(0px,${34 + i * 4}px) scale(.8) rotate(420deg)` }, { offset: 1, opacity: 0, transform: 'translate(0px,40px)' }]}><path d={`M${x} ${y - 6}l1.8 4.2 4.2 1.8-4.2 1.8-1.8 4.2-1.8-4.2-4.2-1.8 4.2-1.8z`} fill={i % 2 ? C : P} stroke="none" /></A>)}
  </>,
  audit: <>
    <path d="M58 8h110v104H58z" fill={S} />{[26, 50, 74, 98].map((y, i) => <g key={y}><path d={`M88 ${y}h${[58, 42, 62, 36][i]}`} opacity=".65" /><circle cx="73" cy={y} r="6" opacity=".45" strokeWidth="2" />{i === 2 ? <A f={come(0.52, 0, 0, 0)}><rect x="64" y="63" width="98" height="22" rx="6" fill={P} stroke="none" /><path d="M73 69v6M73 80v.1" stroke={L} strokeWidth="3.5" /><path d="M88 74h62" stroke={L} /></A> : <Tick x={73} y={y} t={[0.12, 0.3, 0, 0.72][i]} />}</g>)}
    <A f={move([0, 'translate(0px,-52px)'], [0.12, 'translate(0px,-52px)'], [0.24, 'translate(-6px,-28px)'], [0.32, 'translate(0px,-28px)'], [0.44, 'translate(-4px,-2px)'], [0.5, 'translate(0px,-2px) scale(1.25)'], [0.62, 'translate(0px,-2px) scale(1.25)'], [0.7, 'translate(-4px,20px) scale(1)'], [0.8, 'translate(0px,20px)'], [0.9, 'translate(0px,0px)'], [1, 'translate(0px,-52px)'])}><circle cx="184" cy="74" r="17" fill={S} stroke={C} strokeWidth="5" /><path d="M196 87l14 14" strokeWidth="7" /></A>
  </>,
  inventory: <>
    <path d="M94 12v94M214 12v94M94 54h120M94 101h120" strokeWidth="4" />{[[102, 28, 0.06], [130, 28, 0.18], [158, 28, 0.3], [102, 75, 0.42], [130, 75, 0.52], [158, 75, 0.62], [186, 28, 0.7]].map(([x, y, t], i) => <A key={i} f={[{ offset: 0, opacity: 0, transform: `translate(${20 - x}px,${76 - y}px)` }, { offset: t, opacity: 0, transform: `translate(${20 - x}px,${76 - y}px)`, easing: 'ease-out' }, { offset: t + 0.03, opacity: 1, transform: `translate(${36 - x}px,${76 - y}px)`, easing: EASE }, { offset: t + 0.11, opacity: 1, transform: 'translate(0px,0px)' }, { offset: 0.93, opacity: 1, transform: 'translate(0px,0px)' }, { offset: 1, opacity: 0, transform: 'translate(0px,0px)' }]}><Box x={x} y={y} s={22} on={i % 2 === 0} /></A>)}
    <A d={0.2} f={[{ strokeDashoffset: 0 }, { strokeDashoffset: -14 }]} style={{ strokeDasharray: '7 7' }}><path d="M16 103h70" strokeWidth="4" /></A><path d="M52 24v12M38 36h28" /><A d={0.12} f={[{ opacity: 0.9 }, { opacity: 0.3, offset: 0.5 }, { opacity: 0.9 }]}><path d="M42 42l-8 54h36l-8-54z" fill={P} opacity=".35" stroke="none" /></A>
  </>,
  make: <>
    <A d={0.2} f={[{ strokeDashoffset: 0 }, { strokeDashoffset: -14 }]} style={{ strokeDasharray: '7 7' }}><path d="M16 104h208" strokeWidth="4" /></A>
    {[0, 1].map((i) => <A key={i} d={0.5} f={move([0, 'translateX(-20px)', 0], [0.02 + i * 0.4, 'translateX(-20px)', 0], [0.08 + i * 0.4, 'translateX(-6px)', 1], [0.4 + i * 0.4, 'translateX(62px)', 1], [0.42 + i * 0.4, 'translateX(66px)', 0], [1, 'translateX(66px)', 0])} style={i ? { opacity: 0 } : undefined}><rect x="26" y="80" width="18" height="18" rx="3" /></A>)}
    {[0, 1].map((i) => <A key={i} d={0.5} f={move([0, 'translateX(-54px)', 0], [0.12 + i * 0.4, 'translateX(-54px)', 0], [0.16 + i * 0.4, 'translateX(-48px)', 1], [0.46 + i * 0.4, 'translateX(4px)', 1], [0.54 + i * 0.4, 'translateX(16px)', 0], [1, 'translateX(16px)', 0])} style={i ? { opacity: 0 } : undefined}><Box x={196} y={76} s={22} on /></A>)}
    <rect x="80" y="26" width="82" height="75" rx="9" fill={L} /><rect x="80" y="26" width="82" height="75" rx="9" fill={S} /><Gear x={110} y={60} r={13} turns={2} /><Gear x={140} y={78} r={8} turns={-3} />
    {[0, 1, 2].map((i) => <A key={i} d={0.35} f={move([0, 'translateY(8px) scale(.4)', 0], [0.2 + i * 0.15, 'translateY(4px) scale(.7)', 0.8], [0.85, 'translateY(-14px) scale(1.3)', 0], [1, 'translateY(-14px)', 0])} style={{ opacity: 0 }}><circle cx={128 + i * 10} cy="17" r="5" fill={P} stroke="none" /></A>)}
  </>,
  service: <>
    <circle cx="80" cy="64" r="34" fill={S} /><A f={move([0, 'rotate(0deg)'], [0.08, 'rotate(0deg)'], [0.18, 'rotate(60deg)'], [0.28, 'rotate(60deg)'], [0.38, 'rotate(120deg)'], [0.48, 'rotate(120deg)'], [0.58, 'rotate(180deg)'], [1, 'rotate(180deg)'])}><path d="M80 48l14 8v16l-14 8-14-8V56z" fill={P} stroke="none" /><circle cx="80" cy="64" r="5" fill={L} stroke="none" /></A>
    <A f={move([0, 'rotate(-30deg)'], [0.08, 'rotate(-30deg)'], [0.18, 'rotate(30deg)'], [0.28, 'rotate(-30deg)'], [0.38, 'rotate(30deg)'], [0.48, 'rotate(-30deg)'], [0.58, 'rotate(30deg)'], [0.7, 'rotate(0deg)'], [0.93, 'rotate(0deg)'], [1, 'rotate(-30deg)'])} style={about(80, 64)}><path d="M99 46a26 26 0 1 0 0 36h54a18 18 0 0 0 0-36z" strokeWidth="4" /><circle cx="154" cy="64" r="6" /></A>
    {[[0.17, 0], [0.37, 1], [0.57, 2]].flatMap(([t, n]) => [-50, -15, 20].map((a) => <A key={`${n}${a}`} f={[{ offset: 0, opacity: 0 }, { offset: t, opacity: 0, transform: `rotate(${a}deg) translateY(0px)` }, { offset: t + 0.01, opacity: 1, transform: `rotate(${a}deg) translateY(0px)`, easing: 'ease-out' }, { offset: t + 0.1, opacity: 0, transform: `rotate(${a}deg) translateY(-22px)` }, { offset: 1, opacity: 0 }]} style={{ ...about(80, 64), opacity: 0 }}><path d="M80 24v-9" stroke={P} strokeWidth="3.5" /></A>))}
    <Tick x={204} y={34} t={0.66} r={15} /><Ring x={204} y={34} r={15} at={[0.74]} />
  </>,
  supplier: <>
    <A d={0.12} f={[{ strokeDashoffset: 0 }, { strokeDashoffset: 14 }]} style={{ strokeDasharray: '7 7' }}><path d="M16 105h208" opacity=".5" /></A>
    <A f={move([0, 'translateX(-170px)'], [0.2, 'translateX(3px)'], [0.24, 'translateX(0px)'], [0.78, 'translateX(0px)'], [0.83, 'translateX(4px)'], [1, 'translateX(-170px)'])}><A d={0.05} f={move([0, 'translateY(0px)'], [0.5, 'translateY(-1.2px)'], [1, 'translateY(0px)'])}><path d="M30 36h66v56H30z" fill={S} /><path d="M96 52h24l16 18v22H96z" fill={S} /><path d="M106 60h11l9 11h-20z" fill={P} stroke="none" /></A>{[52, 116].map((x) => <A key={x} f={spin(4)}><circle cx={x} cy="94" r="9" fill={L} stroke={P} strokeWidth="4" /><path d={`M${x} 88v12`} stroke={P} strokeWidth="2" /></A>)}</A>
    {[[156, 80, 0.28], [181, 80, 0.38], [206, 80, 0.48], [168, 57, 0.58], [193, 57, 0.66]].map(([x, y, t], i) => <A key={i} f={come(t, 80 - x, 52 - y, 0.5)}><Box x={x} y={y} s={21} on={i % 2 === 0} /></A>)}
  </>,
}
const ORDER = Object.keys(SCENE)
const speed = (el: Element, by: number) => el.getAnimations({ subtree: true }).forEach((a) => a.updatePlaybackRate(by))
/** The scenes start at different moments, so a page of them never moves in step. `quick` runs this scene faster, for a pointer resting on its card. */
export function Motion({ k, className, quick }: { k: string; className?: string; quick?: boolean }) {
  const ref = useRef<SVGSVGElement>(null)
  useEffect(() => { if (ref.current && !still()) speed(ref.current, quick ? 1.9 : 1) }, [quick])
  return <svg ref={ref} data-at={2600 + (ORDER.indexOf(k) * 1130) % 2600} viewBox="0 0 240 120" className={`mo ${className ?? ''}`} fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden>{SCENE[k]}</svg>
}
