"""Gráficos PNG (paleta institucional) para Word."""
from __future__ import annotations

import io

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

PALETA = ["#3A1467", "#F47220", "#7B4BB3", "#F9A66C", "#5A5A6E", "#B79BD9"]


def png(b) -> bytes:
    n = len(b.categorias)
    fig, ax = plt.subplots(figsize=(6.4, min(4.0, max(2.2, 0.27 * n * max(1, len(b.series)) + 1.0))), dpi=150)
    if b.kind == "line":
        for k, s in enumerate(b.series):
            ax.plot(b.categorias, [v or 0 for v in s["values"]], marker="o", color=PALETA[k % 6], label=s["name"])
    else:
        h = 0.8 / max(1, len(b.series))
        for k, s in enumerate(b.series):
            ys = [i + k * h for i in range(n)]
            ax.barh(ys, [v or 0 for v in s["values"]], height=h * 0.9, color=PALETA[k % 6], label=s["name"])
            for y, v in zip(ys, s["values"]):
                if v is not None:
                    ax.text(v, y, f" {v:g}", va="center", fontsize=7, color="#444")
        ax.set_yticks([i + 0.4 - h / 2 for i in range(n)])
        ax.set_yticklabels([c[:34] for c in b.categorias], fontsize=8)
        ax.invert_yaxis()
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    if len(b.series) > 1:
        ax.legend(fontsize=8, frameon=False)
    ax.set_title(b.titulo, fontsize=10, color="#3A1467", loc="left")
    fig.tight_layout()
    buf = io.BytesIO(); fig.savefig(buf, format="png"); plt.close(fig)
    return buf.getvalue()
