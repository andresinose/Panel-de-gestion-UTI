import React, { useMemo, useState } from 'react'
import { ChartColumn, Table2, ShieldCheck, Download, X, FileSpreadsheet, FileText, Presentation, Layers, Info } from 'lucide-react'
import { Chart, fmt } from './a2ui/Charts.jsx'
import DataTable from './a2ui/DataTable.jsx'
import TraceView from './TraceView.jsx'

const TABS = { graf: ['Gráfico', ChartColumn], tabla: ['Tabla', Table2], traza: ['Traza', ShieldCheck], export: ['Exportar', Download] }
const ICON_ACC = { export_xlsx: FileSpreadsheet, report_docx: FileText, report_pptx: Presentation }

function Filtros({ ctrl, onRerun, busy }) {
  const [vals, setVals] = useState(() => Object.fromEntries(ctrl.selectors.map((s) => [s.dim, s.value])))
  if (!ctrl.selectors.length) return null
  const cambiar = (dim, v) => {
    const f = { ...vals, [dim]: v }; setVals(f)
    onRerun(ctrl.tool, { ...ctrl.args, filters: { ...(ctrl.args.filters || {}), ...Object.fromEntries(Object.entries(f).map(([k, x]) => [k, x === '(todos)' ? null : x])) } })
  }
  return (<div className="card"><h4>Filtros <small>recalculan sin consultar al modelo</small></h4>
    <div className="filters">{ctrl.selectors.map((s) => (<label key={s.dim}>{s.label}<select value={vals[s.dim]} disabled={busy} onChange={(e) => cambiar(s.dim, e.target.value)}>{s.options.map((o) => <option key={o}>{o}</option>)}</select></label>))}</div></div>)
}

export function DownloadCard({ c }) {
  const I = c.kind === 'xlsx' ? FileSpreadsheet : c.kind === 'pptx' ? Presentation : FileText
  return (<div className="dl"><div className="t"><span className="ico"><I size={20} /></span><div><b>{c.label}</b><small>{c.filename}</small></div></div>
    <div style={{ display: 'grid', gap: 8, justifyItems: 'end' }}><a className="btn primary" href={c.url} download={c.filename}><Download size={16} />Descargar</a>
      {c.checks?.length > 0 && <ul className="checks">{c.checks.map((k) => <li key={k}>✓ {k}</li>)}</ul>}</div></div>)
}

export default function Evidence({ msg, comps, tab, setTab, onRerun, onAction, busy, error, open, onClose, titulo, fuente }) {
  const charts = comps.filter((c) => c.type === 'chart' || c.type === 'kpi'), tables = comps.filter((c) => c.type === 'table')
  const ctrl = comps.find((c) => c.type === 'controls'), downloads = comps.filter((c) => c.type === 'download')
  const disponibles = useMemo(() => [charts.length && 'graf', tables.length && 'tabla', msg?.traza && 'traza', (ctrl || downloads.length) && 'export'].filter(Boolean), [comps, msg])
  const actual = disponibles.includes(tab) ? tab : disponibles[0]
  return (
    <aside className={'evidence' + (open ? ' open' : '')} aria-label="Evidencia de la respuesta">
      <div className="evhead"><div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
        <h3><Layers size={17} />Evidencia de la respuesta</h3><button className="iconbtn only-mobile-wide" style={{ width: 32, height: 32 }} onClick={onClose} aria-label="Cerrar panel"><X size={18} /></button></div>
        {titulo && <p title={titulo} style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{titulo}</p>}</div>
      {!msg || !disponibles.length ? (
        <div className="evempty"><span className="ring"><ChartColumn size={26} /></span><b>Gráficos, tablas y traza</b>
          <span>Cuando una respuesta incluya datos, aquí verá el gráfico, la tabla, los filtros y la traza de revisión.</span></div>
      ) : (<>
        <div className="tabs" role="tablist">{disponibles.map((k) => { const [l, I] = TABS[k]; return (<button key={k} role="tab" aria-selected={actual === k} onClick={() => setTab(k)}><I size={15} />{l}</button>) })}</div>
        <div className="evbody" role="tabpanel">
          {actual === 'graf' && (<>{ctrl && <Filtros key={JSON.stringify(ctrl.args)} ctrl={ctrl} onRerun={onRerun} busy={busy} />}
            {busy && <span className="status">Actualizando…</span>}{error && <span className="err">{error}</span>}
            {charts.map((c, i) => c.type === 'kpi' ? (<div className="card" key={i}><h4>{c.label}</h4><div className="kpi">{fmt(c.value)} <small>{c.unit}</small></div></div>) : <Chart key={i} c={c} />)}</>)}
          {actual === 'tabla' && tables.map((c, i) => <DataTable key={i + (c.result_id || '')} c={c} />)}
          {actual === 'traza' && <TraceView traza={msg.traza} metricas={msg.metricas} />}
          {actual === 'export' && (<>
            {ctrl && (<div className="card"><h4>Generar entregable <small>con los filtros actuales</small></h4>
              <div style={{ display: 'grid', gap: 8 }}>{ctrl.buttons.map((b) => { const I = ICON_ACC[b.action] || FileText
                return (<button key={b.action} className={'btn' + (b.action === 'report_docx' ? ' primary' : '')} disabled={!b.enabled || busy} title={b.hint} onClick={() => onAction(b.action, ctrl)} style={{ justifyContent: 'flex-start' }}><I size={16} />{b.label}</button>) })}</div>
              {busy && <p className="status">Generando y comprobando el archivo…</p>}{error && <p className="err">{error}</p>}</div>)}
            {downloads.map((c, i) => <DownloadCard key={i} c={c} />)}</>)}
        </div>
        <div className="sealbar"><Info size={15} style={{ flex: 'none', marginTop: 2 }} /><span>{fuente ? <>Fuente: {fuente}</> : 'Cifras calculadas por herramientas deterministas y verificadas antes de mostrarse.'}</span></div></>)}
    </aside>)
}
