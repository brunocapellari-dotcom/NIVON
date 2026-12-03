"""Secex (ComexStat), ANP diesel e line-up de portos com dados artificiais."""
import json
import unittest
from datetime import datetime, timezone

from nivon.fontes import anp_lpc, comexstat, lineup_portos
from nivon.fontes.base import ErroFonte, Pedido
from nivon.fontes.html_tabelas import chave, registros, tabelas

AGORA = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)


def por_id(regs):
    return {r["identidade"]: r for r in regs}


class Secex(unittest.TestCase):
    def test_pedidos_um_por_ano(self):
        ps = comexstat.pedidos(AGORA)
        anos = [json.loads(p.corpo)["period"] for p in ps if p.metodo == "POST"]
        self.assertEqual(anos, [{"from": "2025-11", "to": "2025-12"}, {"from": "2026-01", "to": "2026-12"}])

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
        r = anp_lpc.normalizar(self.P, csv_anp(linhas), AGORA)
        self.assertEqual(len(r), 1)
        self.assertEqual((r[0]["identidade"], r[0]["valor"], r[0]["campos"]["postos"]),
                         ("anp.diesel_s10|MT|2026-11-28", "7.420", 5))
        self.assertEqual(r[0]["campos"]["semana_inicio"], "2026-11-22")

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
        r = por_id(lineup_portos.normalizar(self.PS["santarem"], raw, AGORA))
        k = lambda serie, e: r[f"portos_agencia.{serie}|santarem|{e}|2026-12-03"]["valor"]
        self.assertEqual(k("navios", "exportacao|milho"), "2")
        self.assertEqual(k("tonelagem", "exportacao|milho"), "65000")
        self.assertEqual(k("espera_media", "exportacao|milho"), "2.2")  # 01/12 00h -> 03/12 06h
        self.assertEqual(k("tonelagem", "importacao|fertilizantes"), "26279")
        self.assertEqual(r["portos_agencia.consulta_disponivel|santarem|2026-12-03"]["valor"], "1")
        self.assertFalse(any(i.startswith("portos.") for i in r))  # agência nunca vira série oficial
        self.assertEqual(r["portos_agencia.navios|santarem|exportacao|milho|2026-12-03"]["campos"]["origem"], "agencia")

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

    def test_serveporto_desatualizado_nao_vira_fila_vazia(self):
        raw = serveporto([("Viola", "Corn", "45.000", "", "03/02/2017", "03/02/2017", "08/02/2017")])
        r = lineup_portos.normalizar(self.PS["vila_do_conde"], raw, AGORA)
        self.assertEqual(len(r), 1)
        self.assertEqual((r[0]["campos"]["serie"], r[0]["valor"], r[0]["campos"]["motivo"]),
                         ("portos_agencia.consulta_disponivel", "0", "line-up desatualizado"))
        with self.assertRaises(ErroFonte):
            lineup_portos.normalizar(self.PS["santarem"], b"<html>nada</html>", AGORA)

    def test_itaqui_suspenso_e_retorno_da_tabela(self):
        aviso = "<html><p>A consulta de navios voltará em breve.</p></html>".encode()
        r = lineup_portos.normalizar(self.PS["itaqui"], aviso, AGORA)
        self.assertEqual([(x["identidade"], x["valor"]) for x in r],
                         [("portos.consulta_disponivel|itaqui|2026-12-03", "0")])
        tabela = ("<table><tr><th>Berço</th><th>Navio</th><th>Carga</th><th>Quantidade</th><th>ETA</th></tr>"
                  "<tr><td>103</td><td>N1</td><td>SOJA</td><td>66.000</td><td>01/12/2026 06:00</td></tr>"
                  "<tr><td>106</td><td>N2</td><td>FERTILIZANTES</td><td>30.000</td><td>02/12/2026 06:00</td></tr>"
                  "</table>").encode()
        r = por_id(lineup_portos.normalizar(self.PS["itaqui"], tabela, AGORA))
        self.assertEqual(r["portos.tonelagem|itaqui|exportacao|soja|2026-12-03"]["valor"], "66000")
        self.assertEqual(r["portos.navios|itaqui|importacao|fertilizantes|2026-12-03"]["valor"], "1")
        self.assertEqual(r["portos.consulta_disponivel|itaqui|2026-12-03"]["valor"], "1")
        with self.assertRaises(ErroFonte):
            lineup_portos.normalizar(self.PS["itaqui"], b"<html>layout novo</html>", AGORA)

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
