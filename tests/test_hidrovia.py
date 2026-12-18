"""Módulo de inteligência hidroviária. Eventos, inscrições e pesos INVENTADOS no teste, nunca dado real."""
import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from nivon.hidrovia import comboios, estimativas, eventos, hidrologia, rotas, vinculos
from nivon.hidrovia.eventos import ErroEvento

_SEQ = iter(range(1, 10**6))


def carga(*, tup, org, dst, sentido, merc="1005", cap="12345", peso="2000",
          chegada="01/03/2025 10:00:00", atracacao="01/03/2025 12:00:00", inicio="01/03/2025 13:00:00",
          termino="01/03/2025 20:00:00", desatracacao="01/03/2025 22:00:00", ida=None):
    return {"IDAtracacao": str(ida if ida is not None else next(_SEQ)), "CDTUP": tup, "Sentido": sentido,
            "CDMercadoria": merc, "Origem": org, "Destino": dst, "Nº da Capitania": cap,
            "VLPesoCargaBruta": peso, "Data Chegada": chegada, "Data Atracação": atracacao,
            "Data Início Operação": inicio, "Data Término Operação": termino,
            "Data Desatracação": desatracacao}


def emb(tup="BRPA038", dst="BRPA018", org=None, **kw):
    return carga(tup=tup, org=org or tup, dst=dst, sentido="Embarcados", **kw)


def des(tup="BRPA018", org="BRPA038", **kw):
    return carga(tup=tup, org=org, dst=tup, sentido="Desembarcados", **kw)


def ler(*linhas):
    evs, _ = eventos.ler_eventos(linhas)
    return evs


def utc(*a):
    return datetime(*a, tzinfo=UTC)


class TestRotas(unittest.TestCase):
    def test_oito_rotas_com_sentido(self):
        self.assertEqual(len(rotas.ROTAS), 8)
        self.assertEqual(rotas.sentido_rio(rotas.PORTO_VELHO, rotas.BARCARENA), "DESCIDA")
        self.assertEqual(rotas.sentido_rio(rotas.BARCARENA, rotas.PORTO_VELHO), "SUBIDA")
        with self.assertRaises(KeyError):
            rotas.sentido_rio(rotas.SANTAREM, rotas.BARCARENA)

    def test_todas_as_rotas_tem_piso_regua_e_usina(self):
        for r in rotas.ROTAS:
            self.assertIn(r, rotas.PISO_HORAS)
            self.assertIn(r, rotas.REGUA_DA_ROTA)
            self.assertIn(r, rotas.USINA_ONS_DA_ROTA)


class TestEventos(unittest.TestCase):
    def test_capitania_restaura_zeros_e_rejeita_invalida(self):
        self.assertEqual(eventos.capitania("12345"), "0000012345")
        self.assertEqual(eventos.capitania("12345.0"), "0000012345")
        self.assertIsNone(eventos.capitania(""))
        self.assertIsNone(eventos.capitania("0"))
        self.assertIsNone(eventos.capitania("12345678901"))

    def test_hora_local_vira_utc_pelo_fuso_do_terminal(self):
        self.assertEqual(eventos.data_local("01/03/2025 10:00:00", rotas.BARCARENA), utc(2025, 3, 1, 13))
        self.assertEqual(eventos.data_local("01/03/2025 10:00:00", rotas.PORTO_VELHO), utc(2025, 3, 1, 14))
        self.assertIsNone(eventos.data_local("", rotas.BARCARENA))
        with self.assertRaises(ErroEvento):
            eventos.data_local("31/31/2025", rotas.BARCARENA)

    def test_filtra_mercadoria_rota_e_lado(self):
        evs, diag = eventos.ler_eventos([
            emb(),                                      # vale
            emb(merc="2601"),                           # minério: fora
            emb(tup="BRPA038", dst="BRSP001"),          # destino fora do escopo
            carga(tup="BRPA018", org="BRPA038", dst="BRPA018", sentido="Embarcados"),  # lado trocado
            emb(peso="0"),                              # sem peso
        ])
        self.assertEqual(len(evs), 1)
        self.assertEqual((diag["mercadoria_fora"], diag["fora_de_rota"], diag["lado_trocado"], diag["sem_peso"]),
                         (1, 1, 1, 1))
        self.assertEqual(diag["terminal_nao_catalogado"], {"BRSP001": 1})
        e = evs[0]
        self.assertEqual((e.operacao, e.grupo, e.rota, e.sentido_rio, e.estado_na_saida),
                         ("EMBARQUE", "MILHO", (rotas.ITAITUBA, rotas.BARCARENA), "DESCIDA", "CARREGADA"))

    def test_fertilizante_na_subida(self):
        e = ler(emb(tup="BRPA018", dst="BRPA038", merc="3105"))[0]
        self.assertEqual((e.grupo, e.sentido_rio), ("FERTILIZANTES", "SUBIDA"))

    def test_cargas_da_mesma_atracacao_e_sh4_somam(self):
        evs = ler(emb(ida=7, peso="1000"), emb(ida=7, peso="500"))
        self.assertEqual(len(evs), 1)
        self.assertEqual(evs[0].peso_t, Decimal("1500"))

    def test_por_atracacao_junta_parcelas_de_sh4(self):
        evs = ler(emb(ida=11, merc="1005", peso="1000"), emb(ida=11, merc="1201", peso="500"),
                  emb(ida=12, merc="3102", peso="300"), emb(ida=12, merc="3105", peso="200"), emb(ida=13))
        self.assertEqual(len(evs), 5)
        por = {e.id: e for e in eventos.por_atracacao(evs)}
        self.assertEqual(len(por), 3)
        self.assertEqual((por["11"].peso_t, por["11"].grupo), (Decimal("1500"), "MILHO+SOJA"))
        g = sorted((e.id, e.grupo, e.peso_t) for e in eventos.por_atracacao(evs, por_grupo=True))
        self.assertEqual(g, [("11", "MILHO", Decimal("1000")), ("11", "SOJA", Decimal("500")),
                             ("12", "FERTILIZANTES", Decimal("500")), ("13", "MILHO", Decimal("2000"))])

    def test_por_atracacao_nao_junta_destinos_diferentes(self):
        evs = ler(emb(ida=21, dst="BRPA018", merc="3102", peso="1000"),
                  emb(ida=21, dst="BRSTM", merc="3105", peso="500"))
        por = sorted((e.rota, e.peso_t) for e in eventos.por_atracacao(evs))
        self.assertEqual(por, [((rotas.ITAITUBA, rotas.BARCARENA), Decimal("1000")),
                               ((rotas.ITAITUBA, rotas.SANTAREM), Decimal("500"))])
        self.assertEqual(len(eventos.por_atracacao(evs, por_rota=False)), 1)  # uma barcaça no terminal
        from nivon.hidrovia import relatorio
        res, _, _ = relatorio.analisar(evs, {})
        vol = {x["rota"]: x["toneladas"] for x in res["volume_declarado_por_lado"]}
        self.assertEqual(sorted(vol.values()), [500.0, 1000.0])

    def test_mesma_atracacao_com_rota_diferente_falha(self):
        with self.assertRaises(ErroEvento):
            ler(emb(ida=8), emb(ida=8, dst="BRSTM"))

    def test_duracoes_e_incoerencias(self):
        e = ler(emb())[0]
        d = e.duracoes_h()
        self.assertEqual((d["espera_atracacao"], d["operacao"], d["estadia"]), (2.0, 7.0, 12.0))
        ruim = ler(emb(atracacao="28/02/2025 12:00:00", inicio="01/03/2025 13:00:00",
                       termino="01/03/2025 13:00:00"))[0].duracoes_h()
        self.assertIsNone(ruim["espera_atracacao"])  # atracou antes de chegar
        self.assertIsNone(ruim["operacao"])          # 0 h = sem operação registrada


class TestVinculos(unittest.TestCase):
    def _par(self, **kw_des):
        base = dict(chegada="06/03/2025 10:00:00", atracacao="06/03/2025 20:00:00",
                    inicio="06/03/2025 21:00:00", termino="07/03/2025 05:00:00", desatracacao="07/03/2025 06:00:00")
        base.update(kw_des)
        return [emb(), des(**base)]

    def test_vinculo_candidato_inferido(self):
        vs, diag = vinculos.vincular(ler(*self._par()))
        self.assertEqual(len(vs), 1)
        v = vs[0]
        self.assertEqual((v.status, v.natureza, v.horas), (vinculos.STATUS_OK, "INFERIDO", 108.0))
        self.assertEqual(diag["checagem_chegada_intermediaria"], "so_eventos_das_rotas")

    def test_peso_fora_da_tolerancia_nao_vincula(self):
        self.assertEqual(vinculos.vincular(ler(*self._par(peso="2030")))[0], [])
        self.assertEqual(len(vinculos.vincular(ler(*self._par(peso="1990")))[0]), 1)

    def test_origem_municipal_britb_aceita_so_contra_terminal_de_itaituba(self):
        self.assertEqual(len(vinculos.vincular(ler(*self._par(org="BRITB")))[0]), 1)
        self.assertEqual(vinculos.vincular(ler(*self._par(org="BRPA045")))[0], [])

    def test_tempo_curto_fica_marcado(self):
        vs, diag = vinculos.vincular(ler(*self._par(chegada="02/03/2025 10:00:00")))
        self.assertEqual(vs[0].status, vinculos.STATUS_CURTO)
        self.assertEqual(diag["inconsistentes_tempo_curto"], 1)

    def test_fora_da_janela_nao_vincula(self):
        self.assertEqual(vinculos.vincular(ler(*self._par(chegada="05/04/2025 10:00:00")))[0], [])

    def test_ambiguo_e_descartado_nao_escolhido(self):
        linhas = self._par() + [des(chegada="08/03/2025 10:00:00", atracacao="08/03/2025 12:00:00",
                                    inicio="08/03/2025 13:00:00", termino="08/03/2025 20:00:00",
                                    desatracacao="08/03/2025 22:00:00")]
        vs, diag = vinculos.vincular(ler(*linhas))
        self.assertEqual(vs, [])
        self.assertEqual(diag["ambiguos_descartados"], 2)

    def test_chegada_intermediaria_em_outro_terminal_descarta(self):
        evs = ler(*self._par())
        e = next(x for x in evs if x.operacao == "EMBARQUE")
        outras = {e.capitania: [("999", utc(2025, 3, 4))]}
        vs, diag = vinculos.vincular(evs, outras)
        self.assertEqual(vs, [])
        self.assertEqual((diag["chegada_intermediaria_descartados"], diag["checagem_chegada_intermediaria"]),
                         (1, "atracacoes_completas"))

    def test_fuso_porto_velho_barcarena_em_utc(self):
        linhas = [emb(tup="BRRO002", dst="BRPA018", desatracacao="01/03/2025 22:00:00"),
                  des(tup="BRPA018", org="BRRO002", chegada="06/03/2025 22:00:00", atracacao="06/03/2025 23:00:00",
                      inicio="07/03/2025 00:00:00", termino="07/03/2025 08:00:00", desatracacao="07/03/2025 09:00:00")]
        v = vinculos.vincular(ler(*linhas))[0][0]
        self.assertEqual(v.horas, 119.0)  # 120 h no relógio local, 119 h de fato (UTC-4 -> UTC-3)

    def test_sem_capitania_nao_vincula(self):
        linhas = [emb(cap=""), des(cap="", chegada="06/03/2025 10:00:00", atracacao="06/03/2025 20:00:00",
                                   inicio="06/03/2025 21:00:00", termino="07/03/2025 05:00:00",
                                   desatracacao="07/03/2025 06:00:00")]
        self.assertEqual(vinculos.vincular(ler(*linhas))[0], [])


def _comboio(n_barcacas, terminal="BRPA018", chegada="10/03/2025 10:00:00", saidas_h=None, cap0=100):
    linhas = []
    saidas_h = saidas_h or [0] * n_barcacas
    for i in range(n_barcacas):
        cap = str(cap0 + i)
        s = datetime(2025, 3, 1, 8) + timedelta(hours=saidas_h[i])
        linhas.append(emb(dst=terminal, cap=cap, desatracacao=s.strftime("%d/%m/%Y %H:%M:%S"),
                          chegada="28/02/2025 10:00:00", atracacao="28/02/2025 11:00:00",
                          inicio="28/02/2025 12:00:00", termino="28/02/2025 20:00:00"))
        linhas.append(des(tup=terminal, cap=cap, chegada=chegada, atracacao="11/03/2025 10:00:00",
                          inicio="11/03/2025 11:00:00", termino="11/03/2025 18:00:00",
                          desatracacao="11/03/2025 19:00:00"))
    return linhas


class TestComboios(unittest.TestCase):
    def test_pratica_de_declaracao(self):
        evs = ler(*_comboio(25))
        p = comboios.praticas_declaracao(evs)
        self.assertEqual(p[("BRPA018", "DESEMBARQUE")]["pratica"], comboios.POR_COMBOIO)
        self.assertEqual(p[("BRPA018", "DESEMBARQUE")]["maior_grupo"], 25)
        poucos = comboios.praticas_declaracao(ler(*_comboio(3, cap0=500)))
        self.assertEqual(poucos[("BRPA018", "DESEMBARQUE")]["pratica"], comboios.POUCOS_DADOS)

    def test_pratica_conta_atracacoes_nao_parcelas_de_sh4(self):
        # 20 atracações com chegadas distintas, cada uma com dois SH4: nenhuma chegada é compartilhada
        linhas = []
        for i in range(20):
            cheg = (datetime(2025, 3, 1, 8) + timedelta(hours=6 * i)).strftime("%d/%m/%Y %H:%M:%S")
            for merc in ("1005", "1201"):
                linhas.append(des(ida=9000 + i, cap=str(300 + i), merc=merc, chegada=cheg))
        evs = ler(*linhas)
        self.assertEqual(len(evs), 40)
        p = comboios.praticas_declaracao(evs)[("BRPA018", "DESEMBARQUE")]
        self.assertEqual((p["eventos"], p["fracao_chegada_compartilhada"], p["pratica"]),
                         (20, 0.0, comboios.POR_BARCACA))

    def test_formacao_e_navegacao(self):
        evs = ler(*_comboio(21, saidas_h=[0] * 20 + [24]))
        vs, _ = vinculos.vincular(evs)
        cs = comboios.reconstruir(vs, comboios.praticas_declaracao(evs))
        self.assertEqual(len(cs), 1)
        c = cs[0]
        self.assertEqual((c.barcacas, c.formacao_h, c.natureza), (21, 24.0, "INFERIDO"))
        # chegada 10/03 10:00 local; última saída 02/03 08:00 local -> 194 h (limite superior da navegação)
        self.assertEqual(c.navegacao_max_h, 194.0)
        self.assertEqual(c.toneladas, Decimal(21 * 2000))

    def test_terminal_que_declara_por_barcaca_nao_forma_comboio(self):
        evs = ler(*_comboio(21))
        vs, _ = vinculos.vincular(evs)
        praticas = {("BRPA018", "DESEMBARQUE"): {"pratica": comboios.POR_BARCACA}}
        self.assertEqual(comboios.reconstruir(vs, praticas), [])

    def test_minimo_conta_barcacas_distintas_nao_vinculos(self):
        # duas barcaças, cada uma com três vínculos (três SH4): seis vínculos, duas barcaças, abaixo do mínimo 3
        evs = ler(*_comboio(25))
        vs, _ = vinculos.vincular(evs)
        praticas = comboios.praticas_declaracao(evs)
        duas = [v for v in vs if v.capitania in {vs[0].capitania, vs[1].capitania}]
        repetidos = duas * 3
        self.assertEqual(len(repetidos), 6)
        self.assertEqual(comboios.reconstruir(repetidos, praticas), [])
        (c,) = comboios.reconstruir(repetidos, praticas, minimo=2)
        self.assertEqual(c.barcacas, 2)


def _serie(anos, valor_ano_alvo, dia=date(2025, 3, 15)):
    s = {}
    for k, ano in enumerate(range(dia.year - anos, dia.year)):
        for off in range(-15, 16):
            s[date(ano, dia.month, dia.day) + timedelta(days=off)] = Decimal(500 + 10 * k)
    s[dia] = Decimal(valor_ano_alvo)
    return s


class TestHidrologia(unittest.TestCase):
    def test_fase_so_com_anos_anteriores(self):
        dia = date(2025, 3, 15)
        s = _serie(6, 400, dia)
        s[date(2025, 3, 10)] = Decimal(10)  # mesmo ano: não pode entrar na referência
        f = hidrologia.fase(s, dia)
        self.assertEqual((f["fase"], f["percentil"], f["anos_referencia"], f["natureza"]),
                         ("MUITO_BAIXA", 0.0, 6, "ESTIMADO"))
        self.assertEqual(hidrologia.fase(_serie(6, 900, dia), dia)["fase"], "MUITO_ALTA")

    def test_poucos_anos_sem_referencia(self):
        dia = date(2025, 3, 15)
        self.assertEqual(hidrologia.fase(_serie(4, 400, dia), dia)["fase"], "SEM_REFERENCIA")
        self.assertEqual(hidrologia.fase({}, dia)["fase"], "SEM_REFERENCIA")

    def test_tendencia(self):
        d = date(2025, 3, 15)
        s = {d - timedelta(days=7): Decimal(500), d: Decimal(520)}
        self.assertEqual(hidrologia.tendencia(s, d), "SUBINDO")
        s[d] = Decimal(495)
        self.assertEqual(hidrologia.tendencia(s, d), "ESTAVEL")
        self.assertIsNone(hidrologia.tendencia({}, d))

    def test_cota_repetida_com_valor_diferente_falha(self):
        self.assertEqual(hidrologia.ler_cotas([("1", "2025-01-01", "5"), ("1", "2025-01-01", "5")]),
                         {"1": {date(2025, 1, 1): Decimal(5)}})
        with self.assertRaises(ValueError):
            hidrologia.ler_cotas([("1", "2025-01-01", "5"), ("1", "2025-01-01", "6")])


class TestEstimativas(unittest.TestCase):
    def test_resumo_com_limiares_de_amostra(self):
        self.assertEqual(estimativas.resumo([1, 2, 3, 4])["situacao"], "NAO_ESTIMAVEL")
        r = estimativas.resumo(list(range(1, 11)))
        self.assertEqual((r["situacao"], r["p50"], r["natureza"]), ("AMOSTRA_PEQUENA", 5.5, "ESTIMADO"))
        self.assertEqual(estimativas.resumo(list(range(40)))["situacao"], "OK")
        self.assertEqual(estimativas.resumo([None] * 9 + [1])["situacao"], "NAO_ESTIMAVEL")

    def test_percentil_linear(self):
        self.assertEqual(estimativas.percentil([0, 10], 0.25), 2.5)
        with self.assertRaises(ValueError):
            estimativas.percentil([], 0.5)

    def _viagens(self, n, inicio, horas, cap0):
        linhas = []
        for i in range(n):
            s = inicio + timedelta(days=i)
            c = s + timedelta(hours=horas)
            linhas.append(emb(cap=str(cap0 + i), desatracacao=s.strftime("%d/%m/%Y %H:%M:%S"),
                              chegada=(s - timedelta(hours=10)).strftime("%d/%m/%Y %H:%M:%S"),
                              atracacao=(s - timedelta(hours=9)).strftime("%d/%m/%Y %H:%M:%S"),
                              inicio=(s - timedelta(hours=8)).strftime("%d/%m/%Y %H:%M:%S"),
                              termino=(s - timedelta(hours=1)).strftime("%d/%m/%Y %H:%M:%S")))
            linhas.append(des(cap=str(cap0 + i), chegada=c.strftime("%d/%m/%Y %H:%M:%S"),
                              atracacao=(c + timedelta(hours=40)).strftime("%d/%m/%Y %H:%M:%S"),
                              inicio=(c + timedelta(hours=41)).strftime("%d/%m/%Y %H:%M:%S"),
                              termino=(c + timedelta(hours=50)).strftime("%d/%m/%Y %H:%M:%S"),
                              desatracacao=(c + timedelta(hours=51)).strftime("%d/%m/%Y %H:%M:%S")))
        return linhas

    def test_backtest_sem_vazamento_e_com_recuo(self):
        linhas = self._viagens(10, datetime(2025, 1, 1), 200, 1000) + self._viagens(6, datetime(2025, 7, 2), 200, 2000)
        vs, _ = vinculos.vincular(ler(*linhas))
        corte = utc(2025, 7, 1)
        r = estimativas.backtest_chegadas(vs, corte)
        self.assertEqual((r["n_treino"], r["n_teste"]), (10, 6))
        linha = r["sem_rio"]["Miritituba (Itaituba) -> Barcarena | MILHO"]
        self.assertEqual((linha["n_teste"], linha["erro_abs_mediano_h"], linha["cobertura_p10_p90"]), (6, 0.0, 1.0))
        # classificador que põe o teste numa faixa sem treino: recua para TODAS, não fica sem base
        cls = {"fixo": lambda rota, t: "A" if t < corte else "B"}
        self.assertEqual(estimativas.backtest_chegadas(vs, corte, cls)["fixo"][
            "Miritituba (Itaituba) -> Barcarena | MILHO"]["sem_base"], 0)
        self.assertTrue(all(m["natureza"] == "ESTIMADO" for nome in ("sem_rio", "fixo")
                            for m in estimativas.backtest_chegadas(vs, corte, cls)[nome].values()))

    def test_base_conta_viagem_uma_vez_mesmo_com_varios_sh4(self):
        linhas = []
        for k in range(2):  # duas viagens de subida, cada uma com três fertilizantes
            saida = (datetime(2025, 3, 1, 8) + timedelta(days=10 * k)).strftime("%d/%m/%Y %H:%M:%S")
            cheg = (datetime(2025, 3, 6, 8) + timedelta(days=10 * k)).strftime("%d/%m/%Y %H:%M:%S")
            atr = (datetime(2025, 3, 6, 9) + timedelta(days=10 * k)).strftime("%d/%m/%Y %H:%M:%S")
            fim = (datetime(2025, 3, 6, 20) + timedelta(days=10 * k)).strftime("%d/%m/%Y %H:%M:%S")
            for merc in ("3102", "3104", "3105"):
                linhas.append(emb(tup="BRPA018", dst="BRPA038", ida=8000 + k, cap=str(900 + k), merc=merc,
                                  peso="700", desatracacao=saida))
                linhas.append(des(tup="BRPA038", org="BRPA018", ida=8100 + k, cap=str(900 + k), merc=merc,
                                  peso="700", chegada=cheg, atracacao=atr, inicio=atr, termino=fim,
                                  desatracacao=fim))
        vs, _ = vinculos.vincular(ler(*linhas))
        self.assertEqual(len(vs), 6)
        self.assertEqual(len(vinculos.por_viagem(vs)), 2)
        base = estimativas.linhas_base_viagem(vs)
        rota = (rotas.BARCARENA, rotas.ITAITUBA)
        self.assertEqual(base[(rota, "FERTILIZANTES", "TODAS")]["n"], 2)
        self.assertEqual(base[(rota, "TODOS", "TODAS")]["n"], 2)
        self.assertEqual(base[(rota, "TODOS", "TODAS")]["situacao"], "NAO_ESTIMAVEL")

    def test_chegada_estimada_sem_base(self):
        e = ler(emb())[0]
        self.assertEqual(estimativas.chegada_estimada(e, {})["situacao"], "NAO_ESTIMAVEL")

    def test_lineup_e_realizado_reconstruido(self):
        evs = ler(des(chegada="06/03/2025 10:00:00", atracacao="07/03/2025 10:00:00",
                      inicio="07/03/2025 11:00:00", termino="07/03/2025 18:00:00", desatracacao="07/03/2025 19:00:00"))
        self.assertEqual(estimativas.lineup(evs, utc(2025, 3, 6, 20))["BRPA018"]["fila"], 1)
        r = estimativas.lineup(evs, utc(2025, 3, 7, 15))["BRPA018"]
        self.assertEqual((r["fila"], r["atracadas"], r["natureza"]), (0, 1, "INFORMADO"))
        self.assertEqual(estimativas.lineup(evs, utc(2025, 3, 8)), {})

    def test_lineup_conta_barcaca_uma_vez_e_soma_parcelas(self):
        kw = dict(ida=777, chegada="06/03/2025 10:00:00", atracacao="07/03/2025 10:00:00",
                  inicio="07/03/2025 11:00:00", termino="07/03/2025 18:00:00", desatracacao="07/03/2025 19:00:00")
        evs = ler(des(merc="1005", peso="1000", **kw), des(merc="1201", peso="500", **kw))
        self.assertEqual(len(evs), 2)
        r = estimativas.lineup(evs, utc(2025, 3, 6, 20))["BRPA018"]
        self.assertEqual((r["fila"], r["fila_t"]), (1, Decimal("1500")))

    def test_ciclo_retorno_vazio_e_com_carga(self):
        linhas = [des(cap="77", chegada="06/03/2025 10:00:00", atracacao="06/03/2025 11:00:00",
                      inicio="06/03/2025 12:00:00", termino="06/03/2025 20:00:00", desatracacao="06/03/2025 22:00:00"),
                  emb(cap="77", chegada="16/03/2025 10:00:00", atracacao="16/03/2025 11:00:00",
                      inicio="16/03/2025 12:00:00", termino="16/03/2025 20:00:00", desatracacao="16/03/2025 22:00:00"),
                  des(cap="88", chegada="06/03/2025 10:00:00", atracacao="06/03/2025 11:00:00",
                      inicio="06/03/2025 12:00:00", termino="06/03/2025 20:00:00", desatracacao="06/03/2025 22:00:00"),
                  emb(tup="BRPA018", dst="BRPA038", cap="88", merc="3105", chegada="07/03/2025 10:00:00",
                      atracacao="07/03/2025 11:00:00", inicio="07/03/2025 12:00:00", termino="07/03/2025 20:00:00",
                      desatracacao="07/03/2025 22:00:00")]
        cs = {c["capitania"]: c for c in estimativas.ciclos(ler(*linhas))}
        self.assertEqual((cs["0000000077"]["tipo"], cs["0000000077"]["horas"]), ("RETORNO_VAZIO", 228.0))
        self.assertEqual((cs["0000000088"]["tipo"], cs["0000000088"]["grupo_volta"]),
                         ("RETORNO_COM_CARGA", "FERTILIZANTES"))

    def test_ciclo_volta_com_fertilizante_desembarcado_na_origem_nao_e_vazio(self):
        # descarga em Barcarena; a próxima atracação em Itaituba desembarca fertilizante e embarca grão
        kw = dict(ida=555, cap="66", chegada="16/03/2025 10:00:00", atracacao="16/03/2025 11:00:00",
                  inicio="16/03/2025 12:00:00", termino="16/03/2025 20:00:00", desatracacao="16/03/2025 22:00:00")
        linhas = [des(cap="66", chegada="06/03/2025 10:00:00", atracacao="06/03/2025 11:00:00",
                      inicio="06/03/2025 12:00:00", termino="06/03/2025 20:00:00", desatracacao="06/03/2025 22:00:00"),
                  des(tup="BRPA038", org="BRPA018", merc="3105", **kw), emb(**kw)]
        cs = [c for c in estimativas.ciclos(ler(*linhas)) if c["rota"][0] == rotas.ITAITUBA]
        self.assertEqual([(c["tipo"], c["grupo_volta"]) for c in cs], [("RETORNO_COM_CARGA", "FERTILIZANTES")])

    def test_ciclo_usa_proxima_atracacao_fisica_nao_outra_parcela(self):
        kw = dict(ida=888, cap="99", chegada="06/03/2025 10:00:00", atracacao="06/03/2025 11:00:00",
                  inicio="06/03/2025 12:00:00", termino="06/03/2025 20:00:00", desatracacao="06/03/2025 22:00:00")
        milho_itaituba = des(merc="1005", **kw)
        soja_porto_velho = des(org="BRRO002", merc="1201", **kw)
        volta = emb(cap="99", chegada="16/03/2025 10:00:00", atracacao="16/03/2025 11:00:00",
                    inicio="16/03/2025 12:00:00", termino="16/03/2025 20:00:00", desatracacao="16/03/2025 22:00:00")
        for ordem in ([milho_itaituba, soja_porto_velho], [soja_porto_velho, milho_itaituba]):
            cs = {c["rota"][0]: c["tipo"] for c in estimativas.ciclos(ler(*ordem, volta))}
            self.assertEqual(cs, {rotas.ITAITUBA: "RETORNO_VAZIO", rotas.PORTO_VELHO: "OUTRO"})

    def test_disponibilidade_so_com_o_passado_e_taxa_de_volta(self):
        def descarga(cap, dia):
            c = datetime(2025, 1, 1) + timedelta(days=dia)
            f = "%d/%m/%Y %H:%M:%S"
            return des(cap=str(cap), chegada=c.strftime(f), atracacao=(c + timedelta(hours=1)).strftime(f),
                       inicio=(c + timedelta(hours=2)).strftime(f), termino=(c + timedelta(hours=9)).strftime(f),
                       desatracacao=(c + timedelta(hours=10)).strftime(f))

        def volta(cap, dia):
            c = datetime(2025, 1, 1) + timedelta(days=dia)
            f = "%d/%m/%Y %H:%M:%S"
            return emb(cap=str(cap), chegada=c.strftime(f), atracacao=(c + timedelta(hours=1)).strftime(f),
                       inicio=(c + timedelta(hours=2)).strftime(f), termino=(c + timedelta(hours=9)).strftime(f),
                       desatracacao=(c + timedelta(hours=10)).strftime(f))
        linhas = []
        for i in range(10):  # 10 descargas antigas, metade volta vazia 5 dias depois
            linhas.append(descarga(3000 + i, 10 + i))
            if i % 2 == 0:
                linhas.append(volta(3000 + i, 15 + i))
        for i in range(4):  # descargas recentes: volta prevista dentro do horizonte
            linhas.append(descarga(4000 + i, 95 + i))
        evs = ler(*linhas)
        r = estimativas.disponibilidade(estimativas.ciclos(evs), evs, utc(2025, 4, 10))
        v = r["por_volta"]["Barcarena -> Miritituba (Itaituba)"]
        self.assertEqual((v["descargas_com_volta_no_horizonte"], v["taxa_volta_vazia"], v["barcacas_esperadas"]),
                         (4, 0.5, 2))
        self.assertEqual(r["natureza"], "ESTIMADO")
        # as mesmas descargas recentes com uma segunda parcela de SH4: continuam 4 barcaças, não 8
        extras = [dict(ln, CDMercadoria="1201") for ln in linhas[-4:]]
        evs2 = ler(*linhas, *extras)
        self.assertEqual(len(evs2), len(evs) + 4)
        v2 = estimativas.disponibilidade(estimativas.ciclos(evs2), evs2, utc(2025, 4, 10))["por_volta"][
            "Barcarena -> Miritituba (Itaituba)"]
        self.assertEqual((v2["descargas_com_volta_no_horizonte"], v2["barcacas_esperadas"]), (4, 2))

    def test_taxa_de_volta_vazia_nao_passa_de_uma_rota_para_outra(self):
        f = "%d/%m/%Y %H:%M:%S"

        def horas(c):
            return dict(chegada=c.strftime(f), atracacao=(c + timedelta(hours=1)).strftime(f),
                        inicio=(c + timedelta(hours=2)).strftime(f), termino=(c + timedelta(hours=9)).strftime(f),
                        desatracacao=(c + timedelta(hours=10)).strftime(f))
        linhas = []
        for i in range(5):  # descargas em Barcarena com milho de Itaituba e soja de Porto Velho; volta a Itaituba
            c = datetime(2025, 1, 10) + timedelta(days=i)
            kw = dict(ida=9000 + i, cap=str(5000 + i), **horas(c))
            linhas += [des(merc="1005", **kw), des(org="BRRO002", merc="1201", **kw),
                       emb(cap=str(5000 + i), **horas(c + timedelta(days=5)))]
        evs = ler(*linhas)
        cs = estimativas.ciclos(evs)
        self.assertEqual(sorted(c["tipo"] for c in cs), ["OUTRO"] * 5 + ["RETORNO_VAZIO"] * 5)
        # base de tempo de volta vazia para Porto Velho, de outra barcaça
        cs.append({"capitania": "x", "id_descarga": "y", "rota": (rotas.PORTO_VELHO, rotas.BARCARENA),
                   "grupo_ida": "SOJA", "tipo": "RETORNO_VAZIO", "grupo_volta": None, "horas": 200.0,
                   "saida_destino": utc(2025, 1, 1), "natureza": "INFERIDO"})
        cs += [dict(cs[-1], id_descarga=f"y{k}") for k in range(estimativas.N_MIN_ESTIMAR)]
        recente = ler(des(org="BRRO002", merc="1201", cap="6000", **horas(datetime(2025, 2, 20))))
        r = estimativas.disponibilidade(cs, evs + recente, utc(2025, 3, 1))
        v = r["por_volta"]["Barcarena -> Porto Velho"]
        self.assertEqual((v["taxa_volta_vazia"], v["barcacas_esperadas"]), (0.0, 0))

    def test_descarga_que_ja_voltou_sai_da_previsao(self):
        f = "%d/%m/%Y %H:%M:%S"

        def horas(c):
            return dict(chegada=c.strftime(f), atracacao=(c + timedelta(hours=1)).strftime(f),
                        inicio=(c + timedelta(hours=2)).strftime(f), termino=(c + timedelta(hours=9)).strftime(f),
                        desatracacao=(c + timedelta(hours=10)).strftime(f))
        base = datetime(2025, 1, 1)
        linhas = []
        for i in range(5):  # cinco voltas vazias de dez dias, 90 dias antes do instante
            linhas += [des(cap=str(7000 + i), **horas(base + timedelta(days=i))),
                       emb(cap=str(7000 + i), **horas(base + timedelta(days=i + 10)))]
        # descarga de dois dias antes do instante que já voltou ontem, mais rápida que a P50
        linhas += [des(cap="7100", **horas(base + timedelta(days=98))),
                   emb(cap="7100", **horas(base + timedelta(days=99)))]
        evs = ler(*linhas)
        r = estimativas.disponibilidade(estimativas.ciclos(evs), evs, utc(2025, 4, 11))
        v = r["por_volta"]["Barcarena -> Miritituba (Itaituba)"]
        self.assertEqual((v["descargas_com_volta_no_horizonte"], v["barcacas_esperadas"], v["ja_voltaram"]),
                         (0, 0, 1))

    def test_dois_terminais_do_mesmo_municipio_sao_uma_descarga(self):
        kw = dict(ida=4242, cap="4242", chegada="06/03/2025 10:00:00", atracacao="06/03/2025 11:00:00",
                  inicio="06/03/2025 12:00:00", termino="06/03/2025 20:00:00", desatracacao="06/03/2025 22:00:00")
        evs = ler(des(org="BRPA038", merc="1005", peso="1000", **kw), des(org="BRPA045", merc="1201", peso="500", **kw),
                  emb(cap="4242", chegada="16/03/2025 10:00:00", atracacao="16/03/2025 11:00:00",
                      inicio="16/03/2025 12:00:00", termino="16/03/2025 20:00:00", desatracacao="16/03/2025 22:00:00"))
        juntas = [e for e in eventos.por_atracacao(evs) if e.operacao == "DESEMBARQUE"]
        self.assertEqual([(e.rota, e.peso_t) for e in juntas], [((rotas.ITAITUBA, rotas.BARCARENA), Decimal("1500"))])
        self.assertEqual([c["tipo"] for c in estimativas.ciclos(evs)], ["RETORNO_VAZIO"])

    def test_descarga_que_ja_voltou_carregada_sai_da_previsao(self):
        f = "%d/%m/%Y %H:%M:%S"

        def horas(c):
            return dict(chegada=c.strftime(f), atracacao=(c + timedelta(hours=1)).strftime(f),
                        inicio=(c + timedelta(hours=2)).strftime(f), termino=(c + timedelta(hours=9)).strftime(f),
                        desatracacao=(c + timedelta(hours=10)).strftime(f))
        base = datetime(2025, 1, 1)
        linhas = []
        for i in range(5):
            linhas += [des(cap=str(7200 + i), **horas(base + timedelta(days=i))),
                       emb(cap=str(7200 + i), **horas(base + timedelta(days=i + 10)))]
        # descarga recente seguida, ontem, de embarque de fertilizante em Barcarena (volta carregada)
        linhas += [des(cap="7300", **horas(base + timedelta(days=98))),
                   emb(tup="BRPA018", dst="BRPA038", cap="7300", merc="3105", **horas(base + timedelta(days=99)))]
        evs = ler(*linhas)
        cs = estimativas.ciclos(evs)
        self.assertIn("RETORNO_COM_CARGA", {c["tipo"] for c in cs})
        v = estimativas.disponibilidade(cs, evs, utc(2025, 4, 11))["por_volta"]["Barcarena -> Miritituba (Itaituba)"]
        self.assertEqual((v["descargas_com_volta_no_horizonte"], v["barcacas_esperadas"], v["ja_seguiram_outro_ciclo"]),
                         (0, 0, 1))

    def test_volta_carregada_so_encerra_quando_o_embarque_comeca(self):
        f = "%d/%m/%Y %H:%M:%S"

        def horas(c, inicio=None):
            return dict(chegada=c.strftime(f), atracacao=(c + timedelta(hours=1)).strftime(f),
                        inicio=(inicio or c + timedelta(hours=2)).strftime(f),
                        termino=((inicio or c) + timedelta(hours=9)).strftime(f),
                        desatracacao=((inicio or c) + timedelta(hours=10)).strftime(f))
        base = datetime(2025, 1, 1)
        linhas = []
        for i in range(5):
            linhas += [des(cap=str(7600 + i), **horas(base + timedelta(days=i))),
                       emb(cap=str(7600 + i), **horas(base + timedelta(days=i + 10)))]
        # descarga em 09/04; chega de novo a Barcarena em 10/04, mas só começa a carregar fertilizante em 12/04
        linhas += [des(cap="7700", **horas(base + timedelta(days=98))),
                   emb(tup="BRPA018", dst="BRPA038", cap="7700", merc="3105",
                       **horas(base + timedelta(days=99), inicio=base + timedelta(days=101)))]
        evs = ler(*linhas)
        cs = estimativas.ciclos(evs)
        self.assertIn("RETORNO_COM_CARGA", {c["tipo"] for c in cs if c["capitania"] == "0000007700"})
        # retrato de 11/04: o carregamento ainda não começou, o desfecho não era conhecido
        v = estimativas.disponibilidade(cs, evs, utc(2025, 4, 11))["por_volta"]["Barcarena -> Miritituba (Itaituba)"]
        self.assertEqual((v["descargas_com_volta_no_horizonte"], v["ja_seguiram_outro_ciclo"]), (1, 0))
        # retrato de 13/04: o carregamento já começou, a descarga sai da previsão
        v = estimativas.disponibilidade(cs, evs, utc(2025, 4, 13))["por_volta"]["Barcarena -> Miritituba (Itaituba)"]
        self.assertEqual((v["descargas_com_volta_no_horizonte"], v["ja_seguiram_outro_ciclo"]), (0, 1))

    def test_descarga_recarregada_na_propria_atracacao_sai_da_previsao(self):
        f = "%d/%m/%Y %H:%M:%S"

        def horas(c):
            return dict(chegada=c.strftime(f), atracacao=(c + timedelta(hours=1)).strftime(f),
                        inicio=(c + timedelta(hours=2)).strftime(f), termino=(c + timedelta(hours=9)).strftime(f),
                        desatracacao=(c + timedelta(hours=10)).strftime(f))
        base = datetime(2025, 1, 1)
        linhas = []
        for i in range(5):
            linhas += [des(cap=str(7400 + i), **horas(base + timedelta(days=i))),
                       emb(cap=str(7400 + i), **horas(base + timedelta(days=i + 10)))]
        # mesma atracação: descarrega milho e embarca fertilizante para Itaituba
        mesma = dict(ida=7777, cap="7500", **horas(base + timedelta(days=98)))
        linhas += [des(**mesma), emb(tup="BRPA018", dst="BRPA038", merc="3105", **mesma)]
        evs = ler(*linhas)
        cs = [c for c in estimativas.ciclos(evs) if c["capitania"] == "0000007500"]
        self.assertEqual([(c["tipo"], c["grupo_volta"], c["horas"]) for c in cs],
                         [("RETORNO_COM_CARGA", "FERTILIZANTES", 0.0)])
        v = estimativas.disponibilidade(estimativas.ciclos(evs), evs, utc(2025, 4, 11))["por_volta"][
            "Barcarena -> Miritituba (Itaituba)"]
        self.assertEqual((v["descargas_com_volta_no_horizonte"], v["barcacas_esperadas"], v["ja_seguiram_outro_ciclo"]),
                         (0, 0, 1))

    def test_pressao_semanal(self):
        linhas = []
        f = "%d/%m/%Y %H:%M:%S"
        for semana in range(8):
            for i in range(6):
                c = datetime(2025, 1, 6) + timedelta(weeks=semana, hours=i)
                espera = 100 if semana == 6 else 10
                a = c + timedelta(hours=espera)
                linhas.append(des(cap=str(semana * 10 + i + 5000), chegada=c.strftime(f), atracacao=a.strftime(f),
                                  inicio=(a + timedelta(hours=1)).strftime(f), termino=(a + timedelta(hours=8)).strftime(f),
                                  desatracacao=(a + timedelta(hours=9)).strftime(f)))
        semanas = estimativas.pressao_semanal(ler(*linhas))
        marcadas = [s for s in semanas if s["indice_espera"] and s["indice_espera"] > 1.5]
        self.assertEqual([s["semana"] for s in marcadas], ["2025-02-17"])
        self.assertTrue(all(s["natureza"] == "ESTIMADO" for s in semanas))
        self.assertNotIn("2025-01-06", [s["semana"] for s in semanas])  # borda do extrato fica de fora



class TestChuva(unittest.TestCase):
    """Chuva de 7 dias (clima.acum_7d, ESTIMADO) como faixa na origem; números inventados."""

    def _serie(self):
        inicio = date(2023, 1, 1)
        return {"miritituba": {inicio + timedelta(days=i): float(i % 90) for i in range(400)}}

    def test_ler_chuva_vazio_e_ausencia_e_divergencia_falha(self):
        from nivon.hidrovia import relatorio
        c = relatorio.ler_chuva([["miritituba", "2025-01-01", "12.5"], ["miritituba", "2025-01-02", ""],
                                 ["miritituba", "2025-01-01", "12.5"]])
        self.assertEqual(c, {"miritituba": {date(2025, 1, 1): 12.5}})
        with self.assertRaises(ValueError):
            relatorio.ler_chuva([["santarem", "2025-01-01", "1"], ["santarem", "2025-01-01", "2"]])
        with self.assertRaises(ValueError):
            relatorio.ler_chuva([["santarem", "2025-01-01", "-1"]])

    def test_tercis_so_com_o_passado_e_minimo_de_um_ano(self):
        from nivon.hidrovia import relatorio
        s = self._serie()
        self.assertEqual(relatorio.tercis_chuva(s, date(2023, 6, 1)), {})  # menos de 365 dias antes
        lim = relatorio.tercis_chuva(s, date(2024, 2, 1))
        self.assertIn("miritituba", lim)
        p33, p67 = lim["miritituba"]
        self.assertLess(p33, p67)

    def test_faixa_por_municipio_de_origem(self):
        from nivon.hidrovia import relatorio
        s = {"miritituba": {date(2025, 3, 1): 5.0, date(2025, 3, 2): 50.0, date(2025, 3, 3): 90.0}}
        lim = {"miritituba": (20.0, 60.0)}
        # 02:00 UTC de 2/3 ainda é 1/3 em Itaituba (UTC-3)
        self.assertEqual(relatorio.faixa_chuva(s, lim, rotas.ITAITUBA, datetime(2025, 3, 2, 2, tzinfo=UTC)), "SECO")
        self.assertEqual(relatorio.faixa_chuva(s, lim, rotas.ITAITUBA, datetime(2025, 3, 2, 12, tzinfo=UTC)), "MEDIO")
        self.assertEqual(relatorio.faixa_chuva(s, lim, rotas.ITAITUBA, datetime(2025, 3, 3, 12, tzinfo=UTC)), "CHUVOSO")
        self.assertEqual(relatorio.faixa_chuva(s, lim, rotas.ITAITUBA, datetime(2025, 4, 1, 12, tzinfo=UTC)), "SEM_DADO")
        self.assertEqual(relatorio.faixa_chuva(s, lim, rotas.PORTO_VELHO, datetime(2025, 3, 2, 12, tzinfo=UTC)),
                         "SEM_REFERENCIA")


class TestCargaPorBarcaca(unittest.TestCase):
    def test_soma_parcelas_antes_dos_percentis(self):
        from nivon.hidrovia import relatorio
        linhas = []
        for i in range(5):  # cinco barcaças com 1.000 t de milho + 500 t de soja cada
            d = (datetime(2025, 3, 1, 8) + timedelta(days=i)).strftime("%d/%m/%Y %H:%M:%S")
            for merc, peso in (("1005", "1000"), ("1201", "500")):
                linhas.append(emb(ida=5000 + i, cap=str(700 + i), merc=merc, peso=peso, desatracacao=d))
        res, _, _ = relatorio.analisar(ler(*linhas), {})
        (r,) = res["carga_por_barcaca_por_fase_do_rio_t"].values()
        self.assertEqual((r["n"], r["p50"]), (5, 1500.0))
        vol = {x["grupo"]: x["atracacoes"] for x in res["volume_declarado_por_lado"]}
        self.assertEqual(vol, {"MILHO": 5, "SOJA": 5})


class TestMovimentacaoSemanal(unittest.TestCase):
    def test_semana_conta_barcaca_por_atracacao_e_marca_semana_parcial(self):
        from nivon.hidrovia import relatorio
        # segunda 03/03/2025: uma barcaça com milho e soja (duas parcelas), outra só com soja;
        # quarta 12/03: mais uma; a fonte termina em 12/03, então a semana de 10/03 é parcial
        dia = dict(chegada="03/03/2025 08:00:00", atracacao="03/03/2025 09:00:00", inicio="03/03/2025 10:00:00",
                   termino="03/03/2025 18:00:00", desatracacao="03/03/2025 20:00:00")
        outra = {k: v.replace("03/03", "12/03") for k, v in dia.items()}
        linhas = [emb(ida=900, cap="1", merc="1005", peso="1000", **dia), emb(ida=900, cap="1", merc="1201", peso="500", **dia),
                  emb(ida=901, cap="2", merc="1201", peso="2000", **dia), emb(ida=902, cap="3", merc="1201", peso="1500", **outra)]
        sem, ultima = relatorio.movimentacao_semanal(ler(*linhas))
        self.assertEqual(ultima, date(2025, 3, 12))
        todos = {(r["semana_inicio"], r["barcacas"], r["toneladas"], r["semana_parcial"])
                 for r in sem if r["grupo"] == "TODOS"}
        self.assertEqual(todos, {("2025-03-03", 2, 3500.0, False), ("2025-03-10", 1, 1500.0, True)})
        self.assertEqual({r["natureza"] for r in sem}, {"INFORMADO"})
        # por grupo, a barcaça com milho e soja conta uma vez em cada grupo
        soja = [r for r in sem if r["grupo"] != "TODOS" and r["semana_inicio"] == "2025-03-03" and r["barcacas"] == 2]
        self.assertEqual(len(soja), 1)

    def test_desembarque_entra_na_semana_da_chegada(self):
        from nivon.hidrovia import relatorio
        # chega domingo 09/03 e desatraca segunda 10/03: conta na semana de 03/03 (chegada)
        linhas = [des(ida=910, cap="9", chegada="09/03/2025 22:00:00", atracacao="10/03/2025 01:00:00",
                      inicio="10/03/2025 02:00:00", termino="10/03/2025 08:00:00", desatracacao="10/03/2025 10:00:00")]
        sem, _ = relatorio.movimentacao_semanal(ler(*linhas))
        self.assertEqual({(r["semana_inicio"], r["operacao"]) for r in sem if r["grupo"] == "TODOS"},
                         {("2025-03-03", "DESEMBARQUE")})


class TestRelatorioCsv(unittest.TestCase):
    def test_csvs_de_auditoria_trazem_status_e_natureza(self):
        import csv
        import tempfile
        from pathlib import Path

        from nivon.hidrovia import relatorio
        linhas = _comboio(25)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            with open(d / "eventos.csv", "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(linhas[0]))
                w.writeheader()
                w.writerows(linhas)
            (d / "cotas.csv").write_text("", encoding="utf-8")
            self.assertEqual(relatorio.main(["--eventos", str(d / "eventos.csv"), "--cotas", str(d / "cotas.csv"),
                                             "--saida", str(d / "out")]), 0)
            with open(d / "out" / "vinculos.csv", encoding="utf-8") as f:
                vs = list(csv.DictReader(f))
            with open(d / "out" / "comboios.csv", encoding="utf-8") as f:
                cs = list(csv.DictReader(f))
            with open(d / "out" / "semanal.csv", encoding="utf-8") as f:
                sem = list(csv.DictReader(f))
        self.assertEqual(len(vs), 25)
        self.assertEqual({(v["status"], v["natureza"]) for v in vs}, {(vinculos.STATUS_OK, "INFERIDO")})
        self.assertEqual([(c["barcacas"], c["status"], c["natureza"]) for c in cs],
                         [("25", vinculos.STATUS_OK, "INFERIDO")])
        self.assertTrue(sem and "capitania" not in sem[0] and {r["natureza"] for r in sem} == {"INFORMADO"})


if __name__ == "__main__":
    unittest.main()
