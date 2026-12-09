import React, { useMemo, useState } from 'react'
import { FileDown, Search } from 'lucide-react'
import { fmt } from './Charts.jsx'
import { descargar } from '../lib.js'

// Tabla interactiva: orden, filtro, paginación y CSV (los datos completos vienen del result_id).
export default function DataTable({ c }) {
  const [q, setQ] = useState(''), [sort, setSort] = useState(null), [page, setPage] = useState(0)
  const rows = useMemo(() => {
    let r = c.rows.filter((row) => !q || row.some((x) => String(x ?? '').toLowerCase().includes(q.toLowerCase())))
    if (sort) r = [...r].sort((a, b) => { const x = a[sort.i], y = b[sort.i]; if (x == null) return 1; if (y == null) return -1
      return (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y))) * sort.d })
    return r
  }, [c.rows, q, sort])
  const pages = Math.max(1, Math.ceil(rows.length / c.page_size)), p = Math.min(page, pages - 1)
  const csv = () => descargar(c.title.replace(/[^\w]+/g, '_') + '.csv', '\ufeff' + [c.columns, ...rows].map((r) => r.map((x) => `"${String(x ?? '').replaceAll('"', '""')}"`).join(';')).join('\n'), 'text/csv;charset=utf-8')
  return (
    <div className="card">
      <div className="tbltools"><h4 style={{ margin: 0 }}>{c.title}</h4>
        <div style={{ display: 'flex', gap: 8 }}>
          <label style={{ position: 'relative' }}><span className="sr-only">Filtrar tabla</span><Search size={15} style={{ position: 'absolute', left: 9, top: 11, color: '#6B6577' }} />
            <input className="field" style={{ paddingLeft: 30, width: 150 }} placeholder="Filtrar…" value={q} onChange={(e) => { setQ(e.target.value); setPage(0) }} /></label>
          <button className="btn sm" onClick={csv} title="Descargar CSV"><FileDown size={15} />CSV</button></div></div>
      <div className="tablewrap"><table><thead><tr>{c.columns.map((h, i) => (
        <th key={h} onClick={() => setSort(sort?.i === i ? { i, d: -sort.d } : { i, d: 1 })} aria-sort={sort?.i === i ? (sort.d > 0 ? 'ascending' : 'descending') : 'none'}>{h.replaceAll('_', ' ')}{sort?.i === i ? (sort.d > 0 ? ' ▲' : ' ▼') : ''}</th>))}</tr></thead>
        <tbody>{rows.slice(p * c.page_size, (p + 1) * c.page_size).map((r, i) => (<tr key={i}>{r.map((x, k) => <td key={k} className={typeof x === 'number' ? 'num' : ''}>{typeof x === 'number' ? fmt(x) : x ?? '—'}</td>)}</tr>))}</tbody></table></div>
      <div className="pager"><span>{rows.length} filas</span><button className="btn sm" disabled={p === 0} onClick={() => setPage(p - 1)} aria-label="Página anterior">‹</button><span>{p + 1} / {pages}</span>
        <button className="btn sm" disabled={p >= pages - 1} onClick={() => setPage(p + 1)} aria-label="Página siguiente">›</button></div>
    </div>)
}
