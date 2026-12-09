import React, { useRef } from 'react'
import { ImageDown } from 'lucide-react'
import { descargar } from '../lib.js'

export const PALETA = ['#3A1467', '#F47220', '#7B4BB3', '#F9A66C', '#5A5A6E', '#B79BD9']
export const fmt = (v, d = 2) => (v == null ? '—' : Number(v).toLocaleString('es-EC', { maximumFractionDigits: d }))
const cut = (s, n) => (s.length > n ? s.slice(0, n - 1) + '…' : s)
// Escala 'bonita': tope y 4 intervalos con números redondos.
const nice = (max) => { const e = 10 ** Math.floor(Math.log10(max)), f = max / e, nf = [1, 2, 4, 8, 10].find((x) => x >= f) || 10, top = nf * e; return { top, ticks: [0, 0.25, 0.5, 0.75, 1].map((t) => t * top) } }
// Etiqueta en hasta 2 líneas (corta por palabras) para que no se solapen.
const lineas = (t, max) => { const w = t.split(' '), a = []; let cur = ''; for (const x of w) { if ((cur + ' ' + x).trim().length > max && cur) { a.push(cur); cur = x } else cur = (cur + ' ' + x).trim() } a.push(cur); return a.length > 2 ? [a[0], cut(a.slice(1).join(' '), max)] : a }
const FONT = "Plus Jakarta Sans Variable, Plus Jakarta Sans, Segoe UI, sans-serif"

function Legend({ series }) {
  if (series.length < 2) return null
  return <div className="legend">{series.map((s, i) => <span key={s.name}><i style={{ background: PALETA[i % PALETA.length] }} />{s.name}</span>)}</div>
}

function Grid({ ticks, sy, L, W, R }) {
  return ticks.map((t) => (<g key={t}><line x1={L} x2={W - R} y1={sy(t)} y2={sy(t)} stroke="#EEE9F4" /><text x={L - 8} y={sy(t) + 4} textAnchor="end" fontSize="12" fill="#6B6577">{fmt(t, 0)}</text></g>))
}

// Barras verticales (pocas categorías) u horizontales (etiquetas largas o muchas categorías).
export function BarChart({ c, svgRef }) {
  const n = c.series.length, max = Math.max(1, ...c.series.flatMap((s) => s.values.map((v) => v || 0)))
  const vertical = c.categories.length <= 6 && Math.max(...c.categories.map((x) => x.length)) <= 18
  if (vertical) {
    const W = 480, H = 300, L = 46, R = 10, T = 22, B = 60, gw = (W - L - R) / c.categories.length, bw = Math.min(46, (gw * 0.74) / n), lab = Math.max(7, Math.floor(gw / 8.2))
    const { top, ticks } = nice(max * 1.08), sy = (v) => T + (1 - v / top) * (H - T - B)
    return (<><Legend series={c.series} />
      <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label={c.title} fontFamily={FONT}>
        <Grid ticks={ticks} sy={sy} L={L} W={W} R={R} />
        {c.categories.map((cat, i) => (<g key={cat}>
          {c.series.map((s, k) => { const v = s.values[i] || 0, x = L + i * gw + (gw - bw * n) / 2 + k * bw
            return (<g key={s.name}><rect x={x} y={sy(v)} width={bw - 3} height={Math.max(0, H - B - sy(v))} rx="3" fill={PALETA[k % PALETA.length]}><title>{`${cat} · ${s.name}: ${fmt(v)} ${c.unit}`}</title></rect>
              <text x={x + (bw - 3) / 2} y={sy(v) - 5} textAnchor="middle" fontSize="13" fontWeight="700" fill="#1E1A29">{fmt(v, 1)}</text></g>) })}
          <text x={L + i * gw + gw / 2} y={H - B + 20} textAnchor="middle" fontSize="13" fill="#4A4458"><title>{cat}</title>{lineas(cat, lab).map((ln, k) => <tspan key={k} x={L + i * gw + gw / 2} dy={k ? 15 : 0}>{ln}</tspan>)}</text></g>))}
      </svg></>)
  }
  const rowH = Math.max(16 * n + 14, 36), left = 186, W = 480, H = c.categories.length * rowH + 16, sx = (v) => ((v || 0) / max) * (W - left - 46)
  return (<><Legend series={c.series} />
    <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label={c.title} fontFamily={FONT}>
      {c.categories.map((cat, i) => (<g key={cat} transform={`translate(0 ${i * rowH + 6})`}>
        <text x={left - 8} textAnchor="end" fontSize="12.5" fill="#1E1A29"><title>{cat}</title>{lineas(cat, 22).map((ln, q, arr) => <tspan key={q} x={left - 8} y={rowH / 2 - 2 + (q - (arr.length - 1) / 2) * 14}>{ln}</tspan>)}</text>
        {c.series.map((s, k) => (<g key={s.name}>
          <rect x={left} y={k * 16 + 1} width={Math.max(0, sx(s.values[i]))} height="13" rx="3" fill={PALETA[k % PALETA.length]}><title>{`${cat} · ${s.name}: ${fmt(s.values[i])} ${c.unit}`}</title></rect>
          <text x={left + sx(s.values[i]) + 6} y={k * 16 + 12} fontSize="12.5" fontWeight="700" fill="#1E1A29">{fmt(s.values[i], 1)}</text></g>))}</g>))}
      <line x1={left} y1="0" x2={left} y2={H} stroke="#E4DFEC" /></svg></>)
}

export function LineChart({ c, svgRef }) {
  const W = 480, H = 290, L = 46, R = 22, T = 24, B = 46
  const all = c.series.flatMap((s) => s.values.filter((v) => v != null)), { top: max, ticks } = nice(Math.max(1, ...all) * 1.1)
  const sx = (i) => L + (c.categories.length === 1 ? (W - L - R) / 2 : (i / (c.categories.length - 1)) * (W - L - R)), sy = (v) => T + (1 - v / max) * (H - T - B)
  return (<><Legend series={c.series} />
    <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label={c.title} fontFamily={FONT}>
      <Grid ticks={ticks} sy={sy} L={L} W={W} R={R} />
      {c.categories.map((cat, i) => <text key={cat} x={sx(i)} y={H - 16} textAnchor="middle" fontSize="13" fill="#4A4458">{cut(cat, 12)}</text>)}
      {c.series.map((s, k) => {
        const pts = s.values.map((v, i) => (v == null ? null : [sx(i), sy(v)])), d = pts.filter(Boolean).map((p, i) => (i ? 'L' : 'M') + p[0] + ' ' + p[1]).join(' ')
        return (<g key={s.name}><path d={d} fill="none" stroke={PALETA[k % PALETA.length]} strokeWidth="2.5" strokeLinejoin="round" />
          {pts.map((p, i) => p && (<g key={i}><circle cx={p[0]} cy={p[1]} r="4.5" fill="#fff" stroke={PALETA[k % PALETA.length]} strokeWidth="2.5"><title>{`${s.name} · ${c.categories[i]}: ${fmt(s.values[i])} ${c.unit}`}</title></circle>
            {c.series.length <= 2 && <text x={p[0]} y={p[1] - 10} textAnchor="middle" fontSize="13" fontWeight="700" fill="#1E1A29">{fmt(s.values[i], 1)}</text>}</g>))}</g>)
      })}</svg></>)
}

export function PieChart({ c, svgRef }) {
  const vals = c.series[0].values.map((v) => v || 0), tot = vals.reduce((a, b) => a + b, 0) || 1, R = 90, cx = 110, cy = 110
  let ang = -Math.PI / 2
  const arcs = vals.map((v, i) => {
    const a = (v / tot) * Math.PI * 2, x1 = cx + R * Math.cos(ang), y1 = cy + R * Math.sin(ang); ang += a
    const x2 = cx + R * Math.cos(ang), y2 = cy + R * Math.sin(ang)
    const d = vals.filter((x) => x > 0).length === 1 ? `M${cx - R} ${cy}a${R} ${R} 0 1 0 ${2 * R} 0a${R} ${R} 0 1 0 ${-2 * R} 0` : `M${cx} ${cy}L${x1} ${y1}A${R} ${R} 0 ${a > Math.PI ? 1 : 0} 1 ${x2} ${y2}Z`
    return <path key={i} d={d} fill={PALETA[i % PALETA.length]} stroke="#fff" strokeWidth="2"><title>{`${c.categories[i]}: ${fmt(v)} (${fmt((v / tot) * 100, 1)}%)`}</title></path>
  })
  return (
    <div style={{ display: 'flex', gap: 20, alignItems: 'center', flexWrap: 'wrap' }}>
      <svg ref={svgRef} viewBox="0 0 220 220" width="210" role="img" aria-label={c.title} fontFamily={FONT}>{arcs}<circle cx={cx} cy={cy} r="52" fill="#fff" />
        <text x={cx} y={cy - 2} textAnchor="middle" fontSize="22" fontWeight="800" fill="#3A1467">{fmt(tot, 0)}</text><text x={cx} y={cy + 16} textAnchor="middle" fontSize="11" fill="#6B6577">total</text></svg>
      <div style={{ fontSize: 13, display: 'grid', gap: 4 }}>{c.categories.map((cat, i) => (
        <div key={cat}><i style={{ display: 'inline-block', width: 10, height: 10, background: PALETA[i % PALETA.length], borderRadius: 3, marginRight: 8 }} />{cat}: <b>{fmt(vals[i])}</b> <span style={{ color: '#6B6577' }}>({fmt((vals[i] / tot) * 100, 1)} %)</span></div>))}</div>
    </div>)
}

function svgAPng(svg, nombre) {
  const xml = new XMLSerializer().serializeToString(svg), vb = svg.viewBox.baseVal, esc = 2.5
  const img = new Image(); img.onload = () => {
    const cv = document.createElement('canvas'); cv.width = vb.width * esc; cv.height = vb.height * esc
    const g = cv.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, cv.width, cv.height); g.drawImage(img, 0, 0, cv.width, cv.height)
    cv.toBlob((b) => { const u = URL.createObjectURL(b), a = document.createElement('a'); a.href = u; a.download = nombre; a.click(); setTimeout(() => URL.revokeObjectURL(u), 1000) })
  }
  img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(xml.includes('xmlns=') ? xml : xml.replace('<svg', '<svg xmlns="http://www.w3.org/2000/svg"'))
}

export function Chart({ c }) {
  const ref = useRef(null), Cmp = c.kind === 'line' ? LineChart : c.kind === 'pie' ? PieChart : BarChart
  return (<div className="card"><h4><span>{c.title}{c.unit ? <small> · {c.unit}</small> : null}</span>
    <button className="iconbtn" style={{ width: 32, height: 32 }} aria-label="Descargar gráfico como imagen" title="Descargar PNG" onClick={() => ref.current && svgAPng(ref.current, c.title.replace(/[^\w]+/g, '_') + '.png')}><ImageDown size={17} /></button></h4>
    <Cmp c={c} svgRef={ref} /></div>)
}
