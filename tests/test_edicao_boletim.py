"""Job nivon-boletim: data da edição, frescor das fontes, render seguro e fail-closed (sem nuvem)."""
import unittest
import html
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from nivon.carga import edicao_boletim as e

AGORA = datetime(2026, 12, 7, 9, 40, tzinfo=timezone.utc)  # segunda 06h40 Brasília
ENV = {"NIVON_BOLETIM_HABILITADO": "true", "NIVON_BQ_PROJECT": "nivon-data",
       "NIVON_BQ_DATASET": "nivon_raw", "NIVON_GCS_BUCKET": "bucket-teste"}


def enviado(env, d, pdfs, completo, **kw):
    """E-mail entregue (stub). Sem ele o envio real cai em NAO_CONFIGURADO, que desde a ED-07 não é entrega."""
    return {"status": "ENVIADO", "anexos": len(pdfs)}


def o(serie, d, valor, entidade=None, **campos):
    return {"serie": serie, "entidade": entidade, "data_referencia": d, "valor": valor,
            "natureza": "OBSERVADO", "campos": campos}


class Datas(unittest.TestCase):
    def test_fim_de_semana_repete_sexta(self):
        self.assertEqual(e.data_edicao(date(2026, 12, 5)), (date(2026, 12, 4), True))
        self.assertEqual(e.data_edicao(date(2026, 12, 6)), (date(2026, 12, 4), True))
        self.assertEqual(e.data_edicao(date(2026, 12, 7)), (date(2026, 12, 7), False))

    def test_feriado_repete_ultimo_dia_util(self):
        from nivon.nucleo import config
        fer = config.feriados()
        self.assertIn(date(2026, 12, 25), fer)
        self.assertEqual(e.data_edicao(date(2026, 12, 25), fer), (date(2026, 12, 24), True))
        self.assertEqual(e.data_edicao(date(2027, 1, 1), fer), (date(2026, 12, 31), True))
        self.assertEqual(e.data_edicao(date(2027, 2, 9), fer), (date(2027, 2, 5), True))   # Carnaval seg+ter

    def test_feriados_cobrem_o_proximo_ano(self):
        """Alarme operacional: a partir de dezembro a lista precisa ter o ano seguinte."""
        from nivon.nucleo import config
        hoje = date.today()
        alvo = hoje.year + 1 if hoje.month == 12 else hoje.year
        self.assertTrue(any(x.year == alvo for x in config.feriados()), f"renovar boletim.feriados para {alvo}")

    def test_feriado_invalido_ou_repetido_recusado(self):
        import json
        from nivon.nucleo import config
        for datas in (["2027-13-01"], ["2027-01-01", "2027-01-01"], ["2027-02-01", "2027-01-01"]):
            ruim = json.loads(json.dumps(config.carregar()))
            ruim["boletim"]["feriados"]["datas"] = datas
            with self.assertRaises(config.ErroCatalogo):
                config.validar(ruim)

    def test_segunda_nao_aceita_sucesso_futuro_nem_cotacao_de_terca(self):
        from nivon.terminal import boletim
        agora = datetime(2026, 12, 21, 9, 40, tzinfo=timezone.utc)
        seg = agora.date()
        sex = date(2026, 12, 18)
        self.assertEqual(e.data_edicao(seg), (seg, False))
        self.assertEqual(e.data_edicao(seg - timedelta(days=1)), (sex, True))
        serie = "dolar_fechamento.usd_brl_17h"
        obs = [o(serie, sex, "5.60", "BRL=X"), o(serie, seg + timedelta(days=1), "9", "BRL=X")]
        ok = e.fontes_frescas({"mercado": agora + timedelta(days=1)}, agora, obs=obs, d=seg)
        itens = boletim.montar(seg, obs, fontes_ok_hoje=ok, modo="interno", modulos=["resumo_mercado"])
        item = next(i for i in itens if i["item"] == serie)
        self.assertEqual(item["data_referencia"], sex)
        self.assertEqual(item["etiqueta"], "Atualizado em 18/12")
        self.assertIn("dolar_fechamento", e.fontes_frescas({"mercado": agora}, agora))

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
                     gravar=gravar, registrar=lambda r, **k: saude.extend(r), agora=lambda: AGORA, email=enviado)
        return cod, gravados, saude

    def test_motivo_mesmo_sem_execucao_ok(self):
        obs = [o("cbot.soja_c1", date(2026, 11, dia), "1000", "ZSF27.CBT") for dia in (20, 21)]
        saude = []
        cod = e.main([], env=ENV, consultar=lambda *a: obs, ultimas=lambda p: {},
                     gravar=lambda b, a: list(a), registrar=lambda r, **k: saude.extend(r),
                     agora=lambda: AGORA, email=enviado, pdf=lambda paginas: ({"mercado": b"pdf"}, b"pdf"))
        self.assertEqual(cod, 0)
        self.assertEqual(saude[0]["motivo"], "dado atrasado: cbot.soja_c1 (21/11/2026)")
        self.assertEqual(saude[0]["status"], "PARCIAL")
        self.assertTrue(saude[0]["etapa_falha"].startswith("cobertura:"))

    def test_falha_no_aviso_nao_impede_edicao(self):
        from unittest.mock import patch

        obs = [o("dolar_fechamento.usd_brl_17h", AGORA.date(), "5", "BRL=X")]
        with patch.object(e, "series_atrasadas", side_effect=ValueError):
            cod, arquivos, saude = self.rodar(obs)
        self.assertEqual(cod, 0)
        self.assertIn("boletim/ultimo.html", arquivos)
        self.assertIsNone(saude[0]["motivo"])

    def test_excecoes_sem_conteudo_privado_no_log(self):
        from contextlib import redirect_stdout
        from io import StringIO

        def falha(*args, **kwargs):
            raise ValueError("MARCADOR_PRIVADO")

        for etapa in ("consultar", "pdf", "email"):
            funcoes = dict(consultar=lambda *a: [o("dolar_fechamento.usd_brl_17h", AGORA.date(), "5.6", "BRL=X")],
                           pdf=lambda *a: ({"teste": b"pdf"}, b"pdf"), email=enviado)
            funcoes[etapa] = falha
            with self.subTest(etapa=etapa), redirect_stdout(StringIO()) as log:
                codigo = e.main([], env=ENV, ultimas=lambda p: {}, gravar=lambda b, a: [],
                                registrar=lambda *a, **kw: None, agora=lambda: AGORA, **funcoes)
                self.assertEqual(codigo, 1)
                self.assertIn("ValueError", log.getvalue())
                self.assertNotIn("MARCADOR_PRIVADO", log.getvalue())

    def test_falha_da_consulta_registra_motivo_na_saude(self):
        class BadRequest(Exception):
            pass

        def falha(*a):
            raise BadRequest("Query exceeded limit for bytes billed")
        saude = []
        cod = e.main(["--data", "2026-12-15"], env=ENV, consultar=falha, ultimas=lambda p: {},
                     gravar=lambda b, a: list(a), registrar=lambda r, **k: saude.extend(r), agora=lambda: AGORA)
        self.assertEqual(cod, 1)
        self.assertEqual((saude[0]["status"], saude[0]["etapa_falha"]), ("FALHA", "edicao:BadRequest"))

    def test_limite_cobre_janela_longa_da_tabela(self):
        # 15/12/2026: estimativa da janela de ~6 anos = 570 MB > 500 MB antigos; a tabela inteira tem ~1,6 GB
        self.assertGreaterEqual(e.LIMITE_BYTES, 1_600_000_000)
        self.assertLessEqual(e.LIMITE_BYTES, 5_000_000_000)  # teto de custo: ~US$ 0,03 por consulta

    def test_modo_teste_gera_relatorios_aprovados_sem_mensais_fora_do_boletim_do_dia(self):
        sab = date(2026, 12, 5)  # sábado: a grade normal não teria relatório nenhum
        obs = [o("clima.chuva_7d", sab, "35.2", "Sorriso"), o("dolar_fechamento.usd_brl_17h", sab, "5.6", "BRL=X")]
        obs.extend([o("imea.frete_graos", date(2026, 11, 27), "150", "sorriso_rondonopolis"),
                    o("imea.frete_graos", date(2026, 4, 10), "220", "sapezal_porto_velho")])
        cod, arq, saude = self.rodar(obs, ["--data", "2026-12-05", "--todos-modulos"])
        self.assertEqual(cod, 0)
        self.assertTrue(arq)
        self.assertTrue(all(k.startswith("boletim/teste/") for k in arq))
        indice = arq["boletim/teste/ultimo.html"][0]
        self.assertIn("Edição de TESTE", indice)
        for slug in ("exportacao", "fluxo_rodoviario", "especial_mensal"):
            self.assertNotIn(f"boletim/teste/{slug}.html", arq)
            self.assertNotIn(f"/{slug}.html", indice)
        for slug in ("mercado", "clima", "hidrologia", "portos", "safra_eua_argentina", "fretes"):
            self.assertIn(f"bucket-teste/boletim/teste/{slug}.html", indice)
        self.assertIn("Edição de TESTE", arq["boletim/teste/clima.html"][0])
        fretes = arq["boletim/teste/fretes.html"][0]
        self.assertIn("R$ 150", fretes)
        self.assertEqual(fretes.count("sem cotação"), 7)
        self.assertNotIn("R$ 220", fretes)
        self.assertEqual(saude, [])  # teste não entra em saude_fontes

    def test_natal_no_job_repete_a_vespera_marcada(self):
        natal = datetime(2026, 12, 25, 9, 40, tzinfo=timezone.utc)
        gravados = {}
        cod = e.main([], env=ENV, consultar=lambda *a: [o("dolar_fechamento.usd_brl_17h", date(2026, 12, 24), "5.6", "BRL=X")],
                     ultimas=lambda p: {"mercado": natal}, gravar=lambda b, a: gravados.update(a) or list(a),
                     registrar=lambda r, **k: None, agora=lambda: natal, email=enviado)
        self.assertEqual(cod, 0)
        self.assertIn("boletim/2026-12-24.html", gravados)
        self.assertIn("Sem edição hoje", gravados["boletim/mercado.html"][0])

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
        self.assertIn("<td class='nm'>Soja</td><td class='ct'>jan/27</td>", html)  # contrato pelo vencimento, coluna própria
        self.assertIn("<td>Produto</td><td class='ct'>Contrato</td><td class='v'>Preço</td>", html)
        self.assertIn("<td class='v'>5,6782</td><td class='u'>R$ por US$</td>", html)
        self.assertIn("Cotações<span class='fx-d'>Fechamentos e referências de 07/12/2026</span>", html)
        self.assertIn("<td class='v'>1.060,75</td><td class='u'>¢/bu</td>", html)
        self.assertIn("<title>Resumo de Mercado — 07/12/2026</title>", html)
        self.assertIn("<div class='ntc'>", html)  # notícias em cartões
        self.assertIn("+1,00%", html)
        self.assertIn("Sorriso", clima)
        self.assertIn("Sinop", clima)
        self.assertNotIn("<script>", html)
        self.assertNotIn("javascript:", html)
        self.assertIn("boletim/2026-12-07.txt", arq)
        self.assertEqual(saude[0]["fonte"], "boletim")
        self.assertIsNone(saude[0]["motivo"])
        # poucos itens com valor na fixture: gravado e entregue, mas abaixo do mínimo de cobertura (ED-07)
        self.assertEqual(saude[0]["status"], "PARCIAL")
        self.assertTrue(saude[0]["etapa_falha"].startswith("cobertura:"), saude[0]["etapa_falha"])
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
        # pacote visual 16/12: cartões EUA (avanço/qualidade), Argentina (avanço) e comércio exterior da semana
        self.assertIn("Estados Unidos — comércio exterior na semana<span class='h3d'>semana até 26/11/2026 · mil t", html)
        self.assertIn("<tr><td class='nm'><b>Soja</b></td><td class='c pr'>1.427,1</td>", html)
        self.assertIn("<div class='faixa'>Argentina — todas as culturas", html)  # refeito em 17/12
        self.assertIn("Crop Progress: entressafra", html)        # Crop Progress em dezembro
        self.assertIn("+9 p.p.", html)            # 48% contra 39%: pontos, não %
        self.assertIn("Maior avanço na semana: Soja (plantio), +9,0 p.p.", html)
        self.assertIn("<b>Algodão</b><br><span class='ref'>Plantio</span>", html)

    def test_pdf_esconde_linha_e_cartao_sem_dado(self):
        seg = date(2026, 12, 7)
        obs = [o("dolar_fechamento.usd_brl_17h", seg, "5.6782", "BRL=X")]
        from nivon.terminal import boletim
        itens = boletim.montar(seg, obs, fontes_ok_hoje={"dolar_fechamento"}, modo="interno",
                               modulos=["resumo_mercado"])
        h = e.render_html(itens, seg, repeticao=False, gerado_em=AGORA, relatorio="Mercado", distribuicao=True)
        self.assertRegex(h, r"<table class='cot fx vazio'><colgroup>.*?</colgroup><tr class='gr'><th colspan='4'>"
                            r"Chicago — CBOT")
        self.assertRegex(h, r"<table class='cot fx'><colgroup>.*?</colgroup><tr class='gr'><th colspan='4'>"
                            r"Câmbio e energia")  # tem o dólar
        self.assertIn("<div class='faixa'> Cotações", h)  # emoji sai no PDF
        self.assertIn("<tr class='sd'>", h)
        self.assertIn("tr.sd,.cartao.vazio,table.cot.vazio{display:none}", h)

    def test_resumo_de_mercado_rotulos_e_noticia(self):
        seg = date(2026, 12, 7)
        i = {"item": "b3.etanol", "rotulo": "Etanol B3", "detalhe": {"vencimento": "2026-12-30"}}
        self.assertEqual(e._rotulo_cot(i), ("Etanol", "dez/26"))
        self.assertEqual(e._rotulo_cot({"item": "cbot.soja_c2", "rotulo": "Soja CBOT 2º",
                                        "detalhe": {"vencimento": "2027-03"}}), ("Soja", "mar/27"))
        self.assertEqual(e._rotulo_cot({"item": "x.y", "rotulo": "Brent", "detalhe": {}}), ("Brent", ""))
        longo = "palavra " * 60
        self.assertLessEqual(len(e._curto(longo, e.RESUMO_MAX)), e.RESUMO_MAX + 1)
        self.assertTrue(e._curto(longo, e.RESUMO_MAX).endswith("…"))
        h = e._noticias([{"item": "noticias_agricolas.item", "data_referencia": seg, "etiqueta": None,
                          "detalhe": {"titulo": "<b>T</b>", "link": "javascript:x", "resumo": "R",
                                      "categoria": "milho", "veiculo": "V"}}], html.escape)
        self.assertIn("<h4>&lt;b&gt;T&lt;/b&gt;</h4>", h)  # externo escapado; link inseguro descartado
        self.assertNotIn("javascript", h)
        self.assertIn("<small>V · 07/12</small>", h)


class Distribuicao(unittest.TestCase):
    """PDF de distribuição: cabeçalho com data de divulgação; nada de uso interno, notas, versão ou rodapé."""
    D = date(2026, 12, 7)

    def rodar(self, pdf=None, email=None):
        obs = [o("dolar_fechamento.usd_brl_17h", self.D, "5.6782", "BRL=X"),
               o("clima.chuva_7d", self.D, "35.2", "Sorriso")]
        gravados = {}
        kw = {"pdf": pdf} if pdf else {}
        kw["email"] = email or enviado
        cod = e.main([], env=ENV, consultar=lambda *a: obs, ultimas=lambda p: {"mercado": AGORA},
                     gravar=lambda b, a: gravados.update(a) or list(a), registrar=lambda r, **k: None,
                     agora=lambda: AGORA, **kw)
        return cod, gravados

    def test_versao_de_distribuicao_limpa(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"NIVON_REVISAO": "9d95bbb8abcd"}):
            h = e.render_html([], self.D, repeticao=True, gerado_em=AGORA, relatorio="Fretes",
                              indice_url="https://x/ultimo.html", teste=True, distribuicao=True)
        # data de divulgação à direita, com o rótulo; mesma data dos dados: sem "dados de"
        self.assertIn("<div class='dt'><b><span class='rt'>Divulgação</span> 07/12/2026</b></div></header>", h)
        self.assertNotIn("dados de", h)
        for proibido in ("uso interno", "Uso interno", "versão", "Gerado em", "<footer", "TESTE",
                         "Todos os relatórios", "Sem edição hoje", "class='nota", "class='aviso", "📅"):
            self.assertNotIn(proibido, h)
        self.assertIn("@page", h)
        self.assertIn('content:"NIVON · Inteligência em Agronegócio e Logística"', h)

    def test_divulgacao_diferente_da_data_dos_dados(self):
        # edição de fim de semana/feriado: divulga hoje (gerado_em) com os dados do último dia útil
        h = e.render_html([], date(2026, 12, 4), repeticao=True, gerado_em=AGORA, relatorio="Fretes",
                          distribuicao=True)
        self.assertIn("<div class='dt'><b><span class='rt'>Divulgação</span> 07/12/2026</b>dados de 04/12/2026</div>", h)

    def test_notas_de_fonte_saem_e_dado_fica(self):
        pagina = ("<html><head><style>x</style></head><body><p class='nota'>Fonte: ANTT, painel</p>"
                  "<td>R$ 5,68</td><span class='etq'>Reserva: Brent spot (EIA) de 04/12</span>"
                  "<p class='aviso'>Tabela ainda não carregada (PDF em gs://b)</p></body></html>")
        h = e._distribuicao(pagina, "NIVON · X · 07/12/2026")
        self.assertNotIn("Fonte:", h)
        self.assertNotIn("gs://", h)
        self.assertIn("R$ 5,68", h)
        self.assertIn("<span class='etq'>Brent spot (EIA) de 04/12</span>", h)

    def test_texto_externo_nao_forja_nota(self):
        # texto de fonte é escapado antes; mesmo com "</p>" no título nada além da nota sai
        h = e._distribuicao("<style></style><li>&lt;p class=&#x27;nota&#x27;&gt;X&lt;/p&gt; Soja</li>", "r")
        self.assertIn("Soja", h)

    def test_job_grava_pdf_por_relatorio_e_completo(self):
        cod, arq = self.rodar()
        self.assertEqual(cod, 0)
        for nome in ("boletim/mercado.pdf", "boletim/2026-12-07/mercado.pdf", "boletim/clima.pdf",
                     "boletim/2026-12-07.pdf", "boletim/ultimo.pdf"):
            conteudo, tipo = arq[nome]
            self.assertTrue(conteudo.startswith(b"%PDF"), nome)
            self.assertEqual(tipo, "application/pdf")
        indice = arq["boletim/ultimo.html"][0]
        self.assertIn("bucket-teste/boletim/ultimo.pdf", indice)
        self.assertIn("bucket-teste/boletim/clima.pdf", indice)

    def test_falha_do_pdf_grava_html_e_marca_falha(self):
        def quebra(paginas):
            raise RuntimeError("pango ausente")
        cod, arq = self.rodar(pdf=quebra)
        self.assertEqual(cod, 1)
        self.assertIn("boletim/mercado.html", arq)
        self.assertFalse(any(k.endswith(".pdf") for k in arq))
        self.assertNotIn(".pdf", arq["boletim/ultimo.html"][0])

    def test_email_recebe_os_pdfs_gravados_e_falha_marca_status(self):
        chamadas = []

        def envia(env, d, pdfs, completo, **kw):
            chamadas.append((d, sorted(pdfs), completo[:4], kw["nomes"], kw["teste"]))
            return {"status": "ENVIADO", "anexos": len(pdfs)}
        cod, arq = self.rodar(email=envia)
        self.assertEqual(cod, 0)
        self.assertEqual(chamadas[0][0], self.D)
        self.assertTrue({"clima", "mercado"} <= set(chamadas[0][1]))
        self.assertEqual(chamadas[0][2], b"%PDF")
        self.assertFalse(chamadas[0][4])

        def quebra(*a, **k):
            raise RuntimeError("smtp fora")
        cod, arq = self.rodar(email=quebra)
        self.assertEqual(cod, 1)  # entrega falhou: visível na saúde
        self.assertIn("boletim/ultimo.pdf", arq)  # mas o boletim foi gravado antes

    def test_pdf_nunca_busca_recurso_externo(self):
        for url in ("https://169.254.169.254/x", "file:///etc/passwd", "data:text/plain,x",
                    "data:image/svg+xml,<svg/>", "data:image/png,naobase64"):
            with self.assertRaises(ValueError):
                e._fetcher_sem_rede().fetch(url)
        _, c = e.gerar_pdfs([("x", "<p>ok</p><img src='https://169.254.169.254/latest'>")])
        self.assertTrue(c.startswith(b"%PDF"))


class Artefatos(unittest.TestCase):
    def test_deploy_cria_job_e_agenda_do_boletim(self):
        from pathlib import Path
        t = (Path(__file__).resolve().parents[1] / "scripts/deploy_coletor_job.sh").read_text()
        self.assertIn("nivon.carga.edicao_boletim", t)
        self.assertIn("NIVON_BOLETIM_HABILITADO=true", t)
        self.assertIn('BOLETIM_CRON="${NIVON_BOLETIM_CRON:-40 9 * * *}"', t)

    def test_rodada_do_cloud_shell_para_na_falha_e_nao_mexe_em_iam(self):
        from pathlib import Path
        t = (Path(__file__).resolve().parents[1] / "scripts/rodada_cloud_shell.sh").read_text()
        self.assertIn("set -euo pipefail", t)
        self.assertIn("bash scripts/deploy_coletor_job.sh", t)
        self.assertIn("--todos-modulos", t)
        self.assertIn("boletim/teste/*.pdf", t)
        for proibido in ("add-iam-policy-binding", "allUsers", "allAuthenticatedUsers", "secrets versions access",
                         "--set-secrets", "acl ch", "make-public"):
            self.assertNotIn(proibido, t)


class Versao(unittest.TestCase):
    def test_rodape_mostra_o_commit_da_imagem(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"NIVON_REVISAO": "9d95bbb8abcd"}):
            html = e.render_html([], date(2026, 12, 4), repeticao=False, gerado_em=AGORA)
        self.assertIn("· versão 9d95bbb8abcd.", html)
        with mock.patch.dict(os.environ, {"NIVON_REVISAO": "<script>"}):
            self.assertNotIn("<script>", e.render_html([], date(2026, 12, 4), repeticao=False, gerado_em=AGORA))


class Credito(unittest.TestCase):
    """Linha de crédito: texto só no Secret Manager (repositório público), uma linha, escapada."""

    def test_texto_do_segredo_saneado_e_no_fim_do_relatorio(self):
        self.assertEqual(e.credito({}), "")
        self.assertEqual(e.credito({"NIVON_CREDITO": "  Criado por\n Fulano\x07 "}), "Criado por Fulano")
        self.assertEqual(len(e.credito({"NIVON_CREDITO": "x" * 200})), 80)
        html = e.render_html([], date(2026, 12, 4), repeticao=False, gerado_em=AGORA, relatorio="Rios",
                             distribuicao=True, credito="Criado por <b>Fulano</b>")
        # PDF: crédito no rodapé da página, só caracteres simples (nunca fecha a string CSS)
        self.assertIn('@bottom-center{content:"Criado por bFulano/b"', html)
        self.assertNotIn("class='credito'", html)
        self.assertEqual(e._distribuicao("<style></style><b>Soja</b> <span class='etq'>Atualizado em 08/12</span>", "r"),
                         "<style>" + e._PDF_CSS.replace("%RODAPE%", "r").replace("%CREDITO%", "\\a0") + "</style><b>Soja</b>")
        web = e.render_html([], date(2026, 12, 4), repeticao=False, gerado_em=AGORA, credito="Criado por Fulano")
        self.assertIn("<p class='credito'>Criado por Fulano</p>", web)
        self.assertNotIn("class='credito'", e.render_html([], date(2026, 12, 4), repeticao=False, gerado_em=AGORA))

    def test_deploy_monta_o_segredo_sem_iam_novo(self):
        from pathlib import Path
        raiz = Path(__file__).resolve().parents[1]
        t = (raiz / "scripts/deploy_coletor_job.sh").read_text()
        self.assertIn("NIVON_CREDITO=nivon-credito:latest", t)
        self.assertNotIn("NIVON_CREDITO", [l for l in t.splitlines() if "--set-env-vars" in l][-1])
        r = (raiz / "scripts/rodada_cloud_shell.sh").read_text()
        self.assertIn("preparar_segredos_coletor.sh --so NIVON_CREDITO", r)


class Logo(unittest.TestCase):
    def test_logo_inline_no_cabecalho_de_todos_os_formatos(self):
        for kw in ({}, {"relatorio": "Rios", "distribuicao": True}):
            html = e.render_html([], date(2026, 12, 4), repeticao=False, gerado_em=AGORA, **kw)
            self.assertIn("<div class='marca'><svg class='logo'", html)
            self.assertNotIn("href=", html.split("</header>")[0].split("<header>")[1])  # sem recurso externo
        self.assertIn("<svg class='logo'", e.render_indice([], date(2026, 12, 4), bucket="b", repeticao=False,
                                                          gerado_em=AGORA))


if __name__ == "__main__":
    unittest.main()


class Tabelas(unittest.TestCase):
    """Formato pedido pelo Bruno (04/12): uma linha por cidade / produto / UF, sem grupos poluídos."""
    D = date(2026, 12, 7)

    def montar(self, obs, modulo):
        from nivon.terminal import boletim
        itens = boletim.montar(self.D, obs, fontes_ok_hoje={"clima", "portos", "conab", "argentina", "antt"},
                               modo="interno", modulos=[modulo])
        return e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA)

    def test_clima_por_regiao_com_normal_e_alertas(self):
        diaria = [[(self.D + timedelta(days=k)).isoformat(), 0.0 if k < 9 else 60.0] for k in range(15)]
        obs = [o(f"clima.{s}", self.D, v, "campo_novo_do_parecis", nome="Campo Novo do Parecis")
               for s, v in (("acum_7d", "36.4"), ("acum_15d", "75"), ("chuva_7d", "46"), ("umidade_solo", "14.2"))]
        obs.append(o("clima.previsao_15d", self.D, "360", "campo_novo_do_parecis", nome="Campo Novo do Parecis",
                     diaria=diaria))
        obs.append(o("clima.acum_15d", self.D, "20", "chapeco", nome="Chapecó (SC)"))
        obs.append(o("clima.acum_15d", self.D, "20", "pergamino_ar", nome="Pergamino (BA, Arg.)"))  # vai p/ sexta
        from nivon.terminal import boletim
        itens = boletim.montar(self.D, obs, fontes_ok_hoje={"clima"}, modo="interno", modulos=["clima"])
        linhas = [("campo_novo_do_parecis", self.D.replace(year=a), 150.0) for a in range(2010, 2025)]
        linhas += [("clima.umidade_solo", "campo_novo_do_parecis", self.D.replace(year=a), 30.0) for a in range(2010, 2025)]
        linhas += [("clima.acum_15d", "campo_novo_do_parecis", self.D.replace(year=self.D.year - 1), 88.4),
                   ("clima.umidade_solo", "campo_novo_do_parecis", self.D.replace(year=self.D.year - 1), 25.0)]
        e.anexar_normais(itens, lambda: e.normais_clima(linhas, self.D))
        html = e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA)
        # MT por macrorregião; outras regiões em tabela separada; sem colunas "de hoje"
        # chuva acumulada (passado) e prevista em grupos separados, cada uma com o normal em mm ao lado do %
        self.assertIn("<td colspan='5' class='g gs'>Chuva acumulada (mm)</td>"
                      "<td colspan='4' class='g gs'>Chuva prevista (mm)</td>", html)
        self.assertIn("<tr class='rgc'><td colspan='13'>Oeste</td></tr><tr><td class='nm'>Campo Novo do Parecis</td>"
                      "<td class='v gs'>36</td><td class='v'>75</td><td class='v'>88</td><td class='v'>150</td>"
                      "<td class='v'><span class='nrm ab'>50%</span></td>"
                      "<td class='v gs'>46</td><td class='v'>360</td><td class='v'>—</td><td class='v'>—</td>"
                      "<td class='v gs'><span class='nrm ab'>14%</span></td><td class='v'>25%</td>"
                      "<td class='v'>30%</td></tr>", html)
        self.assertIn("<tr class='rgc'><td colspan='13'>PR, SC e RS</td></tr>", html)
        self.assertNotIn("Pergamino", html)  # clima da Argentina fica no relatório de sexta
        self.assertIn("2010–2024 (15 anos)", html)
        self.assertIn("<td class='v'>Em 2025</td>", html)
        # mapa: cada cidade colorida pelo % do normal, nome curto e valor ao lado; sem normal, sem mapa
        self.assertIn("Mato Grosso: chuva em % da referência histórica (2010–2024, mesmos 15 dias)", html)
        self.assertIn("fill='#ef8a62'", html)  # 50% do normal -> faixa 50 a 80%
        self.assertIn("C. N. Parecis <tspan font-weight='800' fill='#1d2a24'>50%</tspan>", html)
        self.assertNotIn("🗺️", e.render_html(boletim.montar(self.D, obs, fontes_ok_hoje={"clima"}, modo="interno",
                                                             modulos=["clima"]), self.D, repeticao=False,
                                               gerado_em=AGORA))
        # histórico parcial (12 de 15 anos) não vira "normal"; 13 anos já vira
        ano = lambda x: (x[1] if len(x) == 3 else x[2]).year  # noqa: E731
        parcial = [x for x in linhas if ano(x) <= 2021]
        self.assertNotIn("anos_passado", e.normais_clima(parcial, self.D).get("campo_novo_do_parecis", {}))
        treze = [x for x in linhas if ano(x) <= 2022]
        self.assertEqual(e.normais_clima(treze, self.D)["campo_novo_do_parecis"]["anos_passado"], (2010, 2022, 13))
        self.assertNotIn("Mín–máx", html)
        # alertas: 9 dias secos (07/12 a 15/12), solo abaixo de 20%, chuva forte de 60 mm
        self.assertIn("Campo Novo do Parecis (9 dias, 07/12–15/12)", html)
        self.assertIn("Campo Novo do Parecis (14%)", html)
        self.assertIn("Campo Novo do Parecis (60 mm em 16/12)", html)
        self.assertIn("<table class='cal'>", html)
        self.assertNotIn("campo_novo", html)

    def test_normal_exige_13_anos_e_ignora_o_ano_atual(self):
        d = date(2026, 12, 7)
        poucos = [("sorriso", d.replace(year=a), 100.0) for a in range(2010, 2022)]  # 12 anos de 15
        self.assertEqual(e.normais_clima(poucos, d), {})
        fora = [("sorriso", d, 999.0)] + [("sorriso", d.replace(year=a) + timedelta(days=15), 30.0)
                                          for a in range(2005, 2026)]   # fora da janela 2010-2024 não entra
        n = e.normais_clima(fora, d)["sorriso"]
        self.assertEqual(n["futuro"], 30.0)
        self.assertEqual(n["anos_futuro"], (2010, 2024, 15))
        self.assertNotIn("passado", n)

    def test_anec_historico_semanal_e_competencia_mensal(self):
        obs = [o("anec.embarque_semanal", dia, v, "soja|total") for dia, v in (
            (self.D, 120000), (date(2026, 11, 30), 60000), (date(2025, 12, 8), 80000),
            (date(2024, 12, 9), 40000), (date(2024, 12, 2), 999000))]
        obs += [o("anec.embarque_mensal", date(ano, m, dia), v, "soja")
                for ano, dia, v in ((2024, 1, 200000), (2025, 28, 300000), (2026, 1, 400000))
                for m in range(1, 12)]
        h = self.montar(obs, "portos")
        self.assertIn("07/12 a 13/12/2026", h)
        self.assertIn("Semana a semana", h)
        self.assertIn("60<br><span class='up vc'>+100,0%", h)
        self.assertIn("80<br><span class='up vc'>+50,0%", h)
        self.assertIn("60<br><span class='up vc'>+100,0%</span></td><td class='c'>2 anos", h)
        self.assertIn("3.300<br><span class='up vc'>+33,3%", h)
        self.assertIn("250<br><span class='up vc'>+60,0%", h)
        self.assertNotIn("3.300<br>", self.montar([i for i in obs if i["data_referencia"] != date(2025, 3, 28)], "portos"))

    def test_anec_semana_ausente_nao_usa_ultima_e_janela_supera_um_ano(self):
        series = ["anec.embarque_semanal", "anec.embarque_mensal"]
        janelas = e.janelas_longas(series, e.config.carregar())
        self.assertGreater(janelas[series[0]], 6 * 366)
        self.assertGreater(janelas[series[1]], 5 * 366)
        obs = [o(series[0], self.D - timedelta(weeks=k), 1000 * (k + 1), "milho|total")
               for k in range(53) if k != 1]
        h = self.montar(obs, "portos")
        self.assertIn("<title>Semana 1 · 50,0 mil t</title>", h)
        self.assertIn("53<br><span class='dn vc'>−98,1%", h)
        self.assertIn("1 ano</td>", h)
        self.assertNotIn("<title>Semana 49 ·", h)
        self.assertNotIn("−66,7%", h)

    def test_importacao_por_porto(self):
        ent = "santos|importacao|fertilizantes"
        h = self.montar([o("portos.navios", self.D, 1, ent), o("portos.tonelagem", self.D, 70000, ent),
                         o("portos.tonelagem_mes", self.D, 70000, ent + "|2026-12"),
                         o("porto_santos.movimento_mensal", date(2025, 12, 1), 93000, "adubo|importacao"),
                         o("porto_santos.movimento_mensal", date(2025, 12, 1), 99000, "adubo|exportacao")], "portos")
        self.assertIn("Fertilizantes e diesel por porto · importação", h)
        self.assertIn("<td class='nm'>Santos</td><td class='c g0'>70</td>", h)
        self.assertIn("70<br>93²", h)
        self.assertNotIn("70<br>99", h)

    def lineup(self, obs):
        html = self.montar(obs, "portos")
        self.assertNotIn("Programação por produto", html)
        self.assertNotIn("O que mudou", html)
        return html, html[html.index("Programação por porto"):]

    def test_portos_programacao_por_produto_e_mes(self):
        D = self.D  # 07/12/2026
        obs = []
        for porto, prod, n, t, esp, cheg in (("paranagua", "soja", 2, 100000, "10", 2),
                                             ("santos", "soja", 1, 50000, "40", 1),
                                             ("santos", "acucar", 1, 30000, "40", 1),
                                             ("rio_grande", "soja", 4, 777000, "2", 4)):
            ent = f"{porto}|exportacao|{prod}"
            obs += [o("portos.navios", D, n, ent, navios_chegados=cheg), o("portos.tonelagem", D, t, ent),
                    o("portos.espera_media", D, esp, ent, navios_chegados=cheg)]
        # divisão por mês previsto: dez, jan e mar (mar cai em "fev/27 em diante"); nov já passou = dezembro
        for ent, mes, t in (("paranagua|exportacao|soja", "2026-12", 60000), ("paranagua|exportacao|soja", "2027-01", 30000),
                            ("paranagua|exportacao|soja", "2027-03", 10000), ("santos|exportacao|soja", "2026-11", 50000),
                            ("santos|exportacao|acucar", "sem_data", 30000)):
            obs.append(o("portos.tonelagem_mes", D, t, f"{ent}|{mes}", navios_mes=1))
        html, tab = self.lineup(obs)
        self.assertNotIn("777", html)  # recorte do line-up: porto fora da lista do catálogo não entra
        self.assertIn("dez/26</td><td class='c'>jan/27</td><td class='c'>fev/27+", tab)
        self.assertIn("60<br>sem dado", tab)
        self.assertIn("50<br>sem dado", tab)
        self.assertIn("Açúcar", tab)
        self.assertIn(">80 mil t</tspan>", html)  # Santos inclui açúcar mesmo sem mês
        self.assertIn("Soja: 110 mil t programadas para dez/26 e 30 mil t para jan/27.", html)
        self.assertIn("Sem dado nesta coleta: São Francisco do Sul, Santarém, Itaqui, Vila do Conde, Itacoatiara.",
                      html)
        # pág. 2: grãos por porto; Santos sem milho no line-up coletado = 0; porto sem coleta = "sem dado"
        por = html[html.index("<h3>Soja, milho e farelo de soja por porto"):]
        self.assertIn("<tr><td class='nm'>Paranaguá</td><td class='c g0'>60</td><td class='c'>30</td>"
                      "<td class='c'>10</td><td class='c g0'>0</td>", por)
        self.assertIn("<td class='nm'>Santarém</td><td class='c sd' colspan='10'>sem dado nesta coleta</td>", por)
        # Paranaguá + Santos (decisão de 08/12): soma dos dois
        self.assertIn("<tr class='tot'><td class='nm'>Paranaguá + Santos</td><td class='c g0'>110</td>", por)
        # espera ponderada só de soja/milho/farelo: Santos (40 dias, 1 navio)
        self.assertIn("<td class='nm'>Santos</td><td class='c g0'>50</td><td class='c'>0</td><td class='c'>0</td>", por)

    def test_portos_sem_serie_mensal_vai_para_sem_data_e_secex_do_ano_anterior(self):
        D = self.D
        obs = [o("portos.navios", D, 3, "santos|exportacao|soja"), o("portos.tonelagem", D, 90000, "santos|exportacao|soja")]
        obs += [o("secex.exportacao_porto_t", date(2025, 12, 1), 2500000, "0817800|soja"),
                o("secex.exportacao_porto_t", date(2026, 11, 1), 9, "0817800|soja"),
                o("secex.exportacao_porto_t", date(2025, 12, 1), 99, "0917800|soja")]  # Paranaguá sem coleta: fora
        html, tab = self.lineup(obs)
        self.assertIn("sem dado<br>2.500¹", tab)
        self.assertIn("realizado dez/25", tab)
        self.assertIn(">90 mil t</tspan>", html)
        self.assertNotIn("99¹", tab)

    def test_portos_comparacao_com_a_coleta_anterior_do_porto(self):
        ant = self.D - timedelta(days=7)
        obs = [o("portos.navios", self.D, 3, "santos|exportacao|soja"),
               o("portos.tonelagem", self.D, 90000, "santos|exportacao|soja"),
               o("portos.navios", self.D, 1, "santos|exportacao|acucar"),
               o("portos.tonelagem", self.D, 30000, "santos|exportacao|acucar"),
               o("portos.navios", ant, 2, "santos|exportacao|soja"),
               o("portos.tonelagem", ant, 60000, "santos|exportacao|soja"),
               o("portos.navios", self.D, 2, "itaqui|exportacao|soja"),   # sem coleta anterior: fora da base
               o("portos.tonelagem", self.D, 80000, "itaqui|exportacao|soja")]
        html, tab = self.lineup(obs)
        self.assertIn(">120 mil t</tspan>", html)
        self.assertIn(">80 mil t</tspan>", html)
        self.assertNotIn(">60 mil t</tspan>", html)
        self.assertNotIn("+100,0%", tab)
        self.assertNotIn("+50,0%", tab)

    def test_portos_mes_so_com_navio_sem_peso_e_coleta_repetida_no_dia(self):
        D, ent = self.D, "santos|exportacao|milho"
        obs = [o("portos.navios", D, 2, ent), o("portos.tonelagem", D, 60000, ent)]
        # 1º navio (60 mil t) em dez; 2º navio sem peso em jan: a série de jan vem vazia e é descartada
        obs.append(o("portos.tonelagem_mes", D, 60000, f"{ent}|2026-12", navios_mes=1,
                     data_coleta="2026-12-07T20:00:00-03:00"))
        # coleta anterior no mesmo dia tinha 40 mil t em fev: não pode sobrar na soma
        obs.append(o("portos.tonelagem_mes", D, 40000, f"{ent}|2027-02", navios_mes=1,
                     data_coleta="2026-12-07T08:00:00-03:00"))
        html, tab = self.lineup(obs)
        self.assertIn("<td class='c g0'>60</td><td class='c'>—</td><td class='c'>—</td>", tab)
        self.assertNotIn(">40<", tab)

    def test_portos_navio_sem_tonelagem_e_fila_miuda(self):
        obs = [o("portos.navios", self.D, 2, "santos|exportacao|soja"),
               o("portos.navios", self.D, 1, "paranagua|exportacao|soja"),
               o("portos.tonelagem", self.D, 300, "paranagua|exportacao|soja")]
        html, tab = self.lineup(obs)
        # Santos com navio e sem tonelagem: "—" (nunca 0); Paranaguá com menos de 1 mil t: "<1"
        self.assertIn("<td class='nm'>Santos</td><td class='c'>sem dado<br>sem dado</td>", tab)
        # coleta sem divisão por mês: meses "—" (nunca 0) e o total em "Sem data"
        por = html[html.index("<h3>Soja, milho e farelo de soja por porto"):]
        self.assertIn("<td class='nm'>Paranaguá</td><td class='c g0'>—</td><td class='c'>—</td><td class='c'>—</td>", por)
        self.assertIn("<td class='nm'>Santos</td><td class='c g0'>—</td>", por)
        self.assertNotIn("<td class='nm'>Santos</td><td class='c g0'>0</td>", por)
        self.assertIn("&lt;1 mil t", html)

    def test_conab_so_soja_milho_algodao_e_grupo_incompleto_omitido(self):
        ref = date(2026, 11, 27)
        obs = [o("conab.progresso_safra", ref, "90", "soja|semeadura|mato_grosso", mesma_semana_ano_anterior="80",
                 safra="2026/27"),
               o("conab.progresso_safra", ref, "50", "soja|semeadura|parana", mesma_semana_ano_anterior="52.5"),
               o("conab.progresso_safra", ref, "70", "soja|semeadura|amostra_nacional", abrangencia="2 estados",
                 mesma_semana_ano_anterior="66", media_5_anos="68.2"),
               o("conab.progresso_safra", ref, "10", "algodao|semeadura|bahia"),
               o("conab.progresso_safra", ref, "5", "algodao|semeadura|amostra_nacional", abrangencia="2 estados"),
               o("conab.progresso_safra", ref, "40", "arroz|semeadura|rio_grande_do_sul")]
        html = self.montar(obs, "safra_brasil")
        # um mapa por produto: atual (verde) x mesma semana da safra anterior (laranja), por UF
        self.assertEqual(html.count("<figure class='mapa'>"), 1)
        self.assertIn("Plantio comparativo — Soja", html)
        self.assertIn("Safra 2026/27 x 2025/26 · semana até 27/11/2026", html)
        self.assertIn("MT: 90,0% (2026/27) x 80,0% (2025/26)", html)
        self.assertIn("PR: 50,0% (2026/27) x 52,5% (2025/26)", html)
        self.assertIn("Brasil: 70,0%", html)
        self.assertIn("Média 5 anos: 68,2%", html)
        self.assertNotIn("Arroz", html)
        self.assertNotIn("Algodão", html.split("Sem mapa por falta")[0])  # algodão sem MT: não publica parcial
        self.assertIn("Sem mapa por falta de algum estado no levantamento Conab: Algodão — Plantio", html)

    def test_safra_anterior(self):
        self.assertEqual(e._safra_anterior("2026/27"), "2025/26")
        self.assertEqual(e._safra_anterior("2000/01"), "1999/00")
        self.assertEqual(e._safra_anterior("2026"), "2025")
        self.assertEqual(e._safra_anterior("x"), "")

    def test_grafico_evolucao_safra(self):
        from datetime import timedelta as td

        def curva(ano, ate=None):
            ini = date(ano, 9, 15)
            pts = [(ini + td(weeks=k), Decimal(min(100, 8 * k))) for k in range(16)]
            return [p for p in pts if ate is None or p[0] <= ate]
        ev = {f"{a}/{(a + 1) % 100:02d}": curva(a) for a in (2022, 2023, 2024, 2025)}
        ev["2026/27"] = curva(2026, date(2026, 11, 27))
        ev["2023/24"] = [(date(2023, 1, 6), Decimal("98.6"))] + ev["2023/24"]  # semana solta de outra safra
        svg = e.grafico_evolucao(ev, "2026/27", "Plantio")
        self.assertIn("Mín–máx (4 safras)", svg)
        self.assertIn("Safra 2025/26", svg)
        self.assertIn("80,0%", svg)  # rótulo da semana atual
        self.assertNotIn("Jan", svg)
        del ev["2022/23"], ev["2023/24"]
        self.assertEqual(e.grafico_evolucao(ev, "2026/27", "Plantio"), "")  # menos de 3 safras anteriores
        self.assertEqual(e._limpa_safra([(date(2023, 1, 6), 98.0), (date(2023, 9, 1), 1.0), (date(2023, 9, 8), 0.0),
                                         (date(2023, 9, 15), 5.0)]),
                         [(date(2023, 9, 1), 1.0), (date(2023, 9, 8), 0.0), (date(2023, 9, 15), 5.0)])

    def test_anexar_evolucao_falha_sem_derrubar(self):
        itens = [{"item": "conab.progresso_safra", "entidade": "soja|semeadura|amostra_nacional"}]
        e.anexar_evolucao(itens, lambda ents: (_ for _ in ()).throw(RuntimeError("bq")))
        self.assertNotIn("evolucao", itens[0])
        e.anexar_evolucao(itens, lambda ents: {ents[0]: {"2026/27": []}})
        self.assertEqual(itens[0]["evolucao"], {"2026/27": []})

    def test_argentina_so_quatro_culturas(self):
        obs = [o("argentina.progresso_ar", self.D, "48", "soja|siembra"),
               o("argentina.progresso_ar", self.D, "56", "milho|siembra"),
               o("argentina.progresso_ar", self.D, "97", "arroz|siembra")]
        html = self.montar(obs, "safra_eua_argentina")
        self.assertIn("<b>Soja</b><br><span class='ref'>Plantio</span>", html)
        self.assertNotIn("Arroz", html)

    def test_exportacao_tabelas_compactas_por_produto(self):
        sem, ant = date(2026, 11, 15), date(2026, 11, 8)
        obs = [o("anec.embarque_semanal", sem, "318000", "soja|santos"),
               o("anec.embarque_semanal", sem, "65000", "soja|paranagua"),
               o("anec.embarque_semanal", sem, "100000", "soja|santarem"),
               o("anec.embarque_semanal", sem, "54000", "soja|sao_luis_itaqui"),
               o("anec.embarque_semanal", ant, "999000", "soja|barcarena"),  # semana velha: fora da soma
               o("anec.embarque_semanal", sem, "1190000", "soja|total"),
               o("anec.embarque_mensal", date(2026, 11, 1), "4395000", "soja")]
        html = self.montar(obs, "portos")  # ANEC saiu do Comércio Exterior para o Line-up (17/12)
        self.assertIn("ANEC · Shipment Flow", html)
        self.assertIn("ANEC publica só 2026 no site atual; comparações com anos anteriores entram quando houver histórico carregado", html)
        ausente = "<td class='c'>—</td>"
        semanal = html.split("Semana a semana · ANEC")[1].split("</table>")[0]
        mensal = html.split("ANEC — mês e acumulado")[1].split("</table>")[0]
        self.assertIn(ausente * 3, semanal)
        self.assertIn(ausente + "</tr>", mensal)
        self.assertIn("ANEC — semana de 15/11 a 21/11/2026 por corredor (mil t)", html)
        # barra empilhada: Santos / Paranaguá / Arco Norte / demais portos (total menos os corredores)
        self.assertIn("<div class='pn'>Santos 318 · Paranaguá 65 · Arco Norte 154 · Demais portos 653</div></td><td class='c pr'>1.190</td>", html)
        self.assertIn("Atenção: última publicação da ANEC cobre até 21/11", html)  # edição 07/12: 16 dias
        self.assertIn("ANEC — mês e acumulado (mil t)", html)
        self.assertIn("Maior volume ANEC em novembro/26: Soja (4.395 mil t).", html)
        self.assertNotIn("_", html.split("<body")[1].split("Variação contra")[0].replace("class='", ""))

    def test_secex_compara_ano_anterior_media_mes_anterior_e_acumulado(self):
        obs = []
        for ano in range(2021, 2027):
            for mes in range(1, 12):
                obs.append(o("secex.exportacao_t", date(ano, mes, 1), str(1000 * (ano - 2020) + mes), "soja"))
        html = self.montar(obs, "exportacao")
        self.assertIn("Secex — volumes (mil t)", html)
        self.assertIn("<td class='c'>nov/25</td>", html)
        self.assertIn("Média 21–25", html)
        self.assertIn("<td class='c'>out/26</td>", html)
        self.assertIn("<td class='c'>jan–nov/26</td><td class='c'>jan–nov/25</td>", html)
        # nov/26 = 6011; nov/25 = 5011 (+20,0%); média 21-25 = 3011 (+99,6%); out/26 = 6010 (+0,0%);
        # acumulado 2026 = 11*6000 + 66 = 66066; 2025 = 55066 -> +20,0% (uma linha só, base em cima)
        self.assertIn("<tr><td class='nm'>Soja</td><td class='c pr'>6</td><td class='c'>5<br><span class='up vc'>"
                      "+20,0%</span></td><td class='c'>3<br><span class='up vc'>+99,6%</span></td>", html)
        self.assertIn("<td class='c pr'>66</td><td class='c'>55<br><span class='up vc'>+20,0%</span></td></tr>", html)
        # contribuição à variação do acumulado: +11 mil t de soja
        self.assertIn("<td class='c up'>+11</td>", html)
        self.assertIn("Maior aumento no acumulado do ano: Soja (+11 mil t).", html)

    def test_especial_mensal_quadro_dos_portos(self):
        obs = []
        for ano in (2025, 2026):
            for mes in range(1, 10):
                v = 1000 * (ano - 2024)
                obs += [o("porto_santos.movimento_mensal", date(ano, mes, 1), str(v * 3), "soja|exportacao"),
                        o("porto_santos.movimento_mensal", date(ano, mes, 1), str(v), "adubo|importacao"),
                        o("porto_santos.movimento_mensal", date(ano, mes, 1), str(v * 10), "total_geral|total"),
                        o("porto_santos.movimento_mensal", date(ano, mes, 1), "7", "sal|importacao"),
                        o("porto_paranagua.movimento_mensal", date(ano, mes, 1), str(v * 2), "milho|exportacao"),
                        o("porto_paranagua.movimento_mensal", date(ano, mes, 1), str(v * 5), "total|total")]
        html = self.montar(obs, "especial_mensal")
        self.assertIn("Porto de Santos — set/26 e acumulado jan–set (mil t)", html)
        self.assertIn("Portos do Paraná — set/26 e acumulado jan–set (mil t)", html)
        # set/26 = 6000 t de soja contra 3000 em set/25 (+100%); sal fica fora do quadro
        self.assertIn("<tr><td class='nm'>Soja (exp.)</td><td class='c pr'>6</td><td class='c'>3<br>"
                      "<span class='up vc'>+100,0%</span></td>", html)
        self.assertIn("<tr class='tot'><td class='nm'>Total</td><td class='c pr'>20</td>", html)
        self.assertIn("<tr><td class='nm'>Milho (exp.)</td><td class='c pr'>4</td>", html)
        self.assertIn("Variação do acumulado contra o ano anterior — soja e milho", html)
        self.assertIn("Santos · soja: +100,0% no acumulado do ano.", html)
        self.assertNotIn("Sal", html)
        self.assertNotIn("Outros", html)

    def test_acumulado_e_media_nunca_parciais(self):
        from nivon.terminal.boletim import _comparacao_mensal
        obs = [o("secex.exportacao_t", date(2026, m, 1), "10", "soja") for m in (1, 3)]  # falta fevereiro
        obs += [o("secex.exportacao_t", date(2025, m, 1), "5", "soja") for m in (1, 2, 3)]
        c = _comparacao_mensal(obs, "secex.exportacao_t", "soja", date(2026, 3, 1), 5)
        self.assertIsNone(c["acumulado"])
        self.assertIsNone(c["var_acumulado"])
        self.assertIsNone(c["media_anos"])  # só 1 ano anterior: sem média
        self.assertEqual(c["var_ano_anterior"], Decimal("100.00"))
        self.assertIsNone(c["mes_anterior"])  # fevereiro ausente

    def test_combustiveis_s10_e_s500_lado_a_lado_mt_primeiro(self):
        sab = date(2026, 11, 28)
        obs = [o("anp.diesel_s10", sab, "7.06", "GO"), o("anp.diesel_s10", sab, "7.48", "MT"),
               o("anp.diesel_s500", sab, "7.25", "MT"), o("anp.diesel_s10", date(2026, 11, 21), "7.4673", "MT")]
        from nivon.terminal import boletim
        itens = boletim.montar(self.D, obs, fontes_ok_hoje={"anp"}, modo="interno", modulos=["combustiveis"])
        html = e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA)
        self.assertLess(html.index("<td>MT</td>"), html.index("<td>GO</td>"))
        # pacote visual 16/12: Preço e Var. % separados para S-10 e S-500, centralizados, sem "R$" na célula
        self.assertIn("<tr><td>MT</td><td class='c pr'>7,48</td><td class='c up'>+0,2%</td>"
                      "<td class='c pr'>7,25</td><td class='c'>—</td></tr>", html)
        self.assertEqual(e.subtitulo_relatorio("combustiveis", itens),
                         "Preços médios de revenda · semana até 28/11/2026")


class MapasGrade(unittest.TestCase):
    """Mapas do Brasil em cores (grade clima_grade) com a tabela das cidades ao lado."""
    D = date(2026, 12, 10)

    def test_mapa_em_cores_e_tabela_das_cidades(self):
        from nivon.terminal import boletim
        grade = [[lat + 0.5, float(lon), 120.0] for lat in range(-20, -8) for lon in range(-60, -50)]
        obs = [o("clima.acum_15d", self.D, "78", "sorriso", nome="Sorriso"),
               o("clima.grade_acum_15d", self.D, "120", "brasil", grade=grade)]
        itens = boletim.montar(self.D, obs, fontes_ok_hoje={"clima"}, modo="interno", modulos=["clima"])
        html_ = e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA)
        self.assertIn("Chuva acumulada — últimos 15 dias", html_)
        self.assertIn("data:image/png;base64,", html_)  # campo interpolado embutido (sem rede)
        self.assertIn("<td class='nm'>Sorriso</td><td class='v'><span class='chip' style='background:#5a9acb'>"
                      "</span>78</td>", html_)  # 78 mm -> faixa 75–100
        self.assertNotIn("Brasil</td>", html_)  # a grade não vira linha de cidade; focos saíram (17/12)
        self.assertNotIn("Focos de incêndio", html_)
        self.assertNotIn("chuva prevista dia a dia", html_)  # calendários saíram (pedido de 10/12)
        _, pdf = e.gerar_pdfs([("clima", html_)])
        self.assertTrue(pdf.startswith(b"%PDF"))

    def test_umidade_do_ar_sem_grafico_dia_a_dia_e_sem_focos(self):
        from nivon.terminal import boletim
        grade = [[lat + 0.5, float(lon), 70.0] for lat in range(-20, -8) for lon in range(-60, -50)]
        obs = [o("clima.acum_15d", self.D, "78", "sorriso", nome="Sorriso"),
               o("clima.grade_acum_15d", self.D, "120", "brasil", grade=grade),
               o("clima.grade_ur_7d", self.D, "70", "brasil", grade=grade),
               o("inpe.focos_ref", self.D, "10", "MT")]
        itens = boletim.montar(self.D, obs, fontes_ok_hoje={"clima", "inpe"}, modo="interno", modulos=["clima"])
        html_ = e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA)
        self.assertIn("Umidade relativa do ar — próximos 7 dias", html_)
        self.assertNotIn("Focos de incêndio", html_)  # INPE pausado e fora do relatório desde 17/12
        self.assertNotIn("chuva dia a dia", html_)  # gráfico de MT saiu (pedido de 10/12)

    def test_sem_grade_mantem_tabelas_por_regiao(self):
        from nivon.terminal import boletim
        obs = [o("clima.acum_15d", self.D, "78", "sorriso", nome="Sorriso")]
        itens = boletim.montar(self.D, obs, fontes_ok_hoje={"clima"}, modo="interno", modulos=["clima"])
        html_ = e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA)
        self.assertNotIn("data:image/png", html_)
        self.assertIn("Chuva acumulada (mm)", html_)

    def test_valor_interpolado(self):
        from nivon.carga import mapa_clima as mc
        g = [[-12.5, -56.0, 10.0], [-12.5, -55.0, 20.0], [-13.5, -56.0, 10.0], [-13.5, -55.0, 20.0]]
        self.assertAlmostEqual(mc.valor_em(g, -13.0, -55.5), 15.0)
        self.assertEqual(mc.cor(mc.TEMPERATURA, 36.0), "#d73027")
        self.assertIsNone(mc.valor_em(g, 0.0, -40.0))



class ContratoMinimo(unittest.TestCase):
    """ED-07: OK só com edição completa e entregue; PARCIAL abaixo da cobertura mínima; e-mail não enviado não é entrega."""

    @staticmethod
    def it(valor):
        return {"valor": None if valor is None else Decimal(valor)}

    def test_um_de_doze_itens_com_valor_e_parcial(self):
        rels = [("mercado", "Resumo de Mercado", [self.it("1")] * 10),
                ("fretes", "Fretes", [self.it("1")] + [self.it(None)] * 11)]
        itens = [i for _, _, lista in rels for i in lista]
        self.assertEqual(e.situacao_final(itens, rels, erro_pdf=None, erro_email=None, entrega="ENVIADO"),
                         ("PARCIAL", 0, "cobertura:1/12 rel=fretes"))

    def test_total_do_dia_abaixo_do_minimo_e_parcial_e_completo_e_ok(self):
        rels = [("a", "A", [self.it("1")] * 6 + [self.it(None)] * 4),
                ("b", "B", [self.it("1")] * 7 + [self.it(None)] * 3)]  # 13/20 = 65% < 70%; nenhum < 50%
        itens = [i for _, _, lista in rels for i in lista]
        self.assertEqual(e.situacao_final(itens, rels, erro_pdf=None, erro_email=None, entrega="ENVIADO"),
                         ("PARCIAL", 0, "cobertura:13/20 total"))
        rels = [("a", "A", [self.it("1")] * 10)]
        self.assertEqual(e.situacao_final(rels[0][2], rels, erro_pdf=None, erro_email=None, entrega="ENVIADO"),
                         ("OK", 0, None))

    def test_email_sem_envio_nao_conta_como_entregue(self):
        rels = [("a", "A", [self.it("1")] * 10)]
        for entrega in ("NAO_CONFIGURADO", "SEM_PDF"):
            self.assertEqual(e.situacao_final(rels[0][2], rels, erro_pdf=None, erro_email=None, entrega=entrega),
                             ("FALHA", 1, f"entrega:{entrega}"))
        # job real sem os segredos do e-mail: boletim gravado, mas a saúde mostra que não houve entrega
        gravados, saude = {}, []
        seg = date(2026, 12, 7)
        cod = e.main([], env=ENV, consultar=lambda *a: [o("dolar_fechamento.usd_brl_17h", seg, "5.6", "BRL=X")],
                     ultimas=lambda p: {"mercado": AGORA}, gravar=lambda b, a: gravados.update(a) or list(a),
                     registrar=lambda r, **k: saude.extend(r), agora=lambda: AGORA)
        self.assertEqual(cod, 1)
        self.assertIn("boletim/ultimo.pdf", gravados)
        self.assertEqual((saude[0]["status"], saude[0]["etapa_falha"]), ("FALHA", "entrega:NAO_CONFIGURADO"))

    def test_parcial_ainda_envia_o_email_e_grava(self):
        chamadas, saude = [], []
        seg = date(2026, 12, 7)

        def envia(env, d, pdfs, completo, **kw):
            chamadas.append(d)
            return {"status": "ENVIADO", "anexos": len(pdfs)}
        cod = e.main([], env=ENV, consultar=lambda *a: [o("dolar_fechamento.usd_brl_17h", seg, "5.6", "BRL=X")],
                     ultimas=lambda p: {"mercado": AGORA}, gravar=lambda b, a: list(a),
                     registrar=lambda r, **k: saude.extend(r), agora=lambda: AGORA, email=envia)
        self.assertEqual(cod, 0)  # sem nova tentativa do Cloud Run (que reenviaria o e-mail)
        self.assertEqual(chamadas, [seg])
        self.assertEqual(saude[0]["status"], "PARCIAL")
        self.assertRegex(saude[0]["etapa_falha"], r"^cobertura:\d+/\d+ (rel=\w+|total)$")


class FrescorPelaSerie(unittest.TestCase):
    """ED-02: execução OK sem dado novo não torna a fonte fresca; fonte mensal não é julgada como diária."""
    D = date(2026, 12, 16)
    T = datetime(2026, 12, 16, 9, 40, tzinfo=timezone.utc)

    def test_serie_antiga_com_execucao_ok_sem_dado_novo_nao_e_fresca(self):
        # cbot diária parada há 10 dias, mas o coletor "mercado" rodou OK há 1 h
        obs = [o("cbot.soja_c1", self.D - timedelta(days=n), "1000", "ZSF27.CBT") for n in range(10, 30)]
        ult = {"mercado": self.T - timedelta(hours=1)}
        self.assertIn("cbot", e.fontes_frescas(ult, self.T))  # só a execução: regra antiga diria fresca
        frescas = e.fontes_frescas(ult, self.T, obs=obs, d=self.D)
        self.assertNotIn("cbot", frescas)
        self.assertIn("ice", frescas)  # sem observação para decidir: mantém a regra da execução

    def test_serie_diaria_em_dia_continua_fresca(self):
        obs = [o("cbot.soja_c1", self.D - timedelta(days=n), "1000", "ZSF27.CBT") for n in range(0, 20)]
        frescas = e.fontes_frescas({"mercado": self.T - timedelta(hours=1)}, self.T, obs=obs, d=self.D)
        self.assertIn("cbot", frescas)

    def test_fonte_mensal_com_referencia_do_mes_passado_e_fresca(self):
        ult = {"secex": self.T - timedelta(hours=3)}
        meses = [date(2026, m, 1) for m in range(1, 12)]  # jan..nov/2026; edição de 16/12
        obs = [o("secex.exportacao_t", m, "1000", "soja") for m in meses]
        self.assertIn("secex", e.fontes_frescas(ult, self.T, obs=obs, d=self.D))
        # uma referência só: a marca mensal do catálogo (comparar_anos) dá a cadência, nunca diária
        self.assertIn("secex", e.fontes_frescas(ult, self.T, obs=[o("secex.exportacao_t", date(2026, 11, 1), "1", "soja")],
                                                d=self.D))
        # mensal parada desde agosto (mais de 2 publicações perdidas): não é fresca
        velhas = [o("secex.exportacao_t", date(2026, m, 1), "1000", "soja") for m in range(1, 9)]
        self.assertNotIn("secex", e.fontes_frescas(ult, self.T, obs=velhas, d=self.D))

    def test_atraso_por_serie_respeita_cadencia_e_fonte(self):
        dados = e.config.carregar()
        obs = [o("cbot.soja_c1", self.D - timedelta(days=n), "1") for n in (10, 11)]
        obs.append(o("cbot.soja_c2", date(2026, 1, 1), "1"))
        self.assertEqual(e.series_atrasadas(obs, self.D, dados), {"cbot.soja_c1": date(2026, 12, 6)})
        # A série semanal em dia evita o aviso da série parada na mesma fonte.
        obs.extend(o("cbot.milho_c1", self.D - timedelta(days=n), "1") for n in (7, 14))
        self.assertEqual(e.series_atrasadas(obs, self.D, dados), {})

    def test_motivo_ordena_e_corta_entre_series(self):
        longa = "a" * 468
        motivo = e._motivo_atraso({longa: self.D, "z": self.D})
        self.assertEqual(len(motivo), 500)
        self.assertEqual(motivo, f"dado atrasado: {longa} (16/12/2026); +1")
        atrasadas = {"z": self.D, "b" * 480: self.D, "a": self.D}
        self.assertEqual(e._motivo_atraso(atrasadas), "dado atrasado: a (16/12/2026); +2")
        self.assertEqual(e._motivo_atraso({"z": self.D, "a": self.D}),
                         "dado atrasado: a (16/12/2026); z (16/12/2026)")

    def test_cadencia_e_atraso(self):
        self.assertEqual(e.cadencia_dias([date(2026, 12, d) for d in (1, 2, 3, 4, 7, 8)]), 1.0)
        self.assertIsNone(e.cadencia_dias([date(2026, 12, 1)]))
        self.assertEqual(e.cadencia_dias([date(2026, 12, 1)], {"comparar_anos": 5}), 31.0)
        self.assertEqual(e.atraso_maximo_dias(1), 5)
        self.assertEqual(e.atraso_maximo_dias(7), 17.5)


class ConsultaFretesTiaTiub(unittest.TestCase):
    def test_linhas_antigas_tia_tiub_como_araguari_ficam_fora_da_consulta(self):
        """AGRO-02: o valor do corredor TIA/TIUB gravado antes como Araguari não volta ao boletim."""
        capturado = {}

        class Job:
            def result(self):
                return []

        class Cliente:
            def query(self, sql, job_config=None):
                capturado["sql"] = sql
                return Job()

        class Sdk:
            ScalarQueryParameter = ArrayQueryParameter = staticmethod(lambda *a: a)
            QueryJobConfig = staticmethod(lambda **k: k)

        e.consultar_observacoes("p", "d", date(2026, 12, 15), ["fretes_informados.frete_historico"],
                                cliente=Cliente(), sdk=Sdk)
        sql = " ".join(capturado["sql"].split())
        self.assertIn("AND NOT (JSON_VALUE(campos, '$.serie') = 'fretes_informados.frete_historico' "
                      "AND JSON_VALUE(campos, '$.coluna_pdf') = 'TIA / TIUB' "
                      "AND ENDS_WITH(IFNULL(JSON_VALUE(campos, '$.entidade'), ''), '|araguari'))", sql)
        self.assertIn("AND data_coleta <= CURRENT_TIMESTAMP()", sql)
        # campos do line-up por mês e da Secex por porto chegam ao relatório
        for campo in ("navios_mes", "base_mes", "data_coleta", "urf_nome"):
            self.assertIn(f"'$.{campo}')", sql)


class FundosRetirado(unittest.TestCase):
    """Relatório Fundos (CFTC) saiu do boletim em 09/12/2026 (65472ac9); só a coleta CFTC continua."""

    def test_fundos_fora_do_boletim(self):
        import json
        from pathlib import Path
        cfg = json.loads((Path(__file__).resolve().parents[1] / "config" / "fontes.yaml").read_text())
        self.assertFalse([m for m in cfg["boletim"]["modulos"] if "fundo" in m or "cftc" in m])
        self.assertFalse(hasattr(e, "_FUNDOS"))
