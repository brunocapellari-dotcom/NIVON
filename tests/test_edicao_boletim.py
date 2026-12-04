"""Job nivon-boletim: data da edição, frescor das fontes, render seguro e fail-closed (sem nuvem)."""
import unittest
from datetime import date, datetime, timedelta, timezone

from nivon.carga import edicao_boletim as e

AGORA = datetime(2026, 12, 7, 9, 40, tzinfo=timezone.utc)  # segunda 06h40 Brasília
ENV = {"NIVON_BOLETIM_HABILITADO": "true", "NIVON_BQ_PROJECT": "nivon-data",
       "NIVON_BQ_DATASET": "nivon_raw", "NIVON_GCS_BUCKET": "bucket-teste"}


def o(serie, d, valor, entidade=None, **campos):
    return {"serie": serie, "entidade": entidade, "data_referencia": d, "valor": valor,
            "natureza": "OBSERVADO", "campos": campos}


class Datas(unittest.TestCase):
    def test_fim_de_semana_repete_sexta(self):
        self.assertEqual(e.data_edicao(date(2026, 12, 5)), (date(2026, 12, 4), True))
        self.assertEqual(e.data_edicao(date(2026, 12, 6)), (date(2026, 12, 4), True))
        self.assertEqual(e.data_edicao(date(2026, 12, 7)), (date(2026, 12, 7), False))

    def test_frescor_respeita_intervalo_do_coletor(self):
        ult = {"mercado": AGORA - timedelta(hours=1), "anec": AGORA - timedelta(hours=20),
               "cepea": AGORA - timedelta(days=3), "boletim": AGORA}
        frescas = e.fontes_frescas(ult, AGORA)
        self.assertTrue({"cbot", "ice", "brent", "dolar_fechamento", "anec"} <= frescas)
        self.assertNotIn("cepea", frescas)


class Gerar(unittest.TestCase):
    def rodar(self, obs, argv=None, env=ENV):
        gravados, saude = {}, []

        def gravar(bucket, arquivos):
            gravados.update(arquivos)
            return [f"gs://{bucket}/{k}" for k in arquivos]

        cod = e.main(argv or [], env=env, consultar=lambda *a: obs, ultimas=lambda p: {"mercado": AGORA},
                     gravar=gravar, registrar=lambda r, **k: saude.extend(r), agora=lambda: AGORA)
        return cod, gravados, saude

    def test_modo_teste_gera_todos_os_relatorios_fora_do_boletim_do_dia(self):
        sab = date(2026, 12, 5)  # sábado: a grade normal não teria relatório nenhum
        obs = [o("clima.chuva_7d", sab, "35.2", "Sorriso"), o("dolar_fechamento.usd_brl_17h", sab, "5.6", "BRL=X")]
        cod, arq, saude = self.rodar(obs, ["--data", "2026-12-05", "--todos-modulos"])
        self.assertEqual(cod, 0)
        self.assertTrue(arq)
        self.assertTrue(all(k.startswith("boletim/teste/") for k in arq))
        indice = arq["boletim/teste/ultimo.html"][0]
        self.assertIn("Edição de TESTE", indice)
        for slug in ("mercado", "clima", "hidrologia", "portos", "safra_eua_argentina"):
            self.assertIn(f"bucket-teste/boletim/teste/{slug}.html", indice)
        self.assertIn("Edição de TESTE", arq["boletim/teste/clima.html"][0])
        self.assertEqual(saude, [])  # teste não entra em saude_fontes

    def test_selic_fora_do_boletim(self):
        seg = date(2026, 12, 7)
        cod, arq, _ = self.rodar([o("bcb.selic_meta", seg, "10.5", "copom"),
                                  o("dolar_fechamento.usd_brl_17h", seg, "5.6", "BRL=X")])
        self.assertNotIn("Selic", arq["boletim/mercado.html"][0])

    def test_edicao_por_entidade_e_noticia_escapada(self):
        seg = date(2026, 12, 7)
        obs = [o("cbot.soja_c1", date(2026, 12, 4), "1050.25", "ZSF27.CBT", vencimento="2027-01"),
               o("cbot.soja_c1", seg, "1060.75", "ZSF27.CBT", vencimento="2027-01"),
               o("dolar_fechamento.usd_brl_17h", seg, "5.6782", "BRL=X"),
               o("clima.chuva_7d", seg, "35.2", "Sorriso"), o("clima.chuva_7d", seg, "12", "Sinop"),
               o("noticias.manchetes", seg, "0.4", "1", titulo="<script>x</script> Soja sobe",
                 link="javascript:alert(1)", veiculo="Teste")]
        cod, arq, saude = self.rodar(obs)
        self.assertEqual(cod, 0)
        indice = arq["boletim/2026-12-07.html"][0]
        self.assertEqual(arq["boletim/ultimo.html"][0], indice)
        # um relatório por módulo: mercado (cotações + notícias) separado do clima, com link no índice
        self.assertIn("https://storage.cloud.google.com/bucket-teste/boletim/mercado.html", indice)
        self.assertIn("https://storage.cloud.google.com/bucket-teste/boletim/clima.html", indice)
        self.assertEqual(arq["boletim/mercado.html"][0], arq["boletim/2026-12-07/mercado.html"][0])
        html = arq["boletim/mercado.html"][0]
        clima = arq["boletim/clima.html"][0]
        self.assertNotIn("Sinop", html)  # clima fica no relatório próprio
        self.assertIn("Todos os relatórios do dia", html)
        self.assertIn("Soja jan/27<", html)  # contrato pelo vencimento; entidade única não polui o rótulo
        self.assertIn("R$ 5,6782", html)
        self.assertIn("Cotações — fechamento 07/12", html)
        self.assertIn("1.060,75 ¢/bu", html)
        self.assertIn("+1,00%", html)
        self.assertIn("Sorriso", clima)
        self.assertIn("Sinop", clima)
        self.assertNotIn("<script>", html)
        self.assertNotIn("javascript:", html)
        self.assertIn("boletim/2026-12-07.txt", arq)
        self.assertEqual(saude[0]["fonte"], "boletim")
        self.assertEqual(saude[0]["status"], "OK")
        # cepea sem coleta fresca: sai como contingência, nunca como dado do dia
        self.assertIn("sem dado", html)
        self.assertIn("boletim/hidrologia.html", arq)

    def test_dia_util_sem_nenhum_valor_falha_mas_grava(self):
        cod, arq, saude = self.rodar([])
        self.assertEqual(cod, 1)
        self.assertIn("boletim/2026-12-07.html", arq)
        self.assertEqual(saude[0]["status"], "FALHA")

    def test_fail_closed(self):
        self.assertEqual(self.rodar([], env={**ENV, "NIVON_BOLETIM_HABILITADO": "false"})[0], 3)
        self.assertEqual(self.rodar([], env={**ENV, "NIVON_BQ_PROJECT": "outro"})[0], 3)


class Safra(unittest.TestCase):
    def test_eua_e_argentina_separados_entressafra_e_pontos(self):
        from nivon.terminal import boletim
        sex = date(2026, 12, 4)
        obs = [o("usda.export_sales", date(2026, 11, 26), "1427074", "soja"),
               o("usda.export_sales", date(2026, 11, 19), "755700", "soja"),
               o("usda.export_sales", date(2026, 11, 26), "1325053", "milho"),
               o("argentina.progresso_ar", date(2026, 12, 3), "48", "soja|siembra"),
               o("argentina.progresso_ar", date(2026, 11, 26), "39", "soja|siembra"),
               o("argentina.progresso_ar", date(2026, 12, 3), "38", "algodao|siembra")]
        itens = [i for i in boletim.montar(sex, obs, fontes_ok_hoje={"usda", "argentina"}, modo="interno")
                 if i["modulo"] == "safra_eua_argentina"]
        html = e.render_html(itens, sex, repeticao=False, gerado_em=AGORA)
        self.assertIn("🇺🇸 Estados Unidos (USDA)", html)
        self.assertIn("Estados Unidos: vendas líquidas de exportação — semana até 26/11", html)
        self.assertIn("🇦🇷 Argentina: avanço de plantio e colheita", html)
        self.assertIn("entressafra", html)        # Crop Progress em dezembro
        self.assertIn("1,43 mi t", html)
        self.assertIn("+9 p.p.", html)            # 48% contra 39%: pontos, não %
        self.assertIn("Algodão · Plantio", html)


class Artefatos(unittest.TestCase):
    def test_deploy_cria_job_e_agenda_do_boletim(self):
        from pathlib import Path
        t = (Path(__file__).resolve().parents[1] / "scripts/deploy_coletor_job.sh").read_text()
        self.assertIn("nivon.carga.edicao_boletim", t)
        self.assertIn("NIVON_BOLETIM_HABILITADO=true", t)
        self.assertIn('BOLETIM_CRON="${NIVON_BOLETIM_CRON:-40 9 * * *}"', t)


if __name__ == "__main__":
    unittest.main()
