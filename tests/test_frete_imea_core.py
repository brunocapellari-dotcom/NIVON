"""Publicações fictícias. Executa a seleção e a regra da visão em SQLite."""
import json
import re
import sqlite3
import unittest
from datetime import date
from pathlib import Path

from nivon.carga import edicao_boletim as edicao
from nivon.nucleo import config
from nivon.terminal import boletim


class Core(unittest.TestCase):
    def test_vintages_e_regra(self):
        sql = (Path(__file__).parents[1] / "sql/bigquery/050_frete_imea.sql").read_text()
        # Adaptar apenas o dialeto de datas, JSON e nomes de tabela.
        sql = sql.split(" AS\nWITH", 1)[1]
        sql = re.sub(r"`[^`]+nivon_observacoes`", "raw", "WITH" + sql)
        sql = re.sub(r"EXTRACT\((\w+) FROM data\)", r"calendario('\1', data)", sql)
        sql = sql.replace("DATE '", "'").replace("JSON_VALUE", "json_extract")
        sql = sql.replace("CAST(5 AS NUMERIC)", "5.0")
        con = sqlite3.connect(":memory:")
        self.addCleanup(con.close)
        con.row_factory = sqlite3.Row

        def calendario(campo, valor):
            d = date.fromisoformat(valor)
            return dict(ISOWEEK=d.isocalendar().week, ISOYEAR=d.isocalendar().year,
                        MONTH=d.month, YEAR=d.year)[campo]

        con.create_function("calendario", 2, calendario)
        con.execute("CREATE TABLE raw(campos, data_publicacao, data_referencia, data_coleta, "
                    "valor, unidade, fingerprint, natureza, dataset_id)")

        def inserir(ent, dia, v, coleta=1):
            campos = dict(fonte="imea", serie="imea.frete_graos", entidade=ent)
            con.execute("INSERT INTO raw VALUES (?, ?, ?, ?, ?, 'R$/t', 'x', 'INFORMADO', 'IMEA_INDICADORES_BOLETIM')",
                        (json.dumps(campos), dia, dia, coleta, v))

        for n, v in enumerate([277, 262, 291, 300], 1):
            inserir("imea_sorriso_miritituba", f"2021-01-0{n}", v)
        for ent in ("sorriso", "imea_campo_novo_do_parecis"):
            for dest, v in zip(("santos", "paranagua", "rondonopolis"), (161, 165, 166)):
                inserir(f"{ent}_{dest}", "2021-01-01", v)
        inserir("imea_campo_novo_do_parecis_porto_velho", "2021-01-01", 161)
        inserir("imea_campo_novo_do_parecis_porto_velho", "2021-01-02", 166)
        inserir("imea_campo_novo_do_parecis_porto_velho", "2021-01-02", None, 2)
        inserir("imea_campo_novo_do_parecis_porto_velho", "2021-01-02", None, 2)
        inserir("sapezal_porto_velho", "2021-01-01", 999, 9)  # cotação própria de Sapezal não é usada
        inserir("outra_rota", "2021-01-02", 200)
        def semanal(ent, dia, valor, coleta):
            campos = dict(fonte="fretes_informados", serie="fretes_informados.frete_semanal",
                          entidade=ent, regra="imea_frete_v1")
            con.execute("INSERT INTO raw VALUES (?, ?, ?, ?, ?, 'R$/t', 'x', 'INFORMADO', "
                        "'FRETES_INFORMADOS_SEMANAL_XLSX')", (json.dumps(campos), dia, dia, coleta, valor))

        for dia in ("2021-01-01", "2021-01-02"):
            semanal("sapezal|porto_velho", dia, 300, 3)
        linhas = con.execute(sql.rstrip(";\n") + " ORDER BY data").fetchall()
        self.assertEqual(len(linhas), 12)
        for origem in ("sorriso", "campo_novo_do_parecis"):
            self.assertEqual({r["destino"]: r["valor"] for r in linhas if r["origem"] == origem},
                             {"santos_guaruja": 165, "paranagua": 165, "rondonopolis": 170})
        self.assertEqual([r["valor"] for r in linhas if r["origem"] == "sapezal"], [165, 300])  # IMEA vazio: vale o informado
        sapezal = next(r for r in linhas if r["origem"] == "sapezal")
        self.assertEqual([sapezal[k] for k in ("entidade", "valor_original", "spread", "origem_original",
                                               "natureza", "tipo_registro")],
                         ["sapezal_porto_velho", 161, None, "campo_novo_do_parecis", "ESTIMADO",
                          "referencia_outra_origem"])
        sinop = [r for r in linhas if r["origem"] == "sinop"]
        self.assertEqual([r["valor"] for r in sinop], [260, 245, 275, 280])
        self.assertEqual((sinop[0]["ano_iso"], sinop[0]["semana_iso"]), (2020, 53))
        self.assertEqual((sinop[0]["natureza"], sinop[0]["tipo_registro"]), ("ESTIMADO", "calculado_spread"))

        self.assertEqual([(r["origem"], r["data"]) for r in linhas if r["fonte"] != "imea"], [("sapezal", "2021-01-02")])
        semanal("sinop|itaituba", "2025-01-01", 250, 2)
        semanal("sinop|itaituba", "2025-01-01", 240, 1)
        semanal("sorriso|paranagua", "2025-01-02", 162, 1)
        semanal("sapezal|porto_velho", "2025-01-03", 280, 1)
        novas = [r for r in con.execute(sql) if r["data"].startswith("2025")]
        self.assertEqual(len(novas), 3)
        for r in novas:
            self.assertEqual(r["fonte"], "fretes_informados")
            self.assertIsNone(r["valor_original"])
        campos = ("entidade", "valor", "valor_arredondado", "spread", "origem_original", "natureza", "tipo_registro")
        self.assertEqual({tuple(r[k] for k in campos) for r in novas}, {
            ("imea_sorriso_miritituba", 250, 270, -20, "sorriso", "ESTIMADO", "calculado_spread"),
            ("sorriso_paranagua", 162, 162, None, "sorriso", "INFORMADO", "observado_arredondado"),
            ("sapezal_porto_velho", 280, 280, None, "sapezal", "INFORMADO", "observado_arredondado"),
        })

    def test_contingencia_independente_por_rota(self):
        d = date(2026, 12, 15)
        obs = [dict(serie="imea.frete_graos", entidade=ent, data_referencia=date(2026, 12, dia),
                    valor="165", natureza="INFORMADO") for ent, dia in
               [("sorriso_santos", 15), ("sorriso_paranagua", 5), ("sapezal_porto_velho", 4)]]
        dados = config.carregar()
        itens = boletim.montar(d, obs, fontes_ok_hoje={"imea"}, dados=dados, modulos=["fretes"])
        edicao.atualizar_fretes(itens, obs, d, dados, {"imea"})
        tags = {i["entidade"]: i["etiqueta"] for i in itens}
        self.assertEqual(tags["sapezal_porto_velho"], "Atualizado em 04/12")
        self.assertIsNone(tags["sorriso_paranagua"])
        tabela = edicao._tabela_fretes(itens, str).split("<tbody>")[1].split("</tbody>")[0]
        self.assertIn("sem cotação", tabela.split("Sapezal")[1])
        self.assertNotIn("Atualizado em", tabela)

    def test_boletim_consulta_somente_a_visao_para_frete(self):
        from unittest.mock import Mock

        cliente = Mock()
        d = date(2026, 12, 15)
        cliente.query.return_value.result.return_value = [
            dict(entidade="imea_sorriso_miritituba", data=date(2026, 12, 11), valor=260, natureza="ESTIMADO")]
        obs = edicao.consultar_observacoes("p", "nivon_raw", d, ["imea.frete_graos"], cliente=cliente, sdk=Mock())
        cliente.query.assert_called_once()
        self.assertIn("nivon_core.frete_imea", cliente.query.call_args.args[0])
        itens = boletim.montar(d, obs, fontes_ok_hoje={"imea"}, modulos=["fretes"])
        html = edicao._tabela_fretes(itens, str)
        self.assertIn("R$ 260", html)
        self.assertIn("<small>est.</small>", html)
