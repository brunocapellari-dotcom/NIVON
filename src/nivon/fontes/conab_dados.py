"""Conab, Portal de Informações (dados abertos em TXT, atualizados todo domingo).

Arquivos completos (cada um traz toda a série; o histórico vem junto, sem carga separada):
  Frete.txt                     frete rodoviário de grãos por rota e mês desde 2014 (pesquisa e contrato)
  PrecosSemanalUF.txt           preço semanal por UF (grãos: recebido pelo produtor e atacado)
  OfertaDemanda.txt             quadro de oferta e demanda Brasil por safra (vintage = semana da coleta)
  PrecosInsumosMensalMunicipio  preço mensal de insumos nos municípios de MT
  LevantamentoGraos.txt         todos os levantamentos por UF desde 2017/18 (área e produção)
  SerieHistoricaGraos.txt       série histórica por UF desde 1976/77 (área e produção)

Colunas conferidas (fail-closed). A coluna de produtividade dos dois arquivos de safra vem
arredondada a t/ha inteiro e não é usada (calcular de produção/área quando preciso, INFERIDO).
Só entra no BigQuery referência a partir de 01/2010 (decisão do Bruno, 07/12/2026): a série
histórica desde 1976/77 inchava a carga (90 mil linhas) sem uso no boletim nem na IA. O arquivo
inteiro continua preservado no RAW do GCS; para recuperar antes de 2010, mudar DESDE.
Levantamento: a Conab não publica a data de cada levantamento no arquivo; referência = 1º de
janeiro do 1º ano do ano agrícola, número do levantamento na entidade (nunca data inventada).
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from nivon.fontes.base import ErroFonte, Pedido, obs

NOME = "conab_dados"
DATASET = "CONAB_PORTAL_DADOS_ABERTOS"
HOSTS = frozenset({"portaldeinformacoes.conab.gov.br"})
SERIES = frozenset({"conab.frete", "conab.preco_semanal", "conab.oferta_demanda", "conab.preco_insumo_mt",
                    "conab.levantamento_uf", "conab.serie_historica_uf"})
BASE = "https://portaldeinformacoes.conab.gov.br/downloads/arquivos/"
TXT = ("text/plain",)
ARQUIVOS = {
    "frete": ("Frete.txt", ["dsc_fonte", "municipio_origem", "cod_ibge_origem", "uf_origem", "municipio_destino",
                            "cod_ibge_destino", "uf_destino", "ano", "mes", "distancia_km",
                            "valor_frete_tonelada", "valor_tonelada_km"]),
    "preco_semanal": ("PrecosSemanalUF.txt", ["produto", "classificao_produto", "id_produto", "uf", "regiao", "ano",
                                              "mes", "data_inicial_final_semana", "semana",
                                              "dsc_nivel_comercializacao", "valor_produto_kg"]),
    "oferta_demanda": ("OfertaDemanda.txt", ["produto", "id_produto", "dsc_safra", "estoque_inicial_1000t",
                                             "producao_1000t", "importacao_1000t", "consumo_1000t",
                                             "exportacao_1000t", "estoque_final_1000t"]),
    "insumo": ("PrecosInsumosMensalMunicipio.txt", ["produto", "classificao_produto", "id_produto", "nom_municipio",
                                                    "cod_ibge", "uf", "regiao", "ano", "mes",
                                                    "dsc_nivel_comercializacao", "valor_unidade_comercializacao",
                                                    "unidade_comercializacao", "valor_produto_kg"]),
    "levantamento": ("LevantamentoGraos.txt", ["ano_agricola", "safra", "uf", "produto", "id_produto",
                                               "id_levantamento", "dsc_levantamento", "area_plantada_mil_ha",
                                               "producao_mil_t", "produtividade_mil_ha_mil_t"]),
    "serie_historica": ("SerieHistoricaGraos.txt", ["ano_agricola", "dsc_safra_previsao", "uf", "produto",
                                                    "id_produto", "area_plantada_mil_ha", "producao_mil_t",
                                                    "produtividade_mil_ha_mil_t"]),
}
GRAOS = {"SOJA": "soja", "MILHO": "milho", "ALGODAO EM PLUMA": "algodao_pluma", "CAROCO DE ALGODAO": "caroco_algodao",
         "TRIGO": "trigo", "SORGO GRANIFERO": "sorgo", "ARROZ": "arroz", "FEIJAO": "feijao"}
PRECO_PRODUTOS = {"SOJA": "soja", "MILHO": "milho", "ALGODAO EM PLUMA": "algodao_pluma", "TRIGO": "trigo",
                  "SORGO GRANIFERO": "sorgo", "OLEO DE SOJA": "oleo_soja", "FARELO DE SOJA": "farelo_soja"}
NIVEIS = {"PRECO RECEBIDO P/ PR": "recebido_produtor", "ATACADO": "atacado"}
OD_ITENS = {"estoque_inicial_1000t": "estoque_inicial", "producao_1000t": "producao",
            "importacao_1000t": "importacao", "consumo_1000t": "consumo", "exportacao_1000t": "exportacao",
            "estoque_final_1000t": "estoque_final"}
SAFRA_TIPO = {"UNICA": "unica", "1A SAFRA": "1a", "2A SAFRA": "2a", "3A SAFRA": "3a"}
DESDE = "2010-01"  # primeiro mês gravado (AAAA-MM)
MAX_FRETE = Decimal(2000)        # R$/t
MAX_PRECO_KG = Decimal(500)      # R$/kg
MAX_MIL_T = Decimal(2_000_000)   # mil t


def _norm(s) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s or "")) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s.replace("ª", "A").replace("º", "O")).strip().upper()


def _slug(s) -> str:
    return re.sub(r"[^a-z0-9]+", "_", _norm(s).lower()).strip("_")[:40]


def num(s) -> Decimal | None:
    """'160,0' | '13006.2' | '1.234,5' -> Decimal; vazio -> None."""
    s = str(s or "").strip()
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return Decimal(s)
    except InvalidOperation as exc:
        raise ErroFonte(f"Conab: número inválido {s!r}") from exc


def linhas(raw: bytes, tipo: str) -> list[dict]:
    nome, cols = ARQUIVOS[tipo]
    texto = raw.decode("utf-8") if raw[:3] == b"\xef\xbb\xbf" else raw.decode("cp1252", errors="strict")
    leitor = csv.DictReader(io.StringIO(texto.lstrip("﻿")), delimiter=";")
    if [c.strip() for c in (leitor.fieldnames or [])] != cols:
        raise ErroFonte(f"Conab {nome}: colunas mudaram {leitor.fieldnames}")
    out = [{k.strip(): (v or "").strip() for k, v in x.items() if k} for x in leitor]
    if not out:
        raise ErroFonte(f"Conab {nome}: arquivo sem linhas")
    return out


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    return [Pedido(t, BASE + n, TXT, contexto={"tipo": t}) for t, (n, _) in ARQUIVOS.items()]


def _mes(ano, mes) -> str:
    a, m = int(ano), int(mes)
    if not (2000 <= a <= 2100 and 1 <= m <= 12):
        raise ErroFonte(f"Conab: competência inválida {ano}-{mes}")
    return f"{a}-{m:02d}-01"


def _ano_agricola(txt: str) -> int:
    m = re.fullmatch(r"(\d{4})(?:/\d{2})?", txt.strip())
    if not m:
        raise ErroFonte(f"Conab: ano agrícola inválido {txt!r}")
    return int(m.group(1))


def _faixa(v, maximo, oque):
    if v is not None and (v < 0 or v > maximo):
        raise ErroFonte(f"Conab: {oque} fora de faixa ({v})")
    return v


def ler_frete(rs, agora):
    out = []
    for x in rs:
        v = _faixa(num(x["valor_frete_tonelada"]), MAX_FRETE, "frete")
        if v is None:
            continue
        ref = _mes(x["ano"], x["mes"])
        fonte = _slug(x["dsc_fonte"])
        out.append(obs(fonte="conab", serie="conab.frete",
                       entidade=f"{x['cod_ibge_origem']}|{x['cod_ibge_destino']}|{fonte}", referencia=ref,
                       valor=v, unidade="R$/t",
                       extra={"origem": x["municipio_origem"], "uf_origem": x["uf_origem"],
                              "destino": x["municipio_destino"], "uf_destino": x["uf_destino"],
                              "distancia_km": str(num(x["distancia_km"])), "tipo": fonte,
                              "rs_t_km": str(num(x["valor_tonelada_km"])), "data_coleta": agora.isoformat()}))
    return out


def ler_preco_semanal(rs, agora):
    out = []
    for x in rs:
        prod, nivel = PRECO_PRODUTOS.get(_norm(x["produto"])), NIVEIS.get(_norm(x["dsc_nivel_comercializacao"]))
        if not prod or not nivel:
            continue
        m = re.match(r"(\d{2})-(\d{2})-(\d{4})", x["data_inicial_final_semana"])
        if not m:
            raise ErroFonte(f"Conab preço semanal: semana inválida {x['data_inicial_final_semana']!r}")
        ini = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        if ini > agora.date():
            raise ErroFonte(f"Conab preço semanal: semana futura {ini}")
        v = _faixa(num(x["valor_produto_kg"]), MAX_PRECO_KG, "preço")
        if v is None:
            continue
        out.append(obs(fonte="conab", serie="conab.preco_semanal",
                       entidade=f"{prod}|{_slug(x['classificao_produto'])}|{x['uf'].lower()}|{nivel}",
                       referencia=ini, valor=v, unidade="R$/kg",
                       extra={"produto": prod, "uf": x["uf"], "nivel": nivel, "semana": x["data_inicial_final_semana"],
                              "data_coleta": agora.isoformat()}))
    return out


def ler_oferta_demanda(rs, agora):
    """Vintage = segunda-feira da semana da coleta (o arquivo só traz a estimativa vigente)."""
    ref = agora.date() - timedelta(days=agora.weekday())
    out = []
    for x in rs:
        prod, safra = _slug(x["produto"]), x["dsc_safra"]
        if not re.fullmatch(r"\d{4}/\d{2}", safra):
            raise ErroFonte(f"Conab oferta e demanda: safra inválida {safra!r}")
        for col, item in OD_ITENS.items():
            v = _faixa(num(x[col]), MAX_MIL_T, "oferta e demanda")
            if v is None:
                continue
            out.append(obs(fonte="conab", serie="conab.oferta_demanda", entidade=f"{prod}|{safra}|{item}",
                           referencia=ref, valor=v, unidade="mil t", natureza="ESTIMADO",
                           extra={"produto": prod, "safra": safra, "item": item, "vintage": "semana da coleta",
                                  "data_coleta": agora.isoformat()}))
    return out


def ler_insumo(rs, agora):
    out = []
    for x in rs:
        if x["uf"] != "MT":
            continue
        v = num(x["valor_unidade_comercializacao"])
        if v is None:
            continue
        if v < 0:
            raise ErroFonte("Conab insumos: preço negativo")
        un = x["unidade_comercializacao"] or "un"
        out.append(obs(fonte="conab", serie="conab.preco_insumo_mt",
                       entidade=f"{_slug(x['produto'])}|{x['id_produto']}|{_slug(un)}|{x['cod_ibge']}|"
                                f"{_slug(x['dsc_nivel_comercializacao'])}",
                       referencia=_mes(x["ano"], x["mes"]), valor=v, unidade=f"R$/{un}",
                       extra={"produto": x["produto"], "classificacao": x["classificao_produto"],
                              "municipio": x["nom_municipio"], "unidade_comercializacao": un,
                              "rs_kg": str(num(x["valor_produto_kg"])), "data_coleta": agora.isoformat()}))
    return out


def _safra(rs, agora, *, serie, col_safra, levantamento):
    out = []
    for x in rs:
        prod = GRAOS.get(_norm(x["produto"]))
        if not prod:
            continue
        tipo = SAFRA_TIPO.get(_norm(x[col_safra]))
        if tipo is None:
            raise ErroFonte(f"Conab {serie}: safra {x[col_safra]!r} desconhecida")
        ano = _ano_agricola(x["ano_agricola"])
        lev = f"|{int(x['id_levantamento']):02d}" if levantamento else ""
        for col, met, un in (("area_plantada_mil_ha", "area", "mil ha"), ("producao_mil_t", "producao", "mil t")):
            v = _faixa(num(x[col]), MAX_MIL_T, serie)
            if v is None:
                continue
            out.append(obs(fonte="conab", serie=serie,
                           entidade=f"{prod}|{tipo}|{x['uf'].lower()}|{x['ano_agricola']}{lev}|{met}",
                           referencia=date(ano, 1, 1), valor=v, unidade=un, natureza="ESTIMADO",
                           extra={"produto": prod, "safra": tipo, "uf": x["uf"], "ano_agricola": x["ano_agricola"],
                                  "levantamento": x.get("dsc_levantamento"), "metrica": met,
                                  "data_coleta": agora.isoformat()}))
    return out


LEITORES = {"frete": ler_frete, "preco_semanal": ler_preco_semanal, "oferta_demanda": ler_oferta_demanda,
            "insumo": ler_insumo,
            "levantamento": lambda rs, ag: _safra(rs, ag, serie="conab.levantamento_uf", col_safra="safra",
                                                  levantamento=True),
            "serie_historica": lambda rs, ag: _safra(rs, ag, serie="conab.serie_historica_uf",
                                                     col_safra="dsc_safra_previsao", levantamento=False)}


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    tipo = pedido.contexto["tipo"]
    regs = LEITORES[tipo](linhas(raw, tipo), agora)
    if not regs:
        raise ErroFonte(f"Conab {ARQUIVOS[tipo][0]}: nenhum registro reconhecido")
    regs = [r for r in regs if r["referencia"][:7] >= DESDE]
    if not regs:
        raise ErroFonte(f"Conab {ARQUIVOS[tipo][0]}: nenhum registro desde {DESDE}")
    return sem_conflito(regs, ARQUIVOS[tipo][0])


def sem_conflito(regs: list[dict], nome: str) -> list[dict]:
    """Linha repetida igual vira uma; mesma chave com valores diferentes (o arquivo da Conab tem,
    ex.: dois preços na mesma semana) sai inteira, nunca escolhida. Acima de 5% aborta."""
    por: dict[str, list[dict]] = {}
    for r in regs:
        por.setdefault(r["identidade"], []).append(r)
    out, conflitos = [], 0
    for grupo in por.values():
        if len({r["valor"] for r in grupo}) == 1:
            out.append(grupo[0])
        else:
            conflitos += 1
    if conflitos > max(10, len(por) // 20):
        raise ErroFonte(f"Conab {nome}: {conflitos} chaves com valores conflitantes de {len(por)}")
    return out
