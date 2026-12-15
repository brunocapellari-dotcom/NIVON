"""ANA telemetria (serviço público, sem login): cota diária das 4 estações do boletim.

`telemetriaws1.ana.gov.br/ServiceANA.asmx/DadosHidrometeorologicos` devolve as leituras
telemétricas (a cada 15 min/1 h) de nível (cm), vazão e chuva. Dado bruto, NÃO consistido
(a série consistida fica no HidroWebService, que exige login: `nivon.ana_gcp`).

Cota do dia = última leitura válida daquele dia (hora local da estação informada pela ANA).
Cada coleta regrava os últimos JANELA_DIAS dias (MERGE idempotente por série|estação|dia),
para o relatório de Rios comparar a semana. Leitura fora de faixa derruba a estação, nunca
vira número.

Referência e limite: boletim diário da Sala de Situação ANA (PDF público em www.gov.br,
"Acompanhamento da Bacia do Rio Amazonas"), tabela Data | Nível | Referência | Limite |
Diferença por estação. Em "Estiagem" o limite é a Cota 95% da estação (nível superado em 95%
do tempo); Diferença = Nível - Limite. A página da Sala lista os PDFs (o nome muda a cada
edição): o mais recente vira pedido derivado. Grava `ana.limite_<estação>` por dia, com a
referência (Estiagem/Normal/Atenção...) em `estado_referencia`. Linha cuja diferença não
fecha com nível - limite é recusada.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from nivon.nucleo.periodo import INICIO_HISTORICO
from nivon.fontes.base import ErroFonte, Pedido, decimal, obs, periodo_historico

NOME = "ana_telemetria"
DATASET = "ANA_TELEMETRIA_BOLETIM"
BASE = "https://telemetriaws1.ana.gov.br/ServiceANA.asmx/DadosHidrometeorologicos"
HOSTS = frozenset({"telemetriaws1.ana.gov.br", "www.gov.br"})
SALA = "https://www.gov.br/ana/pt-br/sala-de-situacao/rio-amazonas"
# href do próprio gov.br (absoluto ou relativo à raiz); link para outro host nunca vira pedido
_PDF = re.compile(r"""["'](?:https://www\.gov\.br)?(/ana/pt-br/sala-de-situacao/rio-amazonas/boletins/diario/"""
                  r"boletim_01_amazonas_publica(\d{2})(\d{2})(?:-(\d{1,2}))?\.pdf)[\"']")
PDF_IDADE_MAX_DIAS = 10
PDF_PAGINAS_MAX = 10
ESTACOES = {"16030000": ("Itacoatiara", "Amazonas"), "15400000": ("Porto Velho", "Madeira"),
            "17730000": ("Itaituba", "Tapajós"), "17900000": ("Santarém", "Tapajós/Amazonas")}
SERIES = frozenset({f"ana.cota_{e}" for e in ESTACOES} | {f"ana.limite_{e}" for e in ESTACOES})
SP = ZoneInfo("America/Sao_Paulo")
JANELA_DIAS = 10
# Carga histórica: telemetria desde 2010 (mês sem transmissão vem vazio e não é falha). Serve às
# curvas do relatório de Rios (faixa histórica, média e anos anteriores).
HISTORICO_MIN = INICIO_HISTORICO  # piso do NIVON
FAIXA_CM = (Decimal(-500), Decimal(3500))
PAUSA_S = 2
# Pedido lento: baixar() leva até ~178 s (4 x 40 s + esperas). Depois disso nenhum pedido novo começa,
# para a etapa gravar o que veio antes do teto de 900 s do coletor (estourar perderia tudo).
PRAZO_S = 450
_LINHA = re.compile(r"<DadosHidrometereologicos\b[^>]*>(.*?)</DadosHidrometereologicos>", re.S)
# Sem linhas, o serviço devolve uma ErrorTable com o motivo (ex.: "Sem dados para esta estação ...").
_ERRO = re.compile(r"<ErrorTable\b[^>]*>.*?<Error>([^<]*)</Error>", re.S)


def _campo(bloco: str, nome: str) -> str:
    m = re.search(rf"<{nome}>([^<]*)</{nome}>", bloco)
    return m.group(1).strip() if m else ""


def _pedido_cota(chave: str, est: str, ini: date, fim: date, **ctx) -> Pedido:
    return Pedido(chave, f"{BASE}?codEstacao={est}&dataInicio={ini:%d/%m/%Y}&dataFim={fim:%d/%m/%Y}",
                  ("text/xml", "application/xml"), contexto={"estacao": est, **ctx})


def pedidos(agora: datetime, env=None) -> list[Pedido]:
    hoje = agora.astimezone(SP).date()
    hist = periodo_historico(env, HISTORICO_MIN, hoje)
    if hist:  # carga histórica (curvas do relatório de Rios): um mês por pedido, sem a Sala
        de, ate = hist
        out, m = [], date(de.year, de.month, 1)
        while m <= ate:
            prox = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
            ini, fim = max(de, m), min(ate, prox - timedelta(days=1))
            out += [_pedido_cota(f"{est}_{m:%Y-%m}", est, ini, fim, historico=True) for est in ESTACOES]
            m = prox
        return out
    ini = hoje - timedelta(days=JANELA_DIAS)
    return [_pedido_cota(est, est, ini, hoje) for est in ESTACOES] + [
        Pedido("sala_situacao", SALA, ("text/html",), contexto={"tipo": "sala"})]


def pdf_mais_recente(html: str, hoje: date) -> str:
    """URL do boletim diário mais recente listado na página da Sala (data no nome: publicaDDMM[-n])."""
    achados = []
    for m in _PDF.finditer(html):
        dd, mm, n = int(m.group(2)), int(m.group(3)), int(m.group(4) or 0)
        try:
            d = date(hoje.year, mm, dd)
        except ValueError:
            continue
        if d > hoje:  # dezembro listado em janeiro
            d = date(hoje.year - 1, mm, dd)
        achados.append((d, n, "https://www.gov.br" + m.group(1)))
    if not achados:
        raise ErroFonte("Sala de Situação: nenhum boletim diário do Amazonas na página")
    d, _, url = max(achados)
    if (hoje - d).days > PDF_IDADE_MAX_DIAS:
        raise ErroFonte(f"Sala de Situação: boletim mais recente é de {d:%d/%m/%Y}")
    return url


def seguintes(pedido: Pedido, raw: bytes, agora: datetime) -> list[Pedido]:
    if pedido.contexto.get("tipo") != "sala":
        return []
    url = pdf_mais_recente(raw.decode("utf-8", errors="replace"), agora.astimezone(SP).date())
    return [Pedido("sala_situacao_pdf", url, ("application/pdf",), contexto={"tipo": "pdf"})]


_DATA_BOLETIM = re.compile(r"Data do boletim\s+(\d{2}/\d{2}/\d{4})")
_ESTACAO = re.compile(r"Código\s+(\d{8})")
_LINHA_SALA = re.compile(r"(\d{2}/\d{2}/\d{4})\s+(-?\d+)\s+([A-Za-zÀ-ÿ]+)\s+(-?\d+)\s+(-?\d+)")


def ler_sala(texto: str) -> tuple[date, dict[str, list[tuple[date, Decimal, str, Decimal, Decimal]]]]:
    """(data do boletim, {estação: [(dia, nível, referência, limite, diferença)]}) da 1ª página."""
    m = _DATA_BOLETIM.search(texto)
    if not m:
        raise ErroFonte("Sala de Situação: PDF sem 'Data do boletim'")
    data_boletim = datetime.strptime(m.group(1), "%d/%m/%Y").date()
    blocos = _ESTACAO.split(texto)  # [antes, cod1, bloco1, cod2, bloco2, ...]
    out: dict[str, list] = {}
    for cod, bloco in zip(blocos[1::2], blocos[2::2]):
        if cod not in ESTACOES:
            continue
        for dia, niv, ref, lim, dif in _LINHA_SALA.findall(bloco):
            nivel, limite, diferenca = Decimal(niv), Decimal(lim), Decimal(dif)
            if nivel - limite != diferenca:
                raise ErroFonte(f"Sala de Situação {cod}: diferença não fecha ({niv} - {lim} != {dif})")
            if not (FAIXA_CM[0] <= nivel <= FAIXA_CM[1] and FAIXA_CM[0] <= limite <= FAIXA_CM[1]):
                raise ErroFonte(f"Sala de Situação {cod}: valor fora de faixa")
            out.setdefault(cod, []).append((datetime.strptime(dia, "%d/%m/%Y").date(), nivel, ref,
                                            limite, diferenca))
    if not out:
        raise ErroFonte("Sala de Situação: nenhuma estação do boletim no PDF")
    return data_boletim, out


def _texto_pdf(raw: bytes) -> str:
    if not raw.startswith(b"%PDF"):  # antes de carregar o leitor: HTML de bloqueio nunca vira PDF
        raise ErroFonte("Sala de Situação: resposta não é PDF")
    import io

    import pypdf  # extra "pdf" da imagem do coletor
    try:
        leitor = pypdf.PdfReader(io.BytesIO(raw))
        if not 0 < len(leitor.pages) <= PDF_PAGINAS_MAX:
            raise ErroFonte("Sala de Situação: número de páginas inesperado")
        return "\f".join(pg.extract_text() or "" for pg in leitor.pages)
    except pypdf.errors.PdfReadError as exc:
        raise ErroFonte(f"Sala de Situação: PDF ilegível ({exc})") from exc


_REF_ESTACAO = re.compile(r"\((\d{8})\)\s*-\s*RIO[^\n]*\n?([^\n]*)")
_REF_COTAS = {"cota_95": re.compile(r"Cota 95%(?:\s*\([^)]*\))?\s*=\s*(-?\d+)\s*cm"),
              "cota_5": re.compile(r"Cota 5%\s*=\s*(-?\d+)\s*cm"),
              "cota_inundacao": re.compile(r"Cota Inunda\S*o \(SGB\)\s*=\s*(-?\d+)\s*cm"),
              "cota_inundacao_severa": re.compile(r"Cota Inunda\S*o Severa \(SGB\)\s*=\s*(-?\d+)\s*cm")}


def ler_referencias(texto: str) -> dict[str, dict[str, Decimal]]:
    """Cotas de referência por estação, das páginas de gráficos do boletim (Cota 95%, Cota 5%,
    inundação): "PORTO VELHO (15400000) - RIO MADEIRA / Cota 95% (4223m³/s) = 228 cm ..."."""
    out = {}
    for est, linha in _REF_ESTACAO.findall(texto):
        cotas = {k: Decimal(m.group(1)) for k, rx in _REF_COTAS.items() if (m := rx.search(linha))}
        if cotas and all(FAIXA_CM[0] <= v <= FAIXA_CM[1] for v in cotas.values()):
            out.setdefault(est, cotas)
    return out


def _normalizar_sala(raw: bytes, agora: datetime) -> list[dict]:
    hoje = agora.astimezone(SP).date()
    texto = _texto_pdf(raw)
    data_boletim, tabela = ler_sala(texto.split("\f", 1)[0])
    refs = ler_referencias(texto)
    if data_boletim > hoje:
        raise ErroFonte(f"Sala de Situação: boletim com data futura {data_boletim}")
    regs = []
    for est, linhas in sorted(tabela.items()):
        nome, rio = ESTACOES[est]
        cotas = refs.get(est, {})
        # conferência: em Estiagem o limite da tabela é a Cota 95%; se não bate, não usa as referências
        if any(r == "Estiagem" and "cota_95" in cotas and lim != cotas["cota_95"] for _, _, r, lim, _ in linhas):
            cotas = {}
        for dia, nivel, ref, limite, diferenca in linhas:
            if dia > data_boletim:
                raise ErroFonte(f"Sala de Situação {est}: linha posterior ao boletim {dia}")
            regs.append(obs(fonte=NOME, serie=f"ana.limite_{est}", entidade=est, referencia=dia, valor=limite,
                            unidade="cm", natureza="INFORMADO", publicacao=data_boletim,
                            extra={"estacao": est, "nome": nome, "rio": rio, "estado_referencia": ref,
                                   "nivel_boletim": nivel, "diferenca_boletim": diferenca, **cotas,
                                   "dado": "Sala de Situação ANA (boletim diário do Amazonas)",
                                   "data_coleta": agora.isoformat()}))
    return regs


def ler(raw: bytes, estacao: str, *, vazio_ok: bool = False) -> dict[date, tuple[datetime, Decimal]]:
    """{dia: (hora da última leitura, nível cm)}; XML com DOCTYPE/ENTITY é recusado."""
    if b"<!DOCTYPE" in raw[:4096].upper() or b"<!ENTITY" in raw.upper():
        raise ErroFonte("ANA telemetria: XML com DOCTYPE/ENTITY recusado")
    texto = raw.decode("utf-8", errors="replace")
    if "<DataTable" not in texto[:2000]:
        raise ErroFonte(f"ANA telemetria {estacao}: resposta não é a tabela esperada")
    linhas = _LINHA.findall(texto)
    if not linhas and (erro := _ERRO.search(texto)):
        # texto externo: sem controle/formatação (ANSI, bidi, zero-width), espaços juntos, tamanho limitado
        motivo = " ".join("".join(ch for ch in erro.group(1)
                                  if unicodedata.category(ch) not in ("Cc", "Cf")).split())[:160]
        # "Sem dados" num mês do histórico = mês sem transmissão; qualquer outro erro sempre falha
        if vazio_ok and motivo.lower().startswith("sem dados"):
            return {}
        raise ErroFonte(f"ANA telemetria {estacao}: ANA respondeu sem dados ({motivo})")
    dias: dict[date, tuple[datetime, Decimal]] = {}
    for bloco in linhas:
        if _campo(bloco, "CodEstacao") != estacao:
            raise ErroFonte(f"ANA telemetria: estação inesperada na resposta de {estacao}")
        nivel = _campo(bloco, "Nivel")
        if not nivel:
            continue  # leitura sem nível (sensor parado): ignora, nunca vira zero
        quando = datetime.strptime(_campo(bloco, "DataHora")[:19], "%Y-%m-%d %H:%M:%S")
        v = decimal(nivel)
        if not FAIXA_CM[0] <= v <= FAIXA_CM[1]:
            raise ErroFonte(f"ANA telemetria {estacao}: nível fora de faixa {v}")
        atual = dias.get(quando.date())
        if atual is None or quando > atual[0]:
            dias[quando.date()] = (quando, v)
    if not dias and not vazio_ok:
        if linhas:  # a estação transmitiu, mas sem nível (sensor de nível parado)
            raise ErroFonte(f"ANA telemetria {estacao}: {len(linhas)} leitura(s) sem nível na janela")
        raise ErroFonte(f"ANA telemetria {estacao}: nenhuma leitura de nível na janela")
    return dias


def normalizar(pedido: Pedido, raw: bytes, agora: datetime) -> list[dict]:
    tipo = pedido.contexto.get("tipo")
    if tipo == "sala":
        return []  # página-índice: só aponta o PDF (seguintes)
    if tipo == "pdf":
        return _normalizar_sala(raw, agora)
    est = pedido.contexto["estacao"]
    nome, rio = ESTACOES[est]
    hoje = agora.astimezone(SP).date()
    regs = []
    historico = bool(pedido.contexto.get("historico"))
    for dia, (quando, v) in sorted(ler(raw, est, vazio_ok=historico).items()):
        if dia > hoje:
            raise ErroFonte(f"ANA telemetria {est}: leitura com data futura {dia}")
        regs.append(obs(fonte=NOME, serie=f"ana.cota_{est}", entidade=est, referencia=dia, valor=v,
                        unidade="cm", extra={"estacao": est, "nome": nome, "rio": rio,
                                             "hora_leitura": quando.strftime("%H:%M"),
                                             "dia_parcial": dia == hoje, "dado": "telemetria bruta (não consistida)",
                                             "data_coleta": agora.isoformat()}))
    return regs
