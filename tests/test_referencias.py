import json
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from nivon.nucleo import referencias as r


class Cotas(unittest.TestCase):
    def test_quatro_estacoes_sem_valor_inventado(self):
        d = r.cotas_ana()
        self.assertEqual(set(d["estacoes"]), {"16030000", "15400000", "17730000", "17900000"})

    def test_valor_sem_fonte_recusado(self):
        d = r.cotas_ana()
        d["estacoes"]["16030000"]["cotas"]["estiagem"]["cota_cm"] = 300
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "c.yaml"
            p.write_text(json.dumps(d))
            with self.assertRaises(r.ErroReferencia):
                r.cotas_ana(p)


class Fretes(unittest.TestCase):
    def test_nove_rotas_prioritarias(self):
        d = r.fretes()
        prio = {"sorriso_rondonopolis", "sorriso_dom_aquino", "sorriso_itiquira", "sorriso_alto_araguaia",
                "sorriso_uberaba", "sorriso_paranagua", "sorriso_santos", "sinop_miritituba", "sapezal_porto_velho"}
        self.assertEqual(set(d["rotas_prioritarias"]["ids"]), prio)
        self.assertEqual(set(d["rotas"]), prio)                 # as 6 rotas anteriores continuam todas
        self.assertEqual(d["rotas"]["sinop_miritituba"]["destino"], "Itaituba (Miritituba)/PA")
        for rid in ("sorriso_dom_aquino", "sorriso_itiquira", "sorriso_alto_araguaia"):
            x = d["rotas"][rid]                                 # sem fonte: nada inventado
            self.assertEqual((x["origem"], x["distancia_km"], x["pedagio_rs_eixo"], x["pedagio"]["pracas"]),
                             ("Sorriso/MT", None, None, None))
            self.assertIsNone(r.piso_antt_rs_t(rid, "rodotrem_9_eixos", "graneleiro", d))
            self.assertIsNone(r.pedagio_rs_t(rid, "rodotrem_9_eixos", "graneleiro", d))

    def test_rota_extra_aceita_e_prioritaria_nao_some(self):
        def grava(d):
            f = tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False)
            json.dump(d, f)
            f.close()
            return f.name
        d = r.fretes()
        d["rotas"]["querencia_palmeirante"] = dict(d["rotas"]["sorriso_dom_aquino"], origem="Querência/MT",
                                                   destino="Palmeirante/TO")
        self.assertIn("querencia_palmeirante", r.fretes(grava(d))["rotas"])   # histórica extra não é descartada
        for mudar in (lambda d: d["rotas"].pop("sorriso_itiquira"),
                      lambda d: d["rotas_prioritarias"]["ids"].pop(),
                      lambda d: d.pop("rotas_prioritarias"),
                      lambda d: d["rotas"]["sorriso_itiquira"].update(pedagio_rs_eixo=10,
                                                                      fonte_pedagio={"fonte": "x", "data": "y",
                                                                                     "classe": "OBSERVADO"}),
                      lambda d: d["rotas"]["sorriso_itiquira"].update(destino=None)):
            d = r.fretes()
            mudar(d)
            with self.subTest(), self.assertRaises(r.ErroReferencia):
                r.fretes(grava(d))

    def test_tres_veiculos_antt(self):
        v = r.fretes()["veiculos_antt"]
        self.assertEqual({k: x["eixos"] for k, x in v.items()},
                         {"carreta_6_eixos": 6, "bitrem_7_eixos": 7, "rodotrem_9_eixos": 9})

    def test_rodotrem_carga_liquida_informada(self):
        v = r.fretes()["veiculos_antt"]["rodotrem_9_eixos"]
        self.assertEqual((v["pbtc_t"], v["capacidade_liquida_t"]), (74, {"cacamba": 47, "graneleiro": 49}))
        self.assertEqual(v["fonte_capacidade"]["fonte"], "informado_bruno")
        self.assertEqual(v["fonte_capacidade"]["classe"], "INFORMADO")

    def test_coeficientes_portaria_suroc_22_2026(self):
        ref = r.fretes()
        self.assertIn("SUROC/ANTT nº 22", ref["piso_antt"]["resolucao"])
        self.assertEqual({k: (x["ccd_rs_km"], x["cc_rs"]) for k, x in ref["veiculos_antt"].items()},
                         {"carreta_6_eixos": (7.5641, 680.01), "bitrem_7_eixos": (8.2316, 820.34),
                          "rodotrem_9_eixos": (9.4318, 908.91)})

    def test_piso_real_e_pedagio_pendente(self):
        # (9,4318 × 2006 + 908,91) / 49 = 404,68 ; / 47 = 421,90
        self.assertEqual(r.piso_antt_rs_t("sorriso_santos", "rodotrem_9_eixos", "graneleiro"), Decimal("404.68"))
        self.assertEqual(r.piso_antt_rs_t("sorriso_santos", "rodotrem_9_eixos", "cacamba"), Decimal("421.90"))
        c = r.custos_rota("sorriso_santos")["rodotrem_9_eixos"]["graneleiro"]
        self.assertEqual(c["classe_piso"], "ESTIMADO")  # distância OSRM é estimada
        self.assertIsNone(c["pedagio_rs_t"])

    def test_calculo_com_insumos(self):
        ref = r.fretes()
        ref["rotas"]["sorriso_santos"].update(distancia_km=2000, pedagio_rs_eixo=100)
        ref["veiculos_antt"]["rodotrem_9_eixos"].update(ccd_rs_km=7.5, cc_rs=500)
        # (7,5 × 2000 + 500) / 49 t = 316,33 ; / 47 t = 329,79 ; pedágio 100 × 9 / 49 = 18,37
        self.assertEqual(r.piso_antt_rs_t("sorriso_santos", "rodotrem_9_eixos", "graneleiro", ref), Decimal("316.33"))
        self.assertEqual(r.piso_antt_rs_t("sorriso_santos", "rodotrem_9_eixos", "cacamba", ref), Decimal("329.79"))
        self.assertEqual(r.pedagio_rs_t("sorriso_santos", "rodotrem_9_eixos", "graneleiro", ref), Decimal("18.37"))
        ref["rotas"]["sorriso_santos"]["distancia_km"] = None
        self.assertIsNone(r.piso_antt_rs_t("sorriso_santos", "bitrem_7_eixos", "graneleiro", ref))
        with self.assertRaises(r.ErroReferencia):
            r.piso_antt_rs_t("sorriso_santos", "rodotrem_9_eixos", "sider", ref)

    def test_coeficiente_sem_resolucao_recusado(self):
        import json, tempfile
        d = r.fretes()
        for mudar in (lambda d: d["piso_antt"].update(url=None),
                      lambda d: d["veiculos_antt"]["bitrem_7_eixos"]["fonte_capacidade"].update(classe=None),
                      lambda d: d["rotas"]["sorriso_santos"].update(fonte_distancia=None),
                      lambda d: d["rotas"]["sorriso_santos"].update(pedagio_rs_eixo=50),
                      lambda d: d["veiculos_antt"]["rodotrem_9_eixos"]["capacidade_liquida_t"].update(graneleiro=74)):
            d = r.fretes()
            mudar(d)
            with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
                json.dump(d, f)
            with self.subTest(), self.assertRaises(r.ErroReferencia):
                r.fretes(f.name)

    def test_entrada_csv_vazio_vira_none(self):
        csv = b"rota_id,data_referencia,frete_mercado_rs_t,informante\n" \
              b"sorriso_santos,2026-12-08,\"345,50\",Bruno\nsinop_miritituba,2026-12-08,,Bruno\n"
        obs = r.ler_entrada_fretes(csv)
        self.assertEqual(obs[0]["valor"], Decimal("345.50"))
        self.assertIsNone(obs[1]["valor"])
        self.assertEqual(obs[0]["classe"], "INFORMADO")
        self.assertEqual(obs[0]["data_referencia"], date(2026, 12, 8))

    def test_entrada_invalida(self):
        cab = b"rota_id,data_referencia,frete_mercado_rs_t,informante\n"
        for corpo in (b"x,2026-12-08,10,B\n", b"sorriso_santos,08/12/2026,10,B\n",
                      b"sorriso_santos,2026-12-08,0,B\n", b"sorriso_santos,2026-12-08,10,B\nsorriso_santos,2026-12-08,11,B\n"):
            with self.assertRaises(r.ErroReferencia):
                r.ler_entrada_fretes(cab + corpo)


class CadastroAgroindustrial(unittest.TestCase):
    def setUp(self):
        self.d = r.cadastro_agroindustrial()
        self.ev = {e["id"]: e for e in self.d["evidencias"]}

    def _recusa(self, d):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "c.yaml"
            p.write_text(json.dumps(d))
            with self.assertRaises(r.ErroReferencia):
                r.cadastro_agroindustrial(p)

    def test_todas_as_linhas_do_csv_rastreadas_uma_vez(self):
        linhas = [e["linha_csv"] for e in self.d["evidencias"]] + [x["linha_csv"] for x in self.d["lacunas"]]
        self.assertEqual(sorted(linhas), list(range(345)))

    def test_linha_sem_rastreio_recusada(self):
        self.d["lacunas"].pop()
        self._recusa(self.d)

    def test_duplicata_recusada(self):
        e = dict(self.d["evidencias"][0], id="E999", linha_csv=345)
        self.d["evidencias"].append(e)
        self.d["origem"]["linhas_evidencias"] = 346
        self._recusa(self.d)

    def test_ausencia_nunca_vira_zero(self):
        self.d["evidencias"][0]["valor"] = "0"
        self._recusa(self.d)

    def test_sem_valor_so_em_quarentena(self):
        self.assertEqual([e["id"] for e in self.ev.values() if e["valor"] is None], ["E041"])
        self.assertEqual(self.ev["E041"]["classificacao"], "QUARENTENA")
        self.assertIn("498 milhões", self.ev["E041"]["trecho"])  # não inferir "mil"

    def test_homologado_exige_conferencia(self):
        e = self.ev["E004"]
        self.assertEqual(e["classificacao"], "HOMOLOGADO_OPERACIONAL")
        e["verificacao"] = {"status": "nao_conferida", "em": None, "como": None}
        self._recusa(self.d)

    def test_fonte_nivel_d_nao_homologa(self):
        e = self.ev["E000"]  # ADM 6.500 t/dia, reprodução de 2011
        self.assertEqual(e["classificacao"], "PENDENTE")
        e["classificacao"] = "HOMOLOGADO_OPERACIONAL"
        e["verificacao"] = {"status": "conferida", "em": "2026-12-11", "como": "x"}
        self._recusa(self.d)

    def test_corte_500_so_em_t_dia(self):
        pequenos = [e for e in self.ev.values() if e["classificacao"] == "ABAIXO_DO_CORTE"]
        self.assertEqual(len(pequenos), 6)
        self.assertTrue(all(e["unidade_medida"] == "t/dia" and Decimal(e["valor"]) < 500 for e in pequenos))
        e = self.ev["E053"]  # Alvorada 525 mil t/ano: não converter para dia
        e["classificacao"] = "ABAIXO_DO_CORTE"
        self._recusa(self.d)

    def test_divergencia_simetrica_e_mantida(self):
        self.assertEqual(self.ev["E005"]["divergente_com"], ["E006"])
        self.assertEqual(self.ev["E006"]["divergente_com"], ["E005"])
        self.ev["E006"]["divergente_com"] = []
        self._recusa(self.d)

    def test_correcao_aplicada_e_original_preservado(self):
        e = self.ev["E008"]  # 3tentos Vera 3.000 t/dia = antes da expansão para 4.800
        self.assertEqual((e["tipo_capacidade"], e["classificacao"]), ("historica", "HOMOLOGADO_HISTORICO"))
        self.assertEqual(e["correcoes"][0]["de"], "instalada")
        e["tipo_capacidade"] = "instalada"
        self._recusa(self.d)

    def test_capacidades_nunca_somadas(self):
        c = r.capacidades_por_unidade(self.d)
        self.assertEqual(set(c["cofco_rondonopolis"]), {"HOMOLOGADO_OPERACIONAL"})  # projeções divergentes não publicam
        ald = c["ald_nova_marilandia"]  # atual e projetada lado a lado, nunca somadas
        self.assertEqual([x["valor"] for x in ald["HOMOLOGADO_OPERACIONAL"]], [Decimal("335000")])
        self.assertEqual([(x["valor"], x["natureza"]) for x in ald["HOMOLOGADO_PROJETADO"]],
                         [(Decimal("900000"), "PROJETADO")])
        self.assertNotIn("adm_rondonopolis", c)

    def test_sem_periodo_nao_homologa(self):
        e = self.ev["E068"]  # "358 mil toneladas" de DDGS: a fonte não diz por ano
        self.assertEqual((e["classificacao"], e["unidade_medida"]), ("PENDENTE", "t"))
        e["classificacao"] = "HOMOLOGADO_PROJETADO"
        self._recusa(self.d)

    def test_dia_nao_impresso_vira_periodo(self):
        e = self.ev["E015"]  # LDC: relatório 2021, só o ano
        self.assertEqual((e["data_referencia"], e["periodo"]), (None, "2021"))
        r35 = self.ev["E035"]  # FS: milho processado na safra, não no ano civil
        self.assertEqual((r35["unidade_medida"], r35["periodo"], r35["data_referencia"]), ("t/safra", "safra 2024/25", None))

    def test_publicavel_nao_alargado_pela_config(self):
        self.d["regras"]["publicavel"].append("PENDENTE")
        self._recusa(self.d)

    def test_operacional_fora_da_janela_recusado(self):
        e = self.ev["E007"]
        e["data_referencia"], e["data_publicacao"] = "2011-01-05", "2011-02-01"
        self._recusa(self.d)

    def test_referencia_depois_da_publicacao_recusada(self):
        self.ev["E007"]["data_referencia"] = "2027-01-05"
        self._recusa(self.d)

    def test_data_de_verificacao_invalida_recusada(self):
        self.ev["E004"]["verificacao"]["em"] = "ontem"
        self._recusa(self.d)

    def test_quarentena_nao_sai_por_reclassificacao(self):
        e = self.ev["E041"]
        e["classificacao"] = "PENDENTE"
        self._recusa(self.d)  # sem valor só em QUARENTENA

    def test_divergencia_com_valor_igual_recusada(self):
        self.ev["E005"]["valor"] = "10000.0"
        self._recusa(self.d)

    def test_chaves_bq_iguais_as_colunas_do_ddl(self):
        sql = (Path(__file__).resolve().parents[1] / "sql/bigquery/040_referencias.sql").read_text()
        bloco = sql.split("cadastro_agroindustrial_evidencias` (", 1)[1].split(");", 1)[0]
        bloco = "\n".join(x.split("--", 1)[0] for x in bloco.splitlines())
        colunas = {p.split()[0] for p in bloco.replace("\n", " ").split(",") if p.strip()}
        ls = r.linhas_cadastro_bq(self.d, carregado_em="2026-12-11T00:00:00+00:00", sha256="0" * 64)
        self.assertTrue(all(set(x) == colunas for x in ls))

    def test_titularidade_anp_em_cnpj_valido(self):
        u = self.d["unidades"]
        self.assertEqual(u["3tentos_porto_alegre_do_norte"]["cnpj_anp"], ["94813102007778"])
        u["fs_lucas"]["cnpj_anp"] = ["123"]
        self._recusa(self.d)

    def test_linhas_bq_uma_por_linha_do_csv_no_periodo(self):
        ls = r.linhas_cadastro_bq(self.d, carregado_em="2026-12-11T00:00:00+00:00", sha256="0" * 64)
        antigas = {e["id"] for e in self.d["evidencias"] if e["data_referencia"]
                   and e["data_referencia"] < "2010-01-01"}
        ids = {x["evidencia_id"] for x in ls}
        self.assertTrue(antigas)
        self.assertTrue(antigas.isdisjoint(ids))
        self.assertEqual(len(ids), 345 - len(antigas))
        self.assertEqual(len(ls), len(ids))
        lac = [x for x in ls if x["classificacao"] == "LACUNA"]
        self.assertTrue(lac and all(x["valor"] is None for x in lac))


    def test_versao_fora_do_formato_recusada(self):
        self.d["versao"] = "x' OR 1=1 --"
        self._recusa(self.d)

    def test_url_nao_https_recusada_em_qualquer_classe(self):
        self.ev["E000"]["fonte_url"] = "javascript:alert(1)"
        self._recusa(self.d)

    def test_url_com_credencial_recusada_em_lacuna(self):
        self.d["lacunas"][0]["fonte_url"] = "https://u:s@exemplo.gov.br/x"
        self._recusa(self.d)

    def test_texto_com_caractere_de_controle_recusado(self):
        self.ev["E000"]["trecho"] = "ok\u202e oculto"
        self._recusa(self.d)

    def test_linhas_bq_levam_hash_da_config(self):
        ls = r.linhas_cadastro_bq(self.d, carregado_em="2026-12-11T00:00:00+00:00", sha256=r.sha256_cadastro())
        self.assertTrue(all(len(x["config_sha256"]) == 64 for x in ls))


if __name__ == "__main__":
    unittest.main()
