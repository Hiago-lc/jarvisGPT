"""Relatório mensal por cliente (PDF): o que a HAIZEN entregou no mês (com miniaturas), os projetos
e o andamento, os resultados do tráfego (se houver relatório de tráfego do mês) e o próximo mês.

Não gasta o Claude: junta o que o sistema já sabe. Usa a mesma esteira do relatório de tráfego
(tabela relatorios_mensais, com conta_id "cliente:<id>"): aparece no painel para você aprovar;
aprovado, o PDF vai para a pasta do cliente ("Relatórios mensais") e dá para enviar a mensagem.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from haizen import store

_IMG = {".png", ".jpg", ".jpeg", ".webp"}
_NOME_AGENTE = {"criativos": "Criativos", "designer": "Identidade visual", "video": "Vídeo", "social": "Social media",
                "dev": "Site e sistemas", "comercial": "Comercial", "trafego": "Tráfego pago", "financeiro": "Financeiro"}


def conta_id(cliente_id: int) -> str:
    return f"cliente:{int(cliente_id)}"


def _limites(mes: str) -> tuple[float, float]:
    ini = dt.datetime.strptime(mes + "-01", "%Y-%m-%d")
    fim = (ini + dt.timedelta(days=32)).replace(day=1)
    return ini.timestamp(), fim.timestamp()


def coletar(cliente_id: int, mes: str) -> dict:
    from haizen import rotina
    ini, fim = _limites(mes)
    with store.conexao() as con:
        rotina._garantir(con)
        rows = con.execute("SELECT * FROM trabalhos WHERE cliente_id=? AND status='aprovado' AND atualizado_em>=? "
                           "AND atualizado_em<? ORDER BY atualizado_em", (cliente_id, ini, fim)).fetchall()
        trafego = con.execute("SELECT dados FROM relatorios_mensais WHERE cliente_id=? AND mes=? AND conta_id NOT LIKE "
                              "'cliente:%' AND status IN ('pronto','aprovado','enviado') ORDER BY id DESC LIMIT 1",
                              (cliente_id, mes)).fetchone()
        tarefas = con.execute("SELECT titulo, status, data_entrega FROM tarefas WHERE cliente_id=? AND status<>'Concluída' "
                              "ORDER BY data_entrega LIMIT 12", (cliente_id,)).fetchall() \
            if con.execute("SELECT name FROM sqlite_master WHERE name='tarefas'").fetchone() else []
    entregas = []
    for r in rows:
        t = dict(r)
        pasta = Path(t.get("pasta") or "")
        imgs = sorted(f for f in pasta.iterdir() if f.is_file() and f.suffix.lower() in _IMG)[:3] if pasta.is_dir() else []
        outros = sorted(f.name for f in pasta.iterdir() if f.is_file() and f.suffix.lower() in {".mp4", ".pdf", ".mov"})[:3] \
            if pasta.is_dir() else []
        entregas.append({"id": t["id"], "titulo": t.get("titulo") or (t.get("pedido") or "")[:70],
                         "area": _NOME_AGENTE.get(t["agente"], t["agente"]),
                         "dia": dt.date.fromtimestamp(t["atualizado_em"]).strftime("%d/%m"),
                         "imagens": [str(f) for f in imgs], "outros": outros})
    projetos = []
    for p in store.listar_projetos(200) if hasattr(store, "listar_projetos") else []:
        if p.get("cliente_id") == cliente_id:
            etapas = store.trabalhos_do_projeto(p["id"])
            feitas = sum(1 for e in etapas if e["status"] == "aprovado")
            if etapas and (feitas < len(etapas) or any(ini <= (e.get("atualizado_em") or 0) < fim for e in etapas)):
                projetos.append({"titulo": p.get("titulo") or p.get("nome") or "", "feitas": feitas, "total": len(etapas),
                                 "proximas": [e.get("titulo") or e["agente"] for e in etapas if e["status"] != "aprovado"][:4]})
    traf = json.loads(trafego["dados"]) if trafego and trafego["dados"] else {}
    return {"entregas": entregas, "projetos": projetos, "trafego": traf,
            "tarefas": [dict(t) for t in tarefas], "areas": sorted({e["area"] for e in entregas})}


def _miniatura(src: str, tmp: Path) -> str:
    from PIL import Image
    try:
        with Image.open(src) as im:
            im = im.convert("RGB"); im.thumbnail((420, 420))
            out = tmp / (str(abs(hash(src))) + ".jpg")
            im.save(out, quality=82)
            return out.as_uri()
    except Exception:  # noqa: BLE001
        return ""


def html_relatorio(cliente: str, mes: str, d: dict, tmp: Path) -> str:
    from haizen.trafego.mensal import _n, _maiuscula, nome_mes
    e = html.escape
    ent = d["entregas"]
    cards = "".join(
        f'<div class="ent">{"".join(f"<img src={chr(34)}{u}{chr(34)}>" for u in (_miniatura(i, tmp) for i in x["imagens"][:2]) if u)}'
        f'<div class="ent-t"><b>{e(x["titulo"])}</b><span>{e(x["area"])} · {e(x["dia"])}'
        f'{" · " + e(", ".join(x["outros"])) if x["outros"] else ""}</span></div></div>' for x in ent[:12])
    k = (d.get("trafego") or {}).get("kpis") or {}
    traf = ""
    if k:
        res = d["trafego"].get("nome_resultado") or "resultados"
        traf = (f'<h2>Tráfego pago</h2><p class="resumo">{e(str(d["trafego"].get("resumo") or ""))}</p><div class="kpis">'
                f'<div><span>Investimento</span><b>{_n(k.get("investimento"), 2, "R$ ")}</b></div>'
                f'<div><span>{e(_maiuscula(res))}</span><b>{_n(k.get("resultados"))}</b></div>'
                f'<div><span>Custo por resultado</span><b>{_n(k.get("custo_por_resultado"), 2, "R$ ")}</b></div>'
                f'<div><span>Pessoas alcançadas</span><b>{_n(k.get("alcance"))}</b></div></div>')
    proj = "".join(f'<li><b>{e(p["titulo"])}</b> — {p["feitas"]} de {p["total"]} etapas'
                   f'{"; a seguir: " + e(", ".join(p["proximas"])) if p["proximas"] else ""}</li>' for p in d["projetos"])
    proximos = [*(f"{p['titulo']}: {', '.join(p['proximas'][:2])}" for p in d["projetos"] if p["proximas"]),
                *((d.get("trafego") or {}).get("proximos_passos") or [])[:3],
                *(f"{t['titulo']}{' (até ' + dt.date.fromisoformat(t['data_entrega'][:10]).strftime('%d/%m') + ')' if t.get('data_entrega') else ''}"
                  for t in d["tarefas"][:4])]
    resumo = (f"Em {nome_mes(mes)} a HAIZEN entregou {len(ent)} {'peça' if len(ent) == 1 else 'peças/entregas'}"
              + (f" em {', '.join(d['areas'])}" if d["areas"] else "") + ".") if ent else f"Resumo de {nome_mes(mes)}."
    return f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><style>
@page {{ margin: 0 }} html, body {{ width: 1240px }} * {{ box-sizing: border-box }}
body {{ margin: 0; font-family: Inter, Arial, sans-serif; color: #14161c; background: #fff }}
.capa {{ background: #0B1D23; color: #fff; padding: 64px 72px 48px }}
.marca {{ letter-spacing: .32em; font-weight: 800; font-size: 15px; color: #9BC53D }}
h1 {{ font-size: 46px; line-height: 1.05; margin: 28px 0 10px; font-weight: 800 }}
.sub {{ color: #a9b8bb; font-size: 18px }} main {{ padding: 36px 72px 48px }}
.resumo {{ font-size: 18px; line-height: 1.55; border-left: 4px solid #9BC53D; padding: 4px 0 4px 18px; margin: 0 0 26px }}
h2 {{ font-size: 21px; margin: 30px 0 14px }}
.grade {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px }}
.ent {{ border: 1px solid #e6e7eb; border-radius: 14px; overflow: hidden; break-inside: avoid }}
.ent img {{ width: 100%; height: 210px; object-fit: cover; display: block; background: #f1f1ee }}
.ent img + img {{ display: none }}
.ent-t {{ padding: 12px 14px }} .ent-t b {{ display: block; font-size: 15px }} .ent-t span {{ color: #6b7080; font-size: 13px }}
.kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px }}
.kpis div {{ border: 1px solid #e6e7eb; border-radius: 12px; padding: 14px }}
.kpis span {{ display: block; font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: #6b7080 }}
.kpis b {{ font-size: 24px }} ul {{ padding-left: 20px; line-height: 1.7; font-size: 16px }}
footer {{ padding: 0 72px 40px; color: #8a8f9c; font-size: 12px }}
</style></head><body>
<section class="capa"><div class="marca">HAIZEN</div><h1>Relatório do mês<br>{e(_maiuscula(nome_mes(mes)))}</h1>
<div class="sub">{e(cliente)}</div></section>
<main><p class="resumo">{e(resumo)}</p>
{f'<h2>O que entregamos</h2><div class="grade">{cards}</div>' if cards else '<p>Nenhuma entrega aprovada neste mês.</p>'}
{f'<h2>Projetos</h2><ul>{proj}</ul>' if proj else ''}
{traf}
{f'<h2>Próximo mês</h2><ul>{"".join(f"<li>{e(str(x))}</li>" for x in proximos[:8])}</ul>' if proximos else ''}
</main><footer>Relatório preparado pela HAIZEN com o que foi entregue e aprovado em {e(nome_mes(mes))}.</footer>
</body></html>"""


def mensagem(cliente: str, mes: str, d: dict) -> str:
    from haizen.trafego.mensal import nome_mes
    n = len(d["entregas"])
    linhas = [f"Oi! Segue o relatório de {nome_mes(mes)} da HAIZEN para a {cliente}. 📎", ""]
    if n:
        linhas.append(f"• {n} {'entrega' if n == 1 else 'entregas'} no mês" + (f" ({', '.join(d['areas'])})" if d["areas"] else ""))
    k = (d.get("trafego") or {}).get("kpis") or {}
    if k.get("resultados") is not None:
        linhas.append(f"• Tráfego: {k['resultados']} {(d['trafego'].get('nome_resultado') or 'resultados')}")
    linhas += ["", "Qualquer dúvida, estou à disposição!"]
    return "\n".join(linhas)


def gerar(cliente_id: int, mes: str) -> dict:
    from haizen import executor, rotina
    cli = store.cliente_por_id(cliente_id)
    if cli is None:
        raise KeyError(f"não existe o cliente {cliente_id}")
    cid = conta_id(cliente_id)
    agora = time.time()
    with store.conexao() as con:
        rotina._garantir(con)
        con.execute("INSERT OR IGNORE INTO relatorios_mensais(conta_id, cliente_id, mes, criado_em, atualizado_em) "
                    "VALUES(?,?,?,?,?)", (cid, cliente_id, mes, agora, agora))
        rid = con.execute("SELECT id FROM relatorios_mensais WHERE conta_id=? AND mes=?", (cid, mes)).fetchone()[0]
    rotina._mudar_relatorio(rid, status="gerando", erro="")
    try:
        d = coletar(cliente_id, mes)
        destino = rotina._pasta_relatorios() / f"{mes} - {rotina._seguro(cli['nome'])} - mensal.pdf"
        with tempfile.TemporaryDirectory() as tmp:
            h = Path(tmp) / "relatorio.html"
            h.write_text(html_relatorio(cli["nome"], mes, d, Path(tmp)), encoding="utf-8")
            r = subprocess.run([sys.executable, str(executor.FERRAMENTAS), "render", str(h), str(destino),
                                "--largura", "1240", "--altura", "1754"], capture_output=True, text=True,
                               errors="replace", stdin=subprocess.DEVNULL, timeout=300)
            if r.returncode != 0 or not destino.is_file():
                raise RuntimeError(f"o PDF não foi gerado: {(r.stderr or r.stdout)[-400:]}")
        rotina._mudar_relatorio(rid, status="pronto", arquivo=str(destino), mensagem=mensagem(cli["nome"], mes, d),
                                dados=json.dumps({"entregas": len(d["entregas"])}, ensure_ascii=False))
    except Exception as e:  # noqa: BLE001
        rotina._mudar_relatorio(rid, status="erro", erro=str(e)[:600])
    return rotina.relatorio(rid)


def gerar_do_mes(mes: str) -> int:
    """Um relatório para cada cliente que teve entrega aprovada no mês."""
    from haizen import rotina
    ini, fim = _limites(mes)
    with store.conexao() as con:
        rotina._garantir(con)
        ids = [r[0] for r in con.execute("SELECT DISTINCT cliente_id FROM trabalhos WHERE cliente_id IS NOT NULL AND "
                                         "status='aprovado' AND atualizado_em>=? AND atualizado_em<?", (ini, fim))]
        feitos = {r[0] for r in con.execute("SELECT conta_id FROM relatorios_mensais WHERE mes=? AND conta_id LIKE "
                                             "'cliente:%' AND status<>'erro'", (mes,))}
    n = 0
    for cid in ids:
        if conta_id(cid) not in feitos:
            gerar(cid, mes)
            n += 1
    return n
