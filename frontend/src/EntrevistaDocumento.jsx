import React, { useState } from 'react'
import { ClipboardList } from 'lucide-react'

const PREGUNTAS = [  // [campo, pregunta] de opción única (radio)
  ['audiencia', '¿Quién lo leerá?'],
  ['estilo', 'Lenguaje del documento'],
  ['balance', '¿Más gráfico o más texto?'],
  ['extension', 'Extensión'],
]

// Entrevista previa al informe o la presentación (SPEC §9.2): opciones cerradas, ya marcadas con la sugerencia.
export default function EntrevistaDocumento({ e, onResponder, busy, error }) {
  const [p, setP] = useState(e.sugerido)
  const poner = (campo, valor) => setP((x) => ({ ...x, [campo]: valor }))
  const alternar = (k) => poner('contenido', Object.keys(e.opciones.contenido).filter((y) => (y === k) !== p.contenido.includes(y)))
  const que = e.tipos.map((t) => ({ docx: 'el informe', pptx: 'la presentación' }[t])).join(' y ')

  return (
    <section className="confirm-report interview" aria-label="Entrevista del documento">
      <header><span className="ico"><ClipboardList size={18} /></span><div><b>Cuénteme cómo necesita {que}</b>
        <small>Marqué lo sugerido según su pedido y sus preferencias anteriores. Ajuste lo que haga falta.</small></div></header>
      <div className="cr-grid">
        <label>Propósito<select aria-label="Propósito" value={p.proposito} onChange={(x) => poner('proposito', x.target.value)} disabled={busy}>
          {Object.entries(e.opciones.proposito).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        {p.proposito === 'otro' && (
          <label className="full">Describa el propósito<input aria-label="Describa el propósito" maxLength={160} value={p.proposito_libre || ''}
            onChange={(x) => poner('proposito_libre', x.target.value)} disabled={busy} /></label>)}
        {PREGUNTAS.map(([campo, titulo]) => (
          <fieldset key={campo} className="full"><legend>{titulo}</legend>
            {Object.entries(e.opciones[campo]).map(([k, v]) => (
              <label key={k} className="chk"><input type="radio" name={`${e.id}-${campo}`} checked={p[campo] === k}
                onChange={() => poner(campo, k)} disabled={busy} />{v}</label>))}
          </fieldset>))}
        <fieldset className="full"><legend>¿Qué debe incluir?</legend>
          {Object.entries(e.opciones.contenido).map(([k, v]) => (
            <label key={k} className="chk"><input type="checkbox" checked={p.contenido.includes(k)} onChange={() => alternar(k)} disabled={busy} />{v}</label>))}
        </fieldset>
      </div>
      {error && <p className="err" role="alert">{error}</p>}
      <footer>
        <small>Las cifras siempre las calcula el sistema; esto solo define el enfoque y la redacción.</small>
        <button className="btn primary" onClick={() => onResponder(p)} disabled={busy || !p.contenido.length}>
          {busy ? 'Preparando…' : 'Continuar'}</button>
      </footer>
    </section>
  )
}
