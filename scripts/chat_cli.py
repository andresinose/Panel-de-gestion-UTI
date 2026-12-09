"""Chat de consola contra el servidor real (prueba de la Fase 3). Uso: python scripts/chat_cli.py [preguntas...]"""
import sys, io
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from backend.app.agent.agent import Agent
from backend.app.tools.core import Ctx

ag = Agent(Ctx.default("cli"))
qs = sys.argv[1:] or iter(lambda: input("> "), "")
for q in qs:
    r = ag.turn(q)
    print(f"\n» {q}\n[{r['estado']}{' · caché' if r.get('cache_hit') else ''}] {r['texto']}")
    for m in r["metricas"]:
        print(f"   · {m['fase']}: entrada={m['entrada']} + salida≤{m['salida_max']} = {m['pct_ventana']}% ventana {m['recortes'] or ''}")
