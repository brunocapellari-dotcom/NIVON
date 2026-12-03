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


class Lineup(unittest.TestCase):
    PS = {p.chave: p for p in lineup_portos.pedidos(AGORA)}

    def test_html_tabelas_primeiro_nivel_e_cabecalho(self):
        t = tabelas("<table><tr><td>A</td><td>B<table><tr><td>x</td></tr></table></td></tr>"
                    "<tr><td>1</td><td>2</td></tr></table>")
        self.assertEqual(len(t), 1)
        self.assertEqual(chave("Cheg/Arrival d/m/y"), "cheg_arrival_d_m_y")
        self.assertEqual(registros(t[0], {"a"}), [{"a": "1", "b": "2"}])

    def test_produto(self):
        self.assertEqual(lineup_portos.produto("FARELO DE SOJA"), "farelo_soja")
        self.assertEqual(lineup_portos.produto("ÓLEO DE SOJA"), "oleo_soja")
        self.assertEqual(lineup_portos.produto("SOJA EM GRÃOS"), "soja")
        self.assertEqual(lineup_portos.produto("AÇÚCAR VHP"), "acucar")
        self.assertIsNone(lineup_portos.produto("FERTILIZANTES"))

    def test_santos_so_embarque_e_espera(self):
        raw = santos([
            ("A", "01/12/2026 06:00:00", "EMB", "MILHO A GRANEL", "60000", "T1"),
            ("B", "05/12/2026", "EMB", "MILHO A GRANEL", "70000", "T1"),
            ("C", "01/12/2026", "DESC", "MILHO A GRANEL", "10000", "T2"),
            ("D", "01/12/2026", "EMB DESC", "SOJA A GRANEL SOJA", "1 2", "T3"),
            ("E", "01/01/2024", "EMB", "SOJA A GRANEL", "50000", "T3"),
        ])
        r = por_id(lineup_portos.normalizar(self.PS["santos"], raw, AGORA))
        self.assertEqual(r["portos.navios|santos|milho|2026-12-03"]["valor"], "2")
        self.assertEqual(r["portos.tonelagem|santos|milho|2026-12-03"]["valor"], "130000")
        self.assertEqual(r["portos.espera_media|santos|milho|2026-12-03"]["valor"], "2.0")
        self.assertEqual(r["portos.navios|santos|soja|2026-12-03"]["valor"], "1")
        self.assertIsNone(r["portos.espera_media|santos|soja|2026-12-03"]["valor"])  # chegada de 2024 = lixo
        self.assertEqual(r["portos.navios|santos|cafe|2026-12-03"]["valor"], "0")
        self.assertEqual(r["portos.navios|santos|milho|2026-12-03"]["natureza"], "INFERIDO")

    def test_appa_secoes_exportacao(self):
        raw = appa({
            "PROGRAMADOS": [("N1", "Exp", "SOJA EM GRAOS", "", "60.000,000 Tons.")],
            "AO LARGO": [("N2", "Exp", "FARELO DE SOJA", "29/11/2026 06:00", "40.000,000 Tons."),
                         ("N3", "Imp", "FERTILIZANTES", "29/11/2026 06:00", "30.000,000 Tons.")],
            "ESPERADOS": [("N4", "Exp", "SOJA EM GRAOS", "", "66.000,000 Tons.")],
            "ATRACADOS": [("N5", "Exp", "SOJA EM GRAOS", "20/11/2026 06:00", "70.000,000 Tons.")],
        })
        r = por_id(lineup_portos.normalizar(self.PS["paranagua"], raw, AGORA))
        self.assertEqual(r["portos.navios|paranagua|soja|2026-12-03"]["valor"], "2")
        self.assertEqual(r["portos.tonelagem|paranagua|soja|2026-12-03"]["valor"], "126000.000")
        self.assertEqual(r["portos.espera_media|paranagua|farelo_soja|2026-12-03"]["valor"], "4.0")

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
