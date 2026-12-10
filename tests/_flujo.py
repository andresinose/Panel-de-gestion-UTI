"""Ayudantes de prueba para el flujo de entregables con entrevista previa (SPEC §9.2)."""
import json

from backend.app.deliver import solicitudes


def eventos(texto_sse: str) -> list[tuple[str, dict]]:
    ev, out = None, []
    for ln in texto_sse.splitlines():
        if ln.startswith("event:"):
            ev = ln[6:].strip()
        elif ln.startswith("data:"):
            out.append((ev, json.loads(ln[5:])))
    return out


def entrevista_de(evs) -> dict:
    return next(c for e, d in evs if e == "a2ui" for c in d["components"] if c["type"] == "interview")


def responder_api(cli, entrevista: dict, usuario: dict, conversation_id=None, **cambios) -> dict:
    """Responde la entrevista con las opciones sugeridas (más `cambios`) y devuelve el nuevo mensaje del asistente."""
    r = cli.post(f"/api/entrevistas/{entrevista['id']}/responder",
                 json={"perfil": {**entrevista["sugerido"], **cambios}, "usuario": usuario, "conversation_id": conversation_id}).json()
    assert r["estado"] == "Aclaración", r
    return r["mensaje"]


def responder_agente(ctx, ag, respuesta_turno: dict, **cambios) -> dict:
    """Igual que la API para pruebas del agente: deja el esquema de la presentación pendiente en su memoria."""
    e = respuesta_turno["entrevistas"][0]
    r = solicitudes.responder_entrevista(ctx, e["id"], {**e["sugerido"], **cambios}, ag.usuario)
    if r.get("presentacion"):
        ag.mem.pendiente = r["presentacion"]
    return r
