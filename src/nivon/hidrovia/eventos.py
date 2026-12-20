"""Eventos de atracação de barcaças a partir do Sistema de Desempenho Portuário (SDP) da ANTAQ.

Entrada: linhas (dict) com os nomes de coluna oficiais das tabelas Atracacao + TemposAtracacao + Carga
da ANTAQ, já unidas por IDAtracacao (uma linha por registro de carga). Funciona com o arquivo oficial
ou com a réplica secundária; a origem fica registrada por quem chama.

O que é cada coisa (e o que não é):
  - Um registro de atracação é uma embarcação atracando num terminal. Na navegação interior do Tapajós
    e do Madeira é, na prática, UMA BARCAÇA (mediana ~2.000 t), não o comboio inteiro. Empurrador não
    declara carga e não aparece aqui.
  - "Nº da Capitania" é a inscrição da embarcação (10 dígitos no manual do SDP; zeros à esquerda se
    perdem quando a coluna vira número e são restaurados). IMO não serve: barcaça não tem.
  - Atracação NÃO é viagem. Viagem só aparece quando um embarque e um desembarque da mesma barcaça são
    vinculados (vinculos.py), e mesmo assim é INFERIDA, não observada.
  - Datas: tratadas como hora local do terminal (premissa; o manual não diz o fuso). Só afeta Porto
    Velho <-> Barcarena (1 h de diferença) e vai explícito na saída.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from nivon.hidrovia import rotas

COL_ID, COL_TUP, COL_SENTIDO, COL_MERC = "IDAtracacao", "CDTUP", "Sentido", "CDMercadoria"
COL_ORIGEM, COL_DESTINO, COL_CAPITANIA, COL_PESO = "Origem", "Destino", "Nº da Capitania", "VLPesoCargaBruta"
COL_DATAS = {"chegada": "Data Chegada", "atracacao": "Data Atracação", "inicio": "Data Início Operação",
             "termino": "Data Término Operação", "desatracacao": "Data Desatracação"}
DURACAO_MAX = timedelta(days=90)


class ErroEvento(ValueError):
    pass


@dataclass(frozen=True)
class Evento:
    id: str
    cdtup: str
    municipio: str
    origem: str
    destino: str
    origem_mun: str
    destino_mun: str
    operacao: str        # EMBARQUE (no terminal de origem) | DESEMBARQUE (no de destino)
    sh4: str
    grupo: str
    capitania: str | None
    chegada: datetime | None
    atracacao: datetime | None
    inicio: datetime | None
    termino: datetime | None
    desatracacao: datetime | None
    peso_t: Decimal

    @property
    def rota(self) -> tuple[str, str]:
        return self.origem_mun, self.destino_mun

    @property
    def sentido_rio(self) -> str:
        return rotas.sentido_rio(*self.rota)

    @property
    def estado_na_saida(self) -> str:
        """Estado da barcaça ao deixar o terminal. Embarque = sai carregada (declarado). Desembarque =
        sai sem esta carga; vazia é INFERIDO (pode carregar outra coisa depois, ex.: fertilizante)."""
        return "CARREGADA" if self.operacao == "EMBARQUE" else "DESCARREGADA"

    def duracoes_h(self) -> dict[str, float | None]:
        """Tempos no terminal pelos carimbos declarados; incoerente (negativo ou > 90 dias) = None."""
        pares = {"espera_atracacao": (self.chegada, self.atracacao),
                 "espera_inicio_operacao": (self.atracacao, self.inicio),
                 "operacao": (self.inicio, self.termino),
                 "espera_desatracacao": (self.termino, self.desatracacao),
                 "estadia": (self.chegada, self.desatracacao)}
        out = {}
        for nome, (a, b) in pares.items():
            d = (b - a) if a and b else None
            out[nome] = d.total_seconds() / 3600 if d is not None and timedelta(0) <= d <= DURACAO_MAX else None
        if out["operacao"] == 0:
            out["operacao"] = None  # operação de 0 h = sem operação registrada, não operação instantânea
        return out


def _txt(v) -> str:
    return "" if v is None else str(v).strip()


def _inteiro(v) -> str | None:
    s = _txt(v)
    if not s or s.lower() in ("nan", "none"):
        return None
    try:
        d = Decimal(s)
    except InvalidOperation as exc:
        raise ErroEvento(f"número inválido: {s!r}") from exc
    if d != d.to_integral_value() or d <= 0:
        return None
    return str(int(d))


def capitania(v) -> str | None:
    """Inscrição na Capitania com 10 dígitos (zeros à esquerda restaurados); inválida = None."""
    n = _inteiro(v)
    if n is None or len(n) > 10:
        return None
    return n.zfill(10)


def data_local(v, municipio: str) -> datetime | None:
    s = _txt(v)
    if not s or s.lower() in ("nan", "nat", "none"):
        return None
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            ingenua = datetime.strptime(s, fmt)
            break
        except ValueError:
            continue
    else:
        raise ErroEvento(f"data inválida: {s!r}")
    return ingenua.replace(tzinfo=rotas.FUSO[municipio]).astimezone(timezone.utc)


def ler_eventos(linhas, terminais: dict | None = None) -> tuple[list[Evento], dict]:
    """Linhas ANTAQ -> eventos das rotas do escopo, um por atracação e mercadoria (cargas da mesma
    atracação e SH4 somadas). Devolve (eventos, diagnóstico com tudo o que ficou de fora e por quê)."""
    terminais = terminais or rotas.TERMINAIS
    diag = {"linhas": 0, "fora_de_rota": 0, "mercadoria_fora": 0, "lado_trocado": 0,
            "terminal_nao_catalogado": {}, "sem_peso": 0, "sem_capitania": 0}
    acumulado: dict[tuple, dict] = {}
    for ln in linhas:
        diag["linhas"] += 1
        merc = _txt(ln.get(COL_MERC)).split(".")[0]
        sh4 = merc[:4] if merc.isdigit() and len(merc) in (4, 6, 8) else merc  # SH4, SH6 ou NCM -> SH4
        if sh4 not in rotas.GRUPOS:
            diag["mercadoria_fora"] += 1
            continue
        tup, org, dst = _txt(ln.get(COL_TUP)), _txt(ln.get(COL_ORIGEM)), _txt(ln.get(COL_DESTINO))
        for cod in (tup, org, dst):
            if cod and cod not in terminais:
                diag["terminal_nao_catalogado"][cod] = diag["terminal_nao_catalogado"].get(cod, 0) + 1
        om, dm, mun = terminais.get(org), terminais.get(dst), terminais.get(tup)
        if (om, dm) not in rotas.ROTAS or mun is None:
            diag["fora_de_rota"] += 1
            continue
        sentido = _txt(ln.get(COL_SENTIDO))
        if sentido == "Embarcados" and tup == org:
            operacao = "EMBARQUE"
        elif sentido == "Desembarcados" and tup == dst:
            operacao = "DESEMBARQUE"
        else:  # registro no terminal que não é o extremo declarado (ex.: transbordo): fica de fora
            diag["lado_trocado"] += 1
            continue
        try:
            peso = Decimal(_txt(ln.get(COL_PESO)) or "0")
        except InvalidOperation as exc:
            raise ErroEvento(f"peso inválido: {ln.get(COL_PESO)!r}") from exc
        if not peso.is_finite() or peso <= 0:
            diag["sem_peso"] += 1
            continue
        ida = _inteiro(ln.get(COL_ID))
        if ida is None:
            raise ErroEvento(f"IDAtracacao inválido: {ln.get(COL_ID)!r}")
        chave = (ida, sh4)
        datas = {k: data_local(ln.get(c), mun) for k, c in COL_DATAS.items()}
        cap = capitania(ln.get(COL_CAPITANIA))
        atual = acumulado.get(chave)
        if atual:
            if (atual["cdtup"], atual["operacao"], atual["origem"], atual["destino"]) != (tup, operacao, org, dst):
                raise ErroEvento(f"atracação {ida} com cargas de rotas diferentes no mesmo SH4")
            atual["peso_t"] += peso
            continue
        acumulado[chave] = dict(id=ida, cdtup=tup, municipio=mun, origem=org, destino=dst, origem_mun=om,
                                destino_mun=dm, operacao=operacao, sh4=sh4, grupo=rotas.GRUPOS[sh4],
                                capitania=cap, peso_t=peso, **datas)
    eventos = [Evento(**v) for v in acumulado.values()]
    diag["sem_capitania"] = sum(1 for e in eventos if e.capitania is None)
    diag["eventos"] = len(eventos)
    return eventos, diag


def por_atracacao(eventos: list[Evento], por_grupo: bool = False, por_rota: bool = True) -> list[Evento]:
    """Uma entrada por atracação, operação e rota (e grupo de carga, se por_grupo).

    ler_eventos gera um evento por SH4, então uma barcaça com milho e soja, ou com dois fertilizantes,
    vira mais de um evento. Para CONTAR barcaças/atracações ou medir a carga de uma barcaça, as parcelas
    têm de virar uma só: peso somado, SH4 e grupos juntados com "+". Vínculos continuam por SH4.
    Por padrão a rota MUNICIPAL (município de origem e de destino) fica na chave: parcelas da mesma
    atracação para municípios diferentes não se juntam, e cada rota fica com o seu peso; parcelas de dois
    terminais do mesmo município (ex.: milho de um terminal de Itaituba e soja de outro) são a mesma
    barcaça na mesma rota e se juntam. Na entrada juntada, os códigos de terminal `origem`/`destino` são
    os da primeira parcela e não devem ser usados; volume por terminal sai dos eventos, não daqui.
    por_rota=False junta também rotas diferentes, só para contar a presença física da barcaça no terminal
    (espera, pressão, prática); aí a rota da entrada resultante não deve ser usada."""
    grupos: dict[tuple, list[Evento]] = {}
    for e in eventos:
        chave = (e.id, e.operacao) + (e.rota if por_rota else ()) + ((e.grupo,) if por_grupo else ())
        grupos.setdefault(chave, []).append(e)
    out = []
    for parcelas in grupos.values():
        if len(parcelas) == 1:
            out.append(parcelas[0])
            continue
        base = parcelas[0]
        out.append(replace(base, peso_t=sum((x.peso_t for x in parcelas), Decimal(0)),
                           sh4="+".join(sorted({x.sh4 for x in parcelas})),
                           grupo="+".join(sorted({x.grupo for x in parcelas}))))
    return out
