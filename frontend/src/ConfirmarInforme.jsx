import React, { useState } from 'react'
import { FileText, ShieldCheck } from 'lucide-react'

const lineas = (t) => t.split('\n').map((x) => x.trim()).filter(Boolean)
const igual = (a, b) => JSON.stringify(a) === JSON.stringify(b)

// Confirmación previa del informe Word (SPEC §9.1): quien lo pidió revisa y edita solo los campos permitidos.
// Las cifras, la fecha, el número y «Elaborado por» no se editan: los pone el sistema.
export default function ConfirmarInforme({ c, onConfirm, onCancel, busy, error }) {
  const [nombre, setNombre] = useState(c.dirigido_a.nombre), [cargo, setCargo] = useState(c.dirigido_a.cargo || '')
  const [asunto, setAsunto] = useState(c.asunto)
  const [carrera, setCarrera] = useState(c.alcance.carrera || ''), [sede, setSede] = useState(c.alcance.sede || '')
  const [periodos, setPeriodos] = useState(c.alcance.periodos)
  const [conc, setConc] = useState(c.conclusiones.join('\n')), [reco, setReco] = useState(c.recomendaciones.join('\n'))

  const cambios = () => {
    const x = {}
    if (nombre !== c.dirigido_a.nombre || cargo !== (c.dirigido_a.cargo || '')) x.dirigido_a = { nombre, cargo }
    if (asunto !== c.asunto) x.asunto = asunto
    if (carrera !== (c.alcance.carrera || '')) x.carrera = carrera || null
    if (sede !== (c.alcance.sede || '')) x.sede = sede || null
    if (!igual(periodos, c.alcance.periodos)) x.periodos = periodos
    if (!igual(lineas(conc), c.conclusiones)) x.conclusiones = lineas(conc)
    if (!igual(lineas(reco), c.recomendaciones)) x.recomendaciones = lineas(reco)
    return x
  }
  const alternar = (p) => setPeriodos((ps) => (ps.includes(p) ? ps.filter((y) => y !== p) : c.opciones.periodo.filter((y) => y === p || ps.includes(y))))

  return (
    <section className="confirm-report" aria-label="Confirmación del informe">
      <header><span className="ico"><FileText size={18} /></span><div><b>Revise el informe antes de generarlo</b>
        <small>Puede ajustar el alcance, el asunto, a quién va dirigido y los textos. Las cifras las calcula el sistema.</small></div></header>
      <div className="cr-grid">
        <label>Carrera<select aria-label="Carrera" value={carrera} onChange={(e) => setCarrera(e.target.value)} disabled={busy}>
          <option value="">Toda la institución</option>{c.opciones.carrera.map((o) => <option key={o} value={o}>{o}</option>)}</select></label>
        <label>Sede<select aria-label="Sede" value={sede} onChange={(e) => setSede(e.target.value)} disabled={busy}>
          <option value="">Todas</option>{c.opciones.sede.map((o) => <option key={o} value={o}>{o}</option>)}</select></label>
        <fieldset><legend>Periodos</legend>{c.opciones.periodo.map((p) => (
          <label key={p} className="chk"><input type="checkbox" checked={periodos.includes(p)} onChange={() => alternar(p)} disabled={busy} />{p}</label>))}</fieldset>
        <label>Dirigido a<input aria-label="Dirigido a · nombre" value={nombre} onChange={(e) => setNombre(e.target.value)} disabled={busy} /></label>
        <label>Cargo<input aria-label="Dirigido a · cargo" value={cargo} onChange={(e) => setCargo(e.target.value)} disabled={busy} /></label>
        <label className="full">Asunto<input aria-label="Asunto" value={asunto} onChange={(e) => setAsunto(e.target.value)} disabled={busy} /></label>
        <label className="full">Conclusiones <small>(una por línea)</small><textarea aria-label="Conclusiones" rows={4} value={conc} onChange={(e) => setConc(e.target.value)} disabled={busy} /></label>
        <label className="full">Recomendaciones <small>(una por línea)</small><textarea aria-label="Recomendaciones" rows={3} value={reco} onChange={(e) => setReco(e.target.value)} disabled={busy} /></label>
      </div>
      {error && <p className="err">{error}</p>}
      <footer><small><ShieldCheck size={13} /> Cada cambio queda registrado en la traza con su valor original.</small>
        <div><button className="btn" onClick={onCancel} disabled={busy}>Cancelar</button>{' '}
          <button className="btn primary" onClick={() => onConfirm(cambios())} disabled={busy || !nombre.trim() || !periodos.length}>{busy ? 'Generando…' : 'Generar informe'}</button></div></footer>
    </section>)
}
