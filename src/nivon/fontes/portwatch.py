"""IMF PortWatch: navios graneleiros atracados por dia nos portos sem line-up público (AIS).

Fonte: IMF PortWatch (FMI + Universidade de Oxford), dados diários por porto estimados a partir de
sinais AIS dos navios, API ArcGIS aberta (sem login, sem chave), uso livre com citação da fonte.
Serviço: Daily_Ports_Data/FeatureServer/0 (um registro por porto e dia, defasagem de ~10 dias).

Por que existe: Itacoatiara (Hermasa/Amaggi) e Tubarão (Vale) são terminais privados sem line-up
público, e o line-up de Santarém/Vila do Conde só vem por agência. PortWatch não é line-up (navios
esperados): é o realizado (navios que atracaram) — complementa a programação semanal da ANEC
(anec.embarque_semanal, semana corrente PROJETADO), que é o line-up agregado disponível.

Limites (por isso tudo é ESTIMADO e a tonelagem é só indicativa):
  - cobertura AIS no rio Amazonas é parcial: Itacoatiara 2025 = 3,9 Mt no PortWatch contra ~6 Mt
    de soja e milho no Comex Stat (URF Itacoatiara/Manaus);
  - granel sólido em Itaqui (Ponta da Madeira), Tubarão e Vila do Conde inclui minério/bauxita;
    para grãos ali, usar Comex Stat por URF e o line-up/ANEC.
Séries (entidade = porto): portwatch.escalas_granel (navios/dia), portwatch.exportacao_granel_t (t/dia).
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

from nivon.fontes.base import ErroFonte, Pedido, obs, periodo_historico

NOME = "portwatch"
DATASET = "IMF_PORTWATCH_PORTOS_DIARIO"
HOST = "services9.arcgis.com"
HOSTS = frozenset({HOST})
URL = f"https://{HOST}/weJ1QsnbMYJlCHdG/arcgis/rest/services/Daily_Ports_Data/FeatureServer/0/query"
SERIES = frozenset({"portwatch.escalas_granel", "portwatch.exportacao_granel_t"})
HISTORICO_MIN = date(2019, 1, 1)  # início da série PortWatch
JANELA_DIAS = 45                  # coleta diária: cobre a defasagem e revisões recentes
MAX_REGISTROS = 1000              # maxRecordCount do serviço; acima disso o pedido é dividido
PAUSA_S = 2  # carga histórica = 48 pedidos seguidos; o ArcGIS público limita a taxa (08/12: parcial)
# Cota por minuto do serviço, dividida por todos os usuários: vem como HTTP 200 com erro 429 no JSON.
RETENTATIVAS = 6
ESPERA_RETENTATIVA_S = 65  # o serviço pede 60 s
ORCAMENTO_RETENTATIVA_S = 480
PRAZO_S = 480  # carga histórica com cota estourada sai PARCIAL e grava o que veio, sem bater no teto da etapa
# portid PortWatch -> (porto NIVON, nome esperado no registro; troca de nome vira ErroFonte)
PORTOS = {
    "port2099": ("itacoatiara", "Itacoatiara"),
    "port2372": ("santarem", "Santarem"),
    "port2046": ("vila_do_conde_belem", "Vila Do Conde"),
    "port506": ("itaqui_sao_luis", "Itaqui"),
    "port1328": ("tubarao_vitoria", "Tubarao"),
    "port1161": ("sao_francisco_do_sul", "Sao Francisco"),
}
CAMPOS = ("date", "portid", "portname", "portcalls_dry_bulk", "export_dry_bulk")
NOTA_MINERIO = {"itaqui_sao_luis", "tubarao_vitoria", "vila_do_conde_belem"}


def _pedido(chave: str, ids: list[str], de: date, ate: date) -> Pedido:
    lista = ",".join(f"'{i}'" for i in ids)
    q = {"where": f"portid IN ({lista}) AND date >= DATE '{de}' AND date <= DATE '{ate}'",
         "outFields": ",".join(CAMPOS), "orderByFields": "date ASC,portid ASC",
         "resultRecordCount": MAX_REGISTROS, "returnGeometry": "false", "f": "json"}
    return Pedido(chave, f"{URL}?{urlencode(q)}", ("application/json", "text/plain"),
                  contexto={"ids": ids, "de": de.isoformat(), "ate": ate.isoformat()})


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    """Diário: últimos JANELA_DIAS dias, todos os portos (6 x 45 < 1000).
    Histórico (NIVON_HISTORICO_DESDE, desde 2019): um pedido por porto e ano (<= 366 linhas)."""
    hoje = agora.date()
    hist = periodo_historico(env, HISTORICO_MIN, hoje)
    if not hist:
        return [_pedido("recente", sorted(PORTOS), hoje - timedelta(days=JANELA_DIAS), hoje)]
    de, ate = hist
    out = []
    for ano in range(de.year, ate.year + 1):
        ini, fim = max(de, date(ano, 1, 1)), min(ate, date(ano, 12, 31))
        out += [_pedido(f"{pid}_{ano}", [pid], ini, fim) for pid in sorted(PORTOS)]
    return out


def _inteiro(v, campo: str, *, arredondar: bool = False) -> int:
    """Contagem inteira >= 0; tonelagem estimada pode vir decimal (arredondada para t)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v < 0:
        raise ErroFonte(f"PortWatch: {campo} inválido {v!r}")
    if v != int(v) and not arredondar:
        raise ErroFonte(f"PortWatch: {campo} não inteiro {v!r}")
    return round(v)


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    try:
        resp = json.loads(raw)
    except ValueError as exc:
        raise ErroFonte("PortWatch: JSON inválido") from exc
    if not isinstance(resp, dict) or "error" in resp:
        erro = resp.get("error") if isinstance(resp, dict) else resp
        cota = isinstance(erro, dict) and erro.get("code") == 429
        raise ErroFonte(f"PortWatch: erro do serviço {str(erro)[:120]}", codigo="TEMPORARIO" if cota else None)
    if resp.get("exceededTransferLimit"):
        raise ErroFonte("PortWatch: resposta truncada (acima do limite de registros)")
    feats = resp.get("features")
    if not isinstance(feats, list):
        raise ErroFonte("PortWatch: sem lista de registros")
    ctx = pedido.contexto
    regs, vistos = [], set()
    for f in feats:
        a = f.get("attributes") if isinstance(f, dict) else None
        if not isinstance(a, dict):
            raise ErroFonte("PortWatch: registro sem atributos")
        pid, dia = a.get("portid"), a.get("date")
        if pid not in ctx["ids"] or pid not in PORTOS:
            raise ErroFonte(f"PortWatch: porto fora do pedido {pid!r}")
        porto, nome = PORTOS[pid]
        if a.get("portname") != nome:
            raise ErroFonte(f"PortWatch: {pid} mudou de nome ({a.get('portname')!r})")
        try:
            d = date.fromisoformat(dia)
        except (TypeError, ValueError) as exc:
            raise ErroFonte(f"PortWatch: data inválida {dia!r}") from exc
        if not ctx["de"] <= d.isoformat() <= ctx["ate"]:
            raise ErroFonte(f"PortWatch: data fora do filtro {d}")
        if (pid, d) in vistos:
            raise ErroFonte(f"PortWatch: dia repetido {pid} {d}")
        vistos.add((pid, d))
        escalas = _inteiro(a.get("portcalls_dry_bulk"), "portcalls_dry_bulk")
        exp = _inteiro(a.get("export_dry_bulk"), "export_dry_bulk", arredondar=True)
        if escalas > 200 or exp > 5_000_000:
            raise ErroFonte(f"PortWatch: valor implausível em {porto} {d}")
        extra = {"data_coleta": agora.isoformat(), "porto": porto, "portid": pid, "abrangencia": "porto",
                 "metodo": "AIS (IMF PortWatch)",
                 "nota": ("navios que atracaram (realizado), não line-up; cobertura AIS parcial"
                          + ("; granel sólido inclui minério/bauxita" if porto in NOTA_MINERIO else ""))}
        regs.append(obs(fonte=NOME, serie="portwatch.escalas_granel", entidade=porto, referencia=d,
                        valor=escalas, unidade="navios", natureza="ESTIMADO", extra=extra))
        regs.append(obs(fonte=NOME, serie="portwatch.exportacao_granel_t", entidade=porto, referencia=d,
                        valor=exp, unidade="t", natureza="ESTIMADO", extra=extra))
    if not regs:
        raise ErroFonte("PortWatch: nenhum registro no período")
    return regs
