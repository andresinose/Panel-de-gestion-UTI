// Cliente de la API: SSE por fetch (POST) y llamadas simples. El rol SIMULADO viaja en la cabecera X-Rol.
const rol = () => { try { return JSON.parse(localStorage.getItem('usuario') || '{}').rol || '' } catch { return '' } }
const H = (extra = {}) => ({ 'X-Rol': rol(), ...extra })
export async function chatStream(body, on) {
  const res = await fetch('/api/chat', { method: 'POST', headers: H({ 'Content-Type': 'application/json' }), body: JSON.stringify(body) })
  if (!res.ok || !res.body) throw new Error('Error ' + res.status)
  const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = ''
  for (;;) {
    const { value, done } = await reader.read(); if (done) break
    buf += dec.decode(value, { stream: true })
    let i
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const raw = buf.slice(0, i); buf = buf.slice(i + 2)
      let ev = 'message', data = ''
      for (const ln of raw.split('\n')) { if (ln.startsWith('event:')) ev = ln.slice(6).trim(); else if (ln.startsWith('data:')) data += ln.slice(5).trim() }
      if (data) on(ev, JSON.parse(data))
    }
  }
}
const j = (r) => { if (!r.ok) throw new Error('Error ' + r.status); return r.json() }
export const listConvs = () => fetch('/api/conversations', { headers: H() }).then(j)
export const openConv = (id) => fetch('/api/conversations/' + id, { headers: H() }).then(j)
export const rerun = (body) => fetch('/api/rerun', { method: 'POST', headers: H({ 'Content-Type': 'application/json' }), body: JSON.stringify(body) }).then(j)
export const deliver = (body) => fetch('/api/deliver', { method: 'POST', headers: H({ 'Content-Type': 'application/json' }), body: JSON.stringify(body) }).then(j)
export const audit = (path, params = {}) => {
  const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== '' && v != null)).toString()
  return fetch('/api/audit/' + path + (q ? '?' + q : ''), { headers: H() }).then(j)
}
export const getRoles = () => fetch('/api/roles').then(j)
export const overview = () => fetch('/api/overview', { headers: H() }).then(j)
export const deleteConv = (id) => fetch('/api/conversations/' + id, { method: 'DELETE', headers: H() }).then(j)
export const deleteAll = () => fetch('/api/conversations', { method: 'DELETE', headers: H() }).then(j)
export const confirmarSolicitud = (id, body) => fetch(`/api/solicitudes/${id}/confirmar`, { method: 'POST', headers: H({ 'Content-Type': 'application/json' }), body: JSON.stringify(body) }).then(j)
export const responderEntrevista = (id, body) => fetch(`/api/entrevistas/${id}/responder`, { method: 'POST', headers: H({ 'Content-Type': 'application/json' }), body: JSON.stringify(body) }).then(j)
export const cancelarSolicitud = (id, body) => fetch(`/api/solicitudes/${id}/cancelar`, { method: 'POST', headers: H({ 'Content-Type': 'application/json' }), body: JSON.stringify(body) }).then(j)
