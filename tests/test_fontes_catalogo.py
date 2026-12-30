"""Catálogo único config/fontes.yaml: direitos, modo de distribuição e coerência com o coletor."""
import json
import unittest
from pathlib import Path

from nivon.carga.registro_fontes import FONTES
from nivon.nucleo import config

RAIZ = Path(__file__).resolve().parents[1]


class Catalogo(unittest.TestCase):
    def setUp(self):
        self.d = config.carregar()

    def test_padrao_interno_e_override_por_ambiente(self):
        self.assertEqual(self.d["modo_distribuicao"], "interno")
        self.assertEqual(config.modo_distribuicao(env={}), "interno")
        self.assertEqual(config.modo_distribuicao(env={"NIVON_MODO_DISTRIBUICAO": "externo"}), "externo")
        with self.assertRaises(config.ErroCatalogo):
            config.modo_distribuicao(env={"NIVON_MODO_DISTRIBUICAO": "publico"})

    def test_externo_oculta_uso_interno_ia(self):
        for sid in ("cepea.soja_paranagua", "cepea.premio_paranagua", "cbot.soja_c1", "ice.cafe_c2",
                    "b3.etanol", "brent.brent_c1", "dolar_fechamento.usd_brl_17h",
                    # SEG-007: dado informado pelo dono (fretes de transportadoras) nunca sai no modo externo
                    "fretes_informados.frete_mercado", "fretes_informados.frete_historico"):
            self.assertTrue(config.exibivel(sid, "interno"), sid)
            self.assertFalse(config.exibivel(sid, "externo"), sid)
        for sid in ("imea.paridade_soja_mt", "bcb.ptax_venda", "ana.cota_16030000", "anp.diesel_s10",
                    "conab.progresso_safra", "usda.crop_progress",
                    "argentina.progresso_ar", "antt.tu_rondonopolis_santos"):
            self.assertTrue(config.exibivel(sid, "externo"), sid)

    def test_cepea_sempre_uso_interno(self):
        self.assertEqual(self.d["fontes"]["cepea"]["direito_uso"], "uso_interno_ia")

    def test_quatro_estacoes_ana(self):
        estacoes = {s["estacao"] for s in self.d["fontes"]["ana"]["series"].values()}
        self.assertEqual(estacoes, {"16030000", "15400000", "17730000", "17900000"})

    def test_grade_semanal(self):
        m = self.d["boletim"]["modulos"]
        for diario in ("resumo_mercado", "noticias", "hidrologia"):
            self.assertEqual(m[diario]["dias"], ["seg", "ter", "qua", "qui", "sex"])
        self.assertEqual(m["clima"]["dias"], ["seg", "qui"])
        # fretes voltou na terça com histórico da tabela do Bruno + IMEA + MDF-e (Bruno, 04/12/2026 noite)
        for terca in ("portos", "combustiveis", "fretes"):
            self.assertEqual(m[terca]["dias"], ["ter"])
        # Comércio Exterior (Secex) é dado mensal: sai com o Especial Mensal (dono, 17/12/2026)
        self.assertEqual(m["exportacao"]["dias"], ["especial_mensal"])
        self.assertNotIn("anec.embarque_semanal", m["exportacao"]["itens"])   # ANEC foi para o Line-up
        self.assertIn("anec.embarque_semanal", m["portos"]["itens"])
        self.assertEqual(m["safra_brasil"]["dias"], ["qua"])
        self.assertEqual(m["safra_eua_argentina"]["dias"], ["sex"])
        self.assertEqual(self.d["boletim"]["especial_mensal"]["dia"], 15)
        self.assertEqual(m["fluxo_rodoviario"]["dias"], ["especial_mensal"])  # MDF-e é mensal

    def test_fontes_ativas_batem_com_o_coletor(self):
        do_catalogo = {c for f in self.d["fontes"].values() if f["situacao"] == "ativa" for c in f["coletor"]}
        self.assertEqual(do_catalogo, set(FONTES))

    def test_validacao_recusa_uso_interno_exibivel(self):
        ruim = json.loads(json.dumps(self.d))
        ruim["direitos_exibiveis_externo"].append("uso_interno_ia")
        with self.assertRaises(config.ErroCatalogo):
            config.validar(ruim)

    def test_validacao_recusa_informado_bruno_exibivel(self):  # SEG-007
        self.assertNotIn("informado_bruno", self.d["direitos_exibiveis_externo"])
        ruim = json.loads(json.dumps(self.d))
        ruim["direitos_exibiveis_externo"].append("informado_bruno")
        with self.assertRaises(config.ErroCatalogo):
            config.validar(ruim)

    def test_serie_informada_nunca_exibivel_externo_mesmo_com_catalogo_adulterado(self):
        informadas = [sid for sid, s in config.series(self.d).items() if s["direito_uso"] == "informado_bruno"]
        self.assertTrue(informadas)
        ruim = json.loads(json.dumps(self.d))
        ruim["direitos_exibiveis_externo"].append("informado_bruno")  # sem passar por validar()
        for sid in informadas:
            self.assertFalse(config.exibivel(sid, "externo"), sid)
            self.assertFalse(config.exibivel(sid, "externo", ruim), sid)
            self.assertTrue(config.exibivel(sid, "interno"), sid)
            self.assertTrue(config.exibivel(sid, "interno", ruim), sid)

    def test_item_do_boletim_sem_serie_e_recusado(self):
        ruim = json.loads(json.dumps(self.d))
        ruim["boletim"]["modulos"]["hidrologia"]["itens"].append("ana.cota_99999999")
        with self.assertRaises(config.ErroCatalogo):
            config.validar(ruim)


if __name__ == "__main__":
    unittest.main()
