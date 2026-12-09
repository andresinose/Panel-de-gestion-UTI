import React, { useEffect, useState } from 'react'
import { ExternalLink, ShieldCheck, X } from 'lucide-react'
import { audit } from './api.js'
import TraceView from './TraceView.jsx'
import { hora } from './lib.js'

const TABS = [['resumen', 'Resumen'], ['trazas', 'Trazas'], ['actividad', 'Actividad'], ['nominal', 'Consultas nominales'], ['verif', 'Verificaciones'], ['contexto', 'Contexto y caché']]
const Conv = ({ id }) => (id ? <a href={'#/c/' + id} className="btn sm ghost"><ExternalLink size={14} />Conversación</a> : <span style={{ color: 'var(--muted)' }}>—</span>)
const Riesgo = ({ r }) => <span className={'risk ' + r}>{r}</span>
const Estado = ({ e }) => <span className={'pill ' + (e === 'Lista' ? 'ok' : e === 'Detenida' ? 'bad' : 'warn')}>{e}</span>
const Stat = ({ label, value, tone }) => <div className={'stat ' + (tone || '')}><b>{value ?? '—'}</b><span>{label}</span></div>

function Resumen({ f }) {
  const [d, setD] = useState(null)
  useEffect(() => { audit('summary', f).then(setD) }, [f.desde, f.hasta])
  if (!d) return <div className="skel" />
  const b = d.balance, e = b.por_estado, tot = Math.max(1, b.trazas)
  const max = Math.max(1, ...d.riesgo.matriz.flatMap((m) => [m.bajo, m.medio, m.alto]))
  const heat = (v, rgb) => ({ background: v ? `rgba(${rgb},${0.14 + 0.62 * (v / max)})` : 'transparent', color: v ? '#1E1A29' : 'var(--muted)' })
  return (<>
    <div className="stats">
      <Stat label="Trazas registradas" value={b.trazas} /><Stat label="Resueltas (Lista)" value={b.pct_listas != null ? b.pct_listas + ' %' : '—'} tone="ok" />
      <Stat label="Detenidas" value={e.Detenida} tone={e.Detenida ? 'bad' : ''} /><Stat label="Sin dato" value={e['Sin dato']} tone={e['Sin dato'] ? 'warn' : ''} />
      <Stat label="Alertas (hallazgos)" value={b.alertas} /><Stat label="Consultas nominales" value={d.consultas_nominales} />
      <Stat label="Fallos de verificación" value={d.fallos_verificacion.total} tone={d.fallos_verificacion.total ? 'bad' : ''} /><Stat label="Aciertos de caché" value={b.aciertos_cache_herramientas} /></div>
    <div className="card"><h4>Estado de las consultas</h4>
      <div className="stack" role="img" aria-label={`Lista ${e.Lista}, detenida ${e.Detenida}, sin dato ${e['Sin dato']}`}><i className="l" style={{ width: (e.Lista / tot) * 100 + '%' }} /><i className="d" style={{ width: (e.Detenida / tot) * 100 + '%' }} /><i className="s" style={{ width: (e['Sin dato'] / tot) * 100 + '%' }} /></div>
      <div className="legend"><span><i style={{ background: 'var(--ok)' }} />Lista {e.Lista}</span><span><i style={{ background: 'var(--bad)' }} />Detenida {e.Detenida}</span><span><i style={{ background: 'var(--o-500)' }} />Sin dato {e['Sin dato']}</span>
        <span style={{ marginLeft: 'auto' }}>Pasos: {b.pasos.ejecutado} ejecutados · {b.pasos.omitido} omitidos · {b.pasos.detenido} detenidos</span></div></div>
    <div className="grid2">
      <div className="card"><h4>Matriz de riesgo <small>herramienta × nivel</small></h4><div className="tablewrap"><table className="heat"><thead><tr><th>Herramienta</th><th>Bajo</th><th>Medio</th><th>Alto</th><th>Total</th></tr></thead>
        <tbody>{d.riesgo.matriz.map((m) => (<tr key={m.herramienta}><td>{m.herramienta}</td><td className="h" style={heat(m.bajo, '31,107,67')}>{m.bajo}</td><td className="h" style={heat(m.medio, '244,114,32')}>{m.medio}</td><td className="h" style={heat(m.alto, '163,35,27')}>{m.alto}</td><td className="num">{m.total}</td></tr>))}</tbody></table></div></div>
      <div className="card"><h4>Tiempos de ejecución</h4><div className="tablewrap"><table><thead><tr><th>Herramienta</th><th>Ejecuciones</th><th>Prom. (ms)</th><th>Máx. (ms)</th></tr></thead>
        <tbody>{d.tiempos.length ? d.tiempos.map((t) => <tr key={t.herramienta}><td>{t.herramienta}</td><td className="num">{t.n}</td><td className="num">{t.prom_ms}</td><td className="num">{t.max_ms}</td></tr>) : <tr><td colSpan="4" style={{ color: 'var(--muted)' }}>Sin mediciones todavía.</td></tr>}</tbody></table></div></div></div>
  </>)
}

function Trazas({ f }) {
  const [flt, setFlt] = useState({ estado: '', riesgo: '', herramienta: '', q: '' }), [off, setOff] = useState(0), [d, setD] = useState(null), [det, setDet] = useState(null)
  useEffect(() => { audit('traces', { ...f, ...flt, offset: off, limit: 25 }).then(setD) }, [f.desde, f.hasta, flt, off])
  const set = (k) => (e) => { setFlt({ ...flt, [k]: e.target.value }); setOff(0) }
  return (<>
    <div className="filters" style={{ marginBottom: 12 }}>
      <select value={flt.estado} onChange={set('estado')} aria-label="Estado"><option value="">Estado: todos</option><option>Lista</option><option>Detenida</option><option>Sin dato</option></select>
      <select value={flt.riesgo} onChange={set('riesgo')} aria-label="Riesgo"><option value="">Riesgo: todos</option><option>bajo</option><option>medio</option><option>alto</option></select>
      <select value={flt.herramienta} onChange={set('herramienta')} aria-label="Herramienta"><option value="">Herramienta: todas</option>
        {['query_metric', 'compare_periods', 'resolve_entity', 'get_person', 'search_documents', 'summarize_document', 'build_docx', 'build_xlsx', 'build_pptx'].map((x) => <option key={x}>{x}</option>)}</select>
      <input className="field" placeholder="Buscar en la traza…" value={flt.q} onChange={set('q')} aria-label="Buscar" /></div>
    {!d ? <div className="skel" /> : (<div className="card"><div className="tablewrap" style={{ maxHeight: 'none' }}><table>
      <thead><tr><th>Fecha</th><th>Herramienta</th><th>Estado</th><th>Riesgo</th><th>ms</th><th>Hallazgo</th><th></th></tr></thead>
      <tbody>{d.items.map((t) => (<tr key={t.trace_id}><td style={{ whiteSpace: 'nowrap' }}>{hora(t.creada)}</td><td>{t.herramienta}{t.cache_hit ? ' · caché' : ''}</td><td><Estado e={t.estado} /></td><td><Riesgo r={t.riesgo} /></td>
        <td className="num">{t.duracion_ms ?? '—'}</td><td style={{ maxWidth: 300 }}>{t.primer_hallazgo || '—'}</td>
        <td style={{ whiteSpace: 'nowrap' }}><button className="btn sm" onClick={async () => setDet(await audit('traces/' + t.trace_id))}><ShieldCheck size={14} />Ver traza</button> <Conv id={t.conversation_id} /></td></tr>))}</tbody></table></div>
      <div className="pager"><span>{d.total} trazas</span><button className="btn sm" disabled={off === 0} onClick={() => setOff(Math.max(0, off - 25))} aria-label="Anterior">‹</button>
        <span>{Math.floor(off / 25) + 1} / {Math.max(1, Math.ceil(d.total / 25))}</span><button className="btn sm" disabled={off + 25 >= d.total} onClick={() => setOff(off + 25)} aria-label="Siguiente">›</button></div></div>)}
    {det && (<aside className="drawer" aria-label="Detalle de la traza"><header><div><b>{det.traza.herramienta}</b><div style={{ fontSize: 12, color: 'var(--muted)' }}>{hora(det.traza.creada)} · {det.conversacion_titulo || det.conversation_id || 'sin conversación'}</div></div>
      <div style={{ display: 'flex', gap: 6 }}><Conv id={det.conversation_id} /><button className="iconbtn" onClick={() => setDet(null)} aria-label="Cerrar"><X size={18} /></button></div></header>
      <div className="inner"><div style={{ fontSize: 12, color: 'var(--muted)' }}>result_id: {det.result_id || '—'}</div><TraceView traza={det.traza} metricas={null} /></div></aside>)}
  </>)
}

function Lista({ path, f, cols, vacio }) {
  const [d, setD] = useState(null)
  useEffect(() => { audit(path, f).then(setD) }, [path, f.desde, f.hasta])
  if (!d) return <div className="skel" />
  const items = d.items || d
  if (!items.length) return <div className="card" style={{ color: 'var(--muted)' }}>{vacio}</div>
  return <div className="card"><div className="tablewrap" style={{ maxHeight: 'none' }}><table><thead><tr>{cols.map(([, h]) => <th key={h}>{h}</th>)}<th></th></tr></thead>
    <tbody>{items.map((r, i) => <tr key={i}>{cols.map(([k, , fn]) => <td key={k}>{fn ? fn(r) : String(r[k] ?? '')}</td>)}<td><Conv id={r.conversation_id} /></td></tr>)}</tbody></table></div></div>
}

function Actividad({ f }) {
  const [d, setD] = useState(null)
  useEffect(() => { audit('activity', f).then(setD) }, [f.desde, f.hasta])
  if (!d) return <div className="skel" />
  if (!d.length) return <div className="card" style={{ color: 'var(--muted)' }}>Sin actividad en el rango.</div>
  return <div className="card"><ul className="feed">{d.map((r, i) => (<li key={i}><span className="t">{hora(r.ts)}</span><span className={'pt ' + r.tipo} aria-hidden="true" />
    <div><b>{r.titulo}</b>{r.detalle ? <div style={{ color: 'var(--ink-2)' }}>{r.detalle}</div> : null}<div style={{ color: 'var(--muted)', fontSize: 12 }}>{r.tipo}{r.duracion_ms != null ? ` · ${r.duracion_ms} ms` : ''}</div></div>
    <span style={{ display: 'flex', gap: 6, alignItems: 'center' }}><Riesgo r={r.riesgo} /><Conv id={r.conversation_id} /></span></li>))}</ul></div>
}

function Contexto({ f }) {
  const [d, setD] = useState(null)
  useEffect(() => { audit('context', f).then(setD) }, [f.desde, f.hasta])
  if (!d) return <div className="skel" />
  return (<>
    <div className="stats"><Stat label="Llamadas al modelo" value={d.llamadas_llm} /><Stat label="Aciertos de caché de respuestas" value={d.eventos?.cache_respuesta || 0} tone="ok" />
      <Stat label="Resúmenes rodantes" value={d.eventos?.resumen_rodante || 0} /><Stat label="Llamadas con recorte" value={d.llamadas_con_recorte || 0} tone={d.llamadas_con_recorte ? 'warn' : ''} /></div>
    <div className="card"><h4>Uso de la ventana por fase <small>límite 8132 tokens</small></h4>{d.por_fase.length ? d.por_fase.map((x) => (
      <div key={x.fase} style={{ marginBottom: 12 }}><div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13 }}><b>{x.fase}</b><span>{x.llamadas} llamadas · entrada prom. {x.entrada_prom} tok · máx. {x.pct_max} %</span></div>
        <div className="bar" role="progressbar" aria-valuenow={x.pct_prom} aria-valuemin="0" aria-valuemax="100"><i style={{ width: Math.min(100, x.pct_prom) + '%' }} /></div></div>)) : <span style={{ color: 'var(--muted)' }}>Sin llamadas registradas.</span>}</div>
    <div className="card"><h4>Últimas llamadas · tokens por bloque</h4><div className="tablewrap" style={{ maxHeight: 'none' }}><table><thead><tr><th>Hora</th><th>Fase</th><th>Entrada</th><th>% ventana</th><th>Bloques (tok)</th><th>Recortes</th><th></th></tr></thead>
      <tbody>{d.recientes.map((r, i) => <tr key={i}><td style={{ whiteSpace: 'nowrap' }}>{hora(r.ts)}</td><td>{r.fase}</td><td className="num">{r.entrada}</td><td className="num">{r.pct_ventana}</td>
        <td style={{ fontSize: 12 }}>{Object.entries(r.bloques).map(([k, v]) => `${k}: ${v}`).join(' · ')}</td><td>{r.recortes || '—'}</td><td><Conv id={r.conversation_id} /></td></tr>)}</tbody></table></div></div></>)
}

export default function Audit() {
  const [tab, setTab] = useState('resumen'), [desde, setDesde] = useState(''), [hasta, setHasta] = useState('')
  const f = { desde, hasta }
  return (
    <div className="page">
      <div className="auditbar">
        <div><h1>Panel de auditoría</h1><p className="sub">Trazas, riesgos, consultas nominales, verificaciones y consumo de contexto. Solo lectura.</p></div>
        <div className="filters"><label>Desde<input className="field" type="date" value={desde} onChange={(e) => setDesde(e.target.value)} /></label><label>Hasta<input className="field" type="date" value={hasta} onChange={(e) => setHasta(e.target.value)} /></label></div></div>
      <div className="tabs" role="tablist" style={{ padding: 0 }}>{TABS.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}</button>)}</div>
      {tab === 'resumen' && <Resumen f={f} />}
      {tab === 'trazas' && <Trazas f={f} />}
      {tab === 'actividad' && <Actividad f={f} />}
      {tab === 'nominal' && <Lista path="nominal" f={f} vacio="No hay consultas nominales registradas." cols={[['ts', 'Hora', (r) => hora(r.ts)], ['consulta', 'Consulta'], ['rol', 'Rol', (r) => r.rol || '—'], ['docente_id', 'Docente (id interno)', (r) => r.docente_id || '(varias/ninguna)'], ['campos', 'Campos entregados'], ['filas', 'Coincidencias']]} />}
      {tab === 'verif' && <Lista path="verifications" f={f} vacio="Sin fallos de verificación." cols={[['ts', 'Hora', (r) => hora(r.ts)], ['verificador', 'Verificador'], ['motivo', 'Motivo'], ['mensaje', 'Consulta']]} />}
      {tab === 'contexto' && <Contexto f={f} />}
    </div>)
}
