"""Extrato das 4 rotas hidroviárias a partir da réplica SECUNDÁRIA da ANTAQ (Hugging Face).

    python -m nivon.experimental.hidrovia_extrato_replica --anos 2010:2025 --saida ~/nivon_hidrovia \\
        --aceitar-fonte-terceira

Para que serve: o módulo nivon.hidrovia precisa dos eventos de atracação com carimbos de tempo e
inscrição da barcaça. O download oficial da ANTAQ responde com bloqueio Cloudflare a coletores (não
contornado, ver docs/DECISOES.md de 08/12/2026); a réplica vinicius-souza/antaq (CC BY 4.0) traz as
mesmas tabelas Atracacao, TemposAtracacao e Carga. Ela continua SECUNDÁRIA: o extrato é para homologar
o método, nunca vira dado canônico nem vai ao BigQuery por aqui.

O que faz, ano a ano, na revisão FIXADA da réplica:
  1. lista os arquivos do ano (silver/Atracacao, silver/TemposAtracacao, silver/Carga) e falha se
     faltar algum;
  2. baixa, mede tamanho e SHA-256 (vão para o manifesto);
  3. confere o esquema pelo nome normalizado das colunas (sem acento, sem caixa) e pula o ano que
     mudou de esquema, registrando o motivo;
  4. guarda só carga de navegação interior das mercadorias do módulo, nas 8 rotas, com o terminal
     como extremo declarado (o resto do filtro é do nivon.hidrovia.eventos).

Saída (FORA do repositório: tem inscrição de barcaça):
  eventos_AAAA.csv   colunas oficiais da ANTAQ, entrada do nivon.hidrovia.relatorio;
  terminais.json     CDTUP -> município das rotas, tirado do próprio cadastro de cada ano;
  manifesto.json     revisão, arquivos, tamanhos, SHA-256 e contagens por ano (sem dado de barcaça).
Precisa de huggingface_hub e pyarrow (só neste utilitário; o coletor não usa).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from nivon.hidrovia import rotas
from nivon.hidrovia.eventos import COL_DATAS

HF_REPO = "vinicius-souza/antaq"
HF_REVISAO = "ff0349fa6dc8cebcec161ee3ce48f6f73f7f3ba8"
MAX_BYTES = 500_000_000
TABELAS = ("Atracacao", "TemposAtracacao", "Carga")
# SHA-256 dos arquivos de 2025 usados na prova de conceito do ChatGPT (diagnostico.json do pacote):
# se baterem, o extrato parte exatamente do mesmo dado.
SHA_PROVA_2025 = {"Atracacao": "f6da33e4b85e877d54fbbb48525762e2480e3b8545dceed582f3ae282917ec8a",
                  "TemposAtracacao": "bd1f45c87e82d375e9e754fd0052c76b71d90d0094bcf5ace8c0731f936db690",
                  "Carga": "5d3737ab69d4d26805ff69007cf4402bd59ebb5fb4d8e6b79782a1b435d42904"}

COLUNAS = {  # nome canônico (cabeçalho oficial) por tabela
    "Atracacao": ("IDAtracacao", "CDTUP", "Município", "Tipo de Navegação da Atracação", "Nº da Capitania",
                  *COL_DATAS.values()),
    "Carga": ("IDAtracacao", "Origem", "Destino", "CDMercadoria", "Tipo Navegação", "Sentido",
              "VLPesoCargaBruta"),
}
SAIDA = ("IDAtracacao", "CDTUP", "Sentido", "CDMercadoria", "Origem", "Destino", "Nº da Capitania",
         "VLPesoCargaBruta", *COL_DATAS.values())


class ErroExtrato(ValueError):
    pass


def normalizar(txt) -> str:
    """Texto sem acento e em maiúsculas; conserta UTF-8 lido como Latin-1 (comum na réplica)."""
    if txt is None:
        return ""
    s = str(txt)
    if "Ã" in s or "Â" in s:
        try:
            s = s.encode("latin-1").decode("utf-8")
        except UnicodeError:
            pass
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().upper()


def chave_coluna(nome: str) -> str:
    """Chave de comparação de cabeçalho: sem acento, caixa, espaço e sinal de ordinal (Nº, N°)."""
    return re.sub(r"[^A-Z0-9]", "", normalizar(str(nome).replace("º", "").replace("°", "")))


def mapear_colunas(disponiveis: list[str], tabela: str, extra: list[str] = ()) -> tuple[dict, dict]:
    """canônico -> nome real, no arquivo principal ou (datas) no complementar TemposAtracacao.
    Devolve (do principal, do complementar); falha listando o que faltou."""
    principal = {chave_coluna(c): c for c in disponiveis}
    compl = {chave_coluna(c): c for c in extra}
    a, b, faltam = {}, {}, []
    for c in COLUNAS[tabela]:
        k = chave_coluna(c)
        if k in principal:
            a[c] = principal[k]
        elif k in compl:
            b[c] = compl[k]
        else:
            faltam.append(c)
    if faltam:
        raise ErroExtrato(f"{tabela}: colunas ausentes {faltam}")
    return a, b


def arquivos_do_ano(todos: list[str], ano: int) -> dict[str, list[str]]:
    out = {}
    for tab in TABELAS:
        rx = re.compile(rf"^silver/{tab}/ano={ano}/[^/]+\.parquet$", re.IGNORECASE)
        achados = sorted(f for f in todos if rx.match(f))
        if not achados:
            raise ErroExtrato(f"{tab} de {ano} ausente na revisão fixada")
        out[tab] = achados
    return out


def _sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with caminho.open("rb") as f:
        while bloco := f.read(1 << 20):
            h.update(bloco)
    return h.hexdigest()


def _sh4(v) -> str:
    s = "" if v is None else str(v).strip().split(".")[0]
    return s[:4] if s.isdigit() and len(s) in (4, 6, 8) else s


def _texto(v) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    return str(v)


def municipios(atracacoes: list[dict]) -> dict[str, str]:
    """CDTUP -> município do escopo, pelo cadastro do próprio arquivo; terminal com dois municípios falha."""
    alvo = set(rotas.MUNICIPIOS)
    out: dict[str, str] = {}
    for a in atracacoes:
        mun = normalizar(a["Município"])
        tup = str(a["CDTUP"] or "").strip()
        if mun in alvo and tup:
            if out.get(tup, mun) != mun:
                raise ErroExtrato(f"terminal {tup} aparece em dois municípios")
            out[tup] = mun
    for cod in rotas.CODIGOS_MUNICIPAIS:
        out.setdefault(cod, rotas.TERMINAIS[cod])
    return out


def filtrar(atracacoes: list[dict], cargas: list[dict], terminais: dict[str, str]) -> tuple[list[dict], dict]:
    """Carga interior das mercadorias do módulo, nas rotas, com o terminal como extremo declarado."""
    interiores = {str(a["IDAtracacao"]): a for a in atracacoes
                  if normalizar(a["Tipo de Navegação da Atracação"]) == "INTERIOR"
                  and terminais.get(str(a["CDTUP"] or "").strip())}
    cont = {"cargas_pre_filtradas": len(cargas), "fora": 0, "sem_atracacao": 0, "lado_trocado": 0, "linhas": 0}
    linhas = []
    for c in cargas:
        org, dst = str(c["Origem"] or "").strip(), str(c["Destino"] or "").strip()
        if (normalizar(c["Tipo Navegação"]) != "INTERIOR" or _sh4(c["CDMercadoria"]) not in rotas.GRUPOS
                or (terminais.get(org), terminais.get(dst)) not in rotas.ROTAS):
            cont["fora"] += 1
            continue
        a = interiores.get(str(c["IDAtracacao"]))
        if a is None:
            cont["sem_atracacao"] += 1
            continue
        tup = str(a["CDTUP"]).strip()
        sentido = str(c["Sentido"] or "").strip()
        if not ((sentido == "Embarcados" and tup == org) or (sentido == "Desembarcados" and tup == dst)):
            cont["lado_trocado"] += 1
            continue
        linha = {"IDAtracacao": _texto(c["IDAtracacao"]), "CDTUP": tup, "Sentido": sentido,
                 "CDMercadoria": _sh4(c["CDMercadoria"]), "Origem": org, "Destino": dst,
                 "Nº da Capitania": _texto(a["Nº da Capitania"]), "VLPesoCargaBruta": _texto(c["VLPesoCargaBruta"])}
        linha.update({col: _texto(a[col]) for col in COL_DATAS.values()})
        linhas.append(linha)
    cont["linhas"] = len(linhas)
    return linhas, cont


def _pre_filtro_carga(tabela, colunas: dict[str, str]):
    """Corta no pyarrow, antes de virar dict, o que certamente fica fora (a Carga tem ~2,5 milhões de
    linhas por ano): navegação não interior e mercadoria fora do módulo. O filtro fino é o de filtrar()."""
    import pyarrow as pa
    import pyarrow.compute as pc

    nav = pc.utf8_lower(pc.utf8_trim_whitespace(pc.cast(tabela[colunas["Tipo Navegação"]], pa.string())))
    sh4 = pc.utf8_slice_codeunits(pc.cast(tabela[colunas["CDMercadoria"]], pa.string()), 0, 4)
    mascara = pc.and_(pc.equal(nav, "interior"), pc.is_in(sh4, value_set=pa.array(sorted(rotas.GRUPOS))))
    return tabela.filter(pc.fill_null(mascara, False))


def _ler(caminhos: list[Path], colunas: dict[str, str], chave: str | None = None, carga: bool = False) -> list[dict]:
    import pyarrow.parquet as pq  # dependência só deste utilitário

    nomes = list(dict.fromkeys([*colunas.values(), *([chave] if chave else [])]))
    inverso = {v: k for k, v in colunas.items()}
    out = []
    for c in caminhos:
        t = pq.read_table(c, columns=nomes)
        if carga:
            t = _pre_filtro_carga(t, colunas)
        for linha in t.to_pylist():
            out.append({inverso.get(k, k): v for k, v in linha.items()})
    return out


def ler_tabelas(caminhos: dict[str, list[Path]]) -> tuple[list[dict], list[dict]]:
    import pyarrow.parquet as pq

    nomes = {t: list(pq.read_schema(caminhos[t][0]).names) for t in TABELAS}
    atr_a, atr_t = mapear_colunas(nomes["Atracacao"], "Atracacao", nomes["TemposAtracacao"])
    car, _ = mapear_colunas(nomes["Carga"], "Carga")
    atracacoes = _ler(caminhos["Atracacao"], atr_a)
    if atr_t:  # colunas que só existem em TemposAtracacao: junta por IDAtracacao
        id_t = next(c for c in nomes["TemposAtracacao"] if chave_coluna(c) == chave_coluna("IDAtracacao"))
        lidas = _ler(caminhos["TemposAtracacao"], atr_t, id_t)
        tempos = {str(t[id_t]): t for t in lidas}
        if len(tempos) != len(lidas):
            raise ErroExtrato("TemposAtracacao com IDAtracacao repetido")
        for a in atracacoes:
            t = tempos.get(str(a["IDAtracacao"]), {})
            a.update({k: t.get(k) for k in atr_t})
    return atracacoes, _ler(caminhos["Carga"], car, carga=True)


def invalidar_rodada_anterior(saida: Path) -> None:
    """Apaga manifesto, terminais e extratos de rodada anterior ANTES de qualquer acesso à fonte: se a
    rodada nova falhar cedo, nada antigo passa por validado nela."""
    for nome in ("manifesto.json", "terminais.json"):
        (saida / nome).unlink(missing_ok=True)
    for p in [*saida.glob("eventos_*.csv"), *saida.glob("eventos_*.csv.parcial")]:
        p.unlink()


def cobertura(linhas: list[dict]) -> dict:
    """Primeira e última data de chegada ou desatracação do extrato do ano (vai para o manifesto, sem dado de
    barcaça): mostra até onde o ano corrente vai na fonte, porque a ANTAQ publica o ano em andamento aos poucos."""
    datas = []
    for ln in linhas:
        for col in (COL_DATAS["chegada"], COL_DATAS["desatracacao"]):
            txt = (ln.get(col) or "").strip()[:10]
            for fmt in ("%d/%m/%Y", "%Y-%m-%d"):  # texto da ANTAQ ou timestamp do Parquet serializado por _texto()
                try:
                    datas.append(datetime.strptime(txt, fmt).date())
                    break
                except ValueError:
                    continue
    if not datas:
        return {"primeira_data": None, "ultima_data": None}
    return {"primeira_data": min(datas).isoformat(), "ultima_data": max(datas).isoformat()}


def extrair(anos: range, saida: Path) -> dict:
    saida.mkdir(parents=True, exist_ok=True)
    invalidar_rodada_anterior(saida)
    from huggingface_hub import HfApi, hf_hub_download

    todos = HfApi().list_repo_files(HF_REPO, repo_type="dataset", revision=HF_REVISAO)
    manifesto = {"fonte": f"https://huggingface.co/datasets/{HF_REPO}", "revisao": HF_REVISAO,
                 "licenca_declarada": "CC BY 4.0", "natureza": "SECUNDARIA_NAO_CANONICA",
                 "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"), "anos": {}}
    terminais: dict[str, str] = {}
    for ano in anos:
        reg: dict = {"arquivos": {}}
        manifesto["anos"][str(ano)] = reg
        destino = saida / f"eventos_{ano}.csv"
        destino.unlink(missing_ok=True)  # extrato de rodada anterior nunca passa por validado nesta
        try:
            caminhos = {}
            for tab, nomes in arquivos_do_ano(todos, ano).items():
                caminhos[tab] = []
                for nome in nomes:
                    p = Path(hf_hub_download(HF_REPO, nome, repo_type="dataset", revision=HF_REVISAO))
                    tam = p.stat().st_size
                    if not 100 <= tam <= MAX_BYTES:
                        raise ErroExtrato(f"{nome}: tamanho fora do esperado ({tam} bytes)")
                    reg["arquivos"][nome] = {"bytes": tam, "sha256": _sha256(p)}
                    caminhos[tab].append(p)
            if ano == 2025:
                reg["mesmo_arquivo_da_prova_de_conceito"] = {
                    tab: [reg["arquivos"][n]["sha256"] for n in arquivos_do_ano(todos, ano)[tab]] == [SHA_PROVA_2025[tab]]
                    for tab in TABELAS}
            atr, car = ler_tabelas(caminhos)
            mapa = municipios(atr)
            for tup, mun in mapa.items():
                if terminais.get(tup, mun) != mun:
                    raise ErroExtrato(f"terminal {tup} mudou de município entre anos")
                terminais[tup] = mun
            linhas, cont = filtrar(atr, car, mapa)
            tmp = destino.with_suffix(".csv.parcial")
            with open(tmp, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=SAIDA)
                w.writeheader()
                w.writerows(linhas)
            tmp.replace(destino)
            reg.update(cont, atracacoes_lidas=len(atr), situacao="OK", **cobertura(linhas))
        except (ErroExtrato, OSError, KeyError) as exc:
            destino.with_suffix(".csv.parcial").unlink(missing_ok=True)
            destino.unlink(missing_ok=True)
            reg.update(situacao="FALHOU", motivo=str(exc)[:300])
        print(json.dumps({"ano": ano, **{k: v for k, v in reg.items() if k != "arquivos"}}, ensure_ascii=False),
              file=sys.stderr)
    manifesto["terminais_por_municipio"] = {m: sorted(t for t, x in terminais.items() if x == m)
                                            for m in rotas.MUNICIPIOS}
    (saida / "terminais.json").write_text(json.dumps(terminais, ensure_ascii=False, indent=1, sort_keys=True))
    (saida / "manifesto.json").write_text(json.dumps(manifesto, ensure_ascii=False, indent=1))
    return manifesto


def eventos_validados(saida: Path) -> list[Path]:
    """Extratos que a ÚLTIMA rodada validou (situação OK no manifesto atual), só eles entram na análise.
    Arquivo citado como OK que não existe é erro: o manifesto e a pasta não batem."""
    if not (saida / "manifesto.json").is_file():
        raise ErroExtrato("sem manifesto da rodada atual (a extração falhou antes de gravá-lo)")
    m = json.loads((saida / "manifesto.json").read_text(encoding="utf-8"))
    out = []
    for ano, reg in sorted(m["anos"].items()):
        if reg.get("situacao") != "OK":
            continue
        p = saida / f"eventos_{ano}.csv"
        if not p.is_file():
            raise ErroExtrato(f"manifesto diz OK para {ano}, mas {p.name} não existe")
        out.append(p)
    return out


def _anos(txt: str) -> range:
    a, _, b = txt.partition(":")
    ini, fim = int(a), int(b or a)
    if not 2010 <= ini <= fim <= datetime.now(timezone.utc).year:
        raise argparse.ArgumentTypeError("anos fora de 2010..ano atual")
    return range(ini, fim + 1)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Extrato das rotas hidroviárias da réplica secundária ANTAQ")
    ap.add_argument("--anos", type=_anos, required=True, help="AAAA ou AAAA:AAAA (2010 em diante)")
    ap.add_argument("--saida", type=Path, required=True)
    ap.add_argument("--aceitar-fonte-terceira", action="store_true")
    ap.add_argument("--listar-validados", action="store_true",
                    help="só imprime, um por linha, os eventos_AAAA.csv que o manifesto atual dá como OK")
    a = ap.parse_args(argv)
    if a.listar_validados:
        try:
            validados = eventos_validados(a.saida.expanduser())
        except ErroExtrato as exc:
            print(json.dumps({"estado": "SEM_ANO_VALIDADO", "motivo": str(exc)}, ensure_ascii=False), file=sys.stderr)
            return 1
        print("\n".join(str(p) for p in validados))
        return 0
    if not a.aceitar_fonte_terceira:
        print(json.dumps({"estado": "BLOQUEADO_SEM_CONFIRMACAO_FONTE_TERCEIRA"}), file=sys.stderr)
        return 2
    m = extrair(a.anos, a.saida.expanduser())
    falhas = [ano for ano, r in m["anos"].items() if r["situacao"] != "OK"]
    print(json.dumps({"anos_ok": len(m["anos"]) - len(falhas), "anos_falharam": falhas,
                      "saida": str(a.saida)}, ensure_ascii=False))
    return 0 if not falhas else 1


if __name__ == "__main__":
    raise SystemExit(main())
