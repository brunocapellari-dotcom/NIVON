"""CEPEA/ESALQ: soja Paranaguá, milho (Indicador ESALQ/B3, Campinas), açúcar cristal (SP e Santos FOB),
trigo Paraná, algodão em pluma (8 dias), café arábica e robusta, etanol hidratado (diário Paulínia) e prêmio
implícito de exportação em Paranaguá.

Licença CC BY-NC 4.0 -> direito_uso = uso_interno_ia (nunca no modo externo).
Lê as tabelas públicas das páginas de indicador (sem login, sem contornar bloqueio).
Tabela identificada pelo título do indicador; mudança de layout = ErroFonte, nunca chute.

Prêmio Paranaguá (INFERIDO): indicador CEPEA Paranaguá em US$/sc 60 kg convertido para
US¢/bu (1 bu de soja = 27,2155 kg) menos o fechamento CBOT do contrato contínuo (ZS=F) no
mesmo dia. É um prêmio implícito do mercado físico no porto, não cotação de prêmio FOB.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs
from nivon.fontes.html_tabelas import tabelas

NOME = "cepea"
DATASET = "CEPEA_INDICADORES_BOLETIM"
HOSTS = frozenset({"www.cepea.org.br", "query1.finance.yahoo.com"})
SERIES = frozenset({"cepea.soja_paranagua", "cepea.milho_campinas", "cepea.acucar_cristal", "cepea.premio_paranagua",
                    "cepea.acucar_santos_fob", "cepea.trigo_parana", "cepea.algodao_pluma", "cepea.cafe_arabica",
                    "cepea.cafe_robusta", "cepea.etanol_hidratado"})
SP = ZoneInfo("America/Sao_Paulo")
HTML = ("text/html",)
BASE = "https://www.cepea.org.br/br/indicador/{}.aspx"
KG_BUSHEL_SOJA = Decimal("27.2155")
# pagina -> [(titulo do indicador na página, serie, entidade, unidade, faixa R$, opcional)]
# opcional: indicador secundário de uma página já coletada; se o título sumir, só ele fica sem dado
# (os demais da página seguem). Títulos dos indicadores novos (09/12) = os das planilhas "consulta" do site.
INDICADORES = {
    "soja": [("INDICADOR DA SOJA CEPEA/ESALQ - PARANAGUA", "cepea.soja_paranagua", "paranagua",
              "R$/sc 60 kg", (Decimal(30), Decimal(600)), False)],
    "milho": [("INDICADOR DO MILHO ESALQ/BM&FBOVESPA", "cepea.milho_campinas", "campinas",
               "R$/sc 60 kg", (Decimal(10), Decimal(300)), False)],
    "acucar": [("INDICADOR DO ACUCAR CRISTAL BRANCO CEPEA/ESALQ - SAO PAULO", "cepea.acucar_cristal", "sao_paulo",
                "R$/sc 50 kg", (Decimal(30), Decimal(600)), False),
               ("INDICADOR ACUCAR CRISTAL - SANTOS (FOB)", "cepea.acucar_santos_fob", "santos",
                "R$/sc 50 kg", (Decimal(20), Decimal(600)), True)],
    "trigo": [("PRECO MEDIO DO TRIGO CEPEA/ESALQ - PARANA", "cepea.trigo_parana", "parana",
               "R$/t", (Decimal(200), Decimal(5000)), False)],
    "algodao": [("INDICADOR DO ALGODAO EM PLUMA CEPEA/ESALQ - PRAZO DE 8 DIAS", "cepea.algodao_pluma", "8_dias",
                 "centavos de R$/lp", (Decimal(50), Decimal(1500)), False)],
    # café e etanol (09/12): título exato ainda não visto (o site bloqueia o ambiente de desenvolvimento);
    # palavras-chave + tabela única, e a primeira coleta na nuvem homologa ou devolve os títulos achados.
    # Etanol: a página só traz o indicador SEMANAL do hidratado combustível (coleta de 09/12), em R$/litro;
    # data = fim da semana.
    "cafe": [(("CAFE", "ARABICA"), "cepea.cafe_arabica", "sao_paulo", "R$/sc 60 kg",
              (Decimal(300), Decimal(8000)), False),
             (("CAFE", "ROBUSTA"), "cepea.cafe_robusta", "espirito_santo", "R$/sc 60 kg",
              (Decimal(200), Decimal(8000)), True)],
    "etanol": [(("SEMANAL", "ETANOL", "HIDRATADO", "COMBUSTIVEL"), "cepea.etanol_hidratado", "sao_paulo", "R$/L",
                (Decimal(1), Decimal(10)), False)],
}


def _sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).upper()


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    out = [Pedido(p, BASE.format(p), HTML, contexto={"tipo": "cepea", "pagina": p}) for p in INDICADORES]
    out.append(Pedido("ZS=F", "https://query1.finance.yahoo.com/v8/finance/chart/ZS%3DF?range=1mo&interval=1d",
                      ("application/json",), contexto={"tipo": "cbot"}))
    return out


def _sem_ligacao(s: str) -> str:
    """Título comparável: sem acento, sem 'do/da/de' (o site e a planilha variam nisso) e espaços únicos."""
    return " ".join(re.sub(r"\b(DOS|DAS|DO|DA|DE)\b", " ", _sem_acento(s)).split())


def _ultimo_titulo(ctx: str) -> str:
    """Trecho do contexto a partir do último 'INDICADOR' (o contexto inclui texto de tabelas anteriores)."""
    c = _sem_ligacao(ctx)[-200:]
    i = c.rfind("INDICADOR")
    return c[i:] if i >= 0 else c


def _tabela(html: str, titulo):
    """Tabela do indicador. Título em texto: o contexto da tabela termina nele (o título precede a tabela).
    Título em tupla de palavras (indicador cujo título exato ainda não foi visto na página): todas as
    palavras no fim do contexto e exatamente UMA tabela casando; zero ou várias = ErroFonte com os
    títulos achados (só texto, para corrigir o adaptador; conteúdo externo, nunca instrução)."""
    ts = tabelas(html)
    if isinstance(titulo, str):
        alvo = _sem_ligacao(titulo)
        for t in ts:
            if _sem_ligacao(t.contexto).endswith(alvo):
                return t
        casam = []
    else:
        casam = [t for t in ts if all(re.search(rf"\b{re.escape(p)}\b", _ultimo_titulo(t.contexto)) for p in titulo)]
        if len(casam) == 1:
            return casam[0]
    achados = "; ".join(re.sub(r"[^A-Z0-9 /().,-]", "", _sem_ligacao(t.contexto)[-70:]) for t in ts[:8])
    raise ErroFonte(f"CEPEA: tabela {titulo!r} {'ambígua' if casam else 'não encontrada'} "
                    f"(layout mudou?). Títulos na página: {achados}"[:600])


def ler_pagina(pagina: str, html: str, agora: datetime) -> list[dict]:
    hoje = agora.astimezone(SP).date()
    regs = []
    for titulo, serie, entidade, unidade, (lo, hi), opcional in INDICADORES[pagina]:
        try:
            t = _tabela(html, titulo)
        except ErroFonte:
            if opcional:
                continue
            raise
        # colunas pelo nome: valor em R$ ("Valor R$" ou "Centavos R$/lp" no algodão) e, se houver, em US$
        cab = [_sem_acento(c) for c in t.linhas[0]]
        i_brl = next((i for i, c in enumerate(cab) if i and "R$" in c and "US$" not in c), None)
        i_usd = next((i for i, c in enumerate(cab) if i and "US$" in c), None)
        if i_brl is None or (i_brl != 1 and "VALOR" not in cab[i_brl] and "CENTAVOS" not in cab[i_brl]):
            raise ErroFonte(f"CEPEA {pagina}: cabeçalho inesperado {t.linhas[0]}")
        for linha in t.linhas[1:]:
            datas = re.findall(r"\d{2}/\d{2}/\d{4}", linha[0] if linha else "")
            if not datas or len(linha) <= max(i_brl, i_usd or 0):
                continue
            d = datetime.strptime(datas[-1], "%d/%m/%Y").date()  # semana "a a b": fim da semana
            if d > hoje:
                raise ErroFonte(f"CEPEA {pagina}: data futura {d}")
            brl = decimal(linha[i_brl], decimal_br=True)
            usd = decimal(linha[i_usd], decimal_br=True) if i_usd is not None else None
            if brl is not None and not lo <= brl <= hi:
                raise ErroFonte(f"CEPEA {pagina}: valor fora de faixa {brl}")
            regs.append(obs(fonte="cepea", serie=serie, entidade=entidade, referencia=d, valor=brl,
                            unidade=unidade,
                            extra={"valor_usd": None if usd is None else str(usd), "indicador": titulo if isinstance(titulo, str) else t.contexto[-120:],
                                   "licenca": "CC BY-NC 4.0", "url": BASE.format(pagina),
                                   "data_coleta": agora.isoformat()}))
    if not regs:
        raise ErroFonte(f"CEPEA {pagina}: nenhuma linha com data")
    return regs


def _cbot(raw: bytes, agora: datetime) -> list[dict]:
    d = json.loads(raw)
    r = ((d.get("chart") or {}).get("result") or [None])[0]
    if not r:
        raise ErroFonte("Yahoo ZS=F sem resultado")
    fuso = ZoneInfo((r.get("meta") or {}).get("exchangeTimezoneName") or "America/Chicago")
    hoje = agora.astimezone(fuso).date()
    q = ((r.get("indicators") or {}).get("quote") or [{}])[0]
    out = []
    for t, p in zip(r.get("timestamp") or [], q.get("close") or []):
        dia = datetime.fromtimestamp(t, fuso).date()
        if dia < hoje and p is not None:
            # registro auxiliar (não é série do catálogo): só alimenta o prêmio no consolidar
            out.append({"_cbot": True, "dia": dia.isoformat(), "preco": decimal(p)})
    return out


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    if pedido.contexto["tipo"] == "cbot":
        return _cbot(raw, agora)
    return ler_pagina(pedido.contexto["pagina"], raw.decode("utf-8", errors="replace"), agora)


def consolidar(registros: list[dict], agora: datetime) -> list[dict]:
    cbot = {r["dia"]: r["preco"] for r in registros if r.get("_cbot")}
    out = [r for r in registros if not r.get("_cbot")]
    for r in list(out):
        c = r["campos"]
        if c["serie"] != "cepea.soja_paranagua" or c.get("valor_usd") is None:
            continue
        futuro = cbot.get(r["referencia"])
        if futuro is None:
            continue  # sem fechamento CBOT no mesmo dia (feriado nos EUA): prêmio ausente
        usd_bu = Decimal(c["valor_usd"]) * KG_BUSHEL_SOJA / Decimal(60)
        premio = (usd_bu * 100 - futuro).quantize(Decimal("0.1"))
        out.append(obs(fonte="cepea", serie="cepea.premio_paranagua", entidade="paranagua",
                       referencia=r["referencia"], valor=premio, unidade="US¢/bu", natureza="INFERIDO",
                       extra={"metodo": "CEPEA Paranaguá US$/sc60 -> US¢/bu (27,2155 kg/bu) - CBOT ZS=F",
                              "cepea_usd_sc": c["valor_usd"], "cbot_cents_bu": str(futuro),
                              "nota": "prêmio implícito do físico no porto, não cotação de prêmio FOB",
                              "data_coleta": agora.isoformat()}))
    return out
