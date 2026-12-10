// Utilidades compartidas de la interfaz.
export const parseTexto = (t = '') => {
  const [cuerpo, resto = ''] = t.split('\n\nFuente:')
  const [fuente = '', nota = ''] = resto.split('\nNota:')
  return { cuerpo: cuerpo.trim(), fuente: fuente.trim(), nota: nota.trim() }
}
export const hora = (t) => (t || '').replace('T', ' ')
export const iniciales = (n = '') => n.split(/\s+/).filter(Boolean).slice(0, 2).map((x) => x[0].toUpperCase()).join('') || '·'
export const grupoFecha = (iso) => {
  const d = new Date(iso), hoy = new Date(), dif = Math.floor((new Date(hoy.toDateString()) - new Date(d.toDateString())) / 86400000)
  return dif <= 0 ? 'Hoy' : dif === 1 ? 'Ayer' : dif < 7 ? 'Esta semana' : 'Anteriores'
}
export const descargar = (nombre, contenido, tipo) => {
  const url = URL.createObjectURL(new Blob([contenido], { type: tipo })), a = document.createElement('a')
  a.href = url; a.download = nombre; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000)
}

// Separador de miles para cifras de 4+ dígitos; respeta los años (1900–2100). Igual que formato_es() del backend.
const conMiles = (m) => (+m >= 1900 && +m <= 2100 ? m : m.replace(/\B(?=(\d{3})+(?!\d))/g, '.'))

// Texto de respuesta: cifras legibles (256.0 → 256; 11.3 → 11,3; 11,3% → 11,3 %) y sin frases de filtros (se muestran como chips).
export const limpiarTexto = (t = '') => t
  .replace(/\s*\(?Filtros? aplicados?:[^.\n)]*\)?\.?/gi, '')
  .replace(/\s*\(Filtros?:[^)]*\)/g, '')
  .replace(/(\d)\.0(?![\d])/g, '$1')
  .replace(/(?<![\w.])(\d+)\.(\d{1,2})(?![\d\w])/g, '$1,$2')
  .replace(/(?<![\w.,])(\d{4,})(?![\d\w.])/g, conMiles)
  .replace(/(\d)(,\d+)?%/g, '$1$2 %')
  .replace(/[ \t]+\n/g, '\n')
  .trim()

const ETIQUETAS = { periodo: 'Periodo', sede: 'Sede', carrera: 'Carrera', dedicacion: 'Dedicación', categoria: 'Categoría', relacion_ies: 'Relación con la IES' }
// «filtros: a=b; c=d» de la línea de fuente → [{k, v}] para mostrarlos como chips.
export const filtrosDe = (fuente = '') => {
  const m = fuente.match(/filtros:\s*([^·]+)/i)
  if (!m || /sin filtros/i.test(m[1])) return []
  return m[1].split(';').map((x) => x.trim()).filter(Boolean).map((x) => {
    const [k, ...v] = x.split('=')
    return { k: ETIQUETAS[k.trim()] || k.trim().replace(/^./, (c) => c.toUpperCase()).replace('_', ' '), v: v.join('=').replaceAll('/', ' · ').trim() }
  })
}
