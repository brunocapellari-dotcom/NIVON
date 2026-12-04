"""Cloud Run Job `nivon-boletim`: monta a edição do dia e grava HTML/texto privados no GCS.

Lê `nivon_observacoes` (BigQuery) e a saúde das fontes, chama o montador puro
(`nivon.terminal.boletim`) e grava **um relatório por módulo do dia** (Mercado com notícias,
Rios, Clima, Portos...) em `gs://<bucket>/boletim/AAAA-MM-DD/<relatorio>.html` e na cópia
fixa `boletim/<relatorio>.html`, mais o índice `boletim/ultimo.html` (e `AAAA-MM-DD.html`) com
o link de cada relatório e o texto `AAAA-MM-DD.txt`. Nada é público: o objeto herda o IAM
privado do bucket; os links usam storage.cloud.google.com (exige login do dono).
Entrega por e-mail/mensagem fica para quando o canal for escolhido.

Fim de semana/feriado: gera de novo a edição do último dia útil (marcada), para
quem abrir o link ver o fechamento mais recente.
Fail-closed: sem NIVON_BOLETIM_HABILITADO=true nada é lido nem gravado.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from nivon.carga.coletor import FOLGA, PROJETO_ESPERADO, registrar_saude, ultimas_execucoes_ok
from nivon.carga.registro_fontes import FONTES
from nivon.nucleo import config
from nivon.terminal import boletim

SP = ZoneInfo("America/Sao_Paulo")
JANELA_DIAS = 400  # séries mensais (Conab, Secex, ANTT) precisam de ~1 ano para variação
LIMITE_BYTES = 500_000_000
PREFIXO = "boletim"
URL_GCS = "https://storage.cloud.google.com"
# Resumo de Mercado da especificação = cotações + notícias, num relatório só.
RELATORIO_DO_MODULO = {"resumo_mercado": "mercado", "noticias": "mercado"}
NOME_RELATORIO = {"mercado": "Mercado e notícias"}
_MODULOS = {
    "resumo_mercado": "Mercado", "noticias": "Notícias", "hidrologia": "Rios (ANA)", "clima": "Clima MT",
    "portos": "Portos (line-up)", "exportacao": "Exportação", "combustiveis": "Combustíveis",
    "fretes": "Fretes", "safra_brasil": "Safra Brasil", "safra_eua_argentina": "Safra EUA e Argentina",
    "especial_mensal": "Especial mensal",
}


def data_edicao(hoje: date, feriados=frozenset()) -> tuple[date, bool]:
    """(data da edição, é_repeticao). Fora de dia útil repete o último dia útil."""
    d = hoje
    while not boletim.dia_util(d, feriados):
        d -= timedelta(days=1)
    return d, d != hoje


def fontes_frescas(ultimas: dict, agora: datetime, dados=None) -> set[str]:
    """Fontes do catálogo cujos coletores tiveram execução OK dentro do próprio intervalo.

    O coletor só roda fonte vencida; "não rodou hoje" não é falha se a última coleta OK
    ainda está dentro do intervalo (mesma regra de coletor.fontes_vencidas).
    """
    dados = dados or config.carregar()
    ok_registro = {n for n, ult in ultimas.items()
                   if n in FONTES and ult is not None and agora - ult < FONTES[n].intervalo + FOLGA}
    return {fid for fid, f in dados["fontes"].items()
            if f.get("coletor") and any(c in ok_registro for c in f["coletor"])}


def consultar_observacoes(projeto, dataset, d: date, series: list[str], *, cliente=None, sdk=None):
    """Última revisão de cada identidade (por data_coleta), só das séries pedidas."""
    if sdk is None:
        from google.cloud import bigquery as sdk
    cliente = cliente or sdk.Client(project=projeto, location="southamerica-east1")
    sql = (
        "SELECT JSON_VALUE(campos, '$.serie') AS serie, JSON_VALUE(campos, '$.entidade') AS entidade, "
        "data_referencia, valor, natureza, "
        "JSON_VALUE(campos, '$.titulo') AS titulo, JSON_VALUE(campos, '$.link') AS link, "
        "JSON_VALUE(campos, '$.veiculo') AS veiculo, JSON_VALUE(campos, '$.posicao') AS posicao, "
        "JSON_VALUE(campos, '$.contrato') AS contrato, JSON_VALUE(campos, '$.vencimento') AS vencimento, "
        "JSON_VALUE(campos, '$.resumo') AS resumo, JSON_VALUE(campos, '$.categoria') AS categoria, "
        "SAFE_CAST(JSON_VALUE(campos, '$.relevancia') AS INT64) AS relevancia, "
        "SAFE_CAST(JSON_VALUE(campos, '$.posicao_home') AS INT64) AS posicao_home, "
        "JSON_VALUE(campos, '$.rio') AS rio, JSON_VALUE(campos, '$.hora_leitura') AS hora_leitura, "
        "JSON_VALUE(campos, '$.estado_referencia') AS estado_referencia "
        f"FROM `{projeto}.{dataset}.nivon_observacoes` "
        "WHERE data_referencia BETWEEN DATE_SUB(@d, INTERVAL @janela DAY) AND @d "
        "AND JSON_VALUE(campos, '$.serie') IN UNNEST(@series) "
        "QUALIFY ROW_NUMBER() OVER (PARTITION BY identidade ORDER BY data_coleta DESC) = 1")
    P = sdk.ScalarQueryParameter
    cfg = sdk.QueryJobConfig(
        query_parameters=[P("d", "DATE", d), P("janela", "INT64", JANELA_DIAS),
                          sdk.ArrayQueryParameter("series", "STRING", series)],
        maximum_bytes_billed=LIMITE_BYTES)
    out = []
    for r in cliente.query(sql, job_config=cfg).result():
        campos = {k: r[k] for k in ("titulo", "link", "veiculo", "posicao", "contrato", "vencimento", "resumo", "categoria",
                                      "relevancia", "posicao_home", "rio", "hora_leitura",
                                      "estado_referencia")
                  if r[k] is not None}
        out.append({"serie": r["serie"], "entidade": r["entidade"], "data_referencia": r["data_referencia"],
                    "valor": r["valor"], "natureza": r["natureza"], "campos": campos})
    return out


_MESES = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")
_SEMANA = ("Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado", "Domingo")
_MESES_LONGOS = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
                 "outubro", "novembro", "dezembro")
# Cartões do bloco de cotações (ordem de exibição); o que não estiver aqui cai em "Outros indicadores".
CARTOES_MERCADO = (
    ("Chicago — CBOT", "🌱", ("cbot.soja_c1", "cbot.soja_c2", "cbot.milho_c1", "cbot.milho_c2",
                              "cbot.trigo_c1", "cbot.trigo_c2")),
    ("Mercado físico", "🌾", ("cepea.soja_paranagua", "imea.soja_sorriso", "cepea.milho_campinas",
                              "imea.milho_sorriso", "imea.algodao_pluma", "imea.paridade_soja_mt",
                              "cepea.acucar_cristal", "cepea.premio_paranagua")),
    ("Nova York — ICE", "🌐", ("ice.cafe_c1", "ice.cafe_c2", "ice.algodao_c1", "ice.algodao_c2",
                               "ice.acucar_c1", "ice.acucar_c2")),
    ("Energia e economia", "⚡", ("b3.etanol", "brent.brent_c1", "dolar_fechamento.usd_brl_17h",
                                  "bcb.ptax_venda", "b3.di_futuro")),
)
_ICONES = {"noticias": "📰", "hidrologia": "🌊", "clima": "🌦️", "portos": "⚓", "exportacao": "🚢",
           "combustiveis": "⛽", "fretes": "🚚", "safra_brasil": "🌱", "safra_eua_argentina": "🌎",
           "especial_mensal": "📊"}


def _num_br(v: Decimal, casas: int = 2) -> str:
    s = f"{v:,.{casas}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def _fmt(v: Decimal | None) -> str:
    if v is None:
        return "sem dado"
    return _num_br(v, 0 if abs(v) >= 100_000 else 2)


def _valor(v: Decimal | None, unidade: str | None) -> str:
    """Valor com a unidade no formato de mesa: R$ 136,75/sc, 1.273,25 ¢/bu, US$ 95,33/barril."""
    if v is None:
        return "sem dado"
    u = unidade or ""
    if u == "BRL/USD":
        return f"R$ {_num_br(v, 4)}"
    if u.startswith("R$/"):
        return f"R$ {_fmt(v)}/{u[3:]}"
    if u.startswith("US$/"):
        return f"US$ {_fmt(v)}/{'barril' if u == 'US$/bbl' else u[4:]}"
    if u.startswith("US¢/"):
        return f"{_fmt(v)} ¢/{u[4:]}"
    if u.startswith("%"):
        return f"{_num_br(v, 0 if v == v.to_integral_value() else 1)}{u}"
    if u == "t" and abs(v) >= 1_000_000:
        return f"{_num_br(v / 1_000_000, 2)} mi t"
    if u == "t" and abs(v) >= 1_000:
        return f"{_num_br(v / 1_000, 1)} mil t"
    return f"{_fmt(v)} {u}".strip()


def _rotulo(i: dict) -> str:
    venc = (i.get("detalhe") or {}).get("vencimento")
    if venc and len(venc) == 7 and i["item"].endswith(("_c1", "_c2")):
        produto = i["rotulo"].split(" ")[0]
        return f"{produto} {_MESES[int(venc[5:]) - 1]}/{venc[2:4]}"
    rotulo = i["rotulo"]
    return rotulo + (f" — {i['entidade']}" if i.get("varias_entidades") else "")


def _link_seguro(url) -> str | None:
    return url if isinstance(url, str) and url.startswith(("https://", "http://")) else None


_CSS = """
*{box-sizing:border-box}body{margin:0;background:#f6f3e8;color:#1d2a1f;font-family:'Segoe UI',system-ui,sans-serif}
.pg{max-width:900px;margin:0 auto;padding:16px}
header{background:linear-gradient(120deg,#fffdf5 55%,#e9dfb8);border-bottom:3px solid #b8901f;padding:18px 16px 12px;border-radius:12px}
h1{margin:0;font-size:clamp(1.5rem,5vw,2.3rem);line-height:1.05;font-weight:900;color:#17402a;letter-spacing:-.5px}
h1 span{color:#a8801a;display:block}
.sub{margin-top:8px;color:#17402a;font-size:.95rem}.sub b{font-weight:600}
.faixa{background:linear-gradient(90deg,#17402a,#2f6b3d);color:#fff;font-weight:800;text-transform:uppercase;
 letter-spacing:.3px;padding:10px 14px;border-radius:10px;margin:20px 0 10px;font-size:1.15rem}
.grade{display:grid;grid-template-columns:1fr;gap:10px}
@media(min-width:640px){.grade{grid-template-columns:1fr 1fr}}
.cartao{background:#fff;border-radius:10px;box-shadow:0 1px 3px rgba(0,0,0,.12);overflow:hidden}
.cartao h3{margin:0;padding:8px 12px;font-size:.95rem;text-transform:uppercase;color:#fff;
 background:linear-gradient(90deg,#1f5132,#5f8f4e)}
.cartao.ouro h3{background:linear-gradient(90deg,#6b4a0c,#b8901f)}
table{width:100%;border-collapse:collapse;font-size:.93rem}
td{padding:6px 10px;border-bottom:1px solid #eef0ea;vertical-align:middle}
td.v{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
td.p{text-align:right;white-space:nowrap;width:1%;font-weight:600}
tr.c2 td{color:#5b6b5e;font-size:.85rem}
.s{display:inline-block;width:18px;height:18px;border-radius:50%;color:#fff;font-size:.62rem;
 text-align:center;line-height:18px;margin-right:4px;vertical-align:1px}
.up{color:#1b7f2a}.up .s{background:#1b9a3a}.dn{color:#c62828}.dn .s{background:#d32f2f}.nt{color:#666}
.etq{display:inline-block;font-size:.72rem;color:#7a5200;background:#fff1c9;padding:1px 6px;border-radius:4px;margin-left:4px}
.ref{color:#7b867d;font-size:.75rem;white-space:nowrap}
.nota{color:#7b867d;font-size:.75rem;margin:.4rem 10px}.nota.lim{color:#17402a;font-size:.85rem}
.nt-lista{list-style:none;margin:0;padding:0}.nt-lista li{padding:8px 12px;border-bottom:1px solid #eef0ea}
.nt-lista a{color:#17402a;font-weight:700;text-decoration:none}.nt-lista small{display:block;color:#7b867d;font-size:.75rem}
.rs{margin:3px 0 2px;color:#3d4a40;font-size:.88rem;line-height:1.35}
.aviso{background:#fdecea;padding:10px;border-radius:8px;margin-top:12px}
footer{color:#7b867d;font-size:.78rem;margin:18px 2px}
"""


def _seta(i: dict) -> str:
    if str(i.get("unidade") or "").startswith("%") and i.get("valor") is not None \
            and i.get("valor_anterior") is not None:
        pp = i["valor"] - i["valor_anterior"]  # percentual: diferença em pontos, não % sobre %
        cls = "up" if pp > 0 else "dn" if pp < 0 else "nt"
        return f"<span class='{cls}'>{'+' if pp > 0 else ''}{_num_br(pp, 0 if pp == pp.to_integral_value() else 1)} p.p.</span>"
    var = i.get("variacao_pct")
    if var is None:
        return ""
    cls, s = ("up", "▲") if var > 0 else ("dn", "▼") if var < 0 else ("nt", "")
    sinal = "+" if var > 0 else ""
    marca = f"<span class='s'>{s}</span>" if s else ""
    return f"<span class='{cls}'>{marca}{sinal}{_num_br(var)}%</span>"


_TRADUZ = {"siembra": "plantio", "cosecha": "colheita", "algodao": "algodão", "girassol": "girassol",
           "farelo_soja": "farelo de soja", "oleo_soja": "óleo de soja", "feijao": "feijão",
           "cevada": "cevada", "amendoim": "amendoim", "aveia": "aveia", "centeio": "centeio"}
# Módulo com mais de uma fonte/país: cada cartão diz de onde é o dado.
PAIS_FONTE = {"usda": ("🇺🇸", "Estados Unidos (USDA)"), "argentina": ("🇦🇷", "Argentina (MAGyP)")}
_TEMPORADA_NASS = range(4, 12)  # Crop Progress semanal: abril a novembro


def _entidade(i: dict) -> str:
    partes = [_TRADUZ.get(p, p) for p in str(i.get("entidade") or "").split("|") if p]
    return " · ".join(p[:1].upper() + p[1:] for p in partes) or i["rotulo"]


def _linha(i: dict, e, rotulo: str | None = None) -> str:
    if i["valor"] is None and i["item"].startswith("usda.crop_") and i["data_edicao"].month not in _TEMPORADA_NASS:
        return (f"<tr><td>{e(rotulo or _rotulo(i))}<br><span class='ref'>relatório semanal de abril a novembro"
                f"</span></td><td class='v'>entressafra</td><td class='p'></td></tr>")
    etq = f"<span class='etq'>{e(i['etiqueta'])}</span>" if i.get("etiqueta") else ""
    ref = i.get("data_referencia")
    nat = i.get("natureza")
    nota = f"{ref:%d/%m}" if ref else ""
    if nat and nat != "OBSERVADO":
        nota += f" · {nat.lower()}"
    cls = " class='c2'" if i["item"].endswith("_c2") else ""
    return (f"<tr{cls}><td>{e(rotulo or _rotulo(i))}{etq}<br><span class='ref'>{e(nota)}</span></td>"
            f"<td class='v'>{e(_valor(i['valor'], i.get('unidade')))}</td><td class='p'>{_seta(i)}</td></tr>")


def _cartao(titulo: str, icone: str, itens: list[dict], e, ouro=False, por_entidade=False) -> str:
    if not itens:
        return ""
    corpo = "".join(_linha(i, e, _entidade(i) if por_entidade else None) for i in itens)
    return (f"<section class='cartao{' ouro' if ouro else ''}'><h3>{icone} {e(titulo)}</h3>"
            f"<table>{corpo}</table></section>")


def _cm(v) -> str:
    return f"{_num_br(Decimal(v), 0)} cm"


def _delta(v) -> str:
    if v is None:
        return ""
    cls = "up" if v > 0 else "dn" if v < 0 else "nt"
    return f"<span class='{cls}'>{'+' if v > 0 else ''}{_num_br(Decimal(v), 0)} cm</span>"


def _limite_do_dia(limites, dia):
    """Limite vigente no dia: o publicado para o dia ou, se ainda não saiu, o último anterior."""
    return next(((d, v, ref) for d, v, ref in limites if d <= dia), None)


def _cartao_historico(i: dict, e) -> str:
    """Estação de rio: cota dos últimos dias, variação diária e da semana (mais recente no topo).

    Com limite da ANA (Sala de Situação): referência, limite e diferença (cota - limite) por dia."""
    det = i.get("detalhe") or {}
    titulo = str(i["rotulo"]).replace("Cota ", "") + (f" — rio {det['rio']}" if det.get("rio") else "")
    hist = i.get("historico") or []
    if not hist:
        return (f"<section class='cartao'><h3>🌊 {e(titulo)}</h3><table><tr><td>sem dado</td></tr></table>"
                "</section>")
    limites = i.get("limites") or []
    vigente = limites[0] if limites else None  # (dia do boletim, limite, referência) mais recente
    linhas = []
    for n, (dia, v) in enumerate(hist):
        ant = hist[n + 1][1] if n + 1 < len(hist) else None
        rot = f"{dia.day:02d}/{dia.month:02d}" + (f" <span class='ref'>até {e(det['hora_leitura'])}</span>"
                                                    if n == 0 and det.get("hora_leitura") else "")
        extra = ""
        if vigente:
            lim = _limite_do_dia(limites, dia)
            if lim is None:
                extra = "<td class='p'>—</td>"
            else:
                outro = ("" if lim[1:] == vigente[1:] else
                         f"<br><span class='ref'>{e(lim[2] or '—')} · limite {_cm(lim[1])}</span>")
                extra = f"<td class='p'>{_delta(v - lim[1])}{outro}</td>"
        linhas.append(f"<tr><td>{rot}</td><td class='v'>{_cm(v)}</td>"
                      f"<td class='p'>{_delta(v - ant if ant is not None else None)}</td>{extra}</tr>")
    semana = (f"<tr class='c2'><td>Em {len(hist) - 1} dias</td><td></td>"
              f"<td class='p'>{_delta(hist[0][1] - hist[-1][1])}</td>{'<td></td>' if vigente else ''}</tr>"
              if len(hist) > 1 else "")
    etq = f" <span class='etq'>{e(i['etiqueta'])}</span>" if i.get("etiqueta") else ""
    cab = "<td class='p'>Dif. limite</td>" if vigente else ""
    topo = nota = ""
    if vigente:
        topo = (f"<p class='nota lim'>Referência: <b>{e(vigente[2] or '—')}</b> · Limite: <b>{_cm(vigente[1])}</b>"
                f" <span class='ref'>(ANA {vigente[0].day:02d}/{vigente[0].month:02d})</span></p>")
        nota = ("<p class='nota'>Referência e limite: Sala de Situação ANA; dia ainda sem boletim usa o último "
                "limite. Em Estiagem o limite é a Cota 95% da estação (nível superado em 95% do tempo). "
                "Dif. limite = cota − limite (negativo = abaixo do limite).</p>")
    return (f"<section class='cartao'><h3>🌊 {e(titulo)}{etq}</h3>{topo}<table>"
            f"<tr class='c2'><td>Dia</td><td class='v'>Cota</td><td class='p'>Δ dia</td>{cab}</tr>"
            + "".join(linhas) + semana + "</table>" + nota + "</section>")


def _data_longa(d: date) -> str:
    return f"{_SEMANA[d.weekday()]}, {d.day} de {_MESES_LONGOS[d.month - 1]} de {d.year}"


def relatorios(itens: list[dict]) -> list[tuple[str, str, list[dict]]]:
    """[(slug, nome, itens)] na ordem da grade: um relatório por módulo; cotações + notícias juntas."""
    out: dict[str, tuple[str, list[dict]]] = {}
    for i in itens:
        slug = RELATORIO_DO_MODULO.get(i["modulo"], i["modulo"])
        nome = NOME_RELATORIO.get(slug) or _MODULOS.get(i["modulo"], i["modulo"])
        out.setdefault(slug, (nome, []))[1].append(i)
    return [(slug, nome, lista) for slug, (nome, lista) in out.items()]


def _url(bucket: str, nome: str, prefixo: str = PREFIXO) -> str:
    return f"{URL_GCS}/{bucket}/{prefixo}/{nome}"


def _abertura(titulo: str, d: date, e, subtitulo: str) -> list[str]:
    return ["<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>",
            "<meta name='viewport' content='width=device-width,initial-scale=1'>",
            f"<title>{e(titulo)}</title><style>{_CSS}</style></head><body><div class='pg'>",
            f"<header><h1>{subtitulo}</h1>",
            f"<div class='sub'>📅 <b>{e(_data_longa(d))}</b> · Boletim NIVON · uso interno</div></header>"]


def render_indice(rels: list[tuple[str, str, list[dict]]], d: date, *, bucket: str, repeticao: bool,
                  gerado_em: datetime, prefixo: str = PREFIXO, teste: bool = False) -> str:
    """Índice da edição: um cartão por relatório, com link e contagem de itens sem dado."""
    e = html.escape
    partes = _abertura(f"Boletim NIVON — {d:%d/%m/%Y}", d, e, "Relatórios do dia <span>NIVON</span>")
    if teste:
        partes.append("<p class='aviso'>Edição de TESTE: todos os relatórios, independentemente do dia da "
                      "semana (não substitui o boletim do dia).</p>")
    if repeticao:
        partes.append(f"<p class='aviso'>Sem edição hoje (fim de semana/feriado). Relatórios de {d:%d/%m}.</p>")
    partes.append("<section class='cartao'><ul class='nt-lista'>")
    for slug, nome, lista in rels:
        com = sum(1 for i in lista if i["valor"] is not None or (i.get("detalhe") or {}).get("titulo"))
        icone = "📈" if slug == "mercado" else _ICONES.get(slug, "📌")
        link = e(_url(bucket, f"{slug}.html", prefixo), quote=True)
        partes.append(f"<li><a href='{link}'>{icone} {e(nome)}</a>"
                      f"<small>{com} de {len(lista)} itens com dado</small></li>")
    if not rels:
        partes.append("<li><small>Nenhum relatório programado para esta data.</small></li>")
    partes.append("</ul></section>")
    partes.append(f"<footer>Gerado em {gerado_em.astimezone(SP):%d/%m/%Y %H:%M} (Brasília). "
                  "Uso interno — não distribuir.</footer></div></body></html>")
    return "\n".join(partes)


def render_html(itens: list[dict], d: date, *, repeticao: bool, gerado_em: datetime,
                relatorio: str | None = None, indice_url: str | None = None, teste: bool = False) -> str:
    e = html.escape  # todo texto vindo de fonte é UNTRUSTED_EXTERNAL
    titulo = f"{relatorio} — {d:%d/%m/%Y}" if relatorio else f"Boletim NIVON — {d:%d/%m/%Y}"
    cab = (f"{e(relatorio)} <span>NIVON</span>" if relatorio
           else "Resumo estratégico <span>do agronegócio</span>")
    partes = _abertura(titulo, d, e, cab)
    if indice_url:
        partes.append(f"<p class='sub'><a href='{e(indice_url, quote=True)}'>← Todos os relatórios do dia</a></p>")
    if teste:
        partes.append("<p class='aviso'>Edição de TESTE: todos os relatórios, independentemente do dia da "
                      "semana (não substitui o boletim do dia).</p>")
    if repeticao:
        partes.append(f"<p class='aviso'>Sem edição hoje (fim de semana/feriado). Abaixo, a edição de "
                      f"{d:%d/%m} com os dados mais recentes coletados.</p>")
    por_modulo: dict[str, list[dict]] = {}
    for i in itens:
        por_modulo.setdefault(i["modulo"], []).append(i)

    mercado = por_modulo.pop("resumo_mercado", [])
    if mercado:
        refs = [i["data_referencia"] for i in mercado if i["item"].startswith("cbot.") and i["data_referencia"]]
        fech = f" — fechamento {max(refs):%d/%m}" if refs else ""
        partes.append(f"<div class='faixa'>📈 Cotações{fech}</div><div class='grade'>")
        usados = set()
        for n, (nome, icone, series) in enumerate(CARTOES_MERCADO):
            sel = [i for s in series for i in mercado if i["item"] == s]
            usados.update(id(i) for i in sel)
            partes.append(_cartao(nome, icone, sel, e, ouro=(n == 3)))
        resto = [i for i in mercado if id(i) not in usados]
        partes.append(_cartao("Outros indicadores", "📌", resto, e))
        partes.append("</div>")

    noticias = por_modulo.pop("noticias", [])
    if noticias:
        partes.append("<div class='faixa'>📰 Notícias relevantes</div><section class='cartao'><ul class='nt-lista'>")
        for i in noticias:
            det = i.get("detalhe") or {}
            if not det.get("titulo"):
                partes.append("<li><small>Sem manchetes coletadas.</small></li>")
                continue
            link = _link_seguro(det.get("link"))
            t = e(det["titulo"])
            t = f"<a href='{e(link, quote=True)}' rel='noopener noreferrer'>{t}</a>" if link else t
            etq = f"<span class='etq'>{e(i['etiqueta'])}</span>" if i.get("etiqueta") else ""
            resumo = f"<p class='rs'>{e(det['resumo'])}</p>" if det.get("resumo") else ""
            origem = " · ".join(x for x in (str(det.get("veiculo") or ""),
                                            str(det.get("categoria") or "").replace("-", " ")) if x)
            partes.append(f"<li>{t}{etq}{resumo}<small>{e(origem)}</small></li>")
        partes.append("</ul></section>")

    for modulo, lista in por_modulo.items():
        nome = _MODULOS.get(modulo, modulo)
        if any(i.get("historico") is not None for i in lista):
            partes.append(f"<div class='faixa'>{_ICONES.get(modulo, '📌')} {e(nome)}</div><div class='grade'>")
            partes.extend(_cartao_historico(i, e) for i in lista)
            partes.append("</div>")
            continue
        partes.append(f"<div class='faixa'>{_ICONES.get(modulo, '📌')} {e(nome)}</div><div class='grade'>")
        fontes = list(dict.fromkeys(i["fonte"] for i in lista))
        por_pais = len(fontes) > 1 and all(f in PAIS_FONTE for f in fontes)
        for fonte in (fontes if por_pais else [None]):
            grupo_fonte = [i for i in lista if fonte is None or i["fonte"] == fonte]
            icone, pais = PAIS_FONTE[fonte] if fonte else ("", "")
            # Séries de valor único juntas num cartão; série com várias entidades ganha cartão próprio.
            partes.append(_cartao(pais or nome, icone, [i for i in grupo_fonte if not i.get("varias_entidades")], e))
            por_serie: dict[str, list[dict]] = {}
            for i in grupo_fonte:
                if i.get("varias_entidades"):
                    por_serie.setdefault(i["rotulo"], []).append(i)
            for rotulo, grupo in por_serie.items():
                ref = max((i["data_referencia"] for i in grupo if i["data_referencia"]), default=None)
                quando = f" — semana até {ref:%d/%m}" if ref and grupo[0].get("unidade") == "t" else ""
                titulo = (f"{pais.split(' (')[0]}: {rotulo}" if pais else rotulo) + quando
                partes.append(_cartao(titulo, icone, grupo, e, por_entidade=True))
        partes.append("</div>")

    if not itens:
        partes.append("<p class='aviso'>Nenhum item programado para esta data.</p>")
    partes.append(f"<footer>Variação contra a observação anterior da mesma série. “Atualizado em” = fonte sem "
                  f"coleta válida no intervalo; “Reserva” = fonte alternativa identificada. Gerado em "
                  f"{gerado_em.astimezone(SP):%d/%m/%Y %H:%M} (Brasília). Uso interno — não distribuir.</footer>")
    partes.append("</div></body></html>")
    return "\n".join(partes)


def gravar_gcs(bucket: str, arquivos: dict[str, tuple[str, str]], *, cliente=None, sdk=None) -> list[str]:
    if sdk is None:
        from google.cloud import storage as sdk
    b = (cliente or sdk.Client()).bucket(bucket)
    out = []
    for nome, (conteudo, tipo) in arquivos.items():
        blob = b.blob(nome)
        blob.cache_control = "no-store"
        blob.upload_from_string(conteudo.encode("utf-8"), content_type=tipo)
        out.append(f"gs://{bucket}/{nome}")
    return out


def main(argv=None, *, env=None, consultar=consultar_observacoes, ultimas=ultimas_execucoes_ok,
         gravar=gravar_gcs, registrar=registrar_saude, agora=lambda: datetime.now(timezone.utc)):
    env = os.environ if env is None else env
    p = argparse.ArgumentParser(description="NIVON boletim diário (Cloud Run Job)")
    p.add_argument("--data", type=date.fromisoformat, help="edição AAAA-MM-DD (padrão: hoje em Brasília)")
    p.add_argument("--todos-modulos", action="store_true",
                   help="teste: gera todos os relatórios (qualquer dia) em boletim/teste/, sem tocar o boletim do dia")
    a = p.parse_args(argv)
    if env.get("NIVON_BOLETIM_HABILITADO") != "true":
        print("BOLETIM_NAO_HABILITADO: defina NIVON_BOLETIM_HABILITADO=true no job")
        return 3
    projeto, dataset, bucket = (env.get("NIVON_BQ_PROJECT", ""), env.get("NIVON_BQ_DATASET", ""),
                                env.get("NIVON_GCS_BUCKET", ""))
    if projeto != PROJETO_ESPERADO or not dataset or not bucket:
        print("DESTINO_INVALIDO: NIVON_BQ_PROJECT/NIVON_BQ_DATASET/NIVON_GCS_BUCKET")
        return 3
    t0 = agora()
    dados = config.carregar()
    if a.data:
        d, repeticao = a.data, False
    else:
        d, repeticao = data_edicao(t0.astimezone(SP).date())
    modulos = (list(dados["boletim"]["modulos"]) + ["especial_mensal"] if a.todos_modulos
               else boletim.modulos_do_dia(d, dados=dados))
    prefixo = f"{PREFIXO}/teste" if a.todos_modulos else PREFIXO
    if a.todos_modulos:
        repeticao = False
    series = sorted({s for m in modulos
                     for s in config.expandir((dados["boletim"]["especial_mensal"] if m == "especial_mensal"
                                               else dados["boletim"]["modulos"][m])["itens"], dados)}
                    | {fb for s, meta in config.series(dados).items() if (fb := meta.get("fallback"))}
                    | {lim for s, meta in config.series(dados).items() if (lim := meta.get("limite"))})
    status, codigo, gravados, resumo = "FALHA", 1, [], {}
    try:
        obs = consultar(projeto, dataset, d, series) if series else []
        try:
            frescas = fontes_frescas(ultimas(projeto), t0, dados)
        except Exception as exc:  # sem saúde: tudo sai como contingência, nunca como dado fresco
            print(json.dumps({"aviso": "SAUDE_INDISPONIVEL", "erro": type(exc).__name__}))
            frescas = set()
        itens = boletim.montar(d, obs, fontes_ok_hoje=frescas, dados=dados, modulos=modulos)
        com_valor = sum(1 for i in itens if i["valor"] is not None)
        rels = relatorios(itens)
        H = "text/html; charset=utf-8"
        indice = render_indice(rels, d, bucket=bucket, repeticao=repeticao, gerado_em=t0, prefixo=prefixo,
                               teste=a.todos_modulos)
        txt = (f"Boletim NIVON {d:%d/%m/%Y}" + (" (repetição: fim de semana/feriado)" if repeticao else "")
               + "\n" + boletim.texto(itens))
        arquivos = {f"{prefixo}/{d.isoformat()}.html": (indice, H),
                    f"{prefixo}/{d.isoformat()}.txt": (txt, "text/plain; charset=utf-8"),
                    f"{prefixo}/ultimo.html": (indice, H)}
        for slug, nome, lista in rels:
            pagina = render_html(lista, d, repeticao=repeticao, gerado_em=t0, relatorio=nome,
                                 indice_url=_url(bucket, "ultimo.html", prefixo), teste=a.todos_modulos)
            arquivos[f"{prefixo}/{d.isoformat()}/{slug}.html"] = (pagina, H)
            arquivos[f"{prefixo}/{slug}.html"] = (pagina, H)
        gravados = gravar(bucket, arquivos)
        resumo = {"edicao": d.isoformat(), "repeticao": repeticao, "teste": a.todos_modulos,
                  "itens": len(itens), "com_valor": com_valor,
                  "contingencia": sum(1 for i in itens if i["contingencia"]), "observacoes": len(obs),
                  "relatorios": [slug for slug, _, _ in rels]}
        # Edição de dia útil sem nenhum valor é falha (fica visível em saude_fontes), mas o arquivo é gravado.
        if com_valor or not itens:
            status, codigo = "OK", 0
    except Exception as exc:
        print(json.dumps({"erro": type(exc).__name__, "detalhe": str(exc)[:300]}))
    print(json.dumps({"boletim": resumo, "arquivos": gravados, "status": status}))
    if a.todos_modulos:
        return codigo  # teste não entra em saude_fontes (não é a edição do dia)
    execucao_id = env.get("CLOUD_RUN_EXECUTION") or t0.strftime("local-%Y%m%dT%H%M%SZ")
    try:
        registrar([{"fonte": "boletim", "status": status, "etapa_falha": None if codigo == 0 else "edicao",
                    "codigo_saida": codigo, "inicio": t0.isoformat(), "fim": agora().isoformat(),
                    "duracao_s": round((agora() - t0).total_seconds(), 3)}],
                  execucao_id=execucao_id, revisao=env.get("NIVON_REVISAO", "desconhecida"), projeto=projeto)
    except Exception as exc:
        print(json.dumps({"aviso": "SAUDE_NAO_REGISTRADA", "erro": type(exc).__name__}))
    return codigo


if __name__ == "__main__":
    sys.exit(main())
