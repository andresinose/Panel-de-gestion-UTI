import React from 'react'

// Renderizador Markdown mínimo y seguro (sin HTML): párrafos, listas con viñetas/numeradas, **negrita** y *cursiva*.
const inline = (t, key) => t.split(/(\*\*[^*]+\*\*|\*[^*\s][^*]*\*)/g).map((p, i) => {
  if (/^\*\*[^*]+\*\*$/.test(p)) return <strong key={key + i}>{p.slice(2, -2)}</strong>
  if (/^\*[^*]+\*$/.test(p)) return <em key={key + i}>{p.slice(1, -1)}</em>
  return p
})

export default function Markdown({ texto }) {
  const bloques = [], lineas = texto.split('\n')
  let lista = null, parrafo = []
  const cierraP = () => { if (parrafo.length) { bloques.push({ t: 'p', v: parrafo.join(' ') }); parrafo = [] } }
  const cierraL = () => { if (lista) { bloques.push(lista); lista = null } }
  for (const raw of lineas) {
    const l = raw.trimEnd(), vi = l.match(/^\s*[-*•]\s+(.*)$/), nu = l.match(/^\s*(\d+)[.)]\s+(.*)$/)
    if (!l.trim()) { cierraP(); cierraL(); continue }
    if (vi || nu) { cierraP(); const orden = !!nu; if (!lista || lista.orden !== orden) { cierraL(); lista = { t: 'l', orden, items: [] } } lista.items.push((vi || nu)[vi ? 1 : 2]); continue }
    cierraL(); parrafo.push(l.trim())
  }
  cierraP(); cierraL()
  return (<div className="md">{bloques.map((b, i) => b.t === 'p' ? <p key={i}>{inline(b.v, 'p' + i)}</p>
    : b.orden ? <ol key={i}>{b.items.map((x, k) => <li key={k}>{inline(x, `o${i}-${k}-`)}</li>)}</ol> : <ul key={i}>{b.items.map((x, k) => <li key={k}>{inline(x, `u${i}-${k}-`)}</li>)}</ul>)}</div>)
}
