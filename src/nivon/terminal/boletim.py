"""Montador do Boletim Diário (lógica pura, sem rede nem nuvem).

Regras (config/fontes.yaml e decisões de 03/12/2026):
- grade por dia útil + edição especial mensal;
- modo "externo" oculta séries com direito_uso = uso_interno_ia;
- fonte que não coletou OK hoje -> último dado válido com "Atualizado em DD/MM";
- ausência é None (nunca 0); variação sem base comparável é None;
- variação > 0 verde, < 0 vermelho.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from nivon.nucleo import config

_DIAS = ("seg", "ter", "qua", "qui", "sex", "sab", "dom")


def dia_util(d: date, feriados=frozenset()) -> bool:
    return d.weekday() < 5 and d not in feriados


def proximo_dia_util(d: date, feriados=frozenset()) -> date:
    while not dia_util(d, feriados):
        d += timedelta(days=1)
    return d


def data_especial_mensal(ano: int, mes: int, *, data_conab: date | None = None,
                         feriados=frozenset(), dados=None) -> date:
    """Dia 15 (ou próximo dia útil); se o levantamento Conab sair depois, 1º dia útil seguinte."""
    dia = (dados or config.carregar())["boletim"]["especial_mensal"]["dia"]
    base = proximo_dia_util(date(ano, mes, dia), feriados)
    if data_conab and data_conab >= base:
        base = proximo_dia_util(data_conab + timedelta(days=1), feriados)
    return base


def modulos_do_dia(d: date, *, feriados=frozenset(), data_conab: date | None = None, dados=None) -> list[str]:
    dados = dados or config.carregar()
    if not dia_util(d, feriados):
        return []
    sigla = _DIAS[d.weekday()]
    mods = [n for n, m in dados["boletim"]["modulos"].items() if sigla in m["dias"]]
    # "ativo": false pausa a edição especial (e os módulos que saem com ela) sem apagar a configuração
    if dados["boletim"]["especial_mensal"].get("ativo", True) and d == data_especial_mensal(
            d.year, d.month, data_conab=data_conab, feriados=feriados, dados=dados):
        mods.append("especial_mensal")
        mods += [n for n, m in dados["boletim"]["modulos"].items() if "especial_mensal" in m["dias"]]
    return mods


def _num(v):
    if v is None:
        return None
    return v if isinstance(v, Decimal) else Decimal(str(v))


def cor(variacao) -> str | None:
    if variacao is None:
        return None
    return "verde" if variacao > 0 else "vermelho" if variacao < 0 else "neutro"


def _variacao(atual, anterior):
    a, b = _num(atual), _num(anterior)
    if a is None or b is None or b == 0:
        return None
    return ((a - b) / b * 100).quantize(Decimal("0.01"))


def _validas(observacoes, serie, ate: date):
    return [o for o in observacoes if o["serie"] == serie and o["data_referencia"] <= ate
            and o.get("situacao", "VALIDO") == "VALIDO" and o.get("valor") is not None]


def _ultimas(observacoes, serie, ate: date):
    return sorted(_validas(observacoes, serie, ate), key=lambda o: o["data_referencia"], reverse=True)[:2]


def _por_entidade(observacoes, serie, ate: date, n: int = 2) -> list[tuple[object, list[dict]]]:
    """[(entidade, 2 últimas)] só das entidades da publicação corrente (até JANELA_ENTIDADE da mais recente).

    Série com várias entidades (portos, municípios, manchetes, WASDE) vira um item por entidade;
    entidade que parou de ser publicada não reaparece como se fosse atual.
    """
    grupos: dict = {}
    for o in _validas(observacoes, serie, ate):
        grupos.setdefault(o.get("entidade"), []).append(o)
    if not grupos:
        return []
    for lista in grupos.values():
        lista.sort(key=lambda o: o["data_referencia"], reverse=True)
    mais_recente = max(lista[0]["data_referencia"] for lista in grupos.values())
    corte = mais_recente - JANELA_ENTIDADE
    vivos = [(e, _um_por_dia(lista)[:n]) for e, lista in grupos.items() if lista[0]["data_referencia"] >= corte]
    return sorted(vivos, key=lambda par: _chave_entidade(par[0]))


def _limites(observacoes, serie, entidade, ate: date) -> list[tuple[date, Decimal, str | None]]:
    """Limite publicado por dia (mais recente primeiro) da série companheira, mesma entidade."""
    lista = _um_por_dia(sorted((o for o in _validas(observacoes, serie, ate)
                                if str(o.get("entidade")) == str(entidade)),
                               key=lambda o: o["data_referencia"], reverse=True))
    return [(o["data_referencia"], _num(o["valor"]), (o.get("campos") or {}).get("estado_referencia"))
            for o in lista]


def _mes(d: date, n: int) -> date:
    """1º dia do mês `n` meses antes de `d` (n negativo = depois)."""
    m = d.year * 12 + d.month - 1 - n
    return date(m // 12, m % 12 + 1, 1)


def _comparacao_mensal(observacoes, serie, entidade, ref: date | None, anos: int) -> dict | None:
    """Série mensal: mesmo mês do ano anterior, média do mesmo mês nos `anos` anteriores
    (só com 2+ anos presentes), mês anterior e acumulado jan..mês contra o mesmo período do ano
    anterior (só com todos os meses presentes nos dois anos; nunca soma parcial)."""
    if ref is None:
        return None
    por: dict[date, Decimal] = {}
    for o in sorted(_validas(observacoes, serie, ref), key=lambda o: o["data_referencia"], reverse=True):
        if str(o.get("entidade")) == str(entidade):
            por.setdefault(o["data_referencia"], _num(o["valor"]))
    atual = por.get(ref)
    if atual is None:
        return None
    ano_ant = por.get(ref.replace(year=ref.year - 1))
    anteriores = [por[k] for a in range(1, anos + 1) if (k := ref.replace(year=ref.year - a)) in por]
    media = (sum(anteriores) / len(anteriores)).quantize(Decimal("0.001")) if len(anteriores) >= 2 else None
    mes_ant = por.get(_mes(ref, 1))
    meses = [date(ref.year, m, 1) for m in range(1, ref.month + 1)]
    acum = sum(por[m] for m in meses) if all(m in por for m in meses) else None
    meses_ant = [m.replace(year=ref.year - 1) for m in meses]
    acum_ant = sum(por[m] for m in meses_ant) if all(m in por for m in meses_ant) else None
    return {"ano_anterior": ano_ant, "var_ano_anterior": _variacao(atual, ano_ant),
            "media_anos": media, "anos_media": [ref.year - a for a in range(1, anos + 1)
                                                 if ref.replace(year=ref.year - a) in por] if media else [],
            "var_media": _variacao(atual, media),
            "mes_anterior": mes_ant, "var_mes_anterior": _variacao(atual, mes_ant),
            "acumulado": acum, "acumulado_ano_anterior": acum_ant, "var_acumulado": _variacao(acum, acum_ant)}


def _serie_mensal(observacoes, serie, entidade, ref: date | None) -> dict | None:
    """{entidade: {mês: valor}} nos 25 meses até `ref`, da entidade e das irmãs (mesmo prefixo até o
    último '|', ex.: medida reportada × ajustada da ABIOVE), versão mais recente de cada mês. As irmãs
    entram aqui porque a que parou de ser publicada não vira item próprio (JANELA_ENTIDADE)."""
    if ref is None or entidade is None:
        return None
    inicio = date(ref.year - 2, ref.month, 1)
    prefixo = str(entidade).rsplit("|", 1)[0] + "|"
    por: dict[str, dict[date, Decimal]] = {}
    for o in sorted(_validas(observacoes, serie, ref), key=lambda o: o["data_referencia"], reverse=True):
        ent = str(o.get("entidade"))
        if (ent == str(entidade) or ent.startswith(prefixo)) and o["data_referencia"] >= inicio:
            por.setdefault(ent, {}).setdefault(o["data_referencia"], _num(o["valor"]))
    return por


def _um_por_dia(lista: list[dict]) -> list[dict]:
    """Uma observação por data (a primeira da lista já ordenada), para histórico sem duplicata."""
    vistos, out = set(), []
    for o in lista:
        if o["data_referencia"] not in vistos:
            vistos.add(o["data_referencia"])
            out.append(o)
    return out


def _chave_entidade(e):
    if e is None:
        return (0, 0, "")
    s = str(e)
    return (1, int(s), "") if s.isdigit() else (2, 0, s)


JANELA_ENTIDADE = timedelta(days=7)


def _relevantes(observacoes, serie, d: date, ranking: dict, feriados=frozenset()) -> list[tuple[str, list[dict]]]:
    """Notícias mais relevantes desde o dia útil anterior a `d` (inclui fim de semana/feriado no meio).

    Ordem: relevância, depois a mais recente, depois o destaque na página. Abaixo de `minimo` (sem
    tema do negócio, ou só tema periférico sem mercado/logística) não entra; mesma manchete só uma vez; no máximo `max_por_categoria` por editoria.
    Entidade vira a posição ("1".."top"), que é a ordem de exibição.
    """
    corte = d - timedelta(days=1)
    while not dia_util(corte, feriados):
        corte -= timedelta(days=1)
    ultima: dict = {}
    for o in _validas(observacoes, serie, d):
        if o["data_referencia"] >= corte:
            atual = ultima.get(o.get("entidade"))
            if atual is None or o["data_referencia"] > atual["data_referencia"]:
                ultima[o.get("entidade")] = o

    def nota(o):
        c = o.get("campos") or {}
        return (-int(c.get("relevancia") or 0), -o["data_referencia"].toordinal(), int(c.get("posicao_home") or 99))

    top, titulos, por_cat = [], set(), {}
    for o in sorted(ultima.values(), key=nota):
        c = o.get("campos") or {}
        titulo = " ".join(str(c.get("titulo") or "").lower().split())
        cat = c.get("categoria")
        if int(c.get("relevancia") or 0) < ranking.get("minimo", 1) or not titulo or titulo in titulos:
            continue
        if por_cat.get(cat, 0) >= ranking.get("max_por_categoria", 3):
            continue
        titulos.add(titulo)
        por_cat[cat] = por_cat.get(cat, 0) + 1
        top.append(o)
        if len(top) == ranking.get("top", 8):
            break
    return [(str(i), [o]) for i, o in enumerate(top, start=1)]

_DETALHE = ("titulo", "resumo", "link", "veiculo", "categoria", "tags", "posicao", "contrato", "vencimento",
            "rio", "hora_leitura", "nome", "uf", "navios_chegados", "semana_anterior", "mesma_semana_ano_anterior",
            "por_produto", "principais", "produto", "abrangencia", "diaria", "grade",
            "safra", "media_5_anos", "safra_anterior_valor", "dia_parcial", "navios_mes", "base_mes",
            "data_coleta", "urf_nome", "semanas", "semanas_anterior", "campanha", "campanha_anterior",
            "pais", "vendas_semana", "semana_inicio", "area_semeada")


def montar(d: date, observacoes: list[dict], *, fontes_ok_hoje: set[str], modo: str | None = None,
           feriados=frozenset(), data_conab: date | None = None, dados=None,
           modulos: list[str] | None = None) -> list[dict]:
    """Itens exibíveis da edição `d`, um por (série, entidade). `modulos` (teste) ignora a grade do dia.

    observacoes: {serie, data_referencia, valor, situacao?, entidade?, campos?}.
    """
    dados = dados or config.carregar()
    modo = modo or config.modo_distribuicao(dados)
    todas = config.series(dados)
    etiqueta = dados["boletim"]["etiqueta_contingencia"]
    itens = []
    if modulos is None:
        modulos = modulos_do_dia(d, feriados=feriados, data_conab=data_conab, dados=dados)
    for modulo in modulos:
        bloco = (dados["boletim"]["especial_mensal"] if modulo == "especial_mensal"
                 else dados["boletim"]["modulos"][modulo])
        for serie in config.expandir(bloco["itens"], dados):
            meta = todas[serie]
            if not config.exibivel(serie, modo, dados):
                continue
            hist = bloco.get("historico_dias")
            grupos = (_relevantes(observacoes, serie, d, meta["ranking"], feriados) if meta.get("ranking")
                      else _por_entidade(observacoes, serie, d, max(2, hist or 0)))
            if meta.get("entidades"):  # recorte do boletim (ex.: só Paranaguá e Santos; só soja/milho/algodão)
                grupos = [g for g in grupos if any(str(g[0]).startswith(p) for p in meta["entidades"])]
            primaria_fresca = meta["fonte"] in fontes_ok_hoje
            exibida, meta_exibida, reserva = serie, meta, False
            fb = meta.get("fallback")
            if fb and (not primaria_fresca or not grupos) and config.exibivel(fb, modo, dados):
                # Reserva identificada: só quando a primária não coletou no intervalo e a reserva
                # tem publicação mais recente (vale para série de 1 ou de várias entidades).
                grupos_fb = _por_entidade(observacoes, fb, d)
                ref_p = max((u[0]["data_referencia"] for _, u in grupos), default=None)
                ref_fb = max((u[0]["data_referencia"] for _, u in grupos_fb), default=None)
                if ref_fb and (ref_p is None or ref_fb > ref_p):
                    grupos, exibida, meta_exibida, reserva = grupos_fb, fb, todas[fb], True
            grupos = grupos or [(None, [])]
            for entidade, ult in grupos:
                atual = ult[0] if ult else None
                contingencia = atual is not None and (reserva or not primaria_fresca)
                variacao = _variacao(atual["valor"], ult[1]["valor"]) if len(ult) == 2 else None
                ref = atual["data_referencia"] if atual else None
                rotulo_etq = (f"Reserva: {meta_exibida['rotulo']} de {ref.day:02d}/{ref.month:02d}" if reserva
                              else etiqueta.format(dd=f"{ref.day:02d}", mm=f"{ref.month:02d}") if contingencia
                              else None)
                campos = (atual or {}).get("campos") or {}
                itens.append({
                    "data_edicao": d, "modulo": modulo, "item": serie, "rotulo": meta["rotulo"],
                    "entidade": entidade, "varias_entidades": len(grupos) > 1,
                    "valor": _num(atual["valor"]) if atual else None, "unidade": meta["unidade"],
                    "variacao_pct": variacao, "cor": cor(variacao),
                    "valor_anterior": _num(ult[1]["valor"]) if len(ult) == 2 else None,
                    "ref_anterior": ult[1]["data_referencia"] if len(ult) == 2 else None,
                    "data_referencia": ref,
                    "natureza": (atual or {}).get("natureza"),
                    "contingencia": contingencia,
                    "etiqueta": rotulo_etq,
                    "serie_exibida": exibida, "reserva": reserva,
                    "fonte": meta_exibida["fonte"], "direito_uso": meta_exibida["direito_uso"],
                    "detalhe": {k: campos[k] for k in _DETALHE if k in campos},
                    # série diária com histórico (rios): últimos dias, do mais recente ao mais antigo
                    "historico": ([(o["data_referencia"], _num(o["valor"])) for o in ult] if hist else None),
                    # limite oficial da estação (ANA Sala de Situação) por dia: [(dia, limite, referência)]
                    "limites": (_limites(observacoes, meta["limite"], entidade, d)
                                if hist and meta.get("limite") else None),
                    # série mensal (Secex, ANEC): ano anterior, média de anos, mês anterior, acumulado
                    "comparacao": (_comparacao_mensal(observacoes, exibida, entidade, ref, meta["comparar_anos"])
                                   if meta.get("comparar_anos") else None),
                    # série mensal completa (ABIOVE): {entidade: {mês: valor}} da entidade e das irmãs
                    "mensal": (_serie_mensal(observacoes, exibida, entidade, ref) if meta.get("serie_mensal")
                               else None),
                })
    return itens


def texto(itens: list[dict]) -> str:
    """Renderização simples em texto (canal de entrega definido depois)."""
    linhas, modulo = [], None
    for i in itens:
        if i["modulo"] != modulo:
            modulo = i["modulo"]
            linhas.append(f"\n== {modulo.replace('_', ' ').upper()} ==")
        valor = "sem dado" if i["valor"] is None else f"{i['valor']} {i['unidade'] or ''}".strip()
        var = "" if i["variacao_pct"] is None else f" ({'+' if i['variacao_pct'] > 0 else ''}{i['variacao_pct']}% {i['cor']})"
        tag = f" [{i['etiqueta']}]" if i["etiqueta"] else ""
        ent = f" — {i['entidade']}" if i.get("varias_entidades") else ""
        titulo = (i.get("detalhe") or {}).get("titulo")
        if titulo:
            linhas.append(f"- {titulo} ({(i.get('detalhe') or {}).get('veiculo', '')}){tag}")
            continue
        linhas.append(f"- {i['rotulo']}{ent}: {valor}{var}{tag}")
    return "\n".join(linhas).strip() + "\n"
