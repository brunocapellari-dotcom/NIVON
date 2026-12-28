"""Executor comum dos adaptadores `nivon.fontes.*` -> nivon_observacoes.

Uma execução = um RAW combinado (envelope JSON com os bytes exatos de cada
resposta em base64 e o SHA-256 de cada uma) -> cadeia_observacoes (GCS, stage,
MERGE, readback). Falha de um pedido não descarta os demais; o código de saída
indica PARCIAL/FALHA para aparecer em saude_fontes.

Uso: python -m nivon.carga.executar_fonte --fonte mercado --base DIR --executar
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from nivon.carga import cadeia_observacoes, contrato_observacoes
from nivon.fontes.base import ErroFonte, baixar
from nivon.nucleo.periodo import observacao_anterior_ao_inicio

ADAPTADORES = {
    "mercado": "nivon.fontes.mercado_yahoo",
    "b3": "nivon.fontes.b3_ajustes",
    "noticias": "nivon.fontes.noticias_rss",
    "secex": "nivon.fontes.comexstat",
    "anp": "nivon.fontes.anp_lpc",
    "clima": "nivon.fontes.clima_open_meteo",
    "clima_grade": "nivon.fontes.clima_grade",
    "portos": "nivon.fontes.lineup_portos",
    "usda": "nivon.fontes.usda",
    "bcb": "nivon.fontes.bcb",
    "cepea": "nivon.fontes.cepea",
    "imea": "nivon.fontes.imea",
    "imea_boletim": "nivon.fontes.imea_boletim",
    "conab_boletim": "nivon.fontes.conab",
    "antt_boletim": "nivon.fontes.antt_ferrovia",
    "argentina": "nivon.fontes.argentina",
    "brent_eia": "nivon.fontes.brent_eia",
    "enso": "nivon.fontes.enso_noaa",
    "inpe_queimadas": "nivon.fontes.inpe_queimadas",
    "antt_mdfe": "nivon.fontes.antt_mdfe",
    "cftc": "nivon.fontes.cftc_cot",
    "anec": "nivon.fontes.anec",
    "noticias_agricolas": "nivon.fontes.noticias_agricolas",
    "ana_telemetria": "nivon.fontes.ana_telemetria",
    "porto_santos": "nivon.fontes.porto_santos",
    "porto_paranagua": "nivon.fontes.porto_paranagua",
    "conab_dados": "nivon.fontes.conab_dados",
    "conab_logistico": "nivon.fontes.conab_logistico",
    "conab_armazens": "nivon.fontes.conab_armazens",
    "anp_biocombustiveis": "nivon.fontes.anp_biocombustiveis",
    "ibge_sidra": "nivon.fontes.ibge_sidra",
    "abiove": "nivon.fontes.abiove",
    "portwatch": "nivon.fontes.portwatch",
    "wasde": "nivon.fontes.wasde",
    "ons_hidrologia": "nivon.fontes.ons_hidrologia",
}


def adaptador(nome: str):
    if nome not in ADAPTADORES:
        raise ErroFonte(f"fonte sem adaptador: {nome}")
    return importlib.import_module(ADAPTADORES[nome])


MAX_PEDIDOS = 200
# RAW de cada carga fica abaixo do teto de 25 MB (arquivo_raw_gcs.MAX_BYTES): respostas em base64
# acima disto (ex.: carga histórica de PDFs mensais) viram várias cargas, cada uma com o RAW exato
# das respostas que produziram seus registros.
LIMITE_LOTE_B64 = 18_000_000
LIMITE_LOTE_REGISTROS = 140_000  # teto de observações por carga em cadeia_observacoes: 150 mil
_PARAMS_SECRETOS = {"key", "api_key", "apikey", "token", "access_token",
                    "x-amz-credential", "x-amz-signature", "x-amz-security-token"}  # link assinado (S3)


def url_publica(url: str) -> str:
    """Remove da URL parâmetros de credencial antes de gravar no RAW, na origem ou em log."""
    p = urlsplit(url)
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if k.lower() not in _PARAMS_SECRETOS]
    return urlunsplit((p.scheme, p.netloc, p.path, urlencode(q), ""))


def origem_carga(url: str) -> str:
    """Endereço do recurso para a coluna origem da carga: esquema + host + caminho, sem consulta nem
    parâmetros de função OData ("...CotacaoDolarPeriodo(dataInicial=@dataInicial,...)" do PTAX).
    O "@" segue proibido na origem (ingestao_fontes_reais/arquivo_raw_gcs); a URL completa de cada
    resposta continua no RAW (envelope) para a linhagem."""
    p = urlsplit(url_publica(url))
    caminho = re.split(r"[@(#]", p.path, maxsplit=1)[0]
    return urlunsplit((p.scheme, p.netloc.rsplit("@", 1)[-1], caminho, "", ""))


def envelope(nome: str, agora: datetime, respostas: list[dict]) -> bytes:
    return json.dumps({"fonte": nome, "coletado_em": agora.isoformat(), "respostas": respostas},
                      ensure_ascii=False, sort_keys=True).encode()


def _no_periodo(registros):
    return [r for r in registros if not observacao_anterior_ao_inicio(r)]


def coletar(mod, *, agora: datetime, env=None, abridor=None, espera=None) -> dict:
    """Baixa e normaliza todos os pedidos. Não toca a nuvem."""
    env = os.environ if env is None else env
    respostas, registros, falhas, blocos, vistos = [], [], {}, [], set()
    pedidos = mod.pedidos(agora, env)
    if not pedidos:
        raise ErroFonte("adaptador sem pedidos para hoje")
    extra = {} if espera is None else {"espera": espera}
    if hasattr(mod, "TENTATIVAS"):
        extra["tentativas"] = mod.TENTATIVAS
    fila, total = list(pedidos), len(pedidos)
    pausa = getattr(mod, "PAUSA_S", 0)  # espaçamento entre pedidos ao mesmo provedor (limite de taxa)
    # Erro temporário declarado pelo adaptador (ErroFonte codigo="TEMPORARIO"): o pedido volta ao fim
    # da fila, depois de uma espera, até RETENTATIVAS vezes; esgotadas, vira falha normal.
    # Novas tentativas só dentro de ORCAMENTO_RETENTATIVA_S desde o início (a etapa inteira tem teto de
    # tempo no coletor; estourar perderia também os pedidos que deram certo).
    retentativas, espera_ret = getattr(mod, "RETENTATIVAS", 0), getattr(mod, "ESPERA_RETENTATIVA_S", 0)
    orcamento, inicio = getattr(mod, "ORCAMENTO_RETENTATIVA_S", 0), time.monotonic()
    tentativas: dict[str, int] = {}
    prazo = getattr(mod, "PRAZO_S", 0)  # depois disso nenhum pedido começa: sai PARCIAL e grava o que veio
    primeiro = True
    while fila:
        p = fila.pop(0)
        if prazo and time.monotonic() - inicio > prazo:
            falhas[p.chave] = f"sem tempo: prazo da execução ({prazo} s) esgotado antes deste pedido"
            continue
        if pausa and not primeiro:
            (espera or time.sleep)(pausa)
        primeiro = False
        try:
            raw, mime = baixar(p, mod.HOSTS, abridor=abridor, **extra)
            if hasattr(mod, "normalizar_e_reduzir"):
                novos_regs, guardado = mod.normalizar_e_reduzir(p, raw, agora)
            else:
                novos_regs = mod.normalizar(p, raw, agora)
                # Alguns adaptadores guardam só as entradas lidas de um arquivo grande (bytes originais de cada
                # entrada); o sha256 do arquivo baixado inteiro fica na resposta para a linhagem.
                guardado = mod.reduzir_raw(p, raw) if hasattr(mod, "reduzir_raw") else raw
            novos_regs = _no_periodo(novos_regs)
            if getattr(mod, "DEDUPLICAR", False):  # mesma observação em mais de um arquivo: vale a 1ª leitura
                novos_regs = [r for r in novos_regs if r["identidade"] not in vistos and not vistos.add(r["identidade"])]
            resp = {"chave": p.chave, "url": url_publica(p.url), "mime": mime,
                    "sha256": hashlib.sha256(guardado).hexdigest(),
                    "base64": base64.b64encode(guardado).decode()}
            if guardado is not raw:
                resp.update(sha256_original=hashlib.sha256(raw).hexdigest(), bytes_original=len(raw),
                            reduzido="só as entradas lidas pelo adaptador")
            del guardado
            respostas.append(resp)
            registros.extend(novos_regs)
            blocos.append((resp, novos_regs))
            # Página-índice -> arquivo da edição atual (link muda a cada publicação).
            # Os novos pedidos passam pelo mesmo `baixar` (HTTPS e HOSTS do adaptador).
            novos = list(mod.seguintes(p, raw, agora)) if hasattr(mod, "seguintes") else []
            del raw
            if total + len(novos) > MAX_PEDIDOS:
                raise ErroFonte(f"pedidos derivados acima do limite ({MAX_PEDIDOS})")
            fila.extend(novos)
            total += len(novos)
        except ErroFonte as exc:
            if (exc.codigo == "TEMPORARIO" and tentativas.get(p.chave, 0) < retentativas
                    and time.monotonic() - inicio + espera_ret <= orcamento):
                tentativas[p.chave] = tentativas.get(p.chave, 0) + 1
                (espera or time.sleep)(espera_ret)
                fila.append(p)
                continue
            if exc.codigo == 404 and hasattr(mod, "alternativas_404"):
                alternativas = mod.alternativas_404(p, agora)
                if alternativas and total + len(alternativas) <= MAX_PEDIDOS:
                    fila[:0] = alternativas
                    total += len(alternativas)
                    continue
            if exc.codigo == 404 and p.contexto.get("opcional"):
                continue  # ex.: contrato futuro já vencido; ausência esperada, não falha
            falhas[p.chave] = f"ErroFonte: {exc}"[:300]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            falhas[p.chave] = f"{type(exc).__name__}: {exc}"[:300]
    if hasattr(mod, "consolidar") and getattr(mod, "CONSOLIDAR_POR_RESPOSTA", False):
        # consolidação só olha dentro de cada arquivo (ex.: B3, um pregão por ZIP): o RAW segue
        # divisível em lotes abaixo do teto
        blocos = [(resp, _no_periodo(mod.consolidar(regs, agora))) for resp, regs in blocos]
        registros = [r for _, regs in blocos for r in regs]
    elif hasattr(mod, "consolidar"):
        registros = _no_periodo(mod.consolidar(registros, agora))
        blocos = None  # registros cruzam respostas: uma carga só
    # Contrato de qualidade (pandera) antes de gravar qualquer coisa: registro inválido não entra,
    # os demais seguem e a fonte sai PARCIAL com o motivo.
    ruins, motivos = contrato_observacoes.validar(registros, coletado_em=agora)
    if ruins:
        fora = {id(registros[i]) for i in ruins}
        registros = [r for r in registros if id(r) not in fora]
        if blocos is not None:
            blocos = [(resp, [r for r in regs if id(r) not in fora]) for resp, regs in blocos]
        falhas["contrato"] = (f"{len(ruins)} registro(s) barrado(s): " + "; ".join(motivos))[:300]
    return {"respostas": respostas, "registros": registros, "falhas": falhas,
            "pedidos": total, "blocos": blocos}


def lotes(c: dict) -> list[dict]:
    """Divide respostas+registros em cargas com RAW abaixo do teto. Sem divisão possível
    (consolidar) ou necessária: uma carga com tudo. Respostas sem registro (índices) entram no
    lote seguinte; as finais, no último."""
    if not c.get("blocos") or (sum(len(r["base64"]) for r in c["respostas"]) <= LIMITE_LOTE_B64
                               and len(c["registros"]) <= LIMITE_LOTE_REGISTROS):
        return [{"respostas": c["respostas"], "registros": c["registros"]}]
    out, atual, tam = [], {"respostas": [], "registros": []}, 0
    for resp, regs in c["blocos"]:
        n = len(resp["base64"])
        if atual["registros"] and (tam + n > LIMITE_LOTE_B64
                                   or len(atual["registros"]) + len(regs) > LIMITE_LOTE_REGISTROS):
            out.append(atual)
            atual, tam = {"respostas": [], "registros": []}, 0
        atual["respostas"].append(resp)
        atual["registros"].extend(regs)
        tam += n
    if atual["registros"]:
        out.append(atual)
    else:  # respostas finais sem registro: guardadas no último RAW, nunca descartadas
        out[-1]["respostas"].extend(atual["respostas"])
    return out


def executar(nome: str, *, base, projeto, dataset, bucket, agora=None, env=None,
             abridor=None, preflight=None, espera=None, **etapas) -> dict:
    mod = adaptador(nome)
    cadeia_observacoes.preflight(projeto=projeto, dataset=dataset, bucket=bucket,
                                 checker=preflight, erro=ErroFonte)
    tempo = (agora or datetime.now(timezone.utc)).astimezone(timezone.utc)
    c = coletar(mod, agora=tempo, env=env, abridor=abridor, espera=espera)
    resultado = None
    if c["registros"]:
        partes = lotes(c)
        cargas = [cadeia_observacoes.carregar(
            base=Path(base) / (f"lote_{i}" if len(partes) > 1 else ""), projeto=projeto,
            dataset=dataset, bucket=bucket,
            dataset_id=mod.DATASET, origem=origem_carga(lt["respostas"][0]["url"]),
            raw=envelope(nome, tempo, lt["respostas"]), tipo="application/json",
            registros=lt["registros"], coletado_em=tempo,
            nome_stage=f"{nome}.jsonl" if len(partes) == 1 else f"{nome}.{i}.jsonl",
            erro=ErroFonte, **etapas) for i, lt in enumerate(partes)]
        resultado = cargas[0] if len(cargas) == 1 else cargas
    if c["falhas"]:
        status = "PARCIAL" if c["respostas"] else "FALHA"
    else:
        status = "OK" if c["registros"] else "SEM_DADO_NOVO"
    return {"fonte": nome, "status": status, "dataset_id": mod.DATASET,
            "pedidos": c["pedidos"], "registros": len(c["registros"]),
            "falhas": c["falhas"], "carga": resultado, "publicacao_externa": False}


def _causa(falha: str) -> str:
    if falha.startswith("sem tempo:"):
        return "tempo esgotado"
    contrato = re.match(r"([0-9]+) registro\(s\) barrado\(s\):", falha)
    if contrato:
        return f"{contrato[1]} registros barrados pelo contrato"
    if not falha.startswith("ErroFonte: "):
        return falha.partition(":")[0][:160]

    texto = falha.removeprefix("ErroFonte: ")
    # O corte em coletar pode ter removido a aspa final de um valor rejeitado.
    texto = re.sub(r"""(['"])(?:\\(?:.|$)|(?!\1)[^\\])*(?:\1|$)""", "\0", texto, flags=re.DOTALL)
    texto = re.sub(
        r"\b(?:[a-z][a-z0-9+.\-]*://\S+|authorization\s*[:=]\s*(?:(?:basic|bearer)\s+)?\S*"
        r"|bearer\s+\S+|[\w\-]*(?:token|key|senha|secret|password)\s*[:=]\s*\S*)",
        "", texto, flags=re.IGNORECASE,
    )
    return " ".join(texto.replace("\0", " ").split())[:160] or "ErroFonte"


def _gravar_motivo(arquivo, falhas) -> None:
    if not arquivo or not falhas:
        return
    try:
        arquivo.write_text(" | ".join(dict.fromkeys(_causa(f) for f in falhas))[:500], encoding="utf-8")
    except OSError:
        pass  # O coletor ainda registra a etapa e o código.


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="NIVON: adaptador de fonte -> nivon_observacoes")
    p.add_argument("--fonte", required=True, choices=sorted(ADAPTADORES))
    p.add_argument("--base", required=True)
    p.add_argument("--executar", action="store_true")
    p.add_argument("--arquivo-motivo", type=Path)
    a = p.parse_args(argv)
    mod = adaptador(a.fonte)
    if not a.executar:
        pedidos = mod.pedidos(datetime.now(timezone.utc), os.environ)
        print(json.dumps({"status": "PLANO_SEM_REDE", "fonte": a.fonte, "dataset_id": mod.DATASET,
                          "pedidos": [x.chave for x in pedidos]}, ensure_ascii=False))
        return 0
    env = os.environ
    if env.get("NIVON_FONTES_BOLETIM_WRITE_APPROVED") != "true":
        raise PermissionError("gate de escrita das fontes do boletim fechado")
    try:
        r = executar(a.fonte, base=a.base, projeto=env.get("NIVON_BQ_PROJECT"),
                     dataset=env.get("NIVON_BQ_DATASET"), bucket=env.get("NIVON_GCS_BUCKET"))
    except Exception as exc:  # credencial ausente, preflight ou carga: o motivo também fica gravado
        tipo = "ErroFonte" if isinstance(exc, ErroFonte) else type(exc).__name__
        _gravar_motivo(a.arquivo_motivo, [f"{tipo}: {exc}"])
        raise
    # uma linha só: no Cloud Logging vira uma entrada (jsonPayload) com fonte, status e falhas juntos
    print(json.dumps(r, ensure_ascii=False, default=str))
    if a.arquivo_motivo:
        _gravar_motivo(a.arquivo_motivo, r["falhas"].values())
        if r["status"] == "PARCIAL" and r["registros"]:  # sem nenhum registro, a fonte falhou
            from nivon.carga.coletor import SAIDA_HISTORICO_PARCIAL
            return SAIDA_HISTORICO_PARCIAL
    return 0 if r["status"] in ("OK", "SEM_DADO_NOVO") else 1


if __name__ == "__main__":
    raise SystemExit(main())
