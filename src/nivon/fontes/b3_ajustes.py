"""B3: ajuste do dia anterior dos futuros DI1, etanol hidratado (ETH), milho (CCM), café arábica (ICF) e soja (SJC).

Fonte: API pública de cotações do site da B3 (cotacao.b3.com.br, a mesma da página
de cotações). Usa `prvsDayAdjstmntPric` (ajuste do último pregão), que é o preço
oficial de referência. Depois do fechamento (carimbo `Msg.dtTm` a partir de HORA_AJUSTE, horário
de Brasília) o campo já traz o ajuste do próprio dia: a referência é o dia do carimbo. Antes disso,
é o último dia útil anterior. Feriado da B3 não é conhecido aqui, por isso a data fica marcada
como `data_referencia_inferida`.

Histórico (NIVON_HISTORICO_DESDE): arquivo público diário "Preços referenciais" da B3 (pesquisapregao,
PRAAMMDD.zip -> BVBG.086 XML), ajuste oficial (AdjstdQt) de cada futuro com a data do pregão (TradDt, não
inferida). Vencimento estimado pela regra de cada contrato (marcado `vencimento_estimado`). (Coletas das 20h15 confirmam: o ajuste do dia já está no campo;
às 14h15 ainda é o do pregão anterior.)
direito_uso = uso_interno_ia.
"""
from __future__ import annotations

import io
import json
import re
import zipfile
from calendar import monthrange
from datetime import date, datetime, timedelta
from xml.etree import ElementTree as ET

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs, periodo_historico

NOME = "b3"
DATASET = "B3_AJUSTES_FUTUROS"
HOSTS = frozenset({"cotacao.b3.com.br", "www.b3.com.br"})
SERIES = frozenset({"b3.etanol", "b3.di_futuro", "b3.milho_b3", "b3.cafe_b3", "b3.soja_b3"})
URL = "https://cotacao.b3.com.br/mds/api/v1/DerivativeQuotation/{a}"
ATIVOS = {
    "DI1": ("di", "% a.a."),
    "ETH": ("etanol", "R$/m³"),
    "CCM": ("milho_b3", "R$/sc"),
    "ICF": ("cafe_b3", "US$/sc"),  # café arábica 4/5, saca de 60 kg
    "SJC": ("soja_b3", "US$/sc"),  # soja cross listed CME, saca de 60 kg
}


URL_PR = "https://www.b3.com.br/pesquisapregao/download?filelist=PR{d:%y%m%d}.zip,"
HISTORICO_MIN = date(2024, 1, 2)
PR_MAX = 40_000_000        # ZIP diário (~10 MB)
XML_MAX = 400_000_000      # XML descompactado (~115 MB)
# DI1 fica fora: no arquivo o ajuste é PU, não a taxa % a.a. da série diária
RX_FUT = re.compile(r"^(ETH|CCM|ICF|SJC)([FGHJKMNQUVXZ])(\d{2})$")
MES_CODIGO = {c: i + 1 for i, c in enumerate("FGHJKMNQUVXZ")}


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    hist = periodo_historico(env or {}, HISTORICO_MIN, agora.date())
    if hist:
        d, fim, out = hist[0], min(hist[1], agora.date() - timedelta(days=1)), []
        while d <= fim:
            if d.weekday() < 5:  # feriado da B3: arquivo vem vazio e é ignorado
                out.append(Pedido(f"pr_{d:%y%m%d}", URL_PR.format(d=d), ("application/octet-stream", "application/zip"),
                                  contexto={"tipo": "pr", "dia": d.isoformat()}, max_bytes=PR_MAX))
            d += timedelta(days=1)
        return out
    return [Pedido(a, URL.format(a=a), ("application/json",), contexto={"ativo": a}) for a in ATIVOS]


HORA_AJUSTE = 18


def referencia(carimbo: datetime) -> date:
    """Pregão do ajuste em `prvsDayAdjstmntPric` para o carimbo da B3 (horário de Brasília)."""
    if carimbo.hour >= HORA_AJUSTE and carimbo.weekday() < 5:
        return carimbo.date()
    return dia_util_anterior(carimbo.date())


def dia_util_anterior(d: date) -> date:
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def vencimento_estimado(ativo: str, mes: int, ano: int) -> date:
    """Regra de vencimento por contrato (aproximada; dia útil exato depende de feriados da B3)."""
    if ativo in ("CCM", "SJC"):
        return date(ano, mes, 15)
    return date(ano, mes, monthrange(ano, mes)[1])  # ETH, ICF: fim do mês


def ler_precos_referenciais(raw: bytes, dia: date, agora: datetime) -> list[dict]:
    """ZIP PRAAMMDD (ZIP dentro de ZIP com versões do BVBG.086): usa a última versão do dia."""
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        if not z.namelist():
            return []  # sem pregão (feriado)
        internos = [i for i in z.infolist() if i.filename.lower().endswith(".zip")]
        if len(internos) != 1 or internos[0].file_size > PR_MAX:
            raise ErroFonte(f"B3 PR {dia}: esperado um ZIP interno")
        zi = zipfile.ZipFile(io.BytesIO(z.read(internos[0])))
    except zipfile.BadZipFile as exc:
        raise ErroFonte(f"B3 PR {dia}: ZIP inválido") from exc
    xmls = sorted((i for i in zi.infolist() if i.filename.lower().endswith(".xml")), key=lambda i: i.filename)
    if not xmls or xmls[-1].file_size > XML_MAX:
        raise ErroFonte(f"B3 PR {dia}: XML ausente ou grande demais")
    regs = []
    with zi.open(xmls[-1]) as fh:
        pilha = []  # ancestrais: cada PricRpt lido é removido do pai (sem isso a árvore inteira fica em memória)
        for ev, el in ET.iterparse(fh, events=("start", "end")):
            if ev == "start":
                pilha.append(el)
                continue
            pilha.pop()
            nome_tag = el.tag.rsplit("}", 1)[-1]
            if nome_tag == "BizGrp":  # um envelope por instrumento: descarta depois de lido
                el.clear()
                if pilha:
                    pilha[-1].remove(el)
                continue
            if nome_tag != "PricRpt":
                continue
            tk = (el.findtext(".//{*}TckrSymb") or "").strip()
            m = RX_FUT.match(tk)
            ajuste = decimal(el.findtext(".//{*}AdjstdQt")) if m else None
            pregao = el.findtext(".//{*}TradDt/{*}Dt")
            if m and ajuste is not None and pregao == dia.isoformat():
                nome, unidade = ATIVOS[m.group(1)]
                venc = vencimento_estimado(m.group(1), MES_CODIGO[m.group(2)], 2000 + int(m.group(3)))
                abertos = el.findtext(".//{*}OpnIntrst")
                regs.append(obs(fonte="b3", serie=f"b3.{nome}_curva", entidade=tk, referencia=dia,
                                valor=ajuste, unidade=unidade,
                                extra={"vencimento": venc.isoformat(), "vencimento_estimado": True,
                                       "contratos_abertos": int(abertos) if (abertos or "").isdigit() else None,
                                       "data_referencia_inferida": False, "preco": "ajuste do pregão",
                                       "origem": "B3 Preços referenciais (BVBG.086)",
                                       "data_coleta": agora.isoformat()}))
    if not regs:
        raise ErroFonte(f"B3 PR {dia}: nenhum futuro com ajuste")
    return regs


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    if (pedido.contexto or {}).get("tipo") == "pr":
        return ler_precos_referenciais(raw, date.fromisoformat(pedido.contexto["dia"]), agora)
    d = json.loads(raw)
    if (d.get("BizSts") or {}).get("cd") != "OK":
        raise ErroFonte("B3 respondeu sem status OK")
    carimbo = datetime.strptime(d["Msg"]["dtTm"], "%Y-%m-%d %H:%M:%S")
    ref = referencia(carimbo)
    ativo = pedido.contexto["ativo"]
    nome, unidade = ATIVOS[ativo]
    regs = []
    for s in d.get("Scty") or []:
        if (s.get("mkt") or {}).get("cd") != "FUT":
            continue
        q, resumo = s.get("SctyQtn") or {}, (s.get("asset") or {}).get("AsstSummry") or {}
        ajuste = decimal(q.get("prvsDayAdjstmntPric"))
        if ajuste is None:
            continue
        regs.append(obs(fonte="b3", serie=f"b3.{nome}_curva", entidade=s["symb"], referencia=ref,
                        valor=ajuste, unidade=unidade,
                        extra={"vencimento": resumo.get("mtrtyCode"), "contratos_abertos": resumo.get("opnCtrcts"),
                               "data_referencia_inferida": True, "carimbo_b3": d["Msg"]["dtTm"],
                               "preco": "ajuste do pregão anterior", "data_coleta": agora.isoformat()}))
    if not regs:
        raise ErroFonte(f"B3 {ativo}: nenhum futuro com ajuste")
    return regs


CONSOLIDAR_POR_RESPOSTA = True  # agrupa por (série, pregão): um ZIP diário (~13 MB em base64) por lote de RAW


def consolidar(registros: list[dict], agora: datetime) -> list[dict]:
    """Séries do boletim: DI = contrato com mais posições em aberto; demais = vencimento mais próximo."""
    extras = []
    grupos: dict[tuple[str, str], list[dict]] = {}
    for r in registros:
        grupos.setdefault((r["campos"]["serie"], r["referencia"]), []).append(r)
    for (serie, ref), rs in grupos.items():
        if serie == "b3.di_curva":
            esc, alvo, regra = max(rs, key=lambda x: x["campos"]["contratos_abertos"] or 0), "b3.di_futuro", \
                "contrato DI1 com mais posições em aberto"
        else:
            vivos = [x for x in rs if (x["campos"]["vencimento"] or "") >= ref]
            if not vivos:
                continue
            esc = min(vivos, key=lambda x: x["campos"]["vencimento"])
            alvo = serie.removesuffix("_curva")
            regra = "vencimento mais próximo ainda não vencido"
        extras.append({**esc, "identidade": f"{alvo}|{ref}",
                       "campos": {**esc["campos"], "serie": alvo, "contrato": esc["campos"]["entidade"],
                                  "regra_contrato": regra}})
    return registros + extras
