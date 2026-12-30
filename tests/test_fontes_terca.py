"""Secex (ComexStat), ANP diesel e line-up de portos com dados artificiais."""
import json
from decimal import Decimal
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from nivon.fontes import anp_lpc, comexstat, lineup_portos
from nivon.fontes.base import ErroFonte, Pedido
from nivon.fontes.html_tabelas import chave, registros, tabelas

AGORA = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)


def por_id(regs):
    return {r["identidade"]: r for r in regs}


class Secex(unittest.TestCase):
    def test_pedidos_um_por_ano(self):
        ps = comexstat.pedidos(AGORA)
        anos = [json.loads(p.corpo)["period"] for p in ps if p.contexto["tipo"] == "exportacao"]
        # desde janeiro do ano anterior: acumulado do ano x mesmo período do ano anterior
        self.assertEqual(anos, [{"from": "2025-01", "to": "2025-12"}, {"from": "2026-01", "to": "2026-12"}])

    def test_carga_historica_por_variavel(self):
        ps = comexstat.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2015-01"})
        anos = [json.loads(p.corpo)["period"] for p in ps if p.contexto["tipo"] == "exportacao"]
        self.assertEqual(anos[0], {"from": "2015-01", "to": "2015-12"})
        self.assertEqual(len(anos), 12)
        ps = comexstat.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "1990-01", "NIVON_HISTORICO_ATE": "2010-12"})
        self.assertEqual(json.loads(next(p.corpo for p in ps if p.contexto["tipo"] == "exportacao"))["period"]["from"], "2010-01")
        with self.assertRaises(ErroFonte):
            comexstat.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "jan/2015"})

    def test_soma_ncms_media_diaria_e_publicacao(self):
        p = [p for p in comexstat.pedidos(AGORA) if p.metodo == "POST"][0]
        lista = [{"coNcm": "23040010", "year": "2026", "monthNumber": "10", "metricKG": "1000000", "metricFOB": "400"},
                 {"coNcm": "23040090", "year": "2026", "monthNumber": "10", "metricKG": "1000000", "metricFOB": "600"}]
        regs = comexstat.normalizar(p, json.dumps({"success": True, "data": {"list": lista}}).encode(), AGORA)
        att = comexstat.normalizar(comexstat.pedidos(AGORA)[0], json.dumps(
            {"success": True, "data": {"year": 2026, "monthNumber": 10, "updated": "2026-11-06"}}).encode(), AGORA)
        r = por_id(comexstat.consolidar(regs + att, AGORA))
        self.assertEqual(r["secex.exportacao_t|farelo_soja|2026-10-01"]["valor"], "2000")
        self.assertEqual(r["secex.exportacao_usd|farelo_soja|2026-10-01"]["valor"], "1000")
        md = r["secex.media_diaria_embarque|farelo_soja|2026-10-01"]
        self.assertEqual((md["valor"], md["natureza"], md["campos"]["dias_uteis"]), ("90.9", "INFERIDO", 22))
        self.assertEqual(md["publicacao"], "2026-11-06")
        # o marcador de atualização também passa no contrato de qualidade (unidade não vazia)
        from nivon.carga import contrato_observacoes
        self.assertEqual(contrato_observacoes.validar(att, coletado_em=AGORA), ([], []))

    def test_importacao_de_fertilizantes_volume_e_preco_cif(self):
        ps = [p for p in comexstat.pedidos(AGORA) if p.contexto["tipo"] == "importacao_fert"]
        self.assertEqual(len(ps), 2)  # um por ano, como a exportação
        corpo = json.loads(ps[0].corpo)
        self.assertEqual((corpo["flow"], sorted(corpo["filters"][0]["values"])), ("import", sorted(comexstat.FERTILIZANTES)))
        self.assertIn("metricCIF", corpo["metrics"])
        lista = [{"coNcm": "31021010", "year": "2026", "monthNumber": "10", "metricKG": "1000000000",
                  "metricFOB": "450000000", "metricCIF": "497000000"}]
        r = por_id(comexstat.normalizar(ps[1], json.dumps({"success": True, "data": {"list": lista}}).encode(), AGORA))
        self.assertEqual(r["secex.importacao_fert_t|ureia|2026-10-01"]["valor"], "1000000")
        preco = r["secex.importacao_fert_cif_usd_t|ureia|2026-10-01"]
        self.assertEqual((preco["valor"], preco["natureza"]), ("497.00", "INFERIDO"))
        lista[0]["metricCIF"] = "9000000000000"  # US$ 9.000/t: erro de unidade, não preço
        with self.assertRaises(ErroFonte):
            comexstat.normalizar(ps[1], json.dumps({"success": True, "data": {"list": lista}}).encode(), AGORA)
        lista[0].update(coNcm="12019000", metricCIF="1")  # soja não é fertilizante
        with self.assertRaises(ErroFonte):
            comexstat.normalizar(ps[1], json.dumps({"success": True, "data": {"list": lista}}).encode(), AGORA)

    def test_ncm_desconhecido_e_sem_success_falham(self):
        p = [p for p in comexstat.pedidos(AGORA) if p.metodo == "POST"][0]
        with self.assertRaises(ErroFonte):
            comexstat.normalizar(p, b'{"success": false}', AGORA)
        with self.assertRaises(ErroFonte):
            comexstat.normalizar(p, json.dumps({"success": True, "data": {"list": [
                {"coNcm": "99999999", "year": "2026", "monthNumber": "1"}]}}).encode(), AGORA)


CAB = "Regiao - Sigla;Estado - Sigla;Municipio;Revenda;Produto;Data da Coleta;Valor de Venda;Unidade de Medida\n"


def csv_anp(linhas):
    return ("﻿" + CAB + "".join(linhas)).encode("utf-8")


class Anp(unittest.TestCase):
    P = anp_lpc.pedidos(AGORA)[0]

    def test_media_por_uf_semana_e_minimo_de_postos(self):
        linhas = [f"CO;MT;SORRISO;P{i};DIESEL S10;2{i + 2}/11/2026;7,{40 + i};R$ / litro\n" for i in range(5)]
        linhas += [f"CO;MT;SORRISO;Q{i};DIESEL;24/11/2026;7,00;R$ / litro\n" for i in range(4)]  # 4 postos: fora
        linhas += ["S;SC;X;Z;DIESEL S10;24/11/2026;6,00;R$ / litro\n"]  # UF fora do boletim
        todos = anp_lpc.normalizar(self.P, csv_anp(linhas), AGORA)
        r = [x for x in todos if not x["campos"]["serie"].endswith("_cidade") and x["campos"]["entidade"] != "BR"]
        self.assertEqual(len(r), 1)
        self.assertEqual((r[0]["identidade"], r[0]["valor"], r[0]["campos"]["postos"]),
                         ("anp.diesel_s10|MT|2026-11-28", "7.420", 5))
        # cidade-polo: mínimo de 3 revendas (Sorriso entra nos dois produtos)
        self.assertEqual(sorted(x["identidade"] for x in todos if x["campos"]["serie"].endswith("_cidade")),
                         ["anp.diesel_s10_cidade|MT|SORRISO|2026-11-28", "anp.diesel_s500_cidade|MT|SORRISO|2026-11-28"])
        self.assertEqual(r[0]["campos"]["semana_inicio"], "2026-11-22")

    def test_media_nacional_br_com_todas_as_ufs(self):
        linhas = [f"CO;MT;SORRISO;P{i};DIESEL S10;24/11/2026;7,40;R$ / litro\n" for i in range(3)]
        linhas += [f"S;SC;X;Z{i};DIESEL S10;24/11/2026;6,40;R$ / litro\n" for i in range(2)]  # UF fora do boletim entra
        linhas += ["S;RS;Y;W;DIESEL S10;24/11/2026;64,0;R$ / litro\n"]  # implausível fora do boletim: só sai da média
        linhas += ["N;AC;RIO BRANCO;Z;DIESEL S10;24/11/2026;abc;R$ / litro\n",  # ilegíveis fora do boletim
                   "N;AC;RIO BRANCO;Z;DIESEL S10;31/02/2026;6,00;R$ / litro\n", "N;AC;RIO BRANCO;Z;DIESEL S10\n"]
        br = {x["identidade"]: x for x in anp_lpc.normalizar(self.P, csv_anp(linhas), AGORA)}
        r = br["anp.diesel_s10|BR|2026-11-28"]
        self.assertEqual((r["valor"], r["campos"]["postos"], r["natureza"]), ("7.000", 5, "INFERIDO"))
        self.assertNotIn("anp.diesel_s10|MT|2026-11-28", br)  # MT com 3 postos continua abaixo do mínimo

    def test_semana_em_andamento_e_preco_absurdo(self):
        andamento = [f"CO;MT;S;P{i};DIESEL S10;01/12/2026;7,40;R$ / litro\n" for i in range(6)]
        with self.assertRaises(ErroFonte):
            anp_lpc.normalizar(self.P, csv_anp(andamento), AGORA)
        with self.assertRaises(ErroFonte):
            anp_lpc.normalizar(self.P, csv_anp(["CO;MT;S;P;DIESEL S10;24/11/2026;74,0;R$ / litro\n"]), AGORA)

    def test_colunas_ausentes(self):
        with self.assertRaises(ErroFonte):
            anp_lpc.normalizar(self.P, b"a;b\n1;2\n", AGORA)


SANTOS_CAB = ("<tr><td>Navio Ship</td><td>Cheg/Arrival d/m/y</td><td>Opera&ccedil; Operat</td>"
              "<td>Mercadoria Goods</td><td>Peso Weight</td><td>Terminal</td></tr>")


def santos(linhas):
    corpo = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in l) + "</tr>" for l in linhas)
    return (f"<html><p>Navios esperados</p><table><tr><td>GRANEIS DE ORIGEM VEGETAL</td></tr>{SANTOS_CAB}"
            f"{corpo}</table></html>").encode()


def appa(secoes):
    out = "<html>"
    for nome, linhas in secoes.items():
        cab = "<tr><th>Embarcação</th><th>Sentido</th><th>Mercadoria</th><th>Chegada</th><th>Previsto</th></tr>"
        corpo = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in l) + "</tr>" for l in linhas)
        out += f"<table><tr><td>{nome}</td></tr>{cab}{corpo}</table>"
    return (out + "</html>").encode()


def serveporto(linhas):
    cab = ("<tr><th>PORT / BERTH</th><th>VESSEL</th><th>CARGO</th><th>QUANTITY</th><th>OPERATION</th>"
           "<th>ARRIVAL</th><th>BERTHING</th><th>SAILING</th><th>AGENCY</th></tr>")
    corpo = "".join("<tr><td></td>" + "".join(f"<td>{c}</td>" for c in l) + "<td>X</td></tr>" for l in linhas)
    return f"<html><table>{cab}{corpo}</table></html>".encode()


class Lineup(unittest.TestCase):
    PS = {p.chave: p for p in lineup_portos.pedidos(AGORA)}

    def test_html_tabelas_primeiro_nivel_e_cabecalho(self):
        t = tabelas("<table><tr><td>A</td><td>B<table><tr><td>x</td></tr></table></td></tr>"
                    "<tr><td>1</td><td>2</td></tr></table>")
        self.assertEqual(len(t), 1)
        self.assertEqual(chave("Cheg/Arrival d/m/y"), "cheg_arrival_d_m_y")
        self.assertEqual(registros(t[0], {"a"}), [{"a": "1", "b": "2"}])

    def test_produto_por_fluxo(self):
        P = lineup_portos.produto
        self.assertEqual(P("FARELO DE SOJA", "exportacao"), "farelo_soja")
        self.assertEqual(P("SOJA EM GRÃOS", "exportacao"), "soja")
        self.assertEqual(P("MILHO A GRANEL", "exportacao"), "milho")
        self.assertEqual(P("FARELO DE MILHO - DDGS", "exportacao"), "ddgs")
        self.assertEqual(P("DDG A GRANEL", "exportacao"), "ddgs")
        self.assertEqual(P("FARELO DE MILHO", "exportacao"), "ddgs")
        self.assertEqual(P("AÇÚCAR", "exportacao"), "acucar")
        self.assertEqual(P("ACUCAR A GRANEL", "exportacao"), "acucar")
        self.assertEqual(P("OUTS.ACUCARES", "exportacao"), "acucar")
        self.assertIsNone(P("ÓLEO DE SOJA", "exportacao"))
        self.assertIsNone(P("SOJA", "importacao"))
        for fert in ("FERTILIZANTES", "UREIA", "MAP", "CLORETOS DE POTASSIO", "SULFATO DE AMONIO",
                     "NITRATO DE AMONIO", "ADUBOS OU FERTILIZANTES C/NITR", "FERTILIZ.MINER.QUIM.C/NITROGEN",
                     "SUPERFOSFATO SIMPLES"):
            self.assertEqual(P(fert, "importacao"), "fertilizantes", fert)
        self.assertEqual(P("OLEO DIESEL", "importacao"), "diesel")
        self.assertIsNone(P("BIODIESEL E SUAS MISTURAS", "importacao"))
        self.assertIsNone(P("SODA CAUSTICA", "importacao"))
        self.assertIsNone(P("OLEO DIESEL", "exportacao"))  # cabotagem não entra
        self.assertIsNone(P("GASOLINAS", "importacao"))

    def test_santos_fluxo_por_operacao_e_espera(self):
        raw = santos([
            ("A", "01/12/2026 06:00:00", "EMB", "MILHO A GRANEL", "60000", "T1"),
            ("B", "05/12/2026", "EMB", "MILHO A GRANEL", "70000", "T1"),
            ("C", "01/12/2026", "DESC", "MILHO A GRANEL", "10000", "T2"),
            ("D", "01/12/2026", "EMB DESC", "SOJA A GRANEL SOJA", "1 2", "T3"),
            ("E", "01/01/2024", "EMB", "SOJA A GRANEL", "50000", "T3"),
            ("F", "30/11/2026 06:00:00", "DESC", "FERTILIZANTES", "45000", "TERMAG"),
            ("G", "02/12/2026 06:00:00", "DESC", "OLEO DIESEL", "40000", "ALAMOA"),
            ("H", "02/12/2026", "EMB", "OLEO DIESEL", "25000", "ALAMOA"),
            ("I", "02/12/2026 06:00:00", "EMB", "ACUCAR A GRANEL", "50000", "RUMO"),
            ("J", "02/12/2026 06:00:00", "EMB", "DDGS", "30000", "T19"),
        ])
        r = por_id(lineup_portos.normalizar(self.PS["santos"], raw, AGORA))
        k = lambda serie, e: r[f"portos.{serie}|santos|{e}|2026-12-03"]["valor"]
        self.assertEqual(k("navios", "exportacao|milho"), "2")
        self.assertEqual(k("tonelagem", "exportacao|milho"), "130000")
        self.assertEqual(k("espera_media", "exportacao|milho"), "2.0")
        self.assertEqual(k("navios", "exportacao|soja"), "1")
        self.assertIsNone(k("espera_media", "exportacao|soja"))  # chegada de 2024 = lixo
        self.assertEqual(k("navios", "exportacao|farelo_soja"), "0")
        self.assertEqual(k("tonelagem", "importacao|fertilizantes"), "45000")
        self.assertEqual(k("espera_media", "importacao|fertilizantes"), "3.0")
        self.assertEqual((k("navios", "importacao|diesel"), k("tonelagem", "importacao|diesel")), ("1", "40000"))
        self.assertEqual(r["portos.navios|santos|exportacao|milho|2026-12-03"]["natureza"], "INFERIDO")
        self.assertEqual((k("navios", "exportacao|acucar"), k("tonelagem", "exportacao|acucar")), ("1", "50000"))
        self.assertEqual(k("navios", "exportacao|ddgs"), "1")
        self.assertFalse(any("|importacao|milho|" in i for i in r))

    def test_mes_previsto_de_carregamento(self):
        M = lineup_portos.mes_previsto
        base = datetime(2026, 12, 29, 9, 0)
        d = lambda *a: datetime(*a)
        # atracação publicada pelo porto prevalece
        self.assertEqual(M({"atracacao_prevista": d(2027, 1, 3), "chegada": d(2026, 12, 20)}, base, Decimal(2)),
                         (d(2027, 1, 3), "publicado"))
        # fundeado em 29/12, chegou em 27/12, espera média de 10 dias: carrega em janeiro, não em dezembro
        self.assertEqual(M({"chegada": d(2026, 12, 27)}, base, Decimal(10)), (d(2027, 1, 6), "estimado"))
        # na barra sem data de chegada: coleta + espera
        self.assertEqual(M({"chegada": None, "situacao": "Fundeado"}, base, Decimal(10))[0].month, 1)
        # esperando há mais que a média: carrega a partir da coleta
        self.assertEqual(M({"chegada": d(2026, 12, 1)}, base, Decimal(10)), (base, "estimado"))
        # sem espera de referência ou sem data: nunca um mês chutado
        self.assertEqual(M({"chegada": d(2026, 12, 27)}, base, None), (None, "sem_data"))
        self.assertEqual(M({"chegada": None, "situacao": "Esperado"}, base, Decimal(10)), (None, "sem_data"))

    def test_tonelagem_por_mes_previsto_e_estimada(self):
        raw = santos([("A", "01/12/2026 06:00:00", "EMB", "MILHO A GRANEL", "60000", "T1"),
                      ("B", "05/12/2026", "EMB", "MILHO A GRANEL", "70000", "T1"),
                      ("C", "31/12/2026", "EMB", "MILHO A GRANEL", "40000", "T1")])
        r = por_id(lineup_portos.normalizar(self.PS["santos"], raw, AGORA))
        dez = r["portos.tonelagem_mes|santos|exportacao|milho|2026-12|2026-12-03"]
        jan = r["portos.tonelagem_mes|santos|exportacao|milho|2027-01|2026-12-03"]
        self.assertEqual((dez["valor"], jan["valor"]), ("130000", "40000"))  # 31/12 + 2 dias de espera = janeiro
        self.assertEqual(dez["natureza"], "ESTIMADO")
        self.assertEqual((dez["campos"]["navios_mes"], jan["campos"]["navios_mes"]), (2, 1))
        # a soma por mês fecha com a tonelagem total da fila
        self.assertEqual(r["portos.tonelagem|santos|exportacao|milho|2026-12-03"]["valor"], "170000")

    def test_atracacao_publicada_define_o_mes(self):
        # Serveporto (agência): BERTHING futura publicada leva o navio ao mês dela, base "publicado"
        raw = serveporto([("Navio Jan", "Corn", "30.000", "LOADING", "02/12/2026", "05/01/2027", ""),
                          ("Navio Dez", "Corn", "20.000", "LOADING", "01/12/2026", "10/12/2026", "")])
        r = {x["identidade"]: x for x in lineup_portos.normalizar(self.PS["vila_do_conde"], raw, AGORA)}
        jan = [x for i, x in r.items() if "tonelagem_mes|vila_do_conde|exportacao|milho|2027-01" in i]
        dez = [x for i, x in r.items() if "tonelagem_mes|vila_do_conde|exportacao|milho|2026-12" in i]
        self.assertEqual((len(jan), len(dez)), (1, 1))
        self.assertEqual(jan[0]["campos"]["base_mes"], ["publicado"])
        self.assertEqual(Decimal(jan[0]["valor"]) + Decimal(dez[0]["valor"]), Decimal(50000))

    def test_appa_secoes_e_sentido(self):
        raw = appa({
            "PROGRAMADOS": [("N1", "Exp", "SOJA", "", "60.000,000 Tons."),
                            ("N6", "Imp", "UREIA", "", "35.000,000 Tons.")],
            "AO LARGO": [("N2", "Exp", "FARELO DE SOJA", "29/11/2026 06:00", "40.000,000 Tons."),
                         ("N3", "Imp", "CLORETO DE POTASSIO", "29/11/2026 06:00", "30.000,000 Tons."),
                         ("N7", "Imp", "OLEO DIESEL", "01/12/2026 06:00", "22.000,000 Tons."),
                         ("N8", "Imp/Exp", "CONTÊINERES", "01/12/2026 06:00", "600 Movs.")],
            "ESPERADOS": [("N4", "Exp", "SOJA", "", "66.000,000 Tons.")],
            "ATRACADOS": [("N5", "Exp", "SOJA", "20/11/2026 06:00", "70.000,000 Tons.")],
        })
        r = por_id(lineup_portos.normalizar(self.PS["paranagua"], raw, AGORA))
        k = lambda serie, e: r[f"portos.{serie}|paranagua|{e}|2026-12-03"]["valor"]
        self.assertEqual(k("navios", "exportacao|soja"), "2")
        self.assertEqual(k("tonelagem", "exportacao|soja"), "126000.000")
        self.assertEqual(k("espera_media", "exportacao|farelo_soja"), "4.0")
        self.assertEqual(k("navios", "importacao|fertilizantes"), "2")
        self.assertEqual(k("tonelagem", "importacao|fertilizantes"), "65000.000")
        self.assertEqual(k("espera_media", "importacao|diesel"), "2.0")
        campos = r["portos.navios|paranagua|importacao|fertilizantes|2026-12-03"]["campos"]
        self.assertEqual(campos["mercadorias"], ["CLORETO DE POTASSIO", "UREIA"])

    def test_appa_sem_cabecalho_falha_e_secao_vazia_vale(self):
        raw = appa({"PROGRAMADOS": [], "AO LARGO": [], "ESPERADOS": []})
        self.assertEqual(lineup_portos._navios_appa(raw.decode()), [])
        for alterado in (raw.replace(b"Previsto", b"Volume"), raw.replace(b"Previsto", b"Volume", 1)):
            with self.assertRaisesRegex(ErroFonte, "cabeçalho"):
                lineup_portos.normalizar(self.PS["paranagua"], alterado, AGORA)

    def test_classificar_ingles_e_fluxo_inferido(self):
        C = lineup_portos.classificar
        self.assertEqual(C("Corn", "LOADING"), ("exportacao", "milho"))
        self.assertEqual(C("CORN"), ("exportacao", "milho"))
        self.assertEqual(C("soy"), ("exportacao", "soja"))
        self.assertEqual(C("Soybean Meal"), ("exportacao", "farelo_soja"))
        self.assertEqual(C("Corn Meal", "LOADING"), ("exportacao", "ddgs"))
        self.assertEqual(C("NPS 03-30", "DISCHARGE"), ("importacao", "fertilizantes"))
        self.assertEqual(C("Amsul + Urea"), ("importacao", "fertilizantes"))
        self.assertEqual(C("MOP"), ("importacao", "fertilizantes"))
        self.assertEqual(C("Gasoline / Diesel", "DISCHARGE"), ("importacao", "diesel"))
        self.assertIsNone(C("LIVE CATTLE"))
        self.assertIsNone(C("Bauxite"))
        self.assertIsNone(C("Corn", "DISCHARGE"))  # milho descarregado não é exportação

    def test_serveporto_fila_nao_atracada_e_serie_separada(self):
        raw = serveporto([
            ("Cycladic Spire", "Corn", "30.000", "LOADING", "01/12/2026", "05/12/2026", "08/12/2026"),
            ("Aurelia", "Corn", "35.000", "LOADING", "07/12/2026", "", ""),
            ("Ja atracado", "Corn", "40.000", "LOADING", "25/11/2026", "28/11/2026", "05/12/2026"),
            ("Occitan", "NPS 03-30", "26.279", "DISCHARGE", "30/11/2026", "08/12/2026", "13/12/2026"),
            ("Boi", "LIVE CATTLE", "5.000 heads", "", "02/12/2026", "06/12/2026", "07/12/2026"),
        ])
        r = por_id(lineup_portos.normalizar(self.PS["vila_do_conde"], raw, AGORA))
        k = lambda serie, e: r[f"portos_agencia.{serie}|vila_do_conde|{e}|2026-12-03"]["valor"]
        self.assertEqual(k("navios", "exportacao|milho"), "2")
        self.assertEqual(k("tonelagem", "exportacao|milho"), "65000")
        self.assertEqual(k("espera_media", "exportacao|milho"), "2.2")  # 01/12 00h -> 03/12 06h
        self.assertEqual(k("tonelagem", "importacao|fertilizantes"), "26279")
        self.assertEqual(r["portos_agencia.consulta_disponivel|vila_do_conde|2026-12-03"]["valor"], "1")
        self.assertFalse(any(i.startswith("portos.") for i in r))  # agência nunca vira série oficial
        self.assertEqual(r["portos_agencia.navios|vila_do_conde|exportacao|milho|2026-12-03"]["campos"]["origem"], "agencia")

    def test_cdp_santarem_navios_fila_sem_barcacas_nem_programacao_vencida(self):
        def linha(prog, navio, eta, cheg, atr, sai, status, merc, qtd):
            cel = [prog, navio, "AGENTE", eta, cheg, atr, sai, status, merc, qtd, "CLIENTE", "OPERADOR"]
            return "<tr>" + "".join(f"<td>{c}</td>" for c in cel)
        cont = lambda merc, qtd: f"<tr><td>{merc}</td><td>{qtd}</td><td></td><td>OP</td>"
        raw = ("<html><p>RELATÓRIO DE LINE-UP</p><table>"
               "<tr><th colspan='12'>BERÇO CARGIL - ARRENDADO (401) - EXTERNO -LOA 245m</th>"
               + linha("1", "NAVIO MILHO", "01/12/2026 10:00", "02/12/2026 08:00", "", "", "Fundeado",
                       "Milho.", "33.600,000")
               + linha("2", "BARCAÇA", "03/12/2026 10:00", "", "", "", "Confirmado", "Soja", "2.500,000")
               + linha("3", "VELHO", "01/10/2026 10:00", "", "", "", "Confirmado", "Soja", "60.000,000")
               + linha("4", "JA ATRACADO", "28/11/2026 10:00", "29/11/2026 10:00", "30/11/2026", "", "Atracado",
                       "Soja", "60.000,000")
               + "<tr><th colspan='12'>BERÇO CDP - PÚBLICO (101) -LOA 200m</th>"
               + linha("5", "ADUBO", "29/11/2026 10:00", "", "01/12/2026 10:00", "05/12/2026 19:00", "Confirmado",
                       "Adubos (fertilizantes) fosfatados", "20.643,000")
               + cont("Adubos (fertilizantes) potássicos", "5.636,000")
               + "</html>").encode()
        r = por_id(lineup_portos.normalizar(self.PS["santarem"], raw, AGORA))
        k = lambda serie, e: r[f"portos.{serie}|santarem|{e}|2026-12-03"]["valor"]
        self.assertEqual((k("navios", "exportacao|milho"), k("tonelagem", "exportacao|milho")), ("1", "33600"))
        self.assertEqual(k("navios", "exportacao|soja"), "0")  # barcaça, vencido e atracado fora
        self.assertEqual((k("navios", "importacao|fertilizantes"), k("tonelagem", "importacao|fertilizantes")),
                         ("2", "26279"))  # 2 cargas do mesmo navio; saída prevista 05/12 ainda vale
        self.assertFalse(any(i.startswith("portos_agencia.") for i in r))
        self.assertEqual(r["portos.navios|santarem|exportacao|milho|2026-12-03"]["campos"]["origem"], "oficial")

    def test_vila_do_conde_terminais_e_outeiro_separado(self):
        raw = ("<html><table><tr><th>PORT / BERTH</th><th>VESSEL</th><th>CARGO</th><th>QUANTITY</th>"
               "<th>OPERATION</th><th>ARRIVAL</th><th>BERTHING</th><th>SAILING</th></tr>"
               "<tr><td>HIDROVIAS BERTH 01</td><td>A</td><td>CORN</td><td>60.000</td><td></td>"
               "<td>01/12/2026</td><td>06/12/2026</td><td>09/12/2026</td></tr>"
               "<tr><td>UNITAPAJÓS</td><td>B</td><td>CORN</td><td>65.000</td><td></td>"
               "<td>02/12/2026</td><td>10/12/2026</td><td>12/12/2026</td></tr>"
               "<tr><td>OUTEIRO</td><td>C</td><td>Soja</td><td>30.000</td><td></td>"
               "<td>02/12/2026</td><td>07/12/2026</td><td>09/12/2026</td></tr></table></html>").encode()
        r = por_id(lineup_portos.normalizar(self.PS["vila_do_conde"], raw, AGORA))
        milho = r["portos_agencia.navios|vila_do_conde|exportacao|milho|2026-12-03"]
        self.assertEqual(milho["valor"], "2")
        self.assertEqual(milho["campos"]["terminais"], ["HIDROVIAS BERTH 01", "UNITAPAJÓS"])
        self.assertEqual(r["portos_agencia.navios|vila_do_conde|exportacao|soja|2026-12-03"]["valor"], "0")
        self.assertEqual(r["portos_agencia.navios|outeiro|exportacao|soja|2026-12-03"]["valor"], "1")

    def test_itacoatiara_so_terminais_de_itacoatiara_e_fluxo_pelo_produto(self):
        raw = ("<html><table><tr><th>PORT / BERTH</th><th>VESSEL</th><th>CARGO</th><th>QUANTITY</th>"
               "<th>OPERATION</th><th>ARRIVAL</th><th>BERTHING</th><th>SAILING</th></tr>"
               "<tr><td>ITACOATIARA Hermasa Pier 1</td><td>A</td><td>SBS</td><td>54.600</td><td>DISCHARGE</td>"
               "<td>01/12/2026</td><td>06/12/2026</td><td>09/12/2026</td></tr>"
               "<tr><td>CHIBATAO EXTERNAL 02</td><td>B</td><td>MAIZE</td><td>9.000</td><td>DISCHARGE</td>"
               "<td>01/12/2026</td><td>06/12/2026</td><td>09/12/2026</td></tr></table></html>").encode()
        r = por_id(lineup_portos.normalizar(self.PS["itacoatiara"], raw, AGORA))
        self.assertEqual(r["portos_agencia.tonelagem|itacoatiara|exportacao|soja|2026-12-03"]["valor"], "54600")
        self.assertEqual(r["portos_agencia.navios|itacoatiara|exportacao|milho|2026-12-03"]["valor"], "0")

    def test_serveporto_desatualizado_nao_vira_fila_vazia(self):
        raw = serveporto([("Viola", "Corn", "45.000", "", "03/02/2017", "03/02/2017", "08/02/2017")])
        r = lineup_portos.normalizar(self.PS["vila_do_conde"], raw, AGORA)
        self.assertEqual(len(r), 1)
        self.assertEqual((r[0]["campos"]["serie"], r[0]["valor"], r[0]["campos"]["motivo"]),
                         ("portos_agencia.consulta_disponivel", "0", "line-up desatualizado"))
        with self.assertRaises(ErroFonte):
            lineup_portos.normalizar(self.PS["santarem"], b"<html>nada</html>", AGORA)

    def test_serveporto_digitacao_de_data_e_carga_mista(self):
        raw = serveporto([
            ("Mel Grace", "Fertilizer", "32.650", "DISCHARGE", "10/12/2026", "03/01/2026", "07/01/2027"),
            ("Aurelia", "Corn", "35.000", "LOADING", "01/12/2026", "30/11/2026", "08/12/2026"),
            ("Sun Vil II", "Corn", "42.000", "LOADING", "02/12/0206", "05/12/2026", "08/12/2026"),
            ("Horizon", "Gasoline / Diesel", "43.000", "DISCHARGE", "05/12/2026", "08/12/2026", "10/12/2026"),
            ("Nord", "Diesel", "25.000", "DISCHARGE", "06/12/2026", "08/12/2026", "10/12/2026"),
        ])
        r = por_id(lineup_portos.normalizar(self.PS["vila_do_conde"], raw, AGORA))
        k = lambda serie, e: r[f"portos_agencia.{serie}|vila_do_conde|{e}|2026-12-03"]["valor"]
        # atracação antes da chegada: fica só se a chegada for futura (Mel Grace); Aurelia sai
        self.assertEqual(k("navios", "importacao|fertilizantes"), "1")
        # ano 0206 não vira data: navio na fila, sem espera calculada
        self.assertEqual((k("navios", "exportacao|milho"), k("espera_media", "exportacao|milho")), ("1", None))
        # gasolina/diesel conta o navio, não a tonelagem
        self.assertEqual((k("navios", "importacao|diesel"), k("tonelagem", "importacao|diesel")), ("2", "25000"))

    ITAQUI = """Programação - LINE UP
02/12/2026
Status IMO Vessel Beam DWT Arrival Draft Sailing Draft ETA / NOR ETB ETS Cargo * Agente Agency Operador
ATRACADO 9000001 NAVIO CAIS 196,00 32,26 58.802 7,00 13,00 1/12/26 22:00 2/12 4/12 C MILHO 58.000 AG TEGRAM X
FUNDEADO 9000002 GRAO UM * 229,95 32,26 80.455 7,30 13,65 30/11/26 18:00 5/12 7/12 C SOJA 70.543 AG TEGRAM Y
BERÇO 100 Loa: FUNDEADO 9000003 SEM OPERACAO 199,90 32,26 63.500 7,20 12,00 1/12/26 6:00 8/12 9/12 MILHO 59.764 AG T
ESPERADO 9000004 ADUBO 190,00 32,00 50.779 12,00 10,50 6/12/26 12:00 6/12 9/12 D FERTILIZANTES / UREIA 20.500 Z C
FUNDEADO 9000001 NAVIO CAIS 2° ATRACAÇÃO 196,00 32,26 58.802 7,00 13,00 1/12/26 22:00 9/12 11/12 C MILHO 9.000 AG T
ESPERADO 9000005 MISTO 199,53 32,25 43.550 10,98 8,00 21/12/26 10:00 21/12 26/12 D DIESEL /GASOLINA 40.340 N T
ESPERADO 9000006 CELULOSE 201,80 32,26 63.690 9,00 12,50 12/12/26 8:00 20/12 25/12 C CELULOSE 58.000 W G5
ESPERADO MN MANUTENÇÃO - - - 9,00 10,00 14/12/26 0:00 14/12 19/12 MANUTENÇÃO 60.000 TEGRAM
"""

    def test_itaqui_mapa_de_atracacao_pdf(self):
        navios, data_pdf, nao_lidas = lineup_portos.ler_texto_itaqui(self.ITAQUI, AGORA)
        ns = {n["navio"]: n for n in navios}
        self.assertEqual((data_pdf.isoformat(), nao_lidas), ("2026-12-02", 0))  # manutenção não conta
        self.assertEqual(set(ns), {"GRAO UM", "SEM OPERACAO", "ADUBO", "MISTO"})  # atracado/2ª atracação fora
        self.assertEqual((ns["GRAO UM"]["fluxo"], ns["GRAO UM"]["toneladas"]), ("exportacao", Decimal("70543")))
        self.assertEqual(ns["GRAO UM"]["chegada"].day, 30)              # NOR do fundeado = chegada
        self.assertEqual(ns["SEM OPERACAO"]["fluxo"], "exportacao")     # operação vazia: pelo produto
        self.assertIsNone(ns["ADUBO"]["chegada"])                        # ETA de esperado não é chegada
        self.assertEqual(ns["ADUBO"]["fluxo"], "importacao")
        velho = self.ITAQUI.replace("02/12/2026", "20/11/2026")
        self.assertIsNone(lineup_portos.ler_texto_itaqui(velho, AGORA))
        with self.assertRaises(ErroFonte):
            lineup_portos.ler_texto_itaqui("Programação - LINE UP\n02/12/2026\nsem navios", AGORA)
        with self.assertRaises(ErroFonte):
            lineup_portos.ler_texto_itaqui("outro documento", AGORA)

    def test_itaqui_data_antes_do_titulo(self):  # layout da EMAP desde 15/12/2026
        texto = "02/12/2026\n" + self.ITAQUI.replace("Programação - LINE UP\n02/12/2026\n", "Programação - LINE UP\n")
        navios, data_pdf, _ = lineup_portos.ler_texto_itaqui(texto, AGORA)
        self.assertEqual((data_pdf.isoformat(), len(navios)), ("2026-12-02", 4))

    def test_itaqui_modo_layout_sem_titulo_cai_para_plain(self):  # PDF de 15/12/2026: texto girado some no layout
        pdf = Pedido("itaqui_mapa", "https://www.portodoitaqui.com.br/_files/arquivos/x.pdf", ("application/pdf",),
                     contexto={"porto": "itaqui", "origem": "oficial"})
        # ordem do modo plain: data antes do título, números com espaço solto ("32, 24") contam como não lidos
        plain = ("02/12/2026\nProgramação - LINE UP\n" + self.ITAQUI.split("\n", 2)[2]
                 + "FUNDEADO 9000009 QUEBRADO 229,00 32, 24 80.499 12,22 10,79 11/12/26 5:18 16/1 2 18/12 D UREIA 10.000 W\n")
        modos = []

        def texto(raw, modo="layout"):
            modos.append(modo)
            return "Operação Operação" if modo == "layout" else plain
        with patch.object(lineup_portos, "_texto_pdf", side_effect=texto):
            regs = lineup_portos.normalizar(pdf, b"%PDF", AGORA)
        self.assertEqual(modos, ["layout", "plain"])
        disp = next(r for r in regs if "consulta_disponivel" in r["identidade"])
        self.assertTrue(str(disp["publicacao"]).startswith("2026-12-02"))
        self.assertEqual(disp["campos"]["linhas_nao_lidas"], 1)

    def test_itaqui_parcelas_somam_linhas_fora_do_padrao_contadas_e_data_do_pdf(self):
        texto = self.ITAQUI + (
            "ESPERADO 9000007 PARCELA 190,00 32,00 50.000 7,00 12,00 7/12/26 6:00 8/12 9/12 C SOJA 40.000 A T\n"
            "ESPERADO 9000007 PARCELA 2° ATRACAÇÃO 190,00 32,00 50.000 7,00 12,00 7/12/26 6:00 10/12 11/12 C SOJA 25.000 A T\n"
            "ESPERADO 9000008 NPK 190,00 32,00 50.000 7,00 12,00 7/12/26 6:00 8/12 9/12 D NPK 04-14-08 25.000 A T\n"
            "ESPERADO TBN A NOMEAR 190,00 32,00 50.000 7,00 12,00 9/12/26 6:00 10/12 11/12 C MILHO 60.000 A T\n"
            # navio no cais descarregando ureia e na fila para carregar soja: a soja conta
            "ATRACADO 9000010 DUPLO 190,00 32,00 50.000 7,00 12,00 1/12/26 6:00 2/12 3/12 D UREIA 30.000 A T\n"
            "ESPERADO 9000010 DUPLO 190,00 32,00 50.000 7,00 12,00 1/12/26 6:00 5/12 7/12 C SOJA 50.000 A T\n"
            "ESPERADO 9000011 SEM DATA C SOJA 10.000\n"
            "BERÇO 101 Loa: ESPERADO 9000012 PEQUENO 190,00 32,00 50.000 7,00 12,00 7/12/26 6:00 8/12 9/12 C SOJA 900 A\n")
        navios, _, nao_lidas = lineup_portos.ler_texto_itaqui(texto, AGORA)
        ns = {n["navio"]: n for n in navios}
        self.assertEqual(ns["PARCELA"]["toneladas"], Decimal("65000"))       # 2ª atracação = parcela somada
        self.assertEqual(sum(1 for n in navios if n["navio"] == "PARCELA"), 1)
        self.assertEqual((ns["NPK"]["fluxo"], ns["NPK"]["toneladas"]), ("importacao", Decimal("25000")))
        self.assertEqual(ns["A NOMEAR"]["toneladas"], Decimal("60000"))
        self.assertEqual((ns["DUPLO"]["fluxo"], ns["DUPLO"]["mercadoria"]), ("exportacao", "SOJA"))
        self.assertEqual(nao_lidas, 2)                    # "SEM DATA" e linha com prefixo fora do padrão: contadas
        # ponta a ponta: data do PDF vira data_publicacao e a espera é medida até o fim do dia do PDF
        pdf = Pedido("itaqui_mapa", "https://www.portodoitaqui.com.br/_files/arquivos/x.pdf", ("application/pdf",),
                     contexto={"porto": "itaqui", "origem": "oficial"})
        tres_dias = AGORA + timedelta(days=2)  # PDF de 02/12 ainda no prazo de frescor
        with patch.object(lineup_portos, "_texto_pdf", return_value=texto):
            regs = lineup_portos.normalizar(pdf, b"%PDF", tres_dias)
        disp = next(r for r in regs if "consulta_disponivel" in r["identidade"])
        self.assertTrue(all(str(r["publicacao"]).startswith("2026-12-02") for r in regs))
        self.assertEqual(disp["campos"]["linhas_nao_lidas"], 2)
        esp = next(r for r in regs if "espera_media|itaqui|exportacao|soja" in r["identidade"])
        # GRAO UM fundeado desde 30/11 18:00 -> espera até o fim de 02/12 (~2,2 dias), não até a coleta
        self.assertEqual(esp["valor"], "2.2")

    def test_itaqui_pagina_inicial_leva_ao_pdf(self):
        p = self.PS["itaqui"]
        self.assertEqual(lineup_portos.normalizar(p, b"<html></html>", AGORA), [])
        home = ('<a href="/_files/arquivos/tabua.pdf">Tábua de Maré</a>'
                '<a class="x" href="/_files/arquivos/Ab12_x.pdf" target="_blank"> <span>Mapa de Atracação</span></a>')
        (seg,) = lineup_portos.seguintes(p, home.encode(), AGORA)
        self.assertEqual(seg.url, "https://www.portodoitaqui.com.br/_files/arquivos/Ab12_x.pdf")
        self.assertEqual(seg.aceitar, ("application/pdf",))
        self.assertEqual(lineup_portos.seguintes(seg, b"%PDF", AGORA), [])
        self.assertEqual(lineup_portos.seguintes(self.PS["santos"], b"", AGORA), [])
        with self.assertRaises(ErroFonte):
            lineup_portos.seguintes(p, b'<a href="/_files/arquivos/tabua.pdf">Tabua</a>', AGORA)
        with self.assertRaises(ErroFonte):  # link para fora do porto não é seguido
            lineup_portos.seguintes(p, b'<a href="https://outro.site/x.pdf">Mapa de Atracacao</a>', AGORA)

    SFS = """Programação de Navios
Atualizado dia 03 - 12 - 2026 - 05:30
Navios Atracados
Pasta Navios IMO DUV LOA Boca Calado Berço Agência Chegada na barra Atracação ETS Operador Movimentação Produto Previsão (t.)
29584 DESERT OASIS 9543782 055310/2026 193,07 32,26 7,03 101 SEAPORT 19/11/2026 23:10 03/12/2026 15:52 05/12/2026 11:00 ZPORT CARGA MILHO 57.000,000
Navios Fundeados Internamente
Pasta Navios IMO DUV LOA Boca Calado Fundeadouro Agência Chegada na barra Fundeio ETS Operador Produto Previsão (t.)
29562 IONIC PLEIONE 9785354 054687/2026 228,90 35,00 12,80 F3 ALPHAMAR 21/11/2026 09:18 03/12/2026 10:32 A/C ZPORT CARGA MILHO 69.714,285
Navios Fundeados na Barra de São francisco do Sul
Pasta Navios na Barra IMO DUV LOA Boca Calado Berço Agência Anúncio Chegada na Barra Operador Movimentação Produto Previsão (t.)
29574 FEDERAL TYNE 9658903 054362/2026 189,99 32,26 11,20 102 CARGONAVE 30/10/2026 09:12 20/11/2026 06:00 LOGIMODAL DESCARGA URÉIA - FER / IND 44.140,000
29610 ANNE 9593294 056222/2026 190,00 32,26 7,10 101 LITORAL 21/11/2026 15:23 01/12/2026 06:00 LITORAL CARGA MILHO 50.000,000
29552 BERGE RYSY 1049285 050940/2026 199,99 32,24 10,27 201 MASTER 03/11/2026 16:06 16/11/2026 14:54 SEATRADE DESCARGA BOBINAS DE AÇO 41.452,740
Navios Anunciados para o Berços 101
Pasta Navios Esperados IMO DUV LOA Boca Calado Berço Agência Tipo Anúncio ETA Operador Movimentação Produto Previsão (t.)
29596 MYTIKAS 1025992 055252/2026 228,90 32,26 7,00 101 LITORAL GRANELEIRO 16/11/2026 09:44 05/12/2026 11:00 LITORAL CARGA SOJA 68.000,000
CAPE AGULHAS 1096226 179,99 32,00 A/C 201 SEATRADE CARGA GERAL 13/11/2026 17:44 10/12/2026 11:00 SEATRADE CARGA MADEIRA 15.000,000
Navios Desatracados
Pasta Navios Desatracados IMO DUV LOA Boca Calado Berço Agência Chegada na Barra Atracação Desatracação Operador Movimentação Produto Previsão (t.)
29562 IONIC PLEIONE 9785354 054687/2026 228,90 35,00 12,80 101 ALPHAMAR 21/11/2026 09:18 28/11/2026 05:34 03/12/2026 09:10 ZPORT CARGA MILHO 69.714,285
"""

    def test_sfs_pdf_secoes_fila_e_desatracado(self):
        ns = {n["navio"]: n for n in lineup_portos.ler_texto_sfs(self.SFS, AGORA)}
        self.assertNotIn("DESERT OASIS", ns)    # atracado
        self.assertNotIn("IONIC PLEIONE", ns)   # aparece como desatracado
        self.assertEqual((ns["ANNE"]["fluxo"], ns["ANNE"]["toneladas"]), ("exportacao", Decimal("50000.000")))
        self.assertEqual(ns["ANNE"]["chegada"].day, 1)            # chegada na barra, não o anúncio
        self.assertEqual(ns["MYTIKAS"]["chegada"].day, 5)         # ETA
        self.assertEqual(ns["CAPE AGULHAS"]["mercadoria"], "MADEIRA")  # "CARGA GERAL" do tipo não confunde
        self.assertEqual(ns["FEDERAL TYNE"]["fluxo"], "importacao")
        self.assertEqual(lineup_portos.classificar(ns["FEDERAL TYNE"]["mercadoria"], "DISCHARGE"),
                         ("importacao", "fertilizantes"))

    def test_sfs_desatualizado_e_sem_secoes(self):
        velho = self.SFS.replace("03 - 12 - 2026", "20 - 11 - 2026")
        self.assertIsNone(lineup_portos.ler_texto_sfs(velho, AGORA))
        with self.assertRaises(ErroFonte):
            lineup_portos.ler_texto_sfs("Atualizado dia 03 - 12 - 2026 - 05:30\nNavios Atracados\n", AGORA)
        with self.assertRaises(ErroFonte):
            lineup_portos.ler_texto_sfs("sem data", AGORA)
        self.assertEqual(self.PS["sao_francisco_do_sul"].aceitar, ("application/pdf",))

    def test_pagina_sem_tabela_falha_fechado(self):
        with self.assertRaises(ErroFonte):
            lineup_portos.normalizar(self.PS["santos"], b"<html>em manutencao</html>", AGORA)
        with self.assertRaises(ErroFonte):
            lineup_portos.normalizar(self.PS["paranagua"], appa({"PROGRAMADOS": []}), AGORA)

    def test_tonelagem_absurda_falha(self):
        with self.assertRaises(ErroFonte):
            lineup_portos.normalizar(self.PS["santos"], santos(
                [("A", "01/12/2026", "EMB", "MILHO", "9000000", "T")]), AGORA)


if __name__ == "__main__":
    unittest.main()
