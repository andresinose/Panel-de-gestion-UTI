import React, { useEffect, useState } from 'react'
import { ArrowDownRight, ArrowUpRight, ChevronRight, Layers } from 'lucide-react'
import { overview } from './api.js'
import { Chart, fmt } from './a2ui/Charts.jsx'

// Resumen institucional: indicadores y gráficos clave (mismas herramientas verificadas que el chat).
export default function Resumen({ onAsk }) {
  const [d, setD] = useState(null), [err, setErr] = useState('')
  useEffect(() => { overview().then(setD).catch(() => setErr('No se pudo cargar el resumen.')) }, [])
  return (
    <div className="page">
      <div><h1>Resumen institucional · Planta docente</h1>
        <p className="sub">{d ? <>Periodo {d.periodo_actual}{d.periodo_previo ? ` frente a ${d.periodo_previo}` : ''} · datos v{d.version_datos}</> : 'Cargando indicadores…'}</p></div>
      {err && <div className="card err">{err}</div>}
      {!d && !err && <div className="kpis">{[0, 1, 2, 3].map((i) => <div key={i} className="skel" />)}</div>}
      {d && (<>
        <section className="kpis" aria-label="Indicadores clave">{d.kpis.map((k) => (
          <button key={k.key} className="kcard" onClick={() => onAsk(k.question)} title="Preguntar en el chat sobre este indicador">
            <span className="lab">{k.label}</span><span className="val">{fmt(k.value, k.decimals)}{k.unit.startsWith('%') ? ' %' : ''}</span>
            <span className="dlt">{k.delta_pct == null ? '' : <>{k.delta_pct >= 0 ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}{fmt(Math.abs(k.delta_pct), 1)} % vs {k.previo}</>}</span>
            <span className="dlt" style={{ marginTop: -2 }}>{k.unit.startsWith('%') ? k.unit : k.unit}<ChevronRight size={13} style={{ marginLeft: 'auto' }} /></span></button>))}</section>
        <section className="grid2" aria-label="Distribución">{d.charts.map((c) => <Chart key={c.title} c={c} />)}</section>
        <p className="sub" style={{ fontSize: 12, display: 'flex', gap: 6, alignItems: 'flex-start' }}><Layers size={14} style={{ marginTop: 2, flex: 'none' }} />Fuente: {d.fuentes.join('; ')}. Las calificaciones promedio excluyen valores 0 («sin evaluar»). Seleccione un indicador para consultarlo en el chat.</p>
      </>)}
    </div>)
}
