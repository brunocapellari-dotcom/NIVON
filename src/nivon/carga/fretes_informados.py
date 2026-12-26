"""Fretes informados pelo Bruno: histórico mensal (PDF "MT Históricos") -> nivon_observacoes.

O arquivo é dado privado do Bruno: NUNCA vai para o GitHub (repositório público). Ele fica em
na raiz ou em entrada/ do bucket privado (ex.: entrada/fretes/; SEG-007); este módulo só traz o código que o lê.

Formato esperado (planilha Excel exportada em PDF, uma página): para cada mês (JANEIRO..DEZEMBRO),
um cabeçalho com grupos de colunas por ano (2022, 2023, ... e "Média") e, em cada grupo, os destinos
TRO (Rondonópolis), STOS (Santos), TIA (Araguari/MG) ou "TIA / TIUB" (corredor Araguari/Uberaba, MG),
"PVH /MTTba" (Porto Velho/RO ou Miritituba, distrito de Itaituba/PA, conforme a origem) e TIPA
(Palmeirante); uma linha por origem ("Sorriso - MT"). Códigos confirmados pelo dono em 16/12/2026.
Células vazias existem (ex.: Rondonópolis não tem PVH; Querência usa TIPA): por isso cada número é
ligado à coluna pela POSIÇÃO na página (pdfplumber), nunca pela ordem no texto.

Validação fail-closed: a coluna "Média" do próprio PDF precisa bater com a média dos anos lidos
(tolerância de R$ 0,02/t) em cada mês/origem/destino; qualquer desvio, coluna desconhecida, valor
fora de 5..2000 R$/t ou ano repetido aborta a carga. Natureza INFORMADO (classe dos fretes do Bruno).

Série: fretes_informados.frete_historico, entidade origem|destino (destinos com o mesmo nome dos
destinos do MDF-e: rondonopolis, santos_guaruja, araguari, porto_velho, itaituba, palmeirante),
referência = 1º dia do mês, unidade R$/t.

"TIA / TIUB" é UM valor publicado para o corredor Araguari/Uberaba: vira o destino agregado
araguari_uberaba (campos abrangencia="corredor_agregado" e coluna_pdf com o rótulo original), nunca
Araguari sozinho, nunca rateado nem copiado para os dois municípios. Só "TIA" isolado é Araguari.
Observações gravadas antes desta regra com entidade origem|araguari e coluna_pdf "TIA / TIUB" continuam
no ledger (identidade antiga); quem consome o histórico deve descartá-las pelo coluna_pdf.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from nivon.nucleo.periodo import INICIO_HISTORICO
from nivon.fontes.base import ErroFonte, obs

NOME = "fretes_informados"
DATASET = "FRETES_INFORMADOS_HISTORICO_PDF"
SERIE = "fretes_informados.frete_historico"
SERIE_CSV = "fretes_informados.frete_mercado"
SERIE_SEMANAL = "fretes_informados.frete_semanal"
SERIES = frozenset({SERIE, SERIE_CSV, SERIE_SEMANAL})
DATASET_CSV = "FRETES_INFORMADOS_SEMANAL_CSV"
DATASET_XLSX = "FRETES_INFORMADOS_SEMANAL_XLSX"
MAX_PDF = 10_000_000
MESES = ("JANEIRO", "FEVEREIRO", "MARÇO", "ABRIL", "MAIO", "JUNHO", "JULHO", "AGOSTO", "SETEMBRO",
         "OUTUBRO", "NOVEMBRO", "DEZEMBRO")
COLUNAS = ("TRO", "STOS", "TIA", "PVH", "TIPA")
DESTINO_FIXO = {"TRO": "rondonopolis", "STOS": "santos_guaruja", "TIA": "araguari", "TIPA": "palmeirante"}
# "TIA / TIUB": um valor para o corredor Araguari/Uberaba (MG), destino agregado próprio (sem chave IBGE
# única: não casa com o MDF-e por município, de propósito)
ROTULO_TIA_TIUB = "TIA / TIUB"
DESTINO_TIA_TIUB = "araguari_uberaba"
ABRANGENCIA_AGREGADA = "corredor_agregado"
# "PVH /MTTba": Porto Velho pela BR-364 (oeste) ou Miritituba (Itaituba) pela BR-163 (norte). A chave
# continua "itaituba" (município IBGE 1503606, a mesma do MDF-e e do histórico já gravado); Miritituba é
# distrito de Itaituba e aparece só no nome exibido.
PVH_MTBA = {"sapezal": "porto_velho", "sorriso": "itaituba", "sinop": "itaituba"}
# nome exibido dos destinos cujo nome difere do município do MDF-e (antt_mdfe.DESTINOS_BOLETIM)
NOMES_DESTINO = {"itaituba": "Miritituba (Itaituba/PA)", DESTINO_TIA_TIUB: "Araguari/Uberaba (TIA/TIUB)"}
# Rotas do frete IMEA (imea.frete_graos) na mesma chave origem|destino do histórico e do MDF-e
ROTAS_IMEA = {"sorriso_rondonopolis": ("sorriso", "rondonopolis"), "sorriso_santos": ("sorriso", "santos_guaruja"),
              "sorriso_paranagua": ("sorriso", "paranagua"), "sapezal_porto_velho": ("sapezal", "porto_velho"),
              # Sorriso × Miritituba entra só como base do Sinop × Miritituba (spread, REGRA_FRETE)
              "imea_sorriso_miritituba": ("sinop", "itaituba")}
ORIGENS = {"sorriso": "Sorriso", "sinop": "Sinop", "sapezal": "Sapezal", "querencia": "Querência",
           "rondonopolis": "Rondonópolis"}
FAIXA = (Decimal(5), Decimal(2000))
TOLERANCIA_MEDIA = Decimal("0.02")
NUM = re.compile(r"^\d{1,4},\d{2}$")


def _slug(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def _linhas(palavras: list[dict], tol: float = 3.0) -> list[list[dict]]:
    """Agrupa palavras por linha visual (topo dentro da tolerância), da esquerda para a direita."""
    out: list[list[dict]] = []
    for w in sorted(palavras, key=lambda w: (w["top"], w["x0"])):
        if out and abs(out[-1][0]["top"] - w["top"]) <= tol:
            out[-1].append(w)
        else:
            out.append([w])
    return [sorted(ln, key=lambda w: w["x0"]) for ln in out]


def ler_palavras(palavras: list[dict]) -> list[dict]:
    """Palavras posicionadas (text, x0, top) -> [{mes, ano, origem, coluna, rotulo, valor}] validadas."""
    linhas = _linhas(palavras)
    anos: list[tuple[float, str]] = []      # (x0, "2022" | "Media")
    for ln in linhas:
        txt = [w["text"] for w in ln]
        if "2022" in txt and "Média" in txt:
            anos = [(w["x0"], "Media" if w["text"] == "Média" else w["text"]) for w in ln
                    if re.fullmatch(r"20\d\d", w["text"]) or w["text"] == "Média"]
    if not anos or anos[-1][1] != "Media" or len(anos) < 3:
        raise ErroFonte("fretes PDF: linha de anos (2022 ... Média) não encontrada")
    saida, mes, grade = [], None, None
    vistos = set()
    for ln in linhas:
        txt = [w["text"] for w in ln]
        if len(txt) == 1 and txt[0] in MESES:
            mes, grade = MESES.index(txt[0]) + 1, None
            continue
        if txt and txt[0] in MESES:   # mês e cabeçalho na mesma linha visual
            mes, grade, ln, txt = MESES.index(txt[0]) + 1, None, ln[1:], txt[1:]
        if "TRO" in txt and "STOS" in txt:
            if mes is None:
                raise ErroFonte("fretes PDF: cabeçalho de colunas antes do mês")
            grade = []                     # [(x0, coluna, rótulo, ano)]
            for i, w in enumerate(ln):
                if re.fullmatch(r"TIA\s*/\s*TIUB", w["text"]):      # rótulo colado num token só
                    grade.append([w["x0"], "TIA", ROTULO_TIA_TIUB, None])
                    continue
                if w["text"] in COLUNAS:
                    rot = w["text"]
                    if rot == "TIA":
                        seguinte = "".join(x["text"] for x in ln[i + 1:i + 3]).replace(" ", "")
                        if seguinte.upper().startswith("/TIUB"):
                            rot = ROTULO_TIA_TIUB
                        elif seguinte.startswith("/"):            # "TIA / ???": não adivinhar o destino
                            raise ErroFonte(f"fretes PDF: rótulo desconhecido depois de TIA (mês {mes})")
                    if rot == "PVH":
                        rot = "PVH /MTTba"
                    grade.append([w["x0"], w["text"], rot, None])
            # ano do grupo = rótulo de ano dentro da largura de UM grupo a partir do seu TRO. Meses sem
            # o ano corrente (ago-dez) têm um grupo a menos, e o "Média" fica deslocado para a direita.
            trs = [g for g in grade if g[1] == "TRO"]
            if len(trs) < 3:
                raise ErroFonte(f"fretes PDF: cabeçalho com poucos grupos (mês {mes})")
            largura = trs[1][0] - trs[0][0]
            for n, tro in enumerate(trs):
                fim = trs[n + 1][0] if n + 1 < len(trs) else float("inf")
                cands = [a for x, a in anos if tro[0] - 10 <= x < min(fim, tro[0] + largura)]
                if len(cands) != 1:
                    raise ErroFonte(f"fretes PDF: grupo de colunas sem ano único (mês {mes})")
                for g in grade:
                    if tro[0] <= g[0] < fim:
                        g[3] = cands[0]
            continue
        m = re.fullmatch(r"(.+?) - ([A-Z]{2})", " ".join(t for t in txt if not NUM.match(t)).strip())
        nums = [w for w in ln if NUM.match(w["text"])]
        if not nums:
            continue
        if not m or grade is None or mes is None:
            raise ErroFonte(f"fretes PDF: linha de valores fora de um mês/cabeçalho: {' '.join(txt)[:60]}")
        origem = _slug(m.group(1))
        for w in nums:
            col = min(grade, key=lambda g: abs(g[0] - w["x0"]))
            if abs(col[0] - w["x0"]) > 8:
                raise ErroFonte(f"fretes PDF: número sem coluna ({w['text']} em {m.group(1)}, mês {mes})")
            v = Decimal(w["text"].replace(",", "."))
            if not FAIXA[0] <= v <= FAIXA[1]:
                raise ErroFonte(f"fretes PDF: frete fora de faixa {v} ({m.group(1)}, mês {mes})")
            chave = (mes, col[3], origem, col[1])
            if chave in vistos:
                raise ErroFonte(f"fretes PDF: valor repetido {chave}")
            vistos.add(chave)
            saida.append({"mes": mes, "ano": col[3], "origem": origem, "origem_nome": m.group(1),
                          "uf": m.group(2), "coluna": col[1], "rotulo": col[2], "valor": v})
    _conferir_medias(saida)
    return [x for x in saida if x["ano"] != "Media"]


def _conferir_medias(linhas: list[dict]) -> None:
    grupos: dict[tuple, dict] = defaultdict(dict)
    for x in linhas:
        grupos[(x["mes"], x["origem"], x["coluna"])][x["ano"]] = x["valor"]
    if not grupos:
        raise ErroFonte("fretes PDF: nenhum valor lido")
    for chave, por_ano in grupos.items():
        media = por_ano.get("Media")
        anos = [v for a, v in por_ano.items() if a != "Media"]
        if media is None or not anos:
            raise ErroFonte(f"fretes PDF: média ou anos ausentes em {chave}")
        if abs(sum(anos) / len(anos) - media) > TOLERANCIA_MEDIA:
            raise ErroFonte(f"fretes PDF: coluna Média não confere em {chave} (leitura desalinhada)")


def destino(origem: str, coluna: str, rotulo: str | None = None) -> str:
    """Destino da observação. "TIA / TIUB" = corredor agregado (nunca Araguari sozinho)."""
    if coluna == "TIA" and rotulo == ROTULO_TIA_TIUB:
        return DESTINO_TIA_TIUB
    if coluna == "PVH":
        if origem not in PVH_MTBA:
            raise ErroFonte(f"fretes PDF: origem {origem} com valor em PVH/MTBA sem destino definido")
        return PVH_MTBA[origem]
    return DESTINO_FIXO[coluna]


def registros(linhas: list[dict], *, sha256: str, arquivo: str, agora: datetime) -> list[dict]:
    out = []
    for x in linhas:
        if int(x["ano"]) < INICIO_HISTORICO.year:
            continue
        dest = destino(x["origem"], x["coluna"], x["rotulo"])
        extra = {"origem_nome": f"{x['origem_nome']} - {x['uf']}", "destino": dest,
                 "coluna_pdf": x["rotulo"], "arquivo": arquivo, "arquivo_sha256": sha256,
                 "tipo_referencia": "media_mensal", "formato_arquivo": "pdf",
                 "informante": "Bruno (tabela MT Históricos)"}
        if dest == DESTINO_TIA_TIUB:
            # campos só no agregado: as demais observações mantêm o fingerprint já gravado no ledger
            extra.update(abrangencia=ABRANGENCIA_AGREGADA, destino_nome=NOMES_DESTINO[dest])
        out.append(obs(fonte=NOME, serie=SERIE, entidade=f"{x['origem']}|{dest}",
                       referencia=f"{x['ano']}-{x['mes']:02d}", valor=x["valor"], unidade="R$/t",
                       natureza="INFORMADO", extra=extra))
    return out


# Regras do frete IMEA para o NIVON (dono, 18/12/2026; versão "imea_frete_v1"):
# 1) cada publicação arredondada para cima ao múltiplo de R$ 5 (165 continua 165; 166 vira 170);
# 2) Sinop × Miritituba = Sorriso × Miritituba arredondado − R$ 20/t (spread do NIVON, não do IMEA):
#    valor CALCULADO, natureza ESTIMADO, nunca cotação observada; a rota Sorriso × Miritituba segue no RAW.
REGRA_FRETE = "imea_frete_v1"
SPREAD_SINOP = Decimal(20)


def frete_arredondado(v) -> Decimal | None:
    """ceil(v / 5) * 5, em Decimal (sem erro de ponto flutuante)."""
    if v is None:
        return None
    from decimal import ROUND_CEILING
    return (Decimal(str(v)) / 5).to_integral_value(rounding=ROUND_CEILING) * 5


# planilha semanal (Origem, Destino, Data, Semana, Mês, Ano, Unidade, Valor) -> chave origem|destino
DESTINOS_XLSX = {"santos": "santos_guaruja", "paranagua": "paranagua", "rondonopolis": "rondonopolis",
                 "porto velho": "porto_velho", "miritituba": "itaituba"}
ORIGENS_XLSX = {"sorriso": "sorriso", "campo novo do parecis": "campo_novo_do_parecis", "sapezal": "sapezal",
                "sinop": "sinop"}
CAB_XLSX = ("origem", "destino", "data", "semana", "mes", "ano", "unidade", "valor")
MAX_XLSX = 5_000_000


def _sem_acento(s) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s or "")) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().lower()


def registros_xlsx(raw: bytes, *, sha256: str, arquivo: str, agora: datetime) -> list[dict]:
    """Histórico semanal de fretes de grãos (valores do IMEA já tratados pela regra imea_frete_v1), uma
    observação por publicação. Fail-closed: cabeçalho, rota, unidade, semana ISO/mês/ano que não batem com
    a data, data futura, valor fora da faixa ou que não é múltiplo de 5, ou publicação repetida abortam."""
    import openpyxl
    if len(raw) > MAX_XLSX:
        raise ErroFonte("fretes XLSX acima do limite")
    try:
        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception as exc:  # zip/xml inválido
        raise ErroFonte(f"fretes XLSX ilegível: {type(exc).__name__}") from exc
    linhas = list(wb.worksheets[0].iter_rows(values_only=True))
    if not linhas or tuple(_sem_acento(c) for c in linhas[0][:8]) != CAB_XLSX:
        raise ErroFonte("fretes XLSX: cabeçalho diferente de Origem, Destino, Data, Semana, Mês, Ano, Unidade, Valor")
    out, valores = [], {}
    for n, l in enumerate(linhas[1:], start=2):
        if not any(c not in (None, "") for c in l[:8]):
            continue
        o, de, dt, sem, mes, ano, un, v = l[:8]
        origem, dest = ORIGENS_XLSX.get(_sem_acento(o)), DESTINOS_XLSX.get(_sem_acento(de))
        if not origem or not dest:
            raise ErroFonte(f"fretes XLSX linha {n}: rota desconhecida")
        if not isinstance(dt, datetime) or _sem_acento(un) not in ("r$/ton", "r$/t"):
            raise ErroFonte(f"fretes XLSX linha {n}: data ou unidade inválida")
        d = dt.date()
        iso = d.isocalendar()
        if (sem, mes, ano) != (iso[1], d.month, d.year) or d > agora.date():
            raise ErroFonte(f"fretes XLSX linha {n}: semana/mês/ano não batem com a data ou data futura")
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ErroFonte(f"fretes XLSX linha {n}: valor não numérico")
        val = Decimal(str(v))
        if not FAIXA[0] <= val <= FAIXA[1] or val % 5:
            raise ErroFonte(f"fretes XLSX linha {n}: valor fora da faixa ou não múltiplo de 5")
        chave = (origem, dest, d)
        if chave in valores:
            raise ErroFonte(f"fretes XLSX linha {n}: publicação repetida")
        valores[chave] = val
        calculado = origem == "sinop" and dest == "itaituba"
        out.append(obs(fonte=NOME, serie=SERIE_SEMANAL, entidade=f"{origem}|{dest}", referencia=d, valor=val,
                       unidade="R$/t", publicacao=d, natureza="ESTIMADO" if calculado else "INFORMADO",
                       extra={"origem_nome": str(o).strip(), "destino_nome": str(de).strip(),
                              "semana_iso": iso[1], "ano_iso": iso[0], "mes": d.month, "ano": d.year,
                              "indicador": "Preço disponível do frete de grãos (IMEA)",
                              "tipo_registro": "calculado_spread" if calculado else "observado_arredondado",
                              "spread_rs_t": str(-SPREAD_SINOP) if calculado else None,
                              "origem_original": "Sorriso" if calculado else str(o).strip(),
                              "valor_original": None, "regra": REGRA_FRETE,
                              "tipo_referencia": "data_publicacao", "arquivo": arquivo, "arquivo_sha256": sha256,
                              "formato_arquivo": "xlsx", "informante": "Bruno (planilha semanal IMEA tratada)",
                              "data_coleta": agora.isoformat()}))
    # Planilhas parciais podem trazer apenas uma ponta do par.
    for (origem, dest, d), valor in valores.items():
        if origem == "sinop" and dest == "itaituba":
            base = valores.get(("sorriso", dest, d))
            if base is not None and valor != base - SPREAD_SINOP:
                raise ErroFonte(f"fretes XLSX: spread Sinop/Sorriso divergente em {d}")
    if not out:
        raise ErroFonte("fretes XLSX: nenhuma linha")
    return out


def ler_pdf(raw: bytes) -> list[dict]:
    if not raw.startswith(b"%PDF") or len(raw) > MAX_PDF:
        raise ErroFonte("fretes: arquivo não é PDF ou acima do limite")
    import pdfplumber  # extra [pdf] da imagem do coletor
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        if len(pdf.pages) != 1:
            raise ErroFonte(f"fretes PDF: esperado 1 página, veio {len(pdf.pages)}")
        palavras = pdf.pages[0].extract_words()
    return ler_palavras([{"text": w["text"], "x0": w["x0"], "top": w["top"]} for w in palavras])


def _arquivos_gcs(bucket: str):
    """(nome, bytes | None) de PDFs e CSVs da raiz ou de entrada/ do bucket (SEG-007)."""
    from nivon.carga.historico_informado import objetos_entrada
    return objetos_entrada(bucket, (".pdf", ".csv", ".xlsx"), MAX_PDF)


def registros_csv(raw: bytes, *, sha256: str, arquivo: str, agora: datetime) -> list[dict]:
    """CSV semanal (contrato entrada_fretes de config/fretes_rotas.yaml) -> frete_mercado por rota."""
    from nivon.nucleo.referencias import ErroReferencia, ler_entrada_fretes
    try:
        linhas = ler_entrada_fretes(raw)
    except ErroReferencia as exc:
        raise ErroFonte(f"fretes CSV {arquivo}: {exc}") from exc
    return [obs(fonte=NOME, serie=SERIE_CSV, entidade=x["entidade"], referencia=x["data_referencia"],
                valor=x["valor"], unidade="R$/t", natureza="INFORMADO",
                extra={"informante": x["informante"], "arquivo": arquivo, "arquivo_sha256": sha256})
            for x in linhas if x["valor"] is not None and x["data_referencia"] >= INICIO_HISTORICO]


def _origem(bucket: str, nome: str) -> str:
    from urllib.parse import quote
    return f"https://storage.googleapis.com/{quote(bucket)}/{quote(nome)}"


def executar(*, base, projeto, dataset, bucket, agora=None, ler=None, carregar=None, preflight=None) -> dict:
    from nivon.carga import cadeia_observacoes
    agora = agora or datetime.now(timezone.utc)
    cadeia_observacoes.preflight(projeto=projeto, dataset=dataset, bucket=bucket, checker=preflight, erro=ErroFonte)
    arquivos = (ler or _arquivos_gcs)(bucket)
    cargas, ignorados = [], []
    for i, (nome, raw) in enumerate(arquivos):
        # pasta/arquivo com "frete" no nome: formato errado é falha visível; fora disso, PDF/CSV que não é
        # tabela de fretes é só ignorado (o bucket pode ter outros documentos)
        dedicado = "frete" in nome.lower()
        if raw is None:
            if dedicado:
                raise ErroFonte(f"fretes: {nome} acima do limite")
            ignorados.append(nome)
            continue
        sha = hashlib.sha256(raw).hexdigest()
        arq = nome.rsplit("/", 1)[-1]
        pdf = arq.lower().endswith(".pdf")
        xlsx = arq.lower().endswith(".xlsx")
        try:
            regs = (registros(ler_pdf(raw), sha256=sha, arquivo=arq, agora=agora) if pdf
                    else registros_xlsx(raw, sha256=sha, arquivo=arq, agora=agora) if xlsx
                    else registros_csv(raw, sha256=sha, arquivo=arq, agora=agora))
        except ErroFonte:
            if dedicado:
                raise
            ignorados.append(nome)
            continue
        if not regs:
            continue
        r = (carregar or cadeia_observacoes.carregar)(
            base=Path(base) / f"arq{i}", projeto=projeto, dataset=dataset, bucket=bucket,
            # o ledger só aceita origem https e MIME da lista fechada: endereço HTTPS do objeto no GCS
            # (sem credencial) e PDF como octet-stream (formato registrado em cada observação)
            dataset_id=DATASET if pdf else DATASET_XLSX if xlsx else DATASET_CSV, origem=_origem(bucket, nome),
            raw=raw, tipo="application/octet-stream" if pdf or xlsx else "text/csv", registros=regs,
            coletado_em=agora,
            nome_stage=("fretes_historico.jsonl" if pdf else "fretes_semanal.jsonl" if xlsx
                        else "fretes_mercado.jsonl"), erro=ErroFonte)
        cargas.append({"arquivo": nome, "sha256": sha, "observacoes": len(regs), "carga": r})
    return {"fonte": NOME, "status": "OK" if cargas else "SEM_DADO_NOVO", "arquivos": len(cargas), "cargas": cargas,
            "ignorados": ignorados[:20]}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="NIVON: fretes do Bruno (PDF histórico e CSV/XLSX semanal no GCS) -> nivon_observacoes")
    p.add_argument("--base", required=True)
    p.add_argument("--executar", action="store_true")
    p.add_argument("--arquivo", help="PDF local para conferir a leitura (não grava nada)")
    a = p.parse_args(argv)
    if a.arquivo:
        linhas = ler_pdf(Path(a.arquivo).read_bytes())
        print(json.dumps({"status": "LEITURA_OK", "valores": len(linhas),
                          "rotas": sorted({f"{x['origem']}|{destino(x['origem'], x['coluna'], x['rotulo'])}" for x in linhas}),
                          "anos": sorted({x["ano"] for x in linhas})}, ensure_ascii=False))
        return 0
    if not a.executar:
        print(json.dumps({"status": "PLANO_SEM_REDE", "fonte": NOME, "gcs": "PDF/CSV na raiz ou em entrada/ do bucket"}))
        return 0
    env = os.environ
    if env.get("NIVON_FONTES_BOLETIM_WRITE_APPROVED") != "true":
        raise PermissionError("gate de escrita das fontes do boletim fechado")
    Path(a.base).mkdir(parents=True, exist_ok=True)
    r = executar(base=a.base, projeto=env.get("NIVON_BQ_PROJECT"), dataset=env.get("NIVON_BQ_DATASET"),
                 bucket=env.get("NIVON_GCS_BUCKET"))
    print(json.dumps(r, ensure_ascii=False, default=str))
    return 0 if r["status"] in ("OK", "SEM_DADO_NOVO") else 1


if __name__ == "__main__":
    raise SystemExit(main())
