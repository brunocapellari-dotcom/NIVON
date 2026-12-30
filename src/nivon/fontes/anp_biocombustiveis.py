"""ANP, painéis dinâmicos de produtores de etanol e biodiesel (dados abertos em ZIP com CSVs).

Dois ZIPs públicos, cada um com a série inteira (mensal desde 01/2017; capacidade desde 01/2018):
  pb-da-etanol.zip     Etanol_MatériaPrima (t processadas por UF e matéria-prima: cana, milho, melaço...)
                       Etanol_Produção (m³ anidro/hidratado por UF)
                       Etanol_Capacidade 2018-2020 / 2021-2026 (m³/d autorizados por planta, CNPJ e município)
  pb-da-biodiesel.zip  Biodiesel_..._MatériaPrima (m³ por UF e matéria-prima)
                       Biodiesel_..._Produção (m³ por grande região; a ANP não publica por UF)
                       Biodiesel_..._Capacidade (m³/d por planta)

Natureza OBSERVADO: declarações mensais dos produtores à ANP. A matéria-prima do etanol separa milho
de cana por UF (t processadas), o que dispensa supor a fração de milho na conta inversa; o volume
de etanol por matéria-prima continua não publicado e, quando calculado, é ESTIMADO (fator técnico).
Capacidade autorizada ≠ produção. Plantas: só MT (cadastro de usinas para o cadastro mestre);
demais UFs entram somadas. CNPJ e razão social são de pessoa jurídica (dado público do registro).

Colunas conferidas (fail-closed); vazio é ausência (None), nunca zero. Diário: últimos 13 meses;
carga histórica via NIVON_HISTORICO_DESDE/ATE (base.periodo_historico).
"""
from __future__ import annotations

import csv
import io
import unicodedata
import zipfile
from datetime import date, datetime
from decimal import Decimal

from nivon.fontes.base import ErroFonte, Pedido, decimal, obs, periodo_historico

NOME = "anp_biocombustiveis"
DATASET = "ANP_PAINEL_PRODUTORES_BIOCOMBUSTIVEIS"
HOSTS = frozenset({"www.gov.br"})
SERIES = frozenset({"anp_bio.materia_prima_etanol_t", "anp_bio.producao_etanol_m3",
                    "anp_bio.capacidade_etanol_m3d", "anp_bio.materia_prima_biodiesel_m3",
                    "anp_bio.producao_biodiesel_m3", "anp_bio.capacidade_biodiesel_m3d"})
URLS = {
    "etanol": "https://www.gov.br/anp/pt-br/assuntos/producao-e-fornecimento-de-biocombustiveis/etanol/"
              "arquivos-etanol/pb-da-etanol.zip",
    "biodiesel": "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/pb-da-biodiesel.zip",
}
ZIP = ("application/zip", "application/x-zip-compressed", "application/octet-stream")
HISTORICO_MIN = date(2017, 1, 1)
MESES = 13
MAX_DESCOMPACTADO = 60_000_000
UF_PLANTAS = "MT"
UFS = {"Acre": "AC", "Alagoas": "AL", "Amapá": "AP", "Amazonas": "AM", "Bahia": "BA", "Ceará": "CE",
       "Distrito Federal": "DF", "Espírito Santo": "ES", "Goiás": "GO", "Maranhão": "MA", "Mato Grosso": "MT",
       "Mato Grosso do Sul": "MS", "Minas Gerais": "MG", "Pará": "PA", "Paraíba": "PB", "Paraná": "PR",
       "Pernambuco": "PE", "Piauí": "PI", "Rio de Janeiro": "RJ", "Rio Grande do Norte": "RN",
       "Rio Grande do Sul": "RS", "Rondônia": "RO", "Roraima": "RR", "Santa Catarina": "SC",
       "São Paulo": "SP", "Sergipe": "SE", "Tocantins": "TO"}
REGIOES = {"norte", "nordeste", "centro_oeste", "sudeste", "sul"}
# (tipo, palavras do nome do arquivo, colunas esperadas)
ARQUIVOS = {
    "etanol": [
        ("mp_etanol", ("etanol", "mat"), ["Mês/Ano", "Região", "Estado", "Produto", "Quantidade Processada (t)"]),
        ("prod_etanol", ("etanol", "produ"), ["Mês/Ano", "Região", "Estado", "Produção Etanol Hidratado(m³)",
                                              "Produção Etanol Anidro (m³)"]),
        ("cap_etanol", ("etanol", "capacidade"), ["Mês/Ano", "Razão Social", "CNPJ", "Região", "Estado", "Município",
                                                  "Capacidade Produção Etanol Anidro (m³/d)",
                                                  "Capacidade Produção Etanol Hidratado (m³/d)"]),
    ],
    "biodiesel": [
        ("mp_biodiesel", ("biodiesel", "mat"), ["Mês/Ano", "Região", "Estado", "Produto", "Quantidade (m³)"]),
        ("prod_biodiesel", ("biodiesel", "produ"), ["Mês/Ano", "Região", "Produção de Biodiesel"]),
        ("cap_biodiesel", ("biodiesel", "capacidade"), ["Mês/Ano", "Razão Social", "CNPJ", "Região", "Estado",
                                                        "Município", "Capacidade Produção Biodiesel (m³/d)"]),
    ],
}


def _ascii(txt: str) -> str:
    return unicodedata.normalize("NFKD", txt).encode("ascii", "ignore").decode().lower()


def _slug(txt: str) -> str:
    s = "".join(c if c.isalnum() else "_" for c in _ascii(txt).split("(")[0].strip())
    return "_".join(p for p in s.split("_") if p)


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    hoje = agora.date()
    hist = periodo_historico(env, HISTORICO_MIN, hoje)
    if hist:
        de, ate = f"{hist[0]:%Y-%m}", f"{hist[1]:%Y-%m}"
    else:
        m = hoje.year * 12 + hoje.month - 1 - MESES
        de, ate = f"{m // 12:04d}-{m % 12 + 1:02d}", f"{hoje:%Y-%m}"
    return [Pedido(k, u, ZIP, contexto={"tipo": k, "de": de, "ate": ate}) for k, u in URLS.items()]


def _membros(raw: bytes) -> dict[str, list[dict]]:
    """Lê os CSVs do ZIP (UNTRUSTED_EXTERNAL): limite de tamanho descompactado e cabeçalho conferido."""
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise ErroFonte("ZIP da ANP inválido") from exc
    infos = [i for i in z.infolist() if not i.is_dir()]
    if not infos or len(infos) > 20 or sum(i.file_size for i in infos) > MAX_DESCOMPACTADO:
        raise ErroFonte("ZIP da ANP com conteúdo fora do esperado")
    out = {}
    for i in infos:
        nome = _ascii(i.filename)
        if not nome.endswith(".csv") or "/" in nome or ".." in nome:
            raise ErroFonte(f"membro inesperado no ZIP: {i.filename!r}")
        out[nome] = list(csv.reader(io.StringIO(z.read(i).decode("utf-8-sig"))))
    return out


def _tabela(membros: dict, palavras: tuple[str, ...], colunas: list[str]) -> list[dict]:
    achados = [n for n in membros if all(p in n for p in palavras)]
    if not achados:
        raise ErroFonte(f"arquivo {'/'.join(palavras)} ausente do ZIP")
    linhas = []
    for n in sorted(achados):
        cab, *corpo = membros[n]
        if [c.strip() for c in cab] != colunas:
            raise ErroFonte(f"cabeçalho mudou em {n}: {cab}")
        linhas += [dict(zip(colunas, r, strict=True)) for r in corpo if any(x.strip() for x in r)]
    return linhas


def _mes(txt: str) -> str:
    m, _, a = txt.strip().partition("/")
    if not (m.isdigit() and a.isdigit() and len(a) == 4 and 1 <= int(m) <= 12):
        raise ErroFonte(f"Mês/Ano inválido: {txt!r}")
    return f"{a}-{int(m):02d}"


def _uf(nome: str) -> str:
    uf = UFS.get(nome.strip())
    if uf is None:
        raise ErroFonte(f"estado desconhecido: {nome!r}")
    return uf


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    membros = _membros(raw)
    de, ate = pedido.contexto["de"], pedido.contexto["ate"]
    coleta = {"data_coleta": agora.isoformat()}
    regs: list[dict] = []
    chaves: dict[str, str] = {}

    def add(serie, entidade, mes, valor, unidade, extra):
        if not de <= mes <= ate:
            return
        r = obs(fonte=NOME, serie=serie, entidade=entidade, referencia=mes, valor=valor, unidade=unidade,
                extra={**coleta, "competencia": mes, **extra})
        anterior = chaves.get(r["identidade"])
        if anterior is not None:
            if anterior != r["valor"]:
                raise ErroFonte(f"chave repetida com valor diferente: {r['identidade']}")
            return
        chaves[r["identidade"]] = r["valor"]
        regs.append(r)

    for tipo, palavras, colunas in ARQUIVOS[pedido.contexto["tipo"]]:
        for ln in _tabela(membros, palavras, colunas):
            mes = _mes(ln["Mês/Ano"])
            if tipo in ("mp_etanol", "mp_biodiesel"):
                etanol = tipo == "mp_etanol"
                col = "Quantidade Processada (t)" if etanol else "Quantidade (m³)"
                add("anp_bio.materia_prima_etanol_t" if etanol else "anp_bio.materia_prima_biodiesel_m3",
                    f"{_uf(ln['Estado'])}|{_slug(ln['Produto'])}", mes, decimal(ln[col], decimal_br=True),
                    "t" if etanol else "m³", {"produto_anp": ln["Produto"].strip()})
            elif tipo == "prod_etanol":
                for col, prod in (("Produção Etanol Anidro (m³)", "anidro"),
                                  ("Produção Etanol Hidratado(m³)", "hidratado")):
                    add("anp_bio.producao_etanol_m3", f"{_uf(ln['Estado'])}|{prod}", mes,
                        decimal(ln[col], decimal_br=True), "m³", {})
            elif tipo == "prod_biodiesel":
                reg = _slug(ln["Região"])
                if reg not in REGIOES:
                    raise ErroFonte(f"região desconhecida: {ln['Região']!r}")
                add("anp_bio.producao_biodiesel_m3", reg, mes,
                    decimal(ln["Produção de Biodiesel"], decimal_br=True), "m³", {"granularidade": "grande_regiao"})
    for tipo, palavras, colunas in ARQUIVOS[pedido.contexto["tipo"]]:
        if tipo.startswith("cap_"):
            regs += _capacidade(tipo, _tabela(membros, palavras, colunas), de, ate, coleta)
    return regs


def _capacidade(tipo: str, linhas: list[dict], de: str, ate: str, coleta: dict) -> list[dict]:
    """Capacidade autorizada: soma por UF (todas) e planta a planta só em MT."""
    etanol = tipo == "cap_etanol"
    serie = "anp_bio.capacidade_etanol_m3d" if etanol else "anp_bio.capacidade_biodiesel_m3d"
    cols = ((("Capacidade Produção Etanol Anidro (m³/d)", "anidro"),
             ("Capacidade Produção Etanol Hidratado (m³/d)", "hidratado")) if etanol
            else (("Capacidade Produção Biodiesel (m³/d)", "biodiesel"),))
    soma: dict[tuple, list] = {}
    plantas: dict[tuple, dict] = {}
    for ln in linhas:
        mes = _mes(ln["Mês/Ano"])
        if not de <= mes <= ate:
            continue
        uf = _uf(ln["Estado"])
        cnpj = "".join(c for c in ln["CNPJ"] if c.isdigit())
        if len(cnpj) != 14:
            raise ErroFonte(f"CNPJ inválido na capacidade ANP: {ln['CNPJ']!r}")
        for col, prod in cols:
            v = decimal(ln[col], decimal_br=True)
            acc = soma.setdefault((uf, prod, mes), [Decimal(0), 0])
            if v is not None:
                acc[0] += v
                acc[1] += 1
            if uf == UF_PLANTAS:
                k = (cnpj, prod, mes)
                if k in plantas and plantas[k]["v"] != v:
                    raise ErroFonte(f"planta repetida com capacidade diferente: {cnpj} {mes}")
                plantas[k] = {"v": v, "razao_social": ln["Razão Social"].strip(),
                              "municipio": ln["Município"].strip()}
    regs = []
    for (uf, prod, mes), (v, n) in sorted(soma.items()):
        regs.append(obs(fonte=NOME, serie=serie, entidade=f"{uf}|{prod}", referencia=mes, valor=v if n else None,
                        unidade="m³/d", extra={**coleta, "competencia": mes, "plantas": n,
                                               "nota": "capacidade autorizada, não produção"}))
    for (cnpj, prod, mes), p in sorted(plantas.items()):
        regs.append(obs(fonte=NOME, serie=serie, entidade=f"{UF_PLANTAS}|{cnpj}|{prod}", referencia=mes,
                        valor=p["v"], unidade="m³/d",
                        extra={**coleta, "competencia": mes, "cnpj": cnpj, "razao_social": p["razao_social"],
                               "municipio": p["municipio"], "uf": UF_PLANTAS,
                               "nota": "capacidade autorizada, não produção"}))
    return regs
