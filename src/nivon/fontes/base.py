"""Contrato comum dos adaptadores de fonte do Boletim.

Cada adaptador declara:
  NOME        nome da fonte no coletor e em config/fontes.yaml
  DATASET     dataset_id em nivon_observacoes
  HOSTS       hosts HTTPS permitidos (redirect só entre eles)
  pedidos(agora, env) -> list[Pedido]
  normalizar(pedido, raw, agora) -> list[dict]   (registros do contrato de nivon_observacoes)

Regras: identificação honesta (User-Agent NIVON), nunca burlar bloqueio/login,
ausência = None (nunca 0), datas de referência/publicação/coleta preservadas.
Conteúdo baixado é UNTRUSTED_EXTERNAL: só vira dado depois de validado pelo parser.
"""
from __future__ import annotations

import http.client
import re
import ssl

import time
import zlib
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.parse import quote_plus, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from nivon.nucleo.periodo import INICIO_HISTORICO

USER_AGENT = "NIVON/0.1 (coletor de uso proprio; +https://github.com/brunocapellari-dotcom/NIVON)"
MAX_BYTES = 20_000_000
MAX_BYTES_HISTORICO = 500_000_000  # teto absoluto; CSV mensal de focos pode passar de 100 MB
NATUREZAS = ("OBSERVADO", "INFORMADO", "ESTIMADO", "PROJETADO", "INFERIDO")


class ErroFonte(ValueError):
    def __init__(self, msg, codigo=None):
        super().__init__(msg)
        self.codigo = codigo


@dataclass(frozen=True)
class Pedido:
    chave: str                     # identifica o pedido dentro da execução (ex.: "ZS=F")
    url: str
    aceitar: tuple[str, ...]       # MIME aceitos na resposta
    metodo: str = "GET"
    corpo: bytes | None = None
    cabecalhos: dict = field(default_factory=dict)
    contexto: dict = field(default_factory=dict)  # dados do adaptador (ex.: série, contrato)
    max_bytes: int | None = None   # teto da resposta, se diferente de MAX_BYTES (ex.: arquivo histórico)
    parametros_secretos: dict[str, str] = field(default_factory=dict, repr=False)


class _Redirecionador(HTTPRedirectHandler):
    def __init__(self, hosts):
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        p = urlsplit(newurl)
        if p.scheme != "https" or p.hostname not in self.hosts:
            raise ErroFonte(f"redirect para host não permitido: {p.hostname}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def baixar(pedido: Pedido, hosts: frozenset[str], *, abridor=None, tentativas: int = 4,
           espera=time.sleep) -> tuple[bytes, str]:
    """GET/POST HTTPS em host permitido. Repete só em 429/5xx/erro de rede. Devolve (bytes, mime)."""
    p = urlsplit(pedido.url)
    if p.scheme != "https" or p.hostname not in hosts or p.username or p.password:
        raise ErroFonte(f"URL fora da lista permitida: {p.hostname}")
    cliente = abridor or build_opener(_Redirecionador(hosts))
    teto = min(pedido.max_bytes or MAX_BYTES, MAX_BYTES_HISTORICO)
    cab = {"User-Agent": USER_AGENT, "Accept": ", ".join(pedido.aceitar), **pedido.cabecalhos}
    url = pedido.url
    for nome, valor in pedido.parametros_secretos.items():
        if f"{nome}=***" not in url:
            raise ErroFonte(f"{pedido.chave}: marcador do parâmetro secreto ausente na URL")
        url = url.replace(f"{nome}=***", f"{nome}={quote_plus(valor)}")
    ultimo = None
    for n in range(tentativas):
        try:
            req = Request(url, data=pedido.corpo, headers=cab, method=pedido.metodo)
            with cliente.open(req, timeout=40) as r:
                mime = str(r.headers.get("Content-Type", "")).split(";", 1)[0].strip().lower()
                raw = r.read(teto + 1)
        except HTTPError as exc:
            ultimo = exc.code
            if exc.code not in (429, 500, 502, 503, 504):
                break
            if exc.code == 429 and n + 1 < tentativas:
                # limite de taxa: respeita Retry-After ou recua mais que nos 5xx; espera longa (cota diária
                # ou por hora do provedor esgotada) não se resolve repetindo agora: falha já, com o motivo
                pedido_espera = str((exc.headers or {}).get("Retry-After", "")).strip()
                if pedido_espera.isdigit() and int(pedido_espera) > 60:
                    h = int(pedido_espera) / 3600
                    raise ErroFonte(f"falha ao baixar {pedido.chave}: HTTP 429, cota do provedor esgotada "
                                    f"(liberada em ~{h:.1f} h)", codigo=429) from (None if pedido.parametros_secretos else exc)
                espera(int(pedido_espera) if pedido_espera.isdigit() else 15 * (n + 1))
                continue
        except (URLError, TimeoutError, ConnectionError, http.client.HTTPException, ssl.SSLError) as exc:
            # HTTPException: ex. IncompleteRead (arquivo grande cortado no meio)
            ultimo = type(exc).__name__
        except (ValueError, OSError) as exc:
            if not pedido.parametros_secretos:
                raise
            raise ErroFonte(f"falha ao baixar {pedido.chave}: {type(exc).__name__}") from None
        else:
            if len(raw) > teto or not raw:
                raise ErroFonte("resposta vazia ou acima do limite")
            raw = _descompactar(raw, mime, teto)
            if pedido.aceitar and mime not in pedido.aceitar:
                if pedido.parametros_secretos:
                    raise ErroFonte("MIME inesperado")
                raise ErroFonte(f"MIME inesperado: {mime or 'ausente'}")
            return raw, mime
        if n + 1 < tentativas:
            espera(3 * (n + 1))
    codigo = ultimo if isinstance(ultimo, int) else None
    rotulo = f"HTTP {ultimo}" if codigo else ultimo
    raise ErroFonte(f"falha ao baixar {pedido.chave}: {rotulo}", codigo=codigo)


_COMPACTADOS = frozenset({"application/gzip", "application/x-gzip", "application/octet-stream", "application/zip"})


def _descompactar(raw: bytes, mime: str, teto: int) -> bytes:
    """Corpo em gzip sem ter sido pedido (ex.: feed RSS do Globo Rural, sem Content-Encoding):
    descompacta com o mesmo teto de tamanho. Arquivo compactado pedido como tal fica como veio."""
    if not raw.startswith(b"\x1f\x8b") or mime in _COMPACTADOS:
        return raw
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        out = d.decompress(raw, teto + 1)
    except zlib.error as exc:
        raise ErroFonte("resposta gzip corrompida") from exc
    if len(out) > teto or d.unconsumed_tail or not out:
        raise ErroFonte("resposta vazia ou acima do limite")
    return out


def decimal(texto, *, decimal_br: bool = False) -> Decimal | None:
    """Converte número textual; vazio/traço/n.d. vira None (ausência, nunca 0)."""
    if texto is None:
        return None
    if isinstance(texto, (int, float, Decimal)) and not isinstance(texto, bool):
        d = Decimal(str(texto))
        return d if d.is_finite() else None
    s = str(texto).strip().replace("\xa0", "").replace(" ", "")
    if s in ("", "-", "--", "—", "nd", "n.d.", "N/D", "null", "None"):
        return None
    if decimal_br:
        s = s.replace(".", "").replace(",", ".")
    try:
        d = Decimal(s)
    except InvalidOperation as exc:
        raise ErroFonte(f"número inválido: {texto!r}") from exc
    return d if d.is_finite() else None


def obs(*, fonte: str, serie: str, entidade: str, referencia: date | str, valor, unidade: str,
        natureza: str = "OBSERVADO", publicacao: date | datetime | str | None = None,
        extra: dict | None = None) -> dict:
    """Registro no contrato de nivon_observacoes. `serie` = id do catálogo (ex.: 'cbot.soja_1')."""
    if natureza not in NATUREZAS:
        raise ErroFonte(f"natureza inválida: {natureza}")
    ref = referencia.isoformat() if isinstance(referencia, date) else str(referencia)
    if re.fullmatch(r"\d{4}-\d{2}", ref):  # referência mensal: 1º dia do mês (carga exige DATE)
        ref += "-01"
    pub = publicacao.isoformat() if isinstance(publicacao, (date, datetime)) else publicacao
    identidade = f"{serie}|{entidade}|{ref}"
    if len(identidade) > 180:
        raise ErroFonte("identidade acima de 180 caracteres")
    v = None if valor is None else format(Decimal(str(valor)), "f")
    return {"identidade": identidade, "referencia": ref, "competencia": ref[:7], "publicacao": pub,
            "natureza": natureza, "unidade": unidade, "valor": v,
            "campos": {"fonte": fonte, "serie": serie, "entidade": entidade,
                       "data_referencia": ref, "data_publicacao": pub, **_json_puro(extra or {})}}


def _json_puro(v):
    """Decimal -> texto exato (o ledger serializa campos em JSON estrito)."""
    if isinstance(v, Decimal):
        return format(v, "f")
    if isinstance(v, dict):
        return {k: _json_puro(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json_puro(x) for x in v]
    return v




def periodo_historico(env, minimo: date, hoje: date) -> tuple[date, date] | None:
    """Carga histórica única (treino da IA / médias de anos): NIVON_HISTORICO_DESDE e, opcional,
    NIVON_HISTORICO_ATE (AAAA-MM-DD ou AAAA-MM). Fora dela: None (coleta diária normal).

    ATE evita sobrescrever dias já coletados ao vivo (identidade serie|entidade|referência)."""
    env = env or {}
    desde_txt = env.get("NIVON_HISTORICO_DESDE")
    if not desde_txt:
        return None

    def data(txt, nome):
        txt = str(txt).strip()
        try:
            return date.fromisoformat(txt if len(txt) == 10 else txt + "-01")
        except ValueError as exc:
            raise ErroFonte(f"{nome} inválido (use AAAA-MM-DD)") from exc

    desde = data(desde_txt, "NIVON_HISTORICO_DESDE")
    ate = data(env["NIVON_HISTORICO_ATE"], "NIVON_HISTORICO_ATE") if env.get("NIVON_HISTORICO_ATE") else hoje
    if ate > hoje or ate < desde:
        raise ErroFonte("NIVON_HISTORICO_ATE fora do intervalo")
    if ate < INICIO_HISTORICO:
        raise ErroFonte(f"período inteiro antes de {INICIO_HISTORICO.isoformat()} (piso do histórico do NIVON)")
    desde = max(desde, INICIO_HISTORICO)  # pedido mais antigo começa no piso, antes de comparar com o início da fonte
    if desde < minimo:
        raise ErroFonte(f"NIVON_HISTORICO_DESDE antes de {minimo.isoformat()} (início da fonte)")
    return desde, ate
