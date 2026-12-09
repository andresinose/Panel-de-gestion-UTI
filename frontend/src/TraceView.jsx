import React from 'react'
import { CircleCheck, CircleX, CircleMinus, TriangleAlert, Clock } from 'lucide-react'

const ICON = { ejecutado: CircleCheck, detenido: CircleX, omitido: CircleMinus }

// Traza de revisión (SPEC §6.5): línea de tiempo de pasos, hallazgos con riesgo, balance y consumo de contexto.
export default function TraceView({ traza, metricas }) {
  if (!traza) return null
  const b = traza.balance, ok = traza.estado === 'Lista'
  return (
    <div style={{ display: 'grid', gap: 14 }}>
      <div className="chips" style={{ margin: 0 }}>
        <span className={'pill ' + (ok ? 'ok' : traza.estado === 'Detenida' ? 'bad' : 'warn')}>{traza.estado}</span>
        <span className="pill neutral">{b.ejecutados}/{b.total} pasos</span>
        <span className="pill neutral">{b.alertas} alerta(s)</span>
        {traza.duracion_ms != null && <span className="pill neutral"><Clock size={12} />{traza.duracion_ms} ms</span>}
        {traza.cache_hit && <span className="pill">caché</span>}
      </div>
      <ol className="timeline">{traza.pasos.map((p) => { const I = ICON[p.estado] || CircleMinus
        return (<li key={p.nombre}><span className={'dot ' + p.estado}><I size={16} aria-hidden="true" /></span>
          <div><b>{p.nombre}</b> <span className="sr-only">{p.estado}</span><small>{p.fuente || p.nota || p.evidencia}</small></div></li>) })}</ol>
      {traza.hallazgos.length > 0 && (<div><h4 style={{ fontSize: 13, marginBottom: 8 }}>Hallazgos</h4>
        <ul className="finds">{traza.hallazgos.map((h, i) => (<li key={i}><span className={'risk ' + h.riesgo}>{h.riesgo}</span><span>{h.motivo}{h.evidencia ? <><br /><small style={{ color: 'var(--muted)' }}>{h.evidencia}</small></> : null}</span></li>))}</ul></div>)}
      {metricas?.length > 0 && (<div><h4 style={{ fontSize: 13, marginBottom: 8 }}>Consumo de contexto del modelo</h4>
        {metricas.map((m, i) => (<div key={i} style={{ marginBottom: 8, fontSize: 12 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between' }}><span>{m.fase} · {m.entrada} + {m.salida_max} tok</span><b>{m.pct_ventana}% de la ventana</b></div>
          <div className="bar" role="progressbar" aria-valuenow={m.pct_ventana} aria-valuemin="0" aria-valuemax="100"><i style={{ width: Math.min(100, m.pct_ventana) + '%' }} /></div></div>))}</div>)}
    </div>)
}
