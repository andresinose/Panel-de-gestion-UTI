"""Búsqueda híbrida acotada (SPEC §6.2.5): BM25 + similitud de n-gramas de caracteres, top-k ≤ 3,
compresión extractiva y cita (archivo, página). La parte "embedding" es un TF-IDF de trigramas
(local, sin descargas); la interfaz `puntuar_denso` permite cambiarlo por un modelo semántico real."""
from __future__ import annotations

import math
import re
from collections import Counter

from ..data.ingest import sin_tildes

STOP = set("de la el los las un una unos unas y o u en a al del por para con sin sobre que se su sus es son fue ser como mas "
           "este esta estos estas ese esa lo le les no si ya o e muy entre hasta desde cual cuales quien segun".split())
K1, B = 1.5, 0.75
TOP_K_MAX = 3
UMBRAL_DENSO = 0.22


def tokens(t: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+", sin_tildes(t).lower()):
        if w in STOP or len(w) < 2:
            continue
        out.append(w[:6] if len(w) > 6 else w)  # raíz aproximada: docentes/docente/docencia → docent/docent/docenc
    return out


def trigramas(t: str) -> Counter:
    s = " " + re.sub(r"[^a-z0-9]+", " ", sin_tildes(t).lower()).strip() + " "
    return Counter(s[i:i + 3] for i in range(len(s) - 2))


def _coseno(a: dict, b: dict) -> float:
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    num = sum(v * b.get(k, 0) for k, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values())); nb = math.sqrt(sum(v * v for v in b.values()))
    return num / (na * nb) if na and nb else 0.0


class Indice:
    def __init__(self, frags: list[dict]):
        self.frags = frags
        self.tf = [Counter(tokens(f["texto"] + " " + f["seccion"])) for f in frags]
        self.len = [sum(c.values()) for c in self.tf]
        self.avg = (sum(self.len) / len(self.len)) if self.len else 1
        df = Counter()
        for c in self.tf:
            df.update(c.keys())
        n = max(1, len(frags))
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}
        tg = [trigramas(f["texto"]) for f in frags]
        gdf = Counter()
        for c in tg:
            gdf.update(c.keys())
        self.gidf = {t: math.log(1 + n / d) for t, d in gdf.items()}
        self.vec = [{k: v * self.gidf[k] for k, v in c.items()} for c in tg]

    def bm25(self, q: list[str], i: int) -> float:
        s, tf, L = 0.0, self.tf[i], self.len[i]
        for t in set(q):
            f = tf.get(t, 0)
            if f:
                s += self.idf.get(t, 0) * f * (K1 + 1) / (f + K1 * (1 - B + B * L / self.avg))
        return s

    def puntuar_denso(self, query: str) -> list[float]:
        qv = {k: v * self.gidf.get(k, 1.0) for k, v in trigramas(query).items()}
        return [_coseno(qv, v) for v in self.vec]

    def buscar(self, query: str, top_k: int = TOP_K_MAX, doc_ids: set[str] | None = None) -> list[dict]:
        q = tokens(query)
        top_k = max(1, min(top_k, TOP_K_MAX))
        idx = [i for i, f in enumerate(self.frags) if not doc_ids or f["doc_id"] in doc_ids]
        if not idx or not q:
            return []
        b = {i: self.bm25(q, i) for i in idx}
        d_all = self.puntuar_denso(query)
        d = {i: d_all[i] for i in idx}
        mb, md = max(b.values()) or 1, max(d.values()) or 1
        res = []
        for i in idx:
            if b[i] <= 0 and d[i] < UMBRAL_DENSO:
                continue  # sin evidencia léxica ni de similitud: no es relevante
            res.append((0.6 * b[i] / mb + 0.4 * d[i] / md, i))
        res.sort(reverse=True)
        corte = 0.4 * res[0][0] if res else 0  # relevancia relativa: no se citan fragmentos marginales
        out = []
        for score, i in [x for x in res if x[0] >= corte][:top_k]:
            f = dict(self.frags[i]); f["score"] = round(score, 3)
            out.append(f)
        return out


def comprimir(texto: str, query: str, max_chars: int = 420) -> str:
    """Compresión extractiva: conserva las oraciones con más términos de la consulta, en su orden original."""
    if len(texto) <= max_chars:
        return texto
    q = set(tokens(query))
    ors = [s for s in re.split(r"(?<=[.;:!?])\s+", texto) if s.strip()]
    pun = sorted(range(len(ors)), key=lambda i: -len(q & set(tokens(ors[i]))))
    elegidas, total = [], 0
    for i in pun:
        if total + len(ors[i]) > max_chars and elegidas:
            continue
        elegidas.append(i); total += len(ors[i])
        if total >= max_chars:
            break
    return " ".join(ors[i] for i in sorted(elegidas))[:max_chars + 60]


def resumen_extractivo(textos: list[str], n: int = 3, max_chars: int = 480) -> str:
    """Oraciones más 'centrales' (suma de IDF de sus términos / longitud) en orden de aparición."""
    ors = [s.strip() for t in textos for s in re.split(r"(?<=[.;:!?])\s+", t) if 40 <= len(s.strip()) <= 320]
    if not ors:
        return " ".join(textos)[:max_chars]
    tf = [Counter(tokens(s)) for s in ors]
    df = Counter()
    for c in tf:
        df.update(c.keys())
    N = len(ors)
    pun = [sum(math.log(1 + N / df[t]) * c for t, c in tf_i.items()) / (len(tf_i) ** 0.5 or 1) for tf_i in tf]
    top = sorted(sorted(range(N), key=lambda i: -pun[i])[:n])
    out = " ".join(ors[i] for i in top)
    return out[:max_chars]
