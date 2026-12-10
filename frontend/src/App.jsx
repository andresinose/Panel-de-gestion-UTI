import React, { useEffect, useMemo, useRef, useState } from 'react'
import { BookOpen, ChartColumn, Filter, Check, FileText, LayoutDashboard, Layers, LogOut, Menu, Trash2, MessageSquare, PanelRightOpen, Plus, Scale, Send, ShieldCheck, Users, Lock, Sparkles } from 'lucide-react'
import Audit from './Audit.jsx'
import Resumen from './Resumen.jsx'
import Evidence, { DownloadCard } from './Evidence.jsx'
import ConfirmarInforme from './ConfirmarInforme.jsx'
import EntrevistaDocumento from './EntrevistaDocumento.jsx'
import { chatStream, listConvs, openConv, getRoles, rerun, deliver, deleteConv, deleteAll, confirmarSolicitud, cancelarSolicitud, responderEntrevista } from './api.js'
import { fmt } from './a2ui/Charts.jsx'
import Markdown from './Markdown.jsx'
import { filtrosDe, grupoFecha, iniciales, limpiarTexto, parseTexto } from './lib.js'

const SUGERENCIAS = [
  { k: 'Docentes', I: Users, q: '¿Cuántos docentes hay en el periodo A26 por sede?' },
  { k: 'Comparar periodos', I: Scale, q: 'Compara docentes a tiempo completo vs. parcial entre B25 y A26' },
  { k: 'Investigación', I: BookOpen, q: '¿Qué carreras tienen más horas de investigación en A26?' },
  { k: 'Categoría', I: ChartColumn, q: '¿Qué porcentaje de docentes son titulares en A26?' },
  { k: 'Entregables', I: FileText, q: 'Genera un informe de la planta docente de Medicina y una presentación de 8 diapositivas' },
]
const primeraTab = (comps) => (comps.some((c) => c.type === 'chart' || c.type === 'kpi') ? 'graf' : comps.some((c) => c.type === 'table') ? 'tabla' : 'traza')

function Ingreso({ onOk, previo }) {
  const [n, setN] = useState(previo?.nombre || ''), [c, setC] = useState(previo?.cargo || ''), [r, setR] = useState(previo?.rol || ''), [roles, setRoles] = useState({})
  useEffect(() => { getRoles().then((d) => setRoles(d.roles)).catch(() => {}) }, [])
  const entrar = (e) => { e.preventDefault(); if (n.trim() && r) onOk({ nombre: n.trim(), cargo: c.trim(), rol: r }) }
  return (
    <div className="gate" style={{ backgroundImage: 'linear-gradient(100deg, rgba(42,14,77,.94) 0%, rgba(58,20,103,.86) 45%, rgba(58,20,103,.62) 100%), url(/img/campus.webp)' }}>
      <section className="g-brand" aria-label="Universidad Indoamérica">
        <img src="/img/logo-full-white.png" alt="Universidad Indoamérica" className="g-logo" />
        <div className="g-copy"><span className="g-bar" aria-hidden="true" />
          <h1>Panel Inteligente de Gestión Institucional</h1>
          <p>Consulte la información institucional con cifras verificadas, y genere informes, libros y presentaciones en un solo lugar.</p></div>
        <small>© {new Date().getFullYear()} Universidad Indoamérica</small>
      </section>
      <section className="g-card" aria-label="Ingreso al panel">
        <img src="/img/logo-shield.png" alt="" className="g-shield" />
        <h2>Bienvenido a PIGI</h2>
        <p className="g-lead">Ingrese para consultar y generar reportes con la información institucional validada.</p>
        <button type="button" className="g-sso" disabled><Lock size={16} />Ingresar con cuenta institucional</button>
        <div className="g-warn">El inicio de sesión institucional (Microsoft 365) se integrará en la fase 2. Por ahora, ingrese con su nombre y rol.</div>
        <form className="g-test" onSubmit={entrar}>
          <b>Ingreso del MVP (rol simulado)</b>
          <div className="g-row"><label>Nombre y apellido<input value={n} onChange={(e) => setN(e.target.value)} autoFocus autoComplete="name" /></label>
            <label>Cargo<input value={c} onChange={(e) => setC(e.target.value)} placeholder="Ej. Decano de Ingeniería" /></label></div>
          <div className="g-row end"><label>Rol<select value={r} onChange={(e) => setR(e.target.value)}><option value="">Seleccione su rol…</option>
            {Object.entries(roles).filter(([k]) => k !== 'invitado').map(([k, v]) => <option key={k} value={k}>{v.nombre}</option>)}</select></label>
            <button className="btn g-enter" disabled={!n.trim() || !r}>Entrar</button></div>
        </form>
        <p className="g-foot">Uso interno de la Universidad Indoamérica. Cada consulta queda registrada con su rol. ¿Problemas para ingresar? Contacte al Área de Sistemas.</p>
      </section>
    </div>)
}

function Mensaje({ m, comps, sel, anterior, onVer, conf }) {
  if (m.rol === 'user') return <div className="user">{m.texto}</div>
  const { cuerpo, fuente, nota } = parseTexto(m.texto), kpi = comps.find((c) => c.type === 'kpi')
  const dls = comps.filter((c) => c.type === 'download'), hayEv = comps.some((c) => ['chart', 'kpi', 'table'].includes(c.type))
  const b = m.traza?.balance, ok = m.estado === 'Lista'
  return (
    <article className={'bot' + (sel ? ' sel' : '')} aria-label="Respuesta del asistente">
      <div className="chips" style={{ margin: '0 0 8px' }}>
        {m.estado && <span className={'pill ' + (ok ? 'ok' : m.estado === 'Detenida' || m.estado === 'Error' ? 'bad' : m.estado === 'Sin' || m.estado === 'Sin dato' ? 'warn' : '')}>{m.estado}</span>}
        {m.cache_hit && <span className="pill neutral">caché</span>}</div>
      {kpi && <div className="big">{fmt(kpi.value)} <small>{kpi.unit}</small></div>}
      {cuerpo ? <Markdown texto={limpiarTexto(cuerpo)} /> : <span className="status">…</span>}
      {filtrosDe(fuente).length > 0 && <div className="chips" style={{ marginTop: 10 }} aria-label="Filtros aplicados">{filtrosDe(fuente).map((f) => <span key={f.k} className="pill neutral"><Filter size={12} />{f.k}: {f.v}</span>)}</div>}
      {dls.map((c, i) => <DownloadCard key={i} c={c} />)}
      {comps.filter((c) => c.type === 'interview').map((c) => (
        <EntrevistaDocumento key={c.id} e={c} busy={conf.busy === c.id} error={conf.err[c.id]} onResponder={(perfil) => conf.responder(m.id, c.id, perfil)} />))}
      {comps.filter((c) => c.type === 'confirm_report').map((c) => (
        <ConfirmarInforme key={c.id} c={c} busy={conf.busy === c.id} error={conf.err[c.id]}
          onConfirm={(cambios) => conf.confirmar(m.id, c.id, cambios)} onCancel={() => conf.cancelar(m.id, c.id)} />))}
      {nota && <div className="notes">{nota}</div>}
      {m.desactualizado && <div className="stale">Las cifras de esta respuesta se calcularon con una versión anterior de los datos.</div>}
      {(b || hayEv) && (<div className="chips">
        {b && <button className={'pill ' + (ok ? 'ok' : 'bad')} onClick={() => onVer('traza')} title="Ver la traza de revisión"><ShieldCheck size={13} />{ok ? 'Verificado' : 'Detenida'} · {b.ejecutados}/{b.total} pasos{b.alertas ? ` · ${b.alertas} alerta(s)` : ''}</button>}
        {fuente && <button className="pill neutral" onClick={() => onVer('traza')} title={fuente}><Layers size={13} />{fuente.split(' · ')[0].split(' (')[0].slice(0, 34)}{fuente.includes('datos v') ? ' · ' + fuente.split('datos v')[1].slice(0, 6) : ''}</button>}
        {hayEv && <button className="btn sm" onClick={() => onVer(comps.some((c) => c.type === 'chart' || c.type === 'kpi') ? 'graf' : 'tabla')}><PanelRightOpen size={15} />Ver gráfico y tabla</button>}</div>)}
    </article>)
}

export default function App() {
  const [usuario, setUsuario] = useState(() => JSON.parse(localStorage.getItem('usuario') || 'null'))
  const [convs, setConvs] = useState([]), [convId, setConvId] = useState(null), [msgs, setMsgs] = useState([])
  const [input, setInput] = useState(''), [busy, setBusy] = useState(false), [status, setStatus] = useState('')
  const [surf, setSurf] = useState({}), [selId, setSelId] = useState(null), [tab, setTab] = useState('graf')
  const [panelOpen, setPanelOpen] = useState(false), [histOpen, setHistOpen] = useState(false), [menuOpen, setMenuOpen] = useState(false)
  const [evBusy, setEvBusy] = useState(false), [evErr, setEvErr] = useState('')
  const [confirmar, setConfirmar] = useState(null), [aviso, setAviso] = useState('')
  const [confBusy, setConfBusy] = useState(null), [confErr, setConfErr] = useState({})
  const [hash, setHash] = useState(window.location.hash), [roles, setRoles] = useState({})
  const end = useRef(null)
  const grupos = useMemo(() => { const g = {}; convs.forEach((c) => { (g[grupoFecha(c.actualizada)] ||= []).push(c) }); return g }, [convs])
  const refresh = () => listConvs().then(setConvs).catch(() => {})
  useEffect(() => { const h = () => setHash(window.location.hash); window.addEventListener('hashchange', h); return () => window.removeEventListener('hashchange', h) }, [])
  useEffect(() => { getRoles().then((d) => setRoles(d.roles)).catch(() => {}) }, [])
  useEffect(() => { if (usuario?.rol) refresh() }, [usuario])
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [msgs.length, status, msgs[msgs.length - 1]?.texto])
  useEffect(() => { const m = hash.match(/^#\/c\/(.+)$/); if (m && usuario?.rol) { abrir(m[1]); window.location.hash = '' } }, [hash, usuario])

  const permisos = roles[usuario?.rol]?.permisos || []
  const puedeAuditar = permisos.includes('auditoria')
  const vista = hash.startsWith('#/auditoria') ? 'auditoria' : hash.startsWith('#/resumen') ? 'resumen' : 'consultas'
  if (!usuario || !usuario.rol) return <Ingreso previo={usuario} onOk={(u) => { localStorage.setItem('usuario', JSON.stringify(u)); setUsuario(u) }} />

  const cargarSurf = (mensajes) => {
    const s = {}; mensajes.forEach((m) => { if (m.a2ui?.components) s[m.id] = m.a2ui.components }); return s
  }
  const avisar = (t) => { setAviso(t); setTimeout(() => setAviso(''), 4000) }
  const abrir = async (id) => {
    let c; try { c = await openConv(id) } catch { avisar('Esa conversación ya no existe (fue eliminada).'); refresh(); return } setConvId(id); setMsgs(c.mensajes); const s = cargarSurf(c.mensajes); setSurf(s)
    const ult = [...c.mensajes].reverse().find((m) => m.rol === 'assistant' && s[m.id]) || [...c.mensajes].reverse().find((m) => m.rol === 'assistant')
    setSelId(ult?.id || null); setTab(ult && s[ult.id] ? primeraTab(s[ult.id]) : 'traza'); setHistOpen(false); window.location.hash = ''
  }
  const borrar = async (id) => {
    try {
      const r = id === 'todas' ? await deleteAll() : await deleteConv(id)
      if (id === 'todas' || id === convId) nueva()
      avisar(r.eliminadas > 1 ? `${r.eliminadas} conversaciones eliminadas` : 'Conversación eliminada')
    } catch { avisar('No se pudo eliminar la conversación.') }
    setConfirmar(null); refresh()
  }
  // Confirmación del informe Word: la tarjeta se reemplaza por la descarga (o desaparece si se cancela).
  const quitarTarjeta = (msgId, sid, nuevos = []) => setSurf((s) => ({ ...s, [msgId]: [...(s[msgId] || []).filter((x) => x.id !== sid), ...nuevos] }))
  const conf = {
    busy: confBusy, err: confErr,
    confirmar: async (msgId, sid, cambios) => {
      setConfBusy(sid); setConfErr((e) => ({ ...e, [sid]: '' }))
      try {
        const r = await confirmarSolicitud(sid, { cambios, usuario, conversation_id: convId })
        if (r.components) { quitarTarjeta(msgId, sid, r.components); setMsgs((x) => x.map((m) => (m.id === msgId ? { ...m, estado: 'Lista', traza: r.traza || m.traza } : m))); avisar('Informe generado y comprobado') }
        else setConfErr((e) => ({ ...e, [sid]: r.mensaje }))
      } catch { setConfErr((e) => ({ ...e, [sid]: 'No se pudo generar el informe.' })) } finally { setConfBusy(null) }
    },
    // Entrevista: sus respuestas generan un mensaje nuevo (propuesta del informe y/o esquema de la presentación).
    responder: async (msgId, eid, perfil) => {
      setConfBusy(eid); setConfErr((e) => ({ ...e, [eid]: '' }))
      try {
        const r = await responderEntrevista(eid, { perfil, usuario, conversation_id: convId })
        if (!r.mensaje) { setConfErr((e) => ({ ...e, [eid]: r.error || 'No se pudo preparar el documento.' })); return }
        const nm = { ...r.mensaje, id: r.mensaje.id || 'm_' + eid }
        quitarTarjeta(msgId, eid); setMsgs((x) => [...x, nm])
        if (nm.a2ui?.components) setSurf((s) => ({ ...s, [nm.id]: nm.a2ui.components }))
      } catch { setConfErr((e) => ({ ...e, [eid]: 'No se pudo preparar el documento.' })) } finally { setConfBusy(null) }
    },
    cancelar: async (msgId, sid) => {
      try { const r = await cancelarSolicitud(sid, { usuario, conversation_id: convId }); if (r.estado === 'Cancelada') { quitarTarjeta(msgId, sid); avisar('Solicitud cancelada') } else setConfErr((e) => ({ ...e, [sid]: r.mensaje })) }
      catch { setConfErr((e) => ({ ...e, [sid]: 'No se pudo cancelar.' })) }
    },
  }
  const nueva = () => { setConvId(null); setMsgs([]); setSurf({}); setSelId(null); setHistOpen(false); window.location.hash = '' }
  const ver = (id, t) => { setSelId(id); setTab(t); setPanelOpen(true) }
  const enviar = async (texto) => {
    const t = texto.trim(); if (!t || busy) return
    if (vista !== 'consultas') window.location.hash = ''
    setInput(''); setBusy(true); setStatus('')
    const ts = Date.now(), idA = 'a' + ts
    setMsgs((x) => [...x, { id: 'u' + ts, rol: 'user', texto: t }, { id: idA, rol: 'assistant', texto: '', estado: null }])
    const patch = (f) => setMsgs((x) => x.map((m) => (m.id === idA ? { ...m, ...f(m) } : m)))
    try {
      await chatStream({ message: t, conversation_id: convId, usuario }, (ev, d) => {
        if (ev === 'meta') setConvId(d.conversation_id)
        else if (ev === 'status') setStatus(d.texto)
        else if (ev === 'text') { setStatus(''); patch((m) => ({ texto: m.texto + d.delta })) }
        else if (ev === 'a2ui') { setSurf((s) => ({ ...s, [idA]: d.components })); setSelId(idA); setTab(primeraTab(d.components)) }
        else if (ev === 'done') { patch(() => ({ estado: d.estado, traza: d.traza, metricas: d.metricas, cache_hit: d.cache_hit })); setSelId((s) => s || idA) }
      })
    } catch (e) { patch(() => ({ texto: 'No hay conexión con el servidor. Intente de nuevo.', estado: 'Error' })) }
    setBusy(false); setStatus(''); refresh()
  }
  const onRerun = async (tool, args) => {
    setEvBusy(true); setEvErr('')
    try {
      const r = await rerun({ conversation_id: convId, tool, args })
      if (r.a2ui) setSurf((s) => ({ ...s, [selId]: [...r.a2ui.components, ...(s[selId] || []).filter((c) => c.type === 'download')] })); else setEvErr(r.mensaje)
    } catch { setEvErr('No se pudo actualizar') } finally { setEvBusy(false) }
  }
  const onAction = async (action, c) => {
    const filters = c.args?.filters || {}
    if (action === 'report_pptx') { const f = [filters.carrera, filters.sede].flat().filter(Boolean).join(' '); enviar('Genera una presentación de 8 diapositivas de la planta docente' + (f ? ' de ' + f : '')); return }
    setEvBusy(true); setEvErr('')
    try {
      const r = await deliver({ conversation_id: convId, kind: action === 'export_xlsx' ? 'xlsx' : 'docx', filters, usuario })
      if (r.components) { setSurf((s) => ({ ...s, [selId]: [...(s[selId] || []).filter((x) => x.type !== 'download'), ...r.components] })); if (['confirm_report', 'interview'].includes(r.components[0]?.type)) setPanelOpen(false) } else setEvErr(r.mensaje)
    } catch { setEvErr('No se pudo generar el archivo') } finally { setEvBusy(false) }
  }

  const sel = msgs.find((m) => m.id === selId), comps = surf[selId] || []
  const tituloSel = sel ? (msgs[msgs.indexOf(sel) - 1]?.texto || '') : ''
  const hayEvidencia = Object.values(surf).some((c) => c.length) || msgs.some((m) => m.traza)

  return (
    <div className="shell">
      <header className="topbar">
        {vista === 'consultas' && <button className="iconbtn only-mobile" aria-label="Abrir historial" onClick={() => setHistOpen((v) => !v)}><Menu size={20} /></button>}
        <img className="logo" src="/img/logo.png" alt="Universidad Indoamérica" /><span className="sep" /><span className="prod" title="Panel Inteligente de Gestión Institucional">PIGI · Panel Inteligente de Gestión Institucional</span>
        <nav className="nav" aria-label="Secciones">
          <a href="#" aria-current={vista === 'consultas' ? 'page' : undefined}><MessageSquare size={17} /><span>Consultas</span></a>
          <a href="#/resumen" aria-current={vista === 'resumen' ? 'page' : undefined}><LayoutDashboard size={17} /><span>Resumen</span></a>
          {puedeAuditar && <a href="#/auditoria" aria-current={vista === 'auditoria' ? 'page' : undefined}><ShieldCheck size={17} /><span>Auditoría</span></a>}</nav>
        <div className="who"><span className="pill rolename">{roles[usuario.rol]?.nombre}</span>
          <button className="avatar" aria-label="Menú de usuario" aria-expanded={menuOpen} onClick={() => setMenuOpen((v) => !v)}>{iniciales(usuario.nombre)}</button></div>
        {menuOpen && (<div className="menu"><b>{usuario.nombre}</b><small>{usuario.cargo || 'Sin cargo'} · {roles[usuario.rol]?.nombre}</small>
          <button className="btn sm" onClick={() => { localStorage.removeItem('usuario'); setUsuario(null); setMenuOpen(false) }}><LogOut size={15} />Cambiar usuario o rol</button></div>)}
      </header>

      {aviso && <div className="toast" role="status">{aviso}</div>}
      {vista === 'resumen' && <div className="body wide"><Resumen onAsk={enviar} /></div>}
      {vista === 'auditoria' && <div className="body wide">{puedeAuditar ? <Audit /> : (
        <div className="page"><div className="card" style={{ maxWidth: 560, margin: '8vh auto' }}><h4><span><Lock size={16} style={{ verticalAlign: -3 }} /> Acceso restringido</span></h4>
          <p>Su rol ({roles[usuario.rol]?.nombre || usuario.rol}) no tiene acceso al panel de auditoría. Cambie de rol si corresponde.</p></div></div>)}</div>}
      {vista === 'consultas' && (
        <div className="body">
          <aside className={'history' + (histOpen ? ' open' : '')} aria-label="Historial de consultas">
            <div className="top"><button className="btn primary" style={{ width: '100%' }} onClick={nueva}><Plus size={17} />Nueva consulta</button></div>
            <div className="list">{['Hoy', 'Ayer', 'Esta semana', 'Anteriores'].filter((g) => grupos[g]).map((g) => (<div key={g}><h5>{g}</h5>
              {grupos[g].map((c) => confirmar === c.id ? (
                <div key={c.id} className="confirm" role="alertdialog" aria-label="Confirmar eliminación"><span>¿Eliminar «{c.titulo.slice(0, 40)}»? No se puede deshacer.</span>
                  <div><button className="btn sm danger" onClick={() => borrar(c.id)}><Trash2 size={14} />Eliminar</button> <button className="btn sm" onClick={() => setConfirmar(null)}>Cancelar</button></div></div>
              ) : (<div key={c.id} className="conv-row"><button className={'conv' + (c.id === convId ? ' on' : '')} onClick={() => abrir(c.id)} title={c.titulo}>{c.titulo}</button>
                <button className="iconbtn del" aria-label={`Eliminar conversación ${c.titulo}`} title="Eliminar" onClick={() => setConfirmar(c.id)}><Trash2 size={16} /></button></div>))}</div>))}
              {convs.length === 0 && <p style={{ color: 'var(--muted)', fontSize: 13, padding: '8px 10px' }}>Aún no hay conversaciones.</p>}</div>
            {convs.length > 0 && (<div className="histfoot">{confirmar === 'todas' ? (
              <div className="confirm" role="alertdialog" aria-label="Confirmar vaciado"><span>¿Eliminar las {convs.length} conversaciones? No se puede deshacer.</span>
                <div><button className="btn sm danger" onClick={() => borrar('todas')}><Trash2 size={14} />Vaciar</button> <button className="btn sm" onClick={() => setConfirmar(null)}>Cancelar</button></div></div>
            ) : <button className="btn sm ghost" onClick={() => setConfirmar('todas')}><Trash2 size={14} />Vaciar historial</button>}</div>)}
          </aside>
          <main className="chatcol">
            <div className="scroll">
              {msgs.length === 0 ? (
                <div className="hero"><h1>¿Qué desea consultar?</h1>
                  <p>Respondo solo con la información institucional cargada (planta docente, periodos B25 y A26). Cada cifra trae su fuente y se verifica antes de mostrarse.</p>
                  <div className="sugs">{SUGERENCIAS.map(({ k, I, q }) => (<button key={q} className="sug" onClick={() => enviar(q)}><span className="k"><I size={15} />{k}</span><span className="q">{q}</span></button>))}</div></div>
              ) : (<div className="msgs">{msgs.map((m) => <Mensaje key={m.id} m={m} comps={surf[m.id] || []} sel={m.id === selId} onVer={(t) => ver(m.id, t)} conf={conf} />)}
                {status && <span className="status">{status}</span>}<div ref={end} /></div>)}
            </div>
            <div className="composer"><form onSubmit={(e) => { e.preventDefault(); enviar(input) }}>
              <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Escriba su consulta…" disabled={busy} maxLength={4000} aria-label="Consulta" />
              {hayEvidencia && <button type="button" className="iconbtn only-mobile-wide" aria-label="Ver evidencia" onClick={() => setPanelOpen(true)}><Layers size={20} /></button>}
              <button className="btn primary" disabled={busy || !input.trim()}><Send size={16} />Enviar</button></form>
              <div className="hint"><Sparkles size={12} style={{ verticalAlign: -2 }} /> El asistente solo responde con datos cargados y verificados; si no hay dato, lo dice.</div></div>
          </main>
          <Evidence msg={sel} comps={comps} tab={tab} setTab={setTab} onRerun={onRerun} onAction={onAction} busy={evBusy} error={evErr} open={panelOpen} onClose={() => setPanelOpen(false)}
            titulo={tituloSel} fuente={sel ? parseTexto(sel.texto).fuente : ''} />
        </div>)}
    </div>)
}
