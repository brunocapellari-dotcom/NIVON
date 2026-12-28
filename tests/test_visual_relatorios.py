"""Visual dos relatórios (pacote de design de 16/12): moldura comum e layout por relatório.

O pacote define LAYOUT e VISUAL; dados e regras de dado continuam os do repositório. Aqui só se testa
a apresentação: cabeçalho repetido, rodapé, tokens, texto mínimo de 7,5 pt e os blocos de cada relatório."""
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from nivon.carga import edicao_boletim as e

AGORA = datetime(2026, 12, 7, 9, 40, tzinfo=timezone.utc)
D = date(2026, 12, 7)


def pdf_de(html_):
    """(n.º de páginas, menor fonte em pt, textos por página) do PDF renderizado; None sem WeasyPrint."""
    try:
        import io
        import pdfplumber
        _, completo = e.gerar_pdfs([("x", html_)])
    except ImportError:
        return None
    with pdfplumber.open(io.BytesIO(completo)) as pdf:
        tamanhos = [c["size"] for p in pdf.pages for c in p.chars]
        return len(pdf.pages), min(tamanhos), [p.extract_text() or "" for p in pdf.pages]


class Moldura(unittest.TestCase):
    def test_tokens_cabecalho_running_e_rodape(self):
        h = e.render_html([], D, repeticao=False, gerado_em=AGORA, relatorio="Diesel", distribuicao=True,
                          credito="Criado por Fulano", subtitulo="Preços médios de revenda")
        self.assertIn(":root{--nivon-primaria:#153D2B;", h)
        self.assertIn("--nivon-dourado:#C9A633", h)
        self.assertIn("header{position:running(cab)", h)
        self.assertIn("@top-center{content:element(cab)", h)
        self.assertIn('content:counter(page) " / " counter(pages)', h)
        self.assertIn("border-top:0.6pt solid", h)
        self.assertIn("<div class='tit'><h1>Diesel</h1><p class='st'>Preços médios de revenda</p></div>", h)
        self.assertIn("'Lato','DejaVu Sans'", h)

    def test_subtitulo_semanal_usa_a_ultima_referencia_com_dado(self):
        lista = [{"data_referencia": date(2026, 12, 13), "valor": 7}, {"data_referencia": date(2026, 12, 20),
                                                                        "valor": None}]
        self.assertEqual(e.subtitulo_relatorio("combustiveis", lista),
                         "Preços médios de revenda · semana até 13/12/2026")
        self.assertEqual(e.subtitulo_relatorio("mercado", lista), "Inteligência de mercado e agronegócio")

    def test_relatorio_de_um_modulo_nao_repete_o_nome_numa_faixa(self):
        from nivon.terminal import boletim
        obs = [{"serie": "argentina.progresso_ar", "entidade": "soja|siembra", "data_referencia": D, "valor": "48",
                "natureza": "OBSERVADO", "campos": {}}]
        itens = boletim.montar(D, obs, fontes_ok_hoje={"argentina"}, modo="interno", modulos=["safra_eua_argentina"])
        self.assertTrue(itens)
        nome = "Safra e Comércio Internacional"
        h = e.render_html(itens, D, repeticao=False, gerado_em=AGORA, relatorio=nome, distribuicao=True)
        self.assertNotIn(f"<div class='faixa'> {nome}", h)
        self.assertIn(f"<h1>{nome}</h1>", h)
        h = e.render_html(itens, D, repeticao=False, gerado_em=AGORA)  # boletim inteiro: faixa por módulo
        self.assertIn(f"<div class='faixa'>🌎 {nome}</div>", h)

    def test_pdf_com_cabecalho_em_todas_as_paginas_e_texto_minimo(self):
        corpo = "".join(f"<p>linha {k}</p>" for k in range(160))
        h = e.render_html([], D, repeticao=False, gerado_em=AGORA, relatorio="Teste", distribuicao=True)
        r = pdf_de(h.replace("</div></body>", corpo + "</div></body>"))
        if r is None:
            self.skipTest("WeasyPrint ausente")
        paginas, menor, textos = r
        self.assertGreater(paginas, 1)
        self.assertTrue(all("Teste" in t and "NIVON · Inteligência em Agronegócio e Logística" in t for t in textos))
        self.assertTrue(textos[-1].rstrip().endswith(f"{paginas} / {paginas}"))
        self.assertGreaterEqual(round(menor, 1), 7.5)


if __name__ == "__main__":
    unittest.main()


def _obs(serie, d, valor, entidade=None, **campos):
    return {"serie": serie, "entidade": entidade, "data_referencia": d, "valor": valor, "natureza": "OBSERVADO",
            "campos": campos}


class Diesel(unittest.TestCase):
    D = date(2026, 12, 14)
    POLOS = ("MT|CUIABA", "MT|RONDONOPOLIS", "MT|SINOP", "MT|SORRISO", "BA|BARREIRAS", "GO|RIO VERDE", "MA|BALSAS",
             "MG|UBERLANDIA", "MS|DOURADOS", "PA|PARAGOMINAS", "PR|CASCAVEL", "RO|VILHENA", "RS|CRUZ ALTA",
             "TO|ARAGUAINA")

    def itens(self):
        from nivon.terminal import boletim
        a, b = date(2026, 12, 6), date(2026, 12, 13)
        obs = []
        for k, uf in enumerate(("MT", "GO", "MG", "MS", "PA", "PR", "RO", "SP", "BR")):
            obs += [_obs("anp.diesel_s10", a, "7.40", uf), _obs("anp.diesel_s10", b, f"7.{30 + k}", uf),
                    _obs("anp.diesel_s500", b, "7.10", uf)]
        for k, c in enumerate(self.POLOS):
            obs += [_obs("anp.diesel_s10_cidade", a, "7.50", c), _obs("anp.diesel_s10_cidade", b, f"7.{40 + k}", c),
                    _obs("anp.diesel_s500_cidade", b, "7.20", c)]
        itens = boletim.montar(self.D, obs, fontes_ok_hoje={"anp"}, modo="interno", modulos=["combustiveis"])
        semanas = {date(2025, 1, 4) + __import__("datetime").timedelta(days=7 * k): __import__("decimal").Decimal("7.1")
                   for k in range(100)}
        e.anexar_curvas_diesel(itens, lambda: {(s, ent): semanas for s, ent, _ in e.GRAFICOS_DIESEL})
        return itens

    def test_duas_tabelas_em_dois_niveis_comentario_por_regra_e_uma_pagina(self):
        itens = self.itens()
        h = e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA, relatorio="Diesel", distribuicao=True,
                          subtitulo=e.subtitulo_relatorio("combustiveis", itens))
        self.assertIn("<h3>Estados</h3>", h)
        self.assertIn("<h3>Polos do agronegócio</h3>", h)
        self.assertEqual(h.count("<td colspan='2' class='c'>S-10</td><td colspan='2' class='c'>S-500</td>"), 2)
        self.assertIn("Evolução do S-10 · R$/L", h)
        # média nacional: última linha de Estados e 4º gráfico (no lugar de Rio Verde, pedido de 17/12)
        estados = h.split("<h3>Estados</h3>")[1].split("</table>")[0]
        self.assertTrue(estados.rstrip().endswith("</tr>") and estados.rfind("<td>Brasil</td>") > estados.rfind("<td>SP</td>"))
        self.assertIn("<h4 class='sub'>Brasil (média nacional)</h4>", h)
        self.assertNotIn("Rio Verde (GO)</h4>", h)
        self.assertNotIn("R$ 7,", h.split("<h3>Estados</h3>")[1].split("</table>")[0])  # unidade no cabeçalho
        # comentário só com fato da tabela: MT na semana e os polos de maior alta e queda
        self.assertIn("<div class='coment'><b>Comentário</b><p>S-10 em Mato Grosso: R$ 7,30/L, −1,4% na semana.", h)
        self.assertIn("Maior alta entre os polos: Araguaína (TO), +0,4%.", h)
        self.assertIn("Maior queda: Cuiabá (MT), −1,3%.", h)
        r = pdf_de(h)
        if r is None:
            self.skipTest("WeasyPrint ausente")
        paginas, menor, _ = r
        self.assertEqual(paginas, 1)  # pacote: 1 página obrigatória com 8 UFs e 14 polos
        self.assertGreaterEqual(round(menor, 1), 7.5)

    def test_datas_por_preco_contra_subtitulo_em_uma_pagina(self):
        itens = self.itens()
        for i in itens:
            if i["item"] == "anp.diesel_s10":
                i["data_referencia"] = date(2026, 12, 6)
            elif i["item"] == "anp.diesel_s10_cidade":
                i["data_referencia"] = date(2026, 12, 5) if i["entidade"] == "MT|CUIABA" else date(2026, 11, 21)
            elif i["item"] == "anp.diesel_s500_cidade":
                i["data_referencia"] = date(2026, 11, 28)
                if i["entidade"] == "MT|SINOP":
                    i.update(valor=None, variacao_pct=None, data_referencia=self.D)
        for dist in (False, True):
            h = e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA, relatorio="Diesel",
                              distribuicao=dist, subtitulo=e.subtitulo_relatorio("combustiveis", itens))
            estados = h.split("<h3>Estados</h3>")[1].split("</table>")[0]
            polos = h.split("<h3>Polos do agronegócio</h3>")[1].split("</table>")[0]
            self.assertIn("7,30 <span class='ref'>06/12</span></td>", estados)
            self.assertIn("7,10</td>", estados)
            self.assertIn("7,40 <span class='ref'>05/12</span></td>", polos)
            self.assertIn("7,20 <span class='ref'>28/11</span></td>", polos)
            self.assertIn("<td class='c pr'>—</td>", polos)
            self.assertIn("7,41 <span class='ref'>21/11</span></td>", polos)
        r = pdf_de(h)
        if r is None:
            self.skipTest("WeasyPrint ausente")
        paginas, menor, textos = r
        self.assertEqual(paginas, 1)
        self.assertGreaterEqual(round(menor, 1), 7.5)
        self.assertIn("7,30 06/12", textos[0])
        self.assertIn("7,20 28/11", textos[0])

    def test_quadro_inteiro_anterior_ao_subtitulo(self):
        for polos_antigos in (False, True):
            itens = self.itens()
            for i in itens:
                if (i["entidade"] in self.POLOS) == polos_antigos:
                    i["data_referencia"] = date(2026, 12, 6)
            for dist in (False, True):
                with self.subTest(polos_antigos=polos_antigos, distribuicao=dist):
                    h = e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA, relatorio="Diesel",
                                      distribuicao=dist, subtitulo=e.subtitulo_relatorio("combustiveis", itens))
                    self.assertIn("semana até 13/12", h)
                    estados, polos = h.split("<h3>Polos do agronegócio</h3>")
                    marca = "<span class='ref'>06/12</span>"
                    self.assertEqual(estados.count(marca), 0 if polos_antigos else 18)
                    self.assertEqual(polos.count(marca), 28 if polos_antigos else 0)
                    self.assertIn("−1,4% na semana." if polos_antigos else "−1,4% na semana até 06/12.", h)
                    data = " (semana até 06/12)" if polos_antigos else ""
                    self.assertIn(f"Maior alta entre os polos{data}: Araguaína (TO)", h)
                    self.assertIn(f"Maior queda{data}: Cuiabá (MT)", h)
            r = pdf_de(h)
            if r is None:
                self.skipTest("WeasyPrint ausente")
            self.assertEqual(r[0], 1)
            self.assertIn("7,40 06/12" if polos_antigos else "7,30 06/12", r[2][0])

    def test_comentario_data_mt_e_extremos_da_ultima_semana_dos_polos(self):
        itens = self.itens()
        for i in itens:
            if i["item"] == "anp.diesel_s10" and i["entidade"] == "MT":
                i["data_referencia"] = date(2026, 12, 6)
            if i["entidade"] in (self.POLOS[0], self.POLOS[-1]):
                i["data_referencia"] = date(2026, 11, 29)
            elif i["entidade"] in self.POLOS:
                i["data_referencia"] = date(2026, 12, 6)
        por = {(i["item"], i["entidade"]): i for i in itens}
        t = e._comentario_diesel(por, ["MT"], self.POLOS)
        self.assertIn("na semana até 06/12", t)
        self.assertIn("Maior alta entre os polos (semana até 06/12): Cruz Alta (RS)", t)
        self.assertIn("Maior queda (semana até 06/12): Rondonópolis (MT)", t)
        por["anp.diesel_s500_cidade", self.POLOS[1]]["data_referencia"] = self.D
        self.assertNotIn("Maior", e._comentario_diesel(por, ["MT"], self.POLOS))

    def test_sem_variacao_sem_comentario(self):
        self.assertEqual(e._comentario(""), "")
        self.assertEqual(e._comentario_diesel({}, [], []), "")


class Fretes(unittest.TestCase):
    D = date(2026, 12, 15)  # terça

    ROTAS = ("sorriso|rondonopolis", "sorriso|santos_guaruja", "sorriso|paranagua",
             "campo_novo_do_parecis|rondonopolis", "campo_novo_do_parecis|santos_guaruja",
             "campo_novo_do_parecis|paranagua", "sinop|itaituba", "sapezal|porto_velho")

    def pagina(self, completo=True):
        from nivon.terminal import boletim
        from nivon.nucleo import config
        from nivon.carga.fretes_informados import SERIE_SEMANAL
        obs = [dict(_obs("imea.frete_graos", date(2026, 12, 11), "149.25", "sorriso_rondonopolis"),
                    natureza="INFORMADO"),
               dict(_obs("imea.frete_graos", date(2026, 12, 11), "260", "imea_sorriso_miritituba"),
                    natureza="ESTIMADO")]
        if completo:
            for rota in (*self.ROTAS, "sorriso|araguari_uberaba"):
                dados_rota = [(2023, 50, 80), (2025, 50, 120), (2026, 48, 90), (2026, 49, 100), (2026, 50, 150)]
                if rota == self.ROTAS[-1]:
                    dados_rota = [(2026, 15, 220)]
                for ano, sem, valor in dados_rota:
                    dia = date.fromisocalendar(ano, sem, 5)
                    natureza = "ESTIMADO" if rota == "sinop|itaituba" else "INFORMADO"
                    obs.append(dict(_obs(SERIE_SEMANAL, dia, str(valor), rota), natureza=natureza))
        dados = config.carregar()
        frescas = {"imea", "fretes_informados"}
        itens = boletim.montar(self.D, obs, fontes_ok_hoje=frescas, dados=dados, modulos=["fretes"])
        e.completar_fretes(itens, obs, self.D, frescas, dados)
        return e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA,
                             relatorio="Fretes Rodoviários", distribuicao=True)

    def test_visao_e_planilha_sem_recalculo_na_semana_e_na_anterior(self):
        from unittest.mock import Mock
        from nivon.terminal import boletim

        cliente, sdk = Mock(), Mock()
        visao, raw = Mock(), Mock()
        visao.result.return_value = [
            dict(entidade="imea_sorriso_miritituba", data=date(2026, 12, dia), valor=valor, natureza="ESTIMADO")
            for dia, valor in [(4, 201), (11, 301.5), (15, 350)]]
        raw.result.return_value = []
        cliente.query.side_effect = [visao, raw]
        obs = e.consultar_observacoes("p", "nivon_raw", self.D, ["imea.frete_graos", e.SERIE_SEMANAL],
                                      {e.SERIE_SEMANAL: 1400}, cliente=cliente, sdk=sdk)
        self.assertIn("nivon_core.frete_imea", cliente.query.call_args_list[0].args[0])
        sdk.ScalarQueryParameter.assert_any_call("janela", "INT64", 1400)
        sdk.ArrayQueryParameter.assert_any_call("series", "STRING", [e.SERIE_SEMANAL])
        itens = boletim.montar(self.D, obs, fontes_ok_hoje={"imea"}, modulos=["fretes"])
        tabela = e._tabela_fretes(itens, str).split("</table>")[0]
        self.assertIn("301,50</td><td class='c up'>+50,0%", tabela)
        self.assertNotIn("350,00", tabela)

    def test_oito_rotas_fixas_na_ordem_com_traco_sem_dado(self):
        from nivon.nucleo import referencias
        self.assertEqual(tuple(referencias.fretes()["rotas_prioritarias"]["entidades_semanais"]), self.ROTAS)
        h = self.pagina(False)
        tabela = h.split("<h3>Rotas prioritárias — frete de grãos (R$/t)</h3>")[1].split("</table>")[0]
        self.assertEqual(tabela.count("<tr>"), 8)
        self.assertIn("<td class='dst'>Rondonópolis</td><td class='c'>612</td><td class='c pr'>149,25", tabela)
        self.assertIn("<td class='dst'>Rondonópolis</td><td class='c'>—</td><td class='c pr'>—</td>", tabela)
        self.assertIn("260,00", tabela)
        self.assertIn("ESTIMADO", h)
        self.assertNotIn(">0,00<", tabela)
        self.assertNotIn("MDF-e", h)
        self.assertIn("aria-label='Rotas prioritárias de frete da semana'", h)
        self.assertIn("6 de 8 rotas sem cotação na semana.", h)
        self.assertEqual(tabela.count("<td class='c'>—</td></tr>"), 8)

    def test_duas_paginas_tabela_mapa_e_sazonalidade(self):
        import re
        h = self.pagina()
        for bloco in ("Frete de grãos nas rotas prioritárias", "Frete semanal ao longo do ano", "Análise de fretes",
                      "Média 2023, 2025", "Semana 50 · 07/12 a 13/12/2026", "(Atualizado em 10/04/2026)"):
            self.assertIn(bloco, h)
        tabela = h.split("<table class='tab frt'>")[1].split("</table>")[0]
        pares = [(o, d) for o in ("Sorriso", "Campo Novo do Parecis")
                 for d in ("Rondonópolis", "Santos/Guarujá", "Paranaguá")]
        pares += [("Sinop", "Miritituba (Itaituba/PA)"), ("Sapezal", "Porto Velho")]
        self.assertEqual(re.findall("<tr><td>(.*?)</td><td class='dst'>(.*?)</td>", tabela), pares)
        self.assertEqual(re.findall("aria-label='Frete semanal (.*?)'", h), [f"{o} → {d}" for o, d in pares])
        self.assertNotIn("Uberaba", h)
        self.assertNotIn("Histórico de preços por origem", h)
        self.assertIn("+50,0%</td><td class='c up'>+25,0%</td><td class='c up'>+50,0%", tabela)
        self.assertNotIn("149,25", tabela)
        self.assertNotIn("260,00", tabela)
        self.assertIn("2 anos", tabela)
        self.assertIn("Acima da média", h)
        self.assertIn(" C", h.split("aria-label='Frete semanal ")[1].split("</svg>")[0])
        self.assertEqual(tabela.split("Sapezal")[1].count(">—</td>"), 3)
        r = pdf_de(h)
        if r is None:
            self.skipTest("WeasyPrint ausente")
        paginas, menor, textos = r
        self.assertEqual(paginas, 2)
        self.assertIn("FRETE SEMANAL AO LONGO DO ANO", textos[1])
        self.assertGreaterEqual(round(menor, 1), 7.5)


class SazonalFrete(unittest.TestCase):
    def test_curva_monotona_sem_ultrapassar_extremos_nem_ligar_lacunas(self):
        pts = [(0, 1), (3, 10), (6, 11), (9, 2), (12, 2), None, (18, 3)]
        curva = e._curva_frete(pts)
        self.assertEqual(curva.count("M"), 2)
        trechos = curva.split(" M")[0].split(" C")[1:]
        self.assertEqual(len(trechos), 4)
        for (x, y), (xf, yf), trecho in zip(pts, pts[1:], trechos):
            x1, y1, x2, y2, x3, y3 = map(float, trecho.split())
            self.assertEqual((x1, x2, x3, y3), (x + 1, xf - 1, xf, yf))
            alturas = [y, y1, y2, yf]
            self.assertEqual(alturas, sorted(alturas, reverse=y > yf))

    def test_semana_53_na_virada_nao_usa_semana_52_do_ano_anterior(self):
        from nivon.carga.fretes_informados import SERIE_SEMANAL
        item = dict(data_edicao=date(2027, 1, 5), item=SERIE_SEMANAL, entidade="sorriso|rondonopolis",
                    valor=Decimal(150), historico=[(date(2027, 1, 1), Decimal(150)),
                                                  (date(2026, 12, 25), Decimal(120)),
                                                  (date(2025, 12, 26), Decimal(100))])
        h = e._tabela_fretes([item], str)
        self.assertIn("Semana 53 · 28/12 a 03/01/2027", h)
        self.assertIn("+25,0%</td><td class='c'>—</td><td class='c'>—</td>", h)

    def test_legenda_da_media_cita_so_os_anos_que_entram(self):
        h = {date.fromisocalendar(a, m, 5): 100 + a - 2000 for a in (2019, 2021, 2022, 2023) for m in range(1, 13)}
        h.update({date.fromisocalendar(2026, m, 5): 130 for m in range(1, 8)})
        g = e.grafico_sazonal(h, 2026, "x")
        self.assertIn("Média 2019, 2021–2023", g)
        self.assertNotIn("2019–2023", g)
        self.assertEqual(e._periodo_anos([2025]), "2025")


class LineUp(unittest.TestCase):
    D = date(2026, 12, 15)

    def test_programacao_por_mes_portos_e_sem_dado_em_tres_paginas(self):
        from nivon.terminal import boletim
        obs = []
        for porto in ("paranagua", "santos", "sao_francisco_do_sul", "santarem", "itaqui"):
            for fluxo, prod, t in (("exportacao", "soja", 360000), ("exportacao", "milho", 240000),
                                   ("importacao", "fertilizantes", 120000)):
                ent = f"{porto}|{fluxo}|{prod}"
                obs += [_obs("portos.navios", self.D, 6, ent, navios_chegados=4), _obs("portos.tonelagem", self.D, t, ent),
                        _obs("portos.espera_media", self.D, "8.5", ent, navios_chegados=4)]
                for mes, parte in (("2026-12", 0.5), ("2027-01", 0.5)):
                    obs.append(_obs("portos.tonelagem_mes", self.D, int(t * parte), f"{ent}|{mes}", navios_mes=3))
        # ANEC ocupa a terceira página.
        for p, v in (("santos", 318000), ("paranagua", 65000), ("santarem", 154000), ("total", 1190000)):
            obs.append(_obs("anec.embarque_semanal", date(2026, 12, 7), str(v), f"soja|{p}"))
        for ano in (2025, 2026):
            for mes in range(1, 12):
                obs.append(_obs("anec.embarque_mensal", date(ano, mes, 1), str(4000000 + mes * 1000), "soja"))
        itens = boletim.montar(self.D, obs, fontes_ok_hoje={"portos", "anec"}, modo="interno", modulos=["portos"])
        h = e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA, relatorio="Line-up dos Portos",
                          distribuicao=True)
        self.assertNotIn("Programação por produto", h)
        self.assertIn("line-up de 15/12/2026 · 5 de 7 portos · mil toneladas", h)
        self.assertIn("table.lup4 tr td{text-align:center", h)
        self.assertIn("Importação", h)
        self.assertIn("60<br>sem dado", h)
        self.assertIn("Soja: 900 mil t programadas para dez/26 e 900 mil t para jan/27.", h)
        # pág. 2: soja, milho e farelo por porto e mês; total Paranaguá + Santos (decisão do dono, 08/12)
        self.assertIn("<tr class='tot'><td class='nm'>Paranaguá + Santos</td><td class='c g0'>360</td>"
                      "<td class='c'>360</td><td class='c'>0</td><td class='c g0'>240</td>", h)
        self.assertIn("<tr><td class='nm'>Vila do Conde</td><td class='c sd' colspan='10'>sem dado nesta coleta", h)
        self.assertIn("Sem dado nesta coleta: Vila do Conde, Itacoatiara.", h)
        self.assertIn("Análise de line-up", h)
        antes, faixa, depois = h.partition("ANEC · Shipment Flow")
        self.assertTrue(faixa)
        self.assertNotIn("ANEC", antes)
        self.assertTrue(depois.split("<h3>", 1)[1].startswith("ANEC — semana de"))
        self.assertNotIn("O que mudou", h)
        for termo in ("PortWatch", "line-up público", "Fila por porto e produto"):  # termos que o dono rejeitou
            self.assertNotIn(termo, h)
        r = pdf_de(h)
        if r is None:
            self.skipTest("WeasyPrint ausente")
        paginas, menor, textos = r
        self.assertEqual(paginas, 3)
        self.assertGreaterEqual(round(menor, 1), 7.5)
        self.assertNotIn("ANEC", "".join(textos[:2]).upper())
        self.assertIn("ANEC — SEMANA DE 07/12 A 13/12/2026 POR CORREDOR", textos[2].upper())
        self.assertIn("IMPORTAÇÃO", textos[1].upper())
        self.assertIn("SEMANA A SEMANA", textos[2].upper())
        self.assertIn("ANEC — MÊS E ACUMULADO", textos[2].upper())
        self.assertIn("44.066", textos[2])

    def test_zero_publicado_no_mapa_e_produto_ausente_do_line_up_e_zero(self):
        import re
        from nivon.terminal import boletim
        obs = []
        for porto, t in (("paranagua", 360000), ("santos", 0)):
            ent = f"{porto}|exportacao|soja"
            obs += [_obs("portos.navios", self.D, 6 if t else 0, ent), _obs("portos.tonelagem", self.D, t, ent)]
        itens = boletim.montar(self.D, obs, fontes_ok_hoje={"portos"}, modo="interno", modulos=["portos"])
        h = e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA, relatorio="Line-up dos Portos",
                          distribuicao=True)
        self.assertIn(">0 mil t</tspan>", h)            # zero publicado: "0 mil t", não "sem dado"
        self.assertIn(">sem dado</tspan>", h)           # porto sem coleta: só ele fica vazio
        # Santos coletado com 0 navios: 0 em todos os meses (zero publicado); espera sem navio = "—"
        self.assertIn("<tr><td class='nm'>Santos</td><td class='c g0'>0</td><td class='c'>0</td><td class='c'>0</td>", h)
        self.assertIn("<tr><td class='nm'>São Francisco do Sul</td><td class='c sd' colspan='10'>sem dado nesta coleta", h)
        # Paranaguá e São Francisco do Sul: círculos deslocados não se sobrepõem
        mapa = e._mapa_portos({"paranagua": Decimal(900000), "sao_francisco_do_sul": Decimal(900000)},
                              {"paranagua": "Paranaguá", "sao_francisco_do_sul": "São Francisco do Sul"})
        c = [tuple(map(float, m)) for m in re.findall(
            r"<circle cx='([\d.-]+)' cy='([\d.-]+)' r='([\d.]+)' fill='#286143'", mapa)]
        self.assertEqual(len(c), 2)
        (x1, y1, r1), (x2, y2, r2) = c
        self.assertGreater(((x1 - x2) ** 2 + (y1 - y2) ** 2) ** 0.5, r1 + r2)

    def test_navio_sem_tonelagem_nao_vira_zero_no_mapa_nem_no_perfil(self):
        # revisão do Codex (PR #363): navio na fila com tonelagem não publicada
        from nivon.terminal import boletim
        obs = [_obs("portos.navios", self.D, 2, "santos|exportacao|soja"),               # sem tonelagem alguma
               _obs("portos.navios", self.D, 6, "paranagua|exportacao|soja"),
               _obs("portos.tonelagem", self.D, 360000, "paranagua|exportacao|soja"),
               _obs("portos.navios", self.D, 3, "paranagua|importacao|fertilizantes")]   # parte sem tonelagem
        itens = boletim.montar(self.D, obs, fontes_ok_hoje={"portos"}, modo="interno", modulos=["portos"])
        h = e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA, relatorio="Line-up dos Portos",
                          distribuicao=True)
        self.assertIn(">t não informada</tspan>", h)          # Santos: nunca "0 mil t"
        self.assertNotIn(">0 mil t</tspan>", h)
        self.assertIn(">360 mil t (parcial)</tspan>", h)      # Paranaguá: soma só do que foi publicado
        self.assertNotIn("class='perfil'", h)                 # sem perfil exp. × imp. com fila incompleta
        self.assertNotIn("Maior volume na fila", h)


class Rios(unittest.TestCase):
    D = date(2026, 12, 15)

    def test_faixa_de_leitura_tabela_grafico_e_duas_estacoes_por_pagina(self):
        import math
        from datetime import timedelta
        from decimal import Decimal
        from nivon.terminal import boletim
        estacoes = (("16030000", 1200), ("15400000", 400), ("17730000", 300), ("17900000", 250))
        obs = []
        for est, base in estacoes:
            for k in range(8):
                obs += [_obs(f"ana.cota_{est}", self.D - timedelta(days=k), base - 5 * k, est, hora_leitura="08:00"),
                        _obs(f"ana.limite_{est}", self.D - timedelta(days=k), base - 100, est)]
        itens = boletim.montar(self.D, obs, fontes_ok_hoje={"ana"}, modo="interno", modulos=["hidrologia"])

        def curvas(ests):
            out = {}
            for est, base in estacoes:
                x, serie = date(2018, 1, 1), {}
                while x <= self.D:
                    serie[x] = Decimal(round(base + 400 * math.sin(x.toordinal() / 58)))
                    x += timedelta(days=1)
                out[est] = {"serie": serie, "referencias": {"cota_95": Decimal(base - 100)}}
            return out
        e.anexar_curvas(itens, curvas)
        h = e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA, relatorio="Nível dos Rios",
                          distribuicao=True)
        self.assertEqual(h.count("<div class='leit'>"), 4)
        self.assertEqual(h.count("<h4 class='sub'>Evolução anual</h4>"), 4)
        self.assertIn("Alta de 30 cm desde 09/12. O nível está 100 cm acima da referência", h)
        r = pdf_de(h)
        if r is None:
            self.skipTest("WeasyPrint ausente")
        paginas, menor, _ = r
        self.assertEqual(paginas, 2)
        self.assertGreaterEqual(round(menor, 1), 7.5)


    def test_ultimo_ponto_do_grafico_e_a_leitura_da_tabela_e_rotulos_com_unidade(self):
        from datetime import timedelta
        from unittest import mock
        from nivon.carga import grafico_rios
        hist = [(self.D - timedelta(days=k), Decimal(1100 - 5 * k)) for k in range(5)]
        serie = {self.D - timedelta(days=k): Decimal(900 + k % 50) for k in range(1900)}  # outra revisão: não pode vencer
        i = {"item": "ana.cota_x", "rotulo": "Cota Rio X", "data_edicao": self.D, "historico": hist,
             "detalhe": {"hora_leitura": "09:15", "dia_parcial": True}, "limites": [],
             "curva": {"serie": serie, "referencias": {"cota_95": Decimal(1100), "cota_5": Decimal(300)}}}
        visto = {}
        real = grafico_rios.svg

        def espia(serie_, hoje, *a, **k):
            visto["ultimo"] = serie_[max(d for d in serie_ if d <= hoje)]
            return real(serie_, hoje, *a, **k)
        with mock.patch.object(grafico_rios, "svg", espia):
            import html as h_
            h = e._cartao_historico(i, h_.escape)
        self.assertEqual(visto["ultimo"], Decimal(1100))
        self.assertIn("<b>1.100 cm</b>", h)       # Leitura da tabela = último ponto do gráfico
        self.assertIn("Cota 95%: 1.100 cm", h)
        self.assertIn("Faixa do dia: percentis 10–90", h)
        self.assertIn("cotas de referência da Sala de Situação ANA", h)
        self.assertNotIn("Faixa 10%–90%", h)
        self.assertIn("15/12 <span class='ref'>parcial até 09:15</span>", h)


class PlantioColheita(unittest.TestCase):
    D = date(2026, 12, 15)

    def itens(self):
        from datetime import timedelta
        from nivon.terminal import boletim
        ref = date(2026, 12, 6)
        obs = []
        for cult in ("soja", "milho_1a", "algodao"):
            for k, uf in enumerate(("mato_grosso", "goias", "parana")):
                obs.append(_obs("conab.progresso_safra", ref, 60 + 10 * k, f"{cult}|semeadura|{uf}",
                                mesma_semana_ano_anterior=str(62 + 4 * k), safra="2026/27"))
            obs.append(_obs("conab.progresso_safra", ref, 78, f"{cult}|semeadura|amostra_nacional",
                            abrangencia="3 estados", mesma_semana_ano_anterior="80", media_5_anos="76",
                            safra="2026/27"))
        itens = boletim.montar(self.D, obs, fontes_ok_hoje={"conab"}, modo="interno", modulos=["safra_brasil"])

        def curva(ano, ate=None):
            ini = date(ano, 9, 15)
            return [(ini + timedelta(weeks=k), min(100, 6 * k)) for k in range(20)
                    if ate is None or ini + timedelta(weeks=k) <= ate]

        def evolucao(ents):
            ev = {f"{a}/{(a + 1) % 100:02d}": curva(a) for a in range(2021, 2026)}
            ev["2026/27"] = curva(2026, ref)
            return {x: ev for x in ents}
        e.anexar_evolucao(itens, evolucao)
        return itens

    def test_previsao_e_notas_cabem_na_terceira_pagina(self):
        itens = self.itens()
        ref = date(2026, 12, 6)
        curva = [(ref - timedelta(days=7), 0), (ref, 1)]
        r = dict(safra="2026/27", plantado=1, plantio=curva, plantio_previsto=[], colhido=[],
                 colheita_anterior=[], colheita_prevista=[(ref, 0), (date(2027, 4, 1), 100)],
                 marcos={p: date(2027, 3, 1) for p in (10, 50, 90)}, erro_dias={50: 6},
                 anterior_50=date(2026, 3, 7), ciclo_50=110)
        for i in itens:
            if i.get("evolucao"):
                cultura = i["entidade"].split("|")[0]
                i["previsao"] = [(nome, r) for _, nome in e.PREVISAO_UFS[cultura]]
        for fase, v in (("emergencia", 10), ("desenvolvimento_vegetativo", 40), ("floracao", 30),
                        ("formacao_de_macas", 15), ("maturacao", 5)):
            itens.append(dict(item="conab.fenologia", entidade="algodao|" + fase, valor=v,
                              data_referencia=ref, detalhe={"semana_inicio": "2026-11-30"}, modulo="safra_brasil"))
        h = e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA, relatorio="Plantio e Colheita",
                          distribuicao=True)
        self.assertIn("projeção (projetado, não é dado da Conab)", h)
        self.assertIn("</p><p class='fn'>Estados em cinza claro", h)
        pdf = pdf_de(h)
        if pdf is None:
            self.skipTest("WeasyPrint ausente")
        paginas, menor, textos = pdf
        self.assertEqual(paginas, 3)
        self.assertGreaterEqual(round(menor, 1), 7.5)
        self.assertIn("Estados em cinza claro", textos[2])
        self.assertIn("Fase das lavouras", textos[2])
        for proibido in ("Fonte: Conab", "IMEA", "CEPEA"):
            self.assertNotIn(proibido, " ".join(textos))

    def test_bloco_por_cultura_sem_comparacao_nacional_e_duas_paginas(self):
        h = e.render_html(self.itens(), self.D, repeticao=False, gerado_em=AGORA, relatorio="Plantio e Colheita",
                          distribuicao=True)
        for c in ("Soja", "Milho 1ª safra", "Algodão"):
            self.assertIn(f"<div class='cult'><div class='faixa'>{c}</div>", h)
        self.assertEqual(h.count("<figure class='mapa'>"), 6)  # mapa + evolução por cultura
        # comentário só por regra: Brasil x safra anterior e x média de 5 anos; maior avanço e maior atraso
        self.assertIn("Plantio no Brasil em 78,0% da área, −2,0 p.p. contra a safra 2025/26 na mesma semana e "
                      "+2,0 p.p. contra a média de 5 anos. Maior avanço sobre a safra anterior: PR (+10,0 p.p.). "
                      "Maior atraso: MT (−2,0 p.p.).", h)
        self.assertNotIn("Comparação nacional", h)  # tabela retirada em 18/12, pedido do dono
        self.assertNotIn("Fonte: Conab", h)  # nota de fonte fica só no HTML
        r = pdf_de(h)
        if r is None:
            self.skipTest("WeasyPrint ausente")
        paginas, menor, textos = r
        self.assertEqual(paginas, 2)
        self.assertGreaterEqual(round(menor, 1), 7.5)
        self.assertNotIn("COMPARAÇÃO NACIONAL", " ".join(textos).upper())

    def test_grafico_usa_o_valor_publicado_da_safra_anterior(self):
        from datetime import timedelta
        ev = {f"{a}/{(a + 1) % 100:02d}": [(date(a, 9, 15) + timedelta(weeks=k), min(100, 6 * k)) for k in range(20)]
              for a in range(2022, 2027)}
        ev["2026/27"] = ev["2026/27"][:12]
        svg = e.grafico_evolucao(ev, "2026/27", "Plantio", ant_publicado="61.5")
        self.assertIn(">61,5%</text>", svg)
        self.assertIn("Mín–máx (4 safras)", svg)


class EvolucaoPlantio(unittest.TestCase):
    @staticmethod
    def _evol(passo_sem):
        from datetime import timedelta
        out = {}
        for a in range(2022, 2027):
            ini = date(a, 9, 15)
            out[f"{a}/{(a + 1) % 100:02d}"] = [(ini + timedelta(weeks=k), 7 * k) for k in range(0, 15, passo_sem)
                                               if ini + timedelta(weeks=k) <= date(2026, 12, 6)]
        return out

    def test_ponto_final_e_o_brasil_do_mapa(self):
        ev = self._evol(1)
        g = e.grafico_evolucao(ev, "2026/27", "Plantio", 80, 78, date(2026, 12, 1))
        self.assertIn(">78,0%</text>", g)   # mesmo número do "Brasil" do mapa, não o da série da consulta
        self.assertIn("Mín–máx", g)
        self.assertEqual(g.count("<circle"), 2)  # ponto no fim de cada curva, junto do rótulo

    def test_legenda_so_com_o_que_foi_desenhado(self):
        ev = self._evol(4)   # safras anteriores com buracos de 4 semanas: sem faixa nem média
        ev["2026/27"] = self._evol(1)["2026/27"]
        g = e.grafico_evolucao(ev, "2026/27", "Plantio")
        self.assertTrue(g)
        self.assertNotIn("<polygon", g)
        self.assertNotIn("Mín–máx", g)
        self.assertNotIn("Média (", g)
        self.assertIn("Safra 2026/27", g)

    def test_rotulo_de_sc_com_linha_guia(self):
        m = e.mapa_progresso({"SC": (Decimal(93), Decimal(88)), "PR": (Decimal(60), Decimal(55))}, None,
                             ("2026/27", "2025/26", "Plantio"))
        self.assertEqual(m.count("<line"), 1)   # só SC (rótulo fora do estado) ganha a linha guia


class ComercioExterior(unittest.TestCase):
    def test_anec_com_corredor_ausente_nao_infla_demais_portos(self):
        from nivon.terminal import boletim
        sem = date(2026, 11, 29)
        obs = [_obs("anec.embarque_semanal", sem, str(v), f"soja|{p}")
               for p, v in (("paranagua", 65000), ("santarem", 154000), ("total", 1190000))]   # Santos ausente
        itens = boletim.montar(D, obs, fontes_ok_hoje=set(), modo="interno", modulos=["portos"])
        h = e.render_html(itens, D, repeticao=False, gerado_em=AGORA, relatorio="Line-up dos Portos")
        self.assertIn("<div class='pn'>Santos — · Paranaguá 65 · Arco Norte 154 · Demais portos —</div>", h)
        self.assertNotIn("971", h)   # 1190 − 65 − 154 não vira "Demais portos"

    def test_variacao_arredondada_antes_da_cor_e_comentario_com_nomes(self):
        self.assertEqual(e._cel_base(Decimal(1000), Decimal("0.04")), "<td class='c'>1<br><span class='nt vc'>0,0%</span></td>")
        self.assertIn("<span class='dn vc'>−2,5%</span>", e._cel_base(Decimal(1000), Decimal("-2.5")))
        import html as h_
        ref = date(2026, 10, 1)
        comp = lambda v: {"var_ano_anterior": v, "ano_anterior": 400}  # noqa: E731
        lista = [{"item": "secex.importacao_fert_cif_usd_t", "entidade": p, "valor": Decimal(450),
                  "data_referencia": ref, "comparacao": comp(v)}
                 for p, v in (("ureia", "0.02"), ("kcl", "0.0"), ("map", "3.1"))]
        por = {(i["item"], i["entidade"]): i for i in lista}
        h = e._importacao_fertilizantes(lista, por, h_.escape)
        self.assertIn("Preço CIF contra o mesmo mês do ano anterior: MAP em alta; Ureia e Cloreto de potássio "
                      "estáveis.", h)

    def test_produto_so_com_preco_cif_nao_some_quando_outro_tem_volume(self):
        import html as h_
        ref = date(2026, 10, 1)
        lista = [{"item": "secex.importacao_fert_t", "entidade": "ureia", "valor": Decimal(700000),
                  "data_referencia": ref, "comparacao": {}},
                 {"item": "secex.importacao_fert_cif_usd_t", "entidade": "ureia", "valor": Decimal(410),
                  "data_referencia": ref, "comparacao": {}},
                 {"item": "secex.importacao_fert_cif_usd_t", "entidade": "kcl", "valor": Decimal(355),
                  "data_referencia": ref, "comparacao": {}}]
        por = {(i["item"], i["entidade"]): i for i in lista}
        h = e._importacao_fertilizantes(lista, por, h_.escape)
        self.assertIn("Ureia", h)
        self.assertIn("Cloreto de potássio", h)   # só preço: linha presente, volume "—"
        self.assertIn("355", h)
        self.assertNotIn("Composição do volume importado", h)  # um só produto com volume

    def test_uma_pagina_secex_e_fertilizantes_sem_anec(self):
        from nivon.terminal import boletim
        obs = []
        for ano in range(2021, 2027):
            for mes in range(1, 12):
                for k, p in enumerate(("soja", "milho", "farelo_soja", "acucar")):
                    v = 1000 * (ano - 2020) * (4 - k) + mes if p != "acucar" else 1000 * (2030 - ano)  # açúcar cai
                    obs.append(_obs("secex.exportacao_t", date(ano, mes, 1), str(v * 1000), p))
                for k, p in enumerate(("ureia", "kcl", "map")):
                    obs.append(_obs("secex.importacao_fert_t", date(ano, mes, 1), str(300000 * (3 - k)), p))
                    obs.append(_obs("secex.importacao_fert_cif_usd_t", date(ano, mes, 1), str(400 + ano - 2020), p))
        itens = boletim.montar(D, obs, fontes_ok_hoje=set(), modo="interno", modulos=["exportacao"])
        h = e.render_html(itens, D, repeticao=False, gerado_em=AGORA, relatorio="Comércio Exterior",
                          distribuicao=True)
        self.assertIn("Contribuição à variação do acumulado (mil t)", h)
        self.assertIn("<span class='bn'", h)  # açúcar em queda: barra vermelha
        self.assertIn("Maior recuo: Açúcar", h)
        self.assertNotIn("ANEC", h)  # 17/12: Comércio Exterior sai com o mensal; ANEC no Line-up
        self.assertIn("Composição do volume importado — nov/26", h)
        self.assertIn("Ureia e Cloreto de potássio somam 83,3% do volume entre os produtos listados.", h)
        self.assertEqual(h.count("<div class='faixa qp'>"), 0)   # 20/12: Secex e fertilizantes na mesma página
        self.assertNotIn("Comex Stat", h)  # notas de fonte só no HTML
        r = pdf_de(h)
        if r is None:
            self.skipTest("WeasyPrint ausente")
        paginas, menor, textos = r
        self.assertLessEqual(paginas, 2)   # flui sem quebra forçada; com 5 produtos de cada pode passar de 1
        self.assertGreaterEqual(round(menor, 1), 7.5)
        self.assertIn("IMPORTAÇÕES E PREÇO CIF", "".join(textos))


class EspecialMensal(unittest.TestCase):
    def test_quatro_paginas_barras_analise_e_ferrovia_sem_dado(self):
        from nivon.terminal import boletim
        obs = []
        for cult, br, mt in (("soja", 177000, 50000), ("milho", 138000, 52000), ("algodao_pluma", 4000, 2800)):
            obs += [_obs("conab.levantamento", date(2026, 12, 1), str(br), f"{cult}|brasil|2026/27"),
                    _obs("conab.levantamento", date(2026, 12, 1), str(mt), f"{cult}|mt|2026/27")]
        obs += [_obs("ibge.capacidade_armazenagem_t", date(2026, 6, 1), "210000000", "BR|total"),
                _obs("ibge.capacidade_armazenagem_t", date(2026, 6, 1), "55000000", "MT|total")]
        for pais in ("eua", "brasil", "argentina", "mundo"):
            for var, v in (("producao", 120000), ("estoque_final", 30000), ("consumo_domestico", 100000)):
                obs.append(dict(_obs(f"usda.wasde_{var}", date(2026, 12, 4), str(v), f"soja|{pais}"),
                                natureza="ESTIMADO"))
        obs += [_obs("imea.comercializacao", date(2026, 11, 1), "35", "soja|2026/27"),
                _obs("imea.comercializacao", date(2026, 11, 1), "80", "soja|2025/26")]
        obs.append(_obs("antt.tu_terminal", date(2026, 10, 1), "1500000", "rondonopolis",
                        por_produto={"soja": "1000000", "milho": "500000"}))
        for ano in (2025, 2026):
            for mes in range(1, 10):
                obs += [_obs("porto_santos.movimento_mensal", date(ano, mes, 1), str(3000 * (ano - 2024)),
                             "soja|exportacao"),
                        _obs("porto_santos.movimento_mensal", date(ano, mes, 1), str(10000 * (ano - 2024)),
                             "total_geral|total")]
        itens = boletim.montar(D, obs, fontes_ok_hoje=set(), modo="interno", modulos=["especial_mensal"])
        h = e.render_html(itens, D, repeticao=False, gerado_em=AGORA, relatorio="Especial Mensal", distribuicao=True)
        self.assertIn("Participação de MT na produção brasileira (%)", h)
        self.assertIn("Mato Grosso responde por 28,2% da produção estimada de soja, 37,7% da produção estimada de "
                      "milho total, 70,0% da produção estimada de algodão pluma.", h)
        self.assertIn("A capacidade estática equivale a 67% da produção estimada de soja e milho no Brasil e 54% "
                      "da produção estimada de soja e milho em Mato Grosso.", h)
        self.assertIn("Estoque final / consumo mundial (%)", h)
        self.assertIn("<b>30,0%</b>", h)
        self.assertIn("Comercialização de Mato Grosso — nov/26", h)   # sem nome da fonte (regra de 09/12)
        self.assertNotIn("IMEA", h)
        # WASDE: título diz que é estimativa/projeção do USDA, com unidade padronizada em mil t
        self.assertIn("Soja — estimativa USDA · mil t (exceto onde indicado) · WASDE/PSD 12/2026", h)
        self.assertIn("Razão calculada pelo NIVON sobre projeções do USDA", h)
        self.assertIn("<td class='v'>120.000</td>", h)
        # faixa só cita o que tem bloco: sem ABIOVE/indústria quando não há esmagamento
        self.assertIn("Comercialização e ferrovia<span class='fx-d'>ANTT</span>", h)
        self.assertNotIn("ABIOVE", h)
        # ferrovia em mil t, sem coluna de variação vazia
        self.assertIn("Ferrovia: grãos por terminal de origem (mil t)", h)
        self.assertIn("soja 1.000 · milho 500", h)
        self.assertNotIn("vs mês ant.", h)
        # nota da Conab sem "variação embaixo" quando não há variação
        self.assertNotIn("Embaixo, a variação contra a safra anterior", h)
        # ferrovia: terminal sem linha coletada é falta de dado, nunca "sem movimento"
        self.assertIn("<tr><td>Itiquira (MT)</td><td class='v sd'>sem dado</td></tr>", h)
        self.assertNotIn("sem movimento", h)
        # WASDE (curto) não abre página sozinho: só comercialização e portos abrem página
        self.assertEqual(h.count("<div class='faixa qp'>"), 2)
        r = pdf_de(h)
        if r is None:
            self.skipTest("WeasyPrint ausente")
        paginas, menor, textos = r
        self.assertEqual(paginas, 3)
        self.assertGreaterEqual(round(menor, 1), 7.5)
        self.assertIn("OFERTA MUNDIAL DE GRÃOS", textos[0])
        self.assertIn("MOVIMENTAÇÃO PORTUÁRIA", textos[2])


class ResumoMercado(unittest.TestCase):
    def test_colunas_do_pacote_variacao_sem_seta_e_analise_por_regra(self):
        from nivon.terminal import boletim
        obs = [_obs("cbot.soja_c1", D, "1060.75", vencimento="2027-01"),
               _obs("cbot.soja_c1", date(2026, 12, 4), "1050"),
               _obs("cbot.milho_c1", D, "440", vencimento="2027-03"),
               _obs("cbot.milho_c1", date(2026, 12, 4), "452")]
        itens = boletim.montar(D, obs, fontes_ok_hoje={"cbot"}, modo="interno", modulos=["resumo_mercado"])
        h = e.render_html(itens, D, repeticao=False, gerado_em=AGORA, relatorio="Resumo de Mercado",
                          distribuicao=True)
        self.assertIn("<span class='fx-d'>Fechamentos e referências de 07/12/2026</span>", h)
        self.assertNotIn("▲", h)
        self.assertIn("<span class='bdg dn'>−2,65%</span>", h)
        self.assertIn("Maior alta: Soja (jan/27), +1,02%. Maior queda: Milho (mar/27), −2,65%. Das 2 cotações com "
                      "variação, 1 subiu e 1 caiu.", h)
        r = pdf_de(h)
        if r is None:
            self.skipTest("WeasyPrint ausente")
        paginas, menor, _ = r
        self.assertEqual(paginas, 1)
        self.assertGreaterEqual(round(menor, 1), 7.5)


    def test_completo_com_oito_noticias_longas_cabe_em_uma_pagina(self):
        """Regra do dono: Resumo de Mercado é de UMA página, com B3 completa, físico completo e as notícias."""
        from nivon.terminal import boletim
        ant = date(2026, 12, 4)
        obs = []
        for s, v in (("cbot.soja_c1", 1060), ("cbot.soja_c2", 1072), ("cbot.milho_c1", 452), ("cbot.milho_c2", 460),
                     ("cbot.trigo_c1", 548), ("cbot.trigo_c2", 556), ("ice.cafe_c1", 312), ("ice.cafe_c2", 305),
                     ("ice.algodao_c1", 68), ("ice.algodao_c2", 69), ("ice.acucar_c1", 19.8), ("ice.acucar_c2", 19.1),
                     ("b3.milho_b3", 74), ("b3.soja_b3", 138), ("b3.cafe_b3", 329), ("b3.etanol", 3200),
                     ("cepea.soja_paranagua", 142), ("imea.soja_sorriso", 118), ("imea.paridade_soja_mt", 125),
                     ("cepea.milho_campinas", 71), ("imea.milho_sorriso", 52), ("imea.algodao_pluma", 142),
                     ("cepea.algodao_pluma", 410), ("cepea.trigo_parana", 1450), ("cepea.acucar_cristal", 136),
                     ("cepea.acucar_santos_fob", 136), ("cepea.cafe_arabica", 1672), ("cepea.etanol_hidratado", 2.99),
                     ("dolar_fechamento.usd_brl_17h", 5.67), ("brent.brent_c1", 74)):
            venc = {"vencimento": "2027-03"} if s.split(".")[0] in ("cbot", "ice") else {}
            obs += [_obs(s, ant, str(v * 1.01)), _obs(s, D, str(v), **venc)]
        titulo = "soja perde até 15 pontos em Chicago com tombo do óleo e fretes disparam em Mato Grosso"
        resumo = "Derivado cai mais de 2% com pressão do mercado de energia e aumento dos estoques nos EUA. " * 3
        cats = ("soja", "milho", "graos", "logistica")
        obs += [_obs("noticias_agricolas.item", D, "1", str(k), titulo=f"{k}: {titulo}", resumo=resumo,
                     veiculo="Veículo", categoria=cats[k % 4], relevancia=5) for k in range(8)]
        fontes = {"cbot", "ice", "b3", "cepea", "imea", "dolar_fechamento", "brent", "noticias_agricolas"}
        itens = boletim.montar(D, obs, fontes_ok_hoje=fontes, modo="interno", modulos=["resumo_mercado", "noticias"])
        h = e.render_html(itens, D, repeticao=False, gerado_em=AGORA, relatorio="Resumo de Mercado",
                          distribuicao=True)
        for rot in ("Café arábica", "Etanol", "Açúcar cristal (SP)", "Paridade export. MT"):
            self.assertIn(rot, h)
        self.assertEqual(h.count("<div class='ntc'>"), 8)
        self.assertIn("Maior queda: 24 cotações empatadas", h)  # empate grande vira contagem
        # colunas padronizadas: mesma largura em todas as tabelas de cada coluna da página
        self.assertEqual(h.count("<colgroup><col style='width:30%'>"), 3)   # CBOT, ICE, B3 (com Contrato)
        self.assertEqual(h.count("<colgroup><col style='width:46%'>"), 2)   # físico e câmbio
        r = pdf_de(h)
        if r is None:
            self.skipTest("WeasyPrint ausente")
        paginas, menor, _ = r
        self.assertEqual(paginas, 1)
        self.assertGreaterEqual(round(menor, 1), 7.5)


class SacaPadronizada(unittest.TestCase):
    def test_saca_60_kg_em_todas_as_linhas_do_mercado(self):
        import html as h_
        d = date(2026, 12, 15)
        for un in ("R$/sc", "R$/sc 60 kg", "US$/sc"):
            i = {"item": "imea.soja_sorriso", "rotulo": "Soja Sorriso (MT)", "valor": Decimal("118.4"), "unidade": un,
                 "data_referencia": d, "natureza": "OBSERVADO"}
            linha = e._linha_cot(i, h_.escape, d, False)
            self.assertIn("/sc 60 kg</td>", linha)
            self.assertNotIn("/sc</td>", linha)


class PrevisaoTempo(unittest.TestCase):
    def test_comentario_por_regra_nos_extremos_e_sem_caixa_quando_tudo_igual(self):
        vals = [(78.0, "Sorriso"), (175.0, "Sapezal"), (9.0, "Luís Eduardo Magalhães (BA)")]
        self.assertEqual(e._regra_clima("clima.grade_acum_15d", vals),
                         "Maior acumulado em 15 dias: Sapezal, 175 mm; menor: Luís Eduardo Magalhães (BA), 9 mm.")
        self.assertEqual(e._regra_clima("clima.grade_tmax_7d", [(30.2, "Sapezal"), (33.4, "Querência")]),
                         "Máximas médias estimadas (grade 1°) entre 30 °C e 33 °C nas cidades acompanhadas; "
                         "mais alta em Querência.")
        self.assertEqual(e._regra_clima("clima.grade_previsao_15d", [(40.0, "A"), (40.2, "B")]), "")
        self.assertEqual(e._regra_clima("clima.grade_ur_7d", [(40.0, "A")]), "")

    @staticmethod
    def _bloco(serie, valor_por_lat):
        import html as h_
        grade = [(la + 0.5, lo, valor_por_lat(la)) for la in range(-35, 6) for lo in range(-75, -33)]
        lista = [{"item": serie, "detalhe": {"grade": grade}}]
        return e._blocos_grade(lista, [("MT", ["sorriso", "rondonopolis"])],
                               {"sorriso": "Sorriso", "rondonopolis": "Rondonópolis"},
                               lambda *a, **k: None, h_.escape, 2025)

    def test_valor_implausivel_da_grade_vira_traco_e_sai_do_comentario(self):
        h = self._bloco("clima.grade_tmax_7d", lambda la: 61.0 if la > -14 else 31.0)  # Sorriso ~ -12,5
        self.assertIn("<td class='nm'>Sorriso</td><td class='v'>—</td>", h)
        self.assertNotIn("61°", h)
        self.assertNotIn("Máximas médias", h)   # sobra 1 cidade plausível: sem extremo, sem caixa
        h = self._bloco("clima.grade_ur_7d", lambda la: 140.0 if la > -14 else 45.0)
        self.assertIn("<td class='nm'>Sorriso</td><td class='v'>—</td>", h)
        h = self._bloco("clima.grade_tmax_7d", lambda la: 33.0 if la > -14 else 31.0)
        self.assertIn("Máximas médias estimadas (grade 1°) entre 31 °C e 33 °C", h)

    def test_sem_historico_tem_nota_junto_da_tabela_e_traco_nas_colunas(self):
        h = self._bloco("clima.grade_acum_15d", lambda la: 40.0)
        self.assertIn("<p class='sub2'>2025 e média 2010–2024: histórico ainda não carregado.</p>", h)
        self.assertNotIn("% normal", h)
        self.assertIn("<td class='v'>—</td><td class='v'>—</td>", h)  # nunca zero

    def test_nome_da_cidade_com_acento_e_preposicao_minuscula(self):
        self.assertEqual(e._nome_municipio({"entidade": "rondonopolis"}), "Rondonópolis")
        self.assertEqual(e._nome_municipio({"entidade": "chapeco"}), "Chapecó (SC)")
        self.assertEqual(e._nome_municipio({"entidade": "sao_felix_do_araguaia"}), "Sao Felix do Araguaia")

    def test_oni_negativo_com_sinal_de_menos(self):
        t = e._linha_enso({"valor": Decimal("-0.6"), "data_referencia": date(2026, 10, 1)})
        self.assertIn("anomalia ONI −0,60 °C", t)

    def test_escala_de_chuva_com_limites_curtos(self):
        from nivon.carga import mapa_clima
        leg = mapa_clima.legenda(mapa_clima.CHUVA, "mm")
        self.assertNotIn("100–150", leg)
        for t in (">10<", ">25<", ">150<", ">300<"):
            self.assertIn(t, leg)

    def test_siglas_do_mapa_de_focos_legiveis_no_pdf(self):
        from nivon.carga import mapa_clima
        svg = mapa_clima.svg_uf({"MT": 100.0, "PA": 20.0}, mapa_clima.FOCOS)
        self.assertIn("font-size='12.5'", svg)  # ~7,7 pt com o mapa em 47% da largura
        self.assertIn("Lato", svg)


class SafraInternacional(unittest.TestCase):
    def test_boa_ou_excelente_so_com_as_duas_classes(self):
        import html as h_
        d = date(2026, 11, 22)
        base = {"item": "usda.crop_condition", "data_referencia": d, "data_edicao": date(2026, 11, 27)}
        lista = [{**base, "entidade": "trigo_inverno|good", "valor": Decimal("46.4")},
                 {**base, "entidade": "trigo_inverno|fair", "valor": Decimal("32")}]
        h = e._tabela_safra_int(lista, h_.escape)
        self.assertIn("Trigo de inverno — boa ou excelente: —", h)   # sem 'excellent': nunca soma só a boa
        self.assertIn("46,4%", h)

    def test_avanco_eua_com_media_qualidade_e_argentina_por_regra(self):
        from nivon.terminal import boletim
        d = date(2026, 11, 27)
        ref = date(2026, 11, 22)
        obs = [_obs("usda.crop_progress", ref, "97", "milho|harvested", semana_anterior="94",
                    mesma_semana_ano_anterior="99", media_5_anos="99"),
               _obs("usda.crop_progress", ref, "88", "algodao|harvested", semana_anterior="84",
                    mesma_semana_ano_anterior="84", media_5_anos="86")]
        for k, v in (("very_poor", 3), ("poor", 8), ("fair", 32), ("good", 46), ("excellent", 11)):
            obs.append(_obs("usda.crop_condition", ref, str(v), f"trigo_inverno|{k}"))
        obs += [_obs("argentina.progresso_ar", date(2026, 11, 26), "59", "soja|siembra"),
                _obs("argentina.progresso_ar", date(2026, 11, 19), "48", "soja|siembra"),
                _obs("argentina.progresso_ar", date(2026, 11, 26), "56", "trigo|cosecha"),
                _obs("argentina.progresso_ar", date(2026, 11, 19), "41", "trigo|cosecha")]
        itens = boletim.montar(d, obs, fontes_ok_hoje={"usda", "argentina"}, modo="interno",
                               modulos=["safra_eua_argentina"])
        h = e.render_html(itens, d, repeticao=False, gerado_em=AGORA, relatorio="Safra e Comércio Internacional",
                          distribuicao=True)
        self.assertIn("<td class='c pr'>97,0%</td><td class='c'>94,0%</td><td class='c'>99,0%</td><td class='c'>99,0%</td>", h)
        self.assertIn("Milho (colhido): 2,0 p.p. abaixo da média de 5 anos. Algodão (colhido): 2,0 p.p. acima da média "
                      "de 5 anos.", h)
        self.assertIn("Trigo de inverno — boa ou excelente: 57,0%", h)
        self.assertIn("Maior avanço na semana: Trigo (colheita), +15,0 p.p.", h)
        r = pdf_de(h)
        if r is None:
            self.skipTest("WeasyPrint ausente")
        paginas, menor, _ = r
        self.assertEqual(paginas, 1)
        self.assertGreaterEqual(round(menor, 1), 7.5)


    def test_argentina_evolucao_quadro_por_provincia_e_regra(self):
        import html as h_
        d, ref = date(2026, 12, 4), date(2026, 12, 3)
        base = {"data_edicao": d, "data_referencia": ref}
        cols = ["03/12", "05/11", "12/11", "19/11", "26/11", "29/10"]  # ordem alfabética, como o BigQuery devolve
        det = {"campanha": "26/27", "campanha_anterior": "25/26", "mesma_semana_ano_anterior": "45",
               "semanas": dict(zip(cols, ["48", "6", "17", "27", "37", "2"])),
               "semanas_anterior": dict(zip(cols, ["45", "8", "15", "24", "38", "3"]))}
        lista = [{**base, "item": "argentina.progresso_ar", "entidade": "soja|siembra", "valor": Decimal("48"),
                  "valor_anterior": Decimal("36"), "detalhe": det},
                 {**base, "item": "argentina.progresso_ar", "entidade": "girassol|siembra", "valor": Decimal("100"),
                  "valor_anterior": Decimal("100"), "detalhe": {}}]
        for pv, a1, a0 in (("BUENOS AIRES", "51", "45"), ("CORDOBA", "58", None), ("LA PAMPA", "74", "66")):
            lista.append({**base, "item": "argentina.progresso_provincia", "entidade": f"soja|siembra|{pv}",
                          "valor": Decimal(a1), "detalhe": {"mesma_semana_ano_anterior": a0} if a0 else {}})
        lista.append({**base, "data_referencia": date(2026, 11, 26), "item": "argentina.progresso_provincia",
                      "entidade": "soja|siembra|SANTA FE", "valor": Decimal("90"), "detalhe": {}})  # informe velho
        lista.append({**base, "item": "argentina.progresso_provincia", "entidade": "girassol|siembra|CORDOBA",
                      "valor": Decimal("100"), "detalhe": {}})
        h = e._tabela_safra_int(lista, h_.escape)
        self.assertNotIn("<path", h)                      # sem mapa (pedido do dono em 18/12)
        self.assertEqual(h.count("evolução no país</b>"), 1)  # girassol terminado: sem bloco
        self.assertIn("<td>Soja (plantio)</td><td class='c'>26/27</td><td class='c'>25/26</td>", h)
        self.assertIn("<tr><td>Córdoba</td><td class='c pr'>58,0%</td><td class='c'>—</td><td class='c'>—</td></tr>", h)
        self.assertIn("<tr><td>Buenos Aires</td><td class='c pr'>51,0%</td><td class='c'>45,0%</td>"
                      "<td class='c'>+6,0 p.p.</td></tr>", h)
        self.assertIn("Soja (plantio): país com 48,0% da área, 3,0 p.p. à frente da campanha 25/26 na mesma semana.", h)
        self.assertIn("Mais avançada: La Pampa (74,0%); menos: Buenos Aires (51,0%).", h)
        self.assertIn("Campanha 25/26</text>", h)       # legenda do gráfico de evolução
        self.assertIn("<td class='c'>45,0%</td><td class='c pr'>+3,0 p.p.</td>", h)
        self.assertIn("Maior avanço na semana: Soja (plantio), +12,0 p.p.", h)
        self.assertNotIn("Santa Fe", h)  # província do informe anterior não aparece como atual
        # eixo do gráfico em ordem de data mesmo com as chaves em ordem alfabética
        self.assertLess(h.index(">29/10</text>"), h.index(">03/12</text>"))

    def test_provincias_sem_quadro_de_evolucao_quando_faltam_semanas(self):
        import html
        base = dict(data_edicao=D, data_referencia=D, valor=Decimal(48), detalhe={})
        lista = [dict(base, item="argentina.progresso_ar", entidade="soja|siembra"),
                 dict(base, item="argentina.progresso_provincia", entidade="soja|siembra|CORDOBA")]
        h = e._tabela_safra_int(lista, html.escape)
        self.assertIn("Córdoba", h)
        self.assertNotIn("<figure", h)
        self.assertNotIn("Sem as semanas", h)

    def test_eixo_de_vendas_acumuladas(self):
        import xml.etree.ElementTree as ET
        for topo, esperado in [(7, "0 2 4 6 8"), (25, "0 5 10 15 20 25"), (130, "0 50 100 150"),
                               (12, "0 2,5 5 7,5 10 12,5"), (1.2, "0 0,25 0,5 0,75 1 1,25")]:
            with self.subTest(topo=topo):
                hist = [(D - timedelta(days=7), 100_000), (D, topo * 1e6)]
                svg, _, _ = e.grafico_compromissos(hist, D, 9)
                eixo = ET.fromstring(svg).findall("./{*}text[@text-anchor='end']")
                self.assertEqual([t.text for t in eixo], esperado.split())

    def test_datas_por_celula_no_comercio_semanal_usda(self):
        from nivon.terminal import boletim
        obs = [_obs("usda.export_sales", date(2026, 11, 26), 123000, "soja"),
               _obs("usda.embarques_semana", date(2026, 12, 3), 456000, "soja")]
        itens = boletim.montar(D, obs, fontes_ok_hoje={"usda"}, modo="interno", modulos=["safra_eua_argentina"])
        itens.append(dict(itens[0], item="usda.embarques_semana", entidade="milho",
                          data_referencia=date(2026, 11, 19), valor=Decimal(0)))
        itens.append(dict(itens[0], item="usda.export_sales", entidade="milho", data_referencia=D, valor=None))
        for dist in (False, True):
            h = e.render_html(itens, D, repeticao=False, gerado_em=AGORA,
                              relatorio="Safra e Comércio Internacional", distribuicao=dist)
            quadro = h.split("comércio exterior na semana")[1].split("</table>")[0]
            self.assertIn("semana até 03/12/2026", quadro)
            self.assertIn("123,0 <span class='ref'>26/11</span></td>", quadro)
            self.assertIn("456,0</td>", quadro)
            self.assertIn("0,0 <span class='ref'>19/11</span></td>", quadro)
            self.assertIn("<b>Milho</b></td><td class='c'>—</td>", quadro)
        r = pdf_de(h)
        if r is None:
            self.skipTest("WeasyPrint ausente")
        self.assertIn("123,0 26/11", " ".join(r[2]))

    def test_variacoes_semanais_com_uma_casa(self):
        import html
        base = dict(data_edicao=D, data_referencia=D, entidade="soja", valor=Decimal(123000))
        lista = [dict(base, item="usda.export_sales", variacao_pct=Decimal("2.36")),
                 dict(base, item="usda.embarques_semana", variacao_pct=Decimal("-4"))]
        h = e._tabela_safra_int(lista, html.escape)
        self.assertIn(">+2,4%</span>", h)
        self.assertIn(">−4,0%</span>", h)

    def test_pdf_completo_em_ate_duas_paginas(self):
        from nivon.terminal import boletim
        d, ref = date(2026, 11, 27), date(2026, 11, 26)
        obs = [_obs("usda.crop_condition", ref, 50, "trigo_inverno|" + k) for k in ("good", "excellent")]
        for produto in ("soja", "milho"):
            obs.append(_obs("argentina.progresso_ar", ref, 48, produto + "|siembra",
                            semanas={"12/11": "20", "19/11": "30", "26/11": "48"}))
            for pv in ("CORDOBA", "BUENOS AIRES", "LA PAMPA"):
                obs.append(_obs("argentina.progresso_provincia", ref, 48, produto + "|siembra|" + pv))
            obs.append(_obs("usda.crop_progress", ref, 97, produto + "|harvested"))
            for serie in ("usda.export_sales", "usda.embarques_semana", "usda.compromissos_safra"):
                for k in range(2):
                    obs.append(_obs(serie, ref - timedelta(days=7 * k), 25000000 - k * 1000000, produto))
            for k in range(8):
                obs.append(_obs("usda.vendas_destino", ref, 1000, f"{produto}|{100+k}", pais=f"PAIS {k}"))
        itens = boletim.montar(d, obs, fontes_ok_hoje={"usda", "argentina"}, modo="interno",
                               modulos=["safra_eua_argentina"])
        h = e.render_html(itens, d, repeticao=False, gerado_em=AGORA, relatorio="Safra e Comércio Internacional",
                          distribuicao=True)
        self.assertEqual(h.count("evolução no país</b>"), 2)
        self.assertEqual(h.count("vendas acumuladas no ano-safra</b>"), 2)
        self.assertEqual(h.count("— destinos (até"), 2)
        r = pdf_de(h)
        if r is None:
            self.skipTest("WeasyPrint ausente")
        paginas, _, textos = r
        self.assertLessEqual(paginas, 2)
        self.assertIn("Córdoba", textos[0])
        self.assertIn("Demais", textos[-1])

    def test_vendas_acumuladas_com_e_sem_ano_anterior(self):
        import html as h_
        ref = date(2026, 12, 10)
        atual = [(ref - timedelta(days=7 * k), Decimal(20_000_000 - k * 1_000_000)) for k in range(14)]
        ant = [(date(2025, 12, 11) - timedelta(days=7 * k), Decimal(25_000_000 - k * 1_000_000)) for k in range(14)]
        base = {"item": "usda.compromissos_safra", "data_referencia": ref, "data_edicao": date(2026, 12, 11)}
        h = e._tabela_safra_int([{**base, "entidade": "soja", "valor": Decimal(20_000_000), "historico": atual + ant}],
                                h_.escape)
        self.assertIn("Soja — vendas acumuladas no ano-safra", h)
        self.assertIn("Ano-safra 2025/26</text>", h)
        self.assertIn("Soja: 20,0 milhões de t vendidas no ano-safra, 20,0% abaixo do ano anterior na mesma semana.", h)
        h = e._tabela_safra_int([{**base, "entidade": "soja", "valor": Decimal(20_000_000), "historico": atual}],
                                h_.escape)
        self.assertNotIn("Ano-safra 2025/26", h)
        self.assertIn("ano anterior: sem dado carregado.", h)


    def test_destinos_principais_demais_nao_informado_e_total(self):
        import html as h_
        ref = date(2026, 12, 10)
        base = {"item": "usda.vendas_destino", "data_referencia": ref, "data_edicao": date(2026, 12, 11)}
        lista = [{**base, "entidade": f"soja|{100 + k}", "valor": Decimal(1000 * (10 - k)),
                  "detalhe": {"pais": f"PAIS {k}", "vendas_semana": "100"}} for k in range(8)]
        lista[0]["detalhe"]["pais"] = "CHINA, PEOPLES REPUBLIC OF"
        lista.append({**base, "entidade": "soja|9990", "valor": Decimal(1500), "detalhe": {"pais": "UNKNOWN"}})
        lista.append({**base, "data_referencia": date(2026, 12, 3), "entidade": "soja|999", "valor": Decimal(9e6),
                      "detalhe": {}})  # semana anterior: fora
        h = e._tabela_safra_int(lista, h_.escape)
        self.assertIn("Estados Unidos — para onde foram as vendas", h)
        self.assertIn("<tr><td>China</td><td class='c pr'>10</td><td class='c'>18,7%</td><td class='c'>0,1</td></tr>", h)
        self.assertIn("<tr><td>Demais (2)</td><td class='c pr'>7</td>", h)        # 4.000 + 3.000 t
        self.assertIn("<tr><td>Não informado</td><td class='c pr'>2</td><td class='c'>2,8%</td><td class='c'>—</td>", h)
        self.assertIn("<tr class='tot'><td>Total</td><td class='c pr'>54</td><td class='c'>100,0%</td><td class='c'>—</td>", h)
        self.assertIn("Soja — destinos (até 10/12)", h)
        # reserva/contingência: a etiqueta aparece no quadro; nome fora da tabela sai legível
        for i in lista:
            i["etiqueta"] = "dado de 10/12"
        lista[1]["detalhe"]["pais"] = "KOREA, DEMOCRATIC PEOPLE'S REP"
        h = e._tabela_safra_int(lista, h_.escape)
        self.assertIn("<span class='etq'>dado de 10/12</span>", h)
        self.assertIn("Korea, Democratic People&#x27;s Rep", h)


class FluxoRodoviario(unittest.TestCase):
    def test_volume_por_produto_destino_interno_e_analise_por_regra(self):
        import html as h_
        ref = date(2026, 11, 1)

        def it(ent, v, **extra):
            return {"item": "antt_mdfe.saida_t", "entidade": ent, "valor": v, "data_referencia": ref, **extra}
        lista = [it("MT|1201", 2500000, detalhe={"produto": "Soja", "principais": [{"nome": "MT", "t": 1250000}]},
                    comparacao={"ano_anterior": 2000000, "mes_anterior": 2500000}),
                 it("MT>MT|1201", 1250000),
                 it("MT|1005", 3100000, detalhe={"produto": "Milho"}, comparacao={})]
        h = e._tabela_fluxo(lista, h_.escape)
        self.assertIn("Volume por produto — mil t", h)
        self.assertIn("Destino dentro de MT (% do volume do produto)", h)
        self.assertIn("<b>50,0%</b>", h)
        self.assertIn("Maior volume com origem em MT: Milho (3.100 mil t). Destino dentro de MT: soja 50,0%.", h)
        # sem comparação: traço, nunca zero
        self.assertIn("<td class='c pr'>3.100</td><td class='c'>—</td><td class='c'>—</td>", h)


class EscapeSafra(unittest.TestCase):
    def test_rotulo_de_safra_externo_sai_escapado_no_titulo(self):
        s = "2026/27<b>x</b>&"
        lista = [{"item": "ibge.capacidade_armazenagem_t", "entidade": f"{uf}|total", "valor": v,
                  "data_referencia": date(2026, 6, 1)} for uf, v in (("BR", 210000000), ("MT", 55000000))]
        lista += [{"item": "conab.levantamento", "entidade": f"{c}|{u}|{s}", "valor": v, "data_referencia": date(2026, 12, 1)}
                  for c in ("soja", "milho") for u, v in (("brasil", 150000), ("mt", 50000))]
        html_, _ = e._tabela_armazenagem(lista)
        t = "".join(html_)
        self.assertIn("safra 2026/27&lt;b&gt;x&lt;/b&gt;&amp;", t)
        self.assertNotIn("<b>x</b>", t)


class EmpateNosComentarios(unittest.TestCase):
    """Comentário por regra com empate cita todos os empatados (no arredondamento mostrado), nunca o primeiro."""

    def test_extremo_cita_todos_os_empatados(self):
        self.assertEqual(e._extremo([(3.04, "B"), (3.01, "A"), (1, "C")], True, 1), (3.04, "B e A"))
        self.assertEqual(e._extremo([(5, "X"), (5, "Y"), (5, "Z"), (9, "W")], False, 0), (5, "X, Y e Z"))
        self.assertIsNone(e._extremo([]))

    def test_clima_e_fluxo_com_empate(self):
        t = e._regra_clima("clima.grade_acum_15d", [(80.2, "Sinop"), (79.9, "Sorriso"), (10.0, "Cuiabá")])
        self.assertIn("Maior acumulado em 15 dias: Sinop e Sorriso, 80 mm", t)
        import html as h_
        ref = date(2026, 11, 1)
        lista = [{"item": "antt_mdfe.saida_t", "entidade": f"MT|{n}", "valor": 2000000, "data_referencia": ref,
                  "detalhe": {"produto": p}} for n, p in (("1201", "Soja"), ("1005", "Milho"))]
        self.assertIn("Maior volume com origem em MT: Soja e Milho (2.000 mil t).", e._tabela_fluxo(lista, h_.escape))

    def test_diesel_e_mercado_com_empate(self):
        por = {("anp.diesel_s10_cidade", c): {"variacao_pct": v} for c, v in
               (("MT|SINOP", "1.02"), ("MT|SORRISO", "0.98"), ("MT|CUIABA", "-0.5"))}
        t = e._comentario_diesel(por, [], ["MT|SINOP", "MT|SORRISO", "MT|CUIABA"])
        self.assertIn("Maior alta entre os polos: Sinop (MT) e Sorriso (MT), +1,0%.", t)


class SemNomeDeFontePrivada(unittest.TestCase):
    """Regra do dono (09/12): nada de "CEPEA"/"IMEA" escrito no relatório. Vale para o HTML de distribuição
    (o que vira PDF) de todos os relatórios."""

    def test_imea_e_cepea_nao_aparecem_no_html_de_distribuicao(self):
        import re
        from nivon.terminal import boletim
        d = date(2026, 12, 15)
        obs = [_obs("imea.soja_sorriso", d, "118.4", "sorriso"), _obs("cepea.soja_paranagua", d, "142.3", "paranagua"),
               _obs("imea.milho_sorriso", d, "52.1", "sorriso"),
               dict(_obs("imea.frete_graos", date(2026, 12, 12), "160", "sorriso_rondonopolis"), natureza="INFORMADO"),
               dict(_obs("fretes_informados.frete_historico", date(2026, 7, 1), "150", "sorriso|rondonopolis"),
                    natureza="INFORMADO"),
               _obs("imea.comercializacao", date(2026, 11, 1), "35", "soja|2026/27"),
               _obs("antt.tu_terminal", date(2026, 10, 1), "1500000", "rondonopolis")]
        import copy
        from nivon.nucleo import config
        dados = copy.deepcopy(config.carregar())
        dados["boletim"]["especial_mensal"]["ativo"] = True  # pausado na grade desde 17/12; a regra vale igual
        itens = boletim.montar(d, obs, fontes_ok_hoje={"imea", "cepea", "fretes_informados", "antt"},
                               modo="interno", dados=dados)
        rels = e.relatorios(itens)
        self.assertTrue(rels)
        vistos = 0
        for slug, nome, lista in rels:
            h = e.render_html(lista, d, repeticao=False, gerado_em=AGORA, relatorio=nome, distribuicao=True)
            texto = re.sub(r"<style.*?</style>|<[^>]+>", " ", h, flags=re.DOTALL)
            if slug == "especial_mensal":
                self.assertIn("Comercialização de Mato Grosso", texto)   # o bloco existe, sem a fonte no título
            for proibido in ("IMEA", "CEPEA", "Imea", "Cepea"):
                self.assertNotIn(proibido, texto, f"{slug}: '{proibido}' escrito no relatório")
            vistos += 1
        slugs = {slug for slug, _, _ in rels}
        self.assertTrue({"mercado", "fretes", "especial_mensal"} <= slugs, slugs)
        self.assertGreaterEqual(vistos, 3)

class FluxoHubs(unittest.TestCase):
    def test_nome_do_hub_com_acento_base_em_cima_e_explicacao_no_pdf(self):
        import html as h_
        ref = date(2026, 11, 1)
        lista = [{"item": "antt_mdfe.chegada_t", "entidade": "santos_guaruja|1201", "valor": 900000,
                  "data_referencia": ref, "detalhe": {"produto": "Soja"},
                  "comparacao": {"ano_anterior": 774000, "var_ano_anterior": Decimal("16.3")}}]
        h = e._tabela_fluxo(lista, h_.escape)
        self.assertIn("Santos/Guarujá (SP) — chegadas", h)
        self.assertNotIn("santos_guaruja —", h)
        # mesma ordem do Comércio Exterior: base (mil t) em cima, variação embaixo
        self.assertIn("<td class='v'>774<br><span class='up vc'>+16,3%</span></td>", h)
        self.assertIn("<p class='sub2'>Chegadas e fertilizantes: em cada mês de comparação", h)
        d = e._distribuicao("<html><head><style></style></head><body>" + h + "</body></html>", "")
        self.assertIn("a base em mil t em cima e a variação embaixo", d)   # explicação sai no PDF (não é 'nota')


class PrevisaoTempoEspecificacao(unittest.TestCase):
    """Especificação visual do clima, revisão 2 (17/12): 3 páginas A4, 23 localidades nas 5 tabelas com 2026 |
    2025 | média 2010–2024, alertas por regra, sem focos de incêndio."""

    @staticmethod
    def _obs_clima(focos=True, solo=None, estresse=False):
        import math
        from nivon.fontes.clima_open_meteo import MUNICIPIOS, NOMES
        cidades = [c for c in MUNICIPIOS if not c.endswith("_ar")]
        obs = []
        for k, c in enumerate(cidades):
            nome = {"nome": NOMES[c]} if c in NOMES else {}
            diaria = [[(D + timedelta(days=j)).isoformat(),
                       (60.0 + k if j == 10 else 0.0) if estresse else float((j * 7) % 25)] for j in range(15)]
            for s, v in (("acum_15d", 40 + (k * 17) % 90), ("umidade_solo", (5 + k / 10) if estresse else 30 + k % 10)):
                obs.append(_obs(f"clima.{s}", D, str(v), c, **nome))
            obs.append(_obs("clima.previsao_15d", D, str(90 + k), c, diaria=diaria, **nome))
        if solo is not None:
            obs = [x for x in obs if not (x["serie"] == "clima.umidade_solo" and x["entidade"] == cidades[0])]
            obs.append(_obs("clima.umidade_solo", D, solo, cidades[0], **({"nome": NOMES[cidades[0]]}
                                                                          if cidades[0] in NOMES else {})))
        for g, (lo, hi) in {"grade_acum_15d": (5, 220), "grade_previsao_15d": (10, 260), "grade_tmax_7d": (24, 37),
                            "grade_tmin_7d": (15, 23), "grade_umidade_solo": (8, 42),
                            "grade_ur_7d": (35, 92)}.items():
            grade = [[la + 0.5, float(lo_), round(lo + (hi - lo) * (0.5 + 0.4 * math.sin(la / 6) * math.cos(lo_ / 7)), 1)]
                     for la in range(-33, 5) for lo_ in range(-73, -35)]
            obs.append(_obs(f"clima.{g}", D, "100", "brasil", grade=grade))
        obs.append(_obs("enso.oni", date(2026, 10, 1), "-0.6", "oni"))
        return cidades, obs

    def _html(self, comp=None, **kw):
        from nivon.terminal import boletim
        cidades, obs = self._obs_clima(**kw)
        itens = boletim.montar(D, obs, fontes_ok_hoje={"clima", "clima_grade", "enso"}, modo="interno",
                               modulos=["clima"])
        if comp is not None:
            e.anexar_comparacoes(itens, lambda ref: comp)
        return cidades, e.render_html(itens, D, repeticao=False, gerado_em=AGORA, relatorio="Previsão do Tempo",
                                      distribuicao=True)

    @staticmethod
    def _comp(cidades):
        r = {"ant": 50.0, "med": 60.0, "anos": 15}
        return {c: {k: dict(r) for k in ("acum15", "prev7", "prev15", "solo", "tmax", "tmin", "urmed", "urmin")}
                | {"solo_atual": (25.0, D - timedelta(days=5))} for c in cidades}

    def test_tres_paginas_com_as_23_localidades_nas_5_tabelas(self):
        cidades, _ = self._obs_clima()
        _, h = self._html(comp=self._comp(cidades))
        self.assertEqual(len(cidades), 23)
        self.assertEqual(h.count("<table class='clima cid'>"), 5)
        self.assertEqual(h.count("<section class='cartao clm"), 5)
        from nivon.fontes.clima_open_meteo import NOMES
        for c in cidades:  # cada localidade uma vez em cada uma das 5 tabelas
            nome = e._nome_municipio({"entidade": c, "campos": {"nome": NOMES[c]} if c in NOMES else {}})
            self.assertEqual(h.count(f"<td class='nm'>{nome}</td>"), 5, nome)
        for titulo in ("ENSO (NOAA)", "Alertas meteorológicos", "Análise meteorológica", "Fontes e notas de leitura",
                       "Média<br><span class='u'>2010–2024 · mm</span>"):
            self.assertIn(titulo, h)
        for fora in ("Focos de incêndio", "% normal", "INPE"):
            self.assertNotIn(fora, h)
        r = pdf_de(h)
        if r is None:
            self.skipTest("WeasyPrint ausente")
        self.assertEqual(r[0], 3)

    def test_colunas_2025_e_media_com_dado_e_traco_sem(self):
        cidades, _ = self._obs_clima()
        comp = self._comp(cidades)
        comp[cidades[0]]["acum15"] = {"ant": None, "med": None, "anos": 4}  # poucos anos: sem média, nunca zero
        _, h = self._html(comp=comp)
        self.assertIn("Chuva dos últimos 15 dias abaixo da registrada em 2025 em", h)
        self.assertIn("Chuva dos últimos 15 dias abaixo da média 2010–2024 em", h)
        self.assertIn("de 22 localidades.", h)  # a cidade sem histórico não entra na contagem
        self.assertIn(f"% vol. · {D - timedelta(days=5):%d/%m}", h)  # solo: reanálise mais recente
        self.assertNotIn("histórico ainda não carregado", h)

    def test_falha_na_consulta_das_comparacoes_nao_derruba(self):
        itens = [{"item": "clima.grade_acum_15d"}, {"item": "clima.acum_15d", "data_referencia": D}]
        pedidos = []

        def falha(ref):
            pedidos.append(ref)
            raise RuntimeError("x")
        e.anexar_comparacoes(itens, falha)
        self.assertEqual(pedidos, [D])  # janela pela data da previsão
        self.assertNotIn("comparacao", itens[0])

    def test_solo_seco_classifica_pelo_valor_bruto(self):
        cid, h = self._html(solo="19.6")
        self.assertIn("Solo seco — abaixo de 20% do volume", h)
        self.assertIn("(19,6%)", h)

    def test_nenhum_alerta_so_quando_houve_dado_para_avaliar(self):
        avaliado = e._cartao_alertas({"x": "X"}, lambda s, c, item=False: {"valor": "40"} if item else "40",
                                     lambda t: t)
        self.assertIn("Nenhum critério de alerta atingido", avaliado)
        vazio = e._cartao_alertas({"x": "X"}, lambda s, c, item=False: None, lambda t: t)
        self.assertIn("Alertas indisponíveis", vazio)
        self.assertNotIn("Nenhum critério", vazio)

    def test_criterio_sem_localidade_aparece_e_solo_traz_o_dia(self):
        cid, h = self._html(solo="19.6")
        cartao = h.split("Alertas meteorológicos", 1)[1].split("</section>", 1)[0]
        self.assertIn("Chuva forte prevista — 50 mm ou mais em um dia</h5><p>Nenhuma localidade.</p>", cartao)
        a = e._cartao_alertas({"x": "X"}, lambda s, c, item=False: None, lambda t: t, lambda c: 12.0, D)
        self.assertIn(f"(reanálise de {D:%d/%m})", a)

    def test_enso_ausente_diz_indisponivel(self):
        self.assertIn("Índice ONI indisponível", e._cartao_enso(None))

    def test_todas_as_cidades_em_alerta_continua_em_tres_paginas(self):
        """Seca: as 23 localidades nos 2 critérios. O cartão lista as 5 mais severas e conta o resto."""
        _, h = self._html(estresse=True)
        for criterio in ("Solo seco", "Chuva forte prevista"):
            self.assertIn(criterio, h)
        self.assertNotIn("sem chuva", h.split("Alertas meteorológicos", 1)[1].split("</section>", 1)[0])
        self.assertEqual(h.count("e mais 18 localidades (23 no total)."), 2)
        r = pdf_de(h)
        if r is None:
            self.skipTest("WeasyPrint ausente")
        self.assertEqual(r[0], 3)


class ComparacoesClima(unittest.TestCase):
    """2026 | 2025 | média 2010–2024 da reanálise, na mesma janela do calendário."""
    D = date(2026, 12, 15)

    def _linhas(self, anos, serie="clima.acum_15d", desl=0):
        return [(serie, "sorriso", date(a, 12, 15) + timedelta(days=desl), float(a - 2000)) for a in anos]

    def test_ano_anterior_e_media_com_13_anos_ou_mais(self):
        r = e.comparacoes_clima(self._linhas(range(2010, 2026)), self.D)["sorriso"]["acum15"]
        self.assertEqual(r["ant"], 25.0)
        self.assertAlmostEqual(r["med"], 17.0)  # média de 10..24
        self.assertEqual(r["anos"], 15)

    def test_media_com_poucos_anos_fica_ausente_nunca_zero(self):
        r = e.comparacoes_clima(self._linhas(range(2013, 2025)), self.D)["sorriso"]["acum15"]  # 12 anos
        self.assertIsNone(r["med"])
        self.assertIsNone(r["ant"])

    def test_previsao_usa_o_acumulado_do_fim_da_janela(self):
        r = e.comparacoes_clima(self._linhas(range(2010, 2026), "clima.acum_7d", 7), self.D)["sorriso"]["prev7"]
        self.assertEqual(r["ant"], 25.0)
        r = e.comparacoes_clima(self._linhas(range(2010, 2026), "clima.acum_7d", 0), self.D)["sorriso"]["prev7"]
        self.assertIsNone(r["ant"])  # o acumulado do próprio dia d é passado, não a janela da previsão

    def test_diaria_so_com_os_7_dias(self):
        linhas = [("clima.tmax_dia", "sorriso", date(a, 12, 15) + timedelta(days=k), 30.0 + k)
                  for a in range(2010, 2026) for k in range(7) if not (a == 2025 and k == 3)]
        r = e.comparacoes_clima(linhas, self.D)["sorriso"]["tmax"]
        self.assertIsNone(r["ant"])  # 2025 sem um dos dias: fora
        self.assertAlmostEqual(r["med"], 33.0)

    def test_solo_comparado_no_dia_da_reanalise_nao_no_da_edicao(self):
        linhas = [("clima.solo_reanalise", "sorriso", date(2026, 12, 9), 20.0)]
        linhas += [("clima.umidade_solo", "sorriso", date(a, 12, 9), float(a - 2000)) for a in range(2010, 2026)]
        linhas += [("clima.umidade_solo", "sorriso", date(a, 12, 15), 99.0) for a in range(2010, 2026)]
        r = e.comparacoes_clima(linhas, self.D)["sorriso"]["solo"]
        self.assertEqual((r["ant"], r["dia"]), (25.0, date(2026, 12, 9)))
        self.assertAlmostEqual(r["med"], 17.0)

    def test_solo_atual_e_a_reanalise_mais_recente(self):
        linhas = [("clima.solo_reanalise", "sorriso", date(2026, 12, 9), 21.0),
                  ("clima.solo_reanalise", "sorriso", date(2026, 12, 11), 23.0),
                  ("clima.solo_reanalise", "sorriso", date(2026, 10, 1), 99.0)]  # velho demais
        r = e.comparacoes_clima(linhas, self.D)["sorriso"]
        self.assertEqual(r["solo_atual"], (23.0, date(2026, 12, 11)))
