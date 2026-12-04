"""Cloud Run Job `nivon-boletim`: monta a edição do dia e grava HTML/texto privados no GCS.

Lê `nivon_observacoes` (BigQuery) e a saúde das fontes, chama o montador puro
(`nivon.terminal.boletim`) e grava `gs://<bucket>/boletim/AAAA-MM-DD.{html,txt}`
mais `boletim/ultimo.html`. Nada é público: o objeto herda o IAM privado do bucket.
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
        "JSON_VALUE(campos, '$.veiculo') AS veiculo, JSON_VALUE(campos, '$.posicao') AS posicao "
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
        campos = {k: r[k] for k in ("titulo", "link", "veiculo", "posicao") if r[k] is not None}
        out.append({"serie": r["serie"], "entidade": r["entidade"], "data_referencia": r["data_referencia"],
                    "valor": r["valor"], "natureza": r["natureza"], "campos": campos})
    return out


def _fmt(v: Decimal | None) -> str:
    if v is None:
        return "sem dado"
    casas = 0 if abs(v) >= 100_000 else 2
    s = f"{v:,.{casas}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def _link_seguro(url) -> str | None:
    return url if isinstance(url, str) and url.startswith(("https://", "http://")) else None


def render_html(itens: list[dict], d: date, *, repeticao: bool, gerado_em: datetime) -> str:
    e = html.escape  # todo texto vindo de fonte é UNTRUSTED_EXTERNAL
    titulo = f"Boletim NIVON — {d:%d/%m/%Y}"
    partes = [
        "<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>{e(titulo)}</title><style>",
        "body{font-family:system-ui,sans-serif;max-width:860px;margin:0 auto;padding:16px;color:#1b1b1b;background:#fff}",
        "h1{font-size:1.4rem;margin:0}h2{font-size:1.1rem;margin:24px 0 6px;border-bottom:2px solid #2e7d32}",
        "table{width:100%;border-collapse:collapse;font-size:.92rem}td{padding:4px 6px;border-bottom:1px solid #eee}",
        "td.n{text-align:right;white-space:nowrap}.verde{color:#1b7f2a}.vermelho{color:#c62828}",
        ".etq{font-size:.78rem;color:#8a5a00;background:#fff4d6;padding:1px 5px;border-radius:4px}",
        ".meta{color:#666;font-size:.8rem}.aviso{background:#fdecea;padding:8px;border-radius:6px}",
        "</style></head><body>",
        f"<h1>{e(titulo)}</h1>",
        f"<p class='meta'>Uso interno — não distribuir. Gerado em {gerado_em.astimezone(SP):%d/%m/%Y %H:%M} (Brasília).</p>",
    ]
    if repeticao:
        partes.append(f"<p class='aviso'>Sem edição hoje (fim de semana/feriado). Abaixo, a edição de {d:%d/%m} "
                      "com os dados mais recentes coletados.</p>")
    modulo = None
    for i in itens:
        if i["modulo"] != modulo:
            if modulo is not None:
                partes.append("</table>")
            modulo = i["modulo"]
            partes.append(f"<h2>{e(_MODULOS.get(modulo, modulo))}</h2><table>")
        det = i.get("detalhe") or {}
        etq = f" <span class='etq'>{e(i['etiqueta'])}</span>" if i.get("etiqueta") else ""
        if det.get("titulo"):
            link = _link_seguro(det.get("link"))
            t = e(det["titulo"])
            t = f"<a href='{e(link, quote=True)}' rel='noopener noreferrer'>{t}</a>" if link else t
            partes.append(f"<tr><td>{t} <span class='meta'>{e(str(det.get('veiculo') or ''))}</span>{etq}</td></tr>")
            continue
        nome = e(i["rotulo"]) + (f" — {e(str(i['entidade']))}" if i.get("varias_entidades") else "")
        valor = _fmt(i["valor"]) + (f" {e(i['unidade'])}" if i["valor"] is not None and i.get("unidade") else "")
        var = i.get("variacao_pct")
        var_txt = "" if var is None else f"<span class='{i['cor']}'>{'+' if var > 0 else ''}{_fmt(var)}%</span>"
        ref = i.get("data_referencia")
        ref_txt = f"{ref:%d/%m}" if ref else ""
        nat = f" · {e(i['natureza'].lower())}" if i.get("natureza") and i["natureza"] != "OBSERVADO" else ""
        partes.append(f"<tr><td>{nome}{etq}</td><td class='n'>{valor}</td><td class='n'>{var_txt}</td>"
                      f"<td class='n meta'>{ref_txt}{nat}</td></tr>")
    if modulo is not None:
        partes.append("</table>")
    else:
        partes.append("<p class='aviso'>Nenhum item programado para esta data.</p>")
    partes.append("<p class='meta'>Variação: contra a observação anterior da mesma série. "
                  "“Atualizado em” = fonte sem coleta válida no intervalo; “Reserva” = fonte alternativa identificada.</p>")
    partes.append("</body></html>")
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
    series = sorted({s for m in boletim.modulos_do_dia(d, dados=dados)
                     for s in config.expandir((dados["boletim"]["especial_mensal"] if m == "especial_mensal"
                                               else dados["boletim"]["modulos"][m])["itens"], dados)}
                    | {fb for s, meta in config.series(dados).items() if (fb := meta.get("fallback"))})
    status, codigo, gravados, resumo = "FALHA", 1, [], {}
    try:
        obs = consultar(projeto, dataset, d, series) if series else []
        try:
            frescas = fontes_frescas(ultimas(projeto), t0, dados)
        except Exception as exc:  # sem saúde: tudo sai como contingência, nunca como dado fresco
            print(json.dumps({"aviso": "SAUDE_INDISPONIVEL", "erro": type(exc).__name__}))
            frescas = set()
        itens = boletim.montar(d, obs, fontes_ok_hoje=frescas, dados=dados)
        com_valor = sum(1 for i in itens if i["valor"] is not None)
        html_txt = render_html(itens, d, repeticao=repeticao, gerado_em=t0)
        txt = (f"Boletim NIVON {d:%d/%m/%Y}" + (" (repetição: fim de semana/feriado)" if repeticao else "")
               + "\n" + boletim.texto(itens))
        arquivos = {f"{PREFIXO}/{d.isoformat()}.html": (html_txt, "text/html; charset=utf-8"),
                    f"{PREFIXO}/{d.isoformat()}.txt": (txt, "text/plain; charset=utf-8"),
                    f"{PREFIXO}/ultimo.html": (html_txt, "text/html; charset=utf-8")}
        gravados = gravar(bucket, arquivos)
        resumo = {"edicao": d.isoformat(), "repeticao": repeticao, "itens": len(itens), "com_valor": com_valor,
                  "contingencia": sum(1 for i in itens if i["contingencia"]), "observacoes": len(obs)}
        # Edição de dia útil sem nenhum valor é falha (fica visível em saude_fontes), mas o arquivo é gravado.
        if com_valor or not itens:
            status, codigo = "OK", 0
    except Exception as exc:
        print(json.dumps({"erro": type(exc).__name__, "detalhe": str(exc)[:300]}))
    print(json.dumps({"boletim": resumo, "arquivos": gravados, "status": status}))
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
