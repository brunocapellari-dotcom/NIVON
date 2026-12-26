"""ANA telemetria pública: cota diária (última leitura do dia), recusas e relatório de Rios com
histórico. XML artificial, nunca cópia de dado real."""
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal
from io import BytesIO
from unittest.mock import Mock, patch

from nivon.carga import executar_fonte
from nivon.carga import edicao_boletim as eb
from nivon.fontes import ana_telemetria as ana
from nivon.fontes.base import ErroFonte
from nivon.terminal import boletim

AGORA = datetime(2026, 12, 4, 14, 0, tzinfo=timezone.utc)  # 11h em Brasília


def linha(est, quando, nivel):
    return (f"<DadosHidrometereologicos diffgr:id='x'><CodEstacao>{est}</CodEstacao>"
            f"<DataHora>{quando} </DataHora><Vazao>1.0</Vazao><Nivel>{nivel}</Nivel><Chuva>0.00</Chuva>"
            "</DadosHidrometereologicos>")


def xml(*linhas):
    return ("<?xml version='1.0' encoding='utf-8'?><DataTable xmlns='http://MRCS/'><diffgr:diffgram>"
            + "".join(linhas) + "</diffgr:diffgram></DataTable>").encode()


EST = "16030000"
P = next(p for p in ana.pedidos(AGORA) if p.contexto["estacao"] == EST)


class Leitura(unittest.TestCase):
    def test_ultima_leitura_de_cada_dia_e_sem_nivel_ignorado(self):
        raw = xml(linha(EST, "2026-12-04 10:00:00", "297.00"), linha(EST, "2026-12-04 08:00:00", "298.00"),
                  linha(EST, "2026-12-03 23:00:00", "300.00"), linha(EST, "2026-12-03 07:00:00", "305.00"),
                  linha(EST, "2026-12-02 12:00:00", ""))
        regs = ana.normalizar(P, raw, AGORA)
        por_dia = {r["referencia"]: r for r in regs}
        self.assertEqual(sorted(por_dia), ["2026-12-03", "2026-12-04"])
        self.assertEqual(por_dia["2026-12-04"]["valor"], "297.00")
        self.assertEqual(por_dia["2026-12-03"]["valor"], "300.00")
        self.assertEqual(por_dia["2026-12-04"]["campos"]["hora_leitura"], "10:00")
        self.assertEqual(por_dia["2026-12-04"]["campos"]["serie"], f"ana.cota_{EST}")
        self.assertEqual(por_dia["2026-12-04"]["campos"]["rio"], "Amazonas")

    def test_pedido_sem_login_e_janela_de_dias(self):
        self.assertTrue(P.url.startswith("https://telemetriaws1.ana.gov.br/"))
        self.assertIn("dataInicio=24/11/2026&dataFim=04/12/2026", P.url)
        self.assertEqual(len(ana.pedidos(AGORA)), 5)  # 4 estações + página da Sala de Situação
        sala = next(p for p in ana.pedidos(AGORA) if p.contexto.get("tipo") == "sala")
        self.assertEqual(sala.url, "https://www.gov.br/ana/pt-br/sala-de-situacao/rio-amazonas")
        self.assertEqual(ana.normalizar(sala, b"<html></html>", AGORA), [])

    def test_recusas(self):
        for raw in (b"<!DOCTYPE x><DataTable/>", b"<html>erro</html>", xml(),
                    xml(linha("99999999", "2026-12-04 10:00:00", "1")),
                    xml(linha(EST, "2026-12-04 10:00:00", "99999"))):
            with self.assertRaises(ErroFonte):
                ana.normalizar(P, raw, AGORA)


def xml_erro(msg):
    """Resposta da ANA sem linhas: ErrorTable com a mensagem (layout do serviço, texto inventado)."""
    return ("<?xml version='1.0' encoding='utf-8'?><DataTable xmlns='http://MRCS/'><xs:schema id='NewDataSet'/>"
            "<diffgr:diffgram><DocumentElement xmlns=''><ErrorTable diffgr:id='ErrorTable1'>"
            f"<Error>{msg}</Error></ErrorTable></DocumentElement></diffgr:diffgram></DataTable>").encode()


class RespostaSemLinhas(unittest.TestCase):
    """15/12/2026: a ANA devolveu ErrorTable 'Sem dados' para as 4 estações em qualquer período
    (até meses antigos) e a lista de estações telemétricas vazia; a falha dizia só 'nenhuma leitura
    de nível na janela', como se fosse sensor parado. A mensagem da ANA precisa aparecer na falha."""

    def test_errortable_da_ana_vira_falha_com_a_mensagem_da_fonte(self):
        raw = xml_erro(f"Sem dados para esta estação (Código: {EST}) no período solicitado!")
        with self.assertRaises(ErroFonte) as ctx:
            ana.normalizar(P, raw, AGORA)
        msg = str(ctx.exception)
        self.assertIn(EST, msg)
        self.assertIn("ANA respondeu sem dados", msg)
        self.assertIn("Sem dados para esta estação", msg)
        self.assertNotIn("nenhuma leitura de nível", msg)

    def test_errortable_sem_dados_no_historico_e_mes_vazio_mas_outro_erro_falha(self):
        hist = next(p for p in ana.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2020-01-01",
                                                    "NIVON_HISTORICO_ATE": "2020-01-31"})
                    if p.contexto["estacao"] == EST)
        sem = xml_erro(f"Sem dados para esta estação (Código: {EST}) no período solicitado!")
        self.assertEqual(ana.normalizar(hist, sem, AGORA), [])
        with self.assertRaises(ErroFonte) as ctx:  # erro que não é "sem dados" nunca vira mês vazio
            ana.normalizar(hist, xml_erro("Falha interna qualquer"), AGORA)
        self.assertIn("Falha interna qualquer", str(ctx.exception))

    def test_leituras_sem_nivel_sao_sensor_sem_dado_e_nao_resposta_vazia(self):
        raw = xml(linha(EST, "2026-12-04 10:00:00", ""), linha(EST, "2026-12-04 09:00:00", ""))
        with self.assertRaises(ErroFonte) as ctx:
            ana.normalizar(P, raw, AGORA)
        self.assertIn("2 leitura(s) sem nível", str(ctx.exception))

    def test_prazo_deixa_o_ultimo_pedido_terminar_antes_do_teto_da_etapa(self):
        from nivon.carga import coletor
        # pior caso de um pedido em baixar(): 4 tentativas de 40 s + 3 esperas de 429 com Retry-After de 60 s
        pior_pedido = 4 * 40 + 3 * 60
        self.assertGreater(ana.PRAZO_S, 0)
        self.assertLessEqual(ana.PRAZO_S + pior_pedido + 60, coletor.TIMEOUT_ETAPA_S)  # 60 s para a carga


BASE_PDF = "/ana/pt-br/sala-de-situacao/rio-amazonas/boletins/diario/boletim_01_amazonas_publica"


def texto_sala(dif_itaituba="10"):
    """Texto no formato da 1ª página do boletim (valores artificiais)."""
    return ("Acompanhamento da Bacia do Rio Amazonas\nData do boletim\n03/12/2026\n"
            "MANAUS - RIO NEGRO\nCódigo 14990000 - Área\nData Nível\n02/12/2026 1000 Estiagem 900 100\n"
            "ITAITUBA - RIO TAPAJÓS\nCódigo 17730000 - Área\nData Nível\n(cm)\nReferência Limite\n"
            f"02/12/2026 210 Estiagem 200 10\n03/12/2026 210 Estiagem 200 {dif_itaituba}\n"
            "ITACOATIARA - RIO AMAZONAS\nCódigo 16030000 - Área\n03/12/2026 500 Normal 450 50\n")


class TempoDeColeta(unittest.TestCase):
    def coletar(self, sem_resposta):
        segundos = 0
        chamadas = []
        chaves = {p.url: p.chave for p in ana.pedidos(AGORA)}
        chaves[f"https://www.gov.br{BASE_PDF}0312.pdf"] = "sala_situacao_pdf"

        def avancar(s):
            nonlocal segundos
            segundos += s

        def abrir(req, timeout):
            chave = chaves[req.full_url]
            chamadas.append(chave)
            if chave in sem_resposta:
                avancar(timeout)
                raise TimeoutError
            if chave == "sala_situacao":
                raw, mime = f"<a href='{BASE_PDF}0312.pdf'>".encode(), "text/html"
            elif chave == "sala_situacao_pdf":
                raw, mime = b"%PDF-1.7", "application/pdf"
            else:
                raw, mime = xml(linha(chave, "2026-12-04 10:00:00", "297")), "text/xml"
            resposta = BytesIO(raw)
            resposta.headers = {"Content-Type": mime}
            return resposta

        with patch.object(executar_fonte.time, "monotonic", lambda: segundos), \
                patch.object(ana, "_texto_pdf", return_value=texto_sala()):
            coleta = executar_fonte.coletar(ana, agora=AGORA, env={}, abridor=Mock(open=abrir), espera=avancar)
        return chamadas, coleta

    def test_todos_sem_resposta_ainda_tenta_a_sala(self):
        pedidos = [*ana.ESTACOES, "sala_situacao"]
        chamadas, coleta = self.coletar(pedidos)
        self.assertCountEqual(chamadas, pedidos * 2)
        self.assertEqual(set(coleta["falhas"]), set(pedidos))
        self.assertEqual(coleta["respostas"], [])
        self.assertEqual(coleta["registros"], [])

    def test_uma_estacao_sem_resposta_preserva_demais_cotas_e_sala(self):
        chamadas, coleta = self.coletar({EST})
        self.assertEqual(chamadas.count(EST), 2)
        self.assertEqual(set(coleta["falhas"]), {EST})
        self.assertIn("TimeoutError", coleta["falhas"][EST])
        series = {r["campos"]["serie"] for r in coleta["registros"]}
        self.assertEqual(series, {f"ana.cota_{e}" for e in ana.ESTACOES if e != EST}
                         | {"ana.limite_17730000", "ana.limite_16030000"})


class SalaDeSituacao(unittest.TestCase):
    HOJE = date(2026, 12, 4)

    def test_pdf_mais_recente_pela_data_do_nome(self):
        html = (f"<a href='https://www.gov.br{BASE_PDF}2711-1.pdf'>a</a><a href='{BASE_PDF}0312-1.pdf'>b</a>"
                f"<a href='https://www.gov.br{BASE_PDF}0312.pdf'>c</a><a href='https://x.com{BASE_PDF}0412.pdf'>")
        self.assertEqual(ana.pdf_mais_recente(html, self.HOJE), f"https://www.gov.br{BASE_PDF}0312-1.pdf")
        # dezembro listado em janeiro é do ano anterior, não do futuro
        self.assertEqual(ana.pdf_mais_recente(f"<a href='{BASE_PDF}3112.pdf'>", date(2027, 1, 2)),
                         f"https://www.gov.br{BASE_PDF}3112.pdf")
        for velho in ("", f"<a href='{BASE_PDF}1011.pdf'>"):
            with self.assertRaises(ErroFonte):
                ana.pdf_mais_recente(velho, self.HOJE)

    def test_seguintes_so_da_pagina(self):
        sala = next(p for p in ana.pedidos(AGORA) if p.contexto.get("tipo") == "sala")
        [pdf] = ana.seguintes(sala, f"<a href='{BASE_PDF}0312.pdf'>".encode(), AGORA)
        self.assertEqual(pdf.aceitar, ("application/pdf",))
        self.assertEqual(ana.seguintes(P, b"", AGORA), [])

    def test_le_referencia_e_limite_das_estacoes_do_boletim(self):
        data, tab = ana.ler_sala(texto_sala())
        self.assertEqual(data, date(2026, 12, 3))
        self.assertEqual(sorted(tab), ["16030000", "17730000"])  # Manaus fica de fora
        self.assertEqual(tab["17730000"][-1], (date(2026, 12, 3), Decimal(210), "Estiagem", Decimal(200),
                                               Decimal(10)))
        self.assertEqual(tab["16030000"][0][2], "Normal")

    def test_diferenca_que_nao_fecha_e_recusada(self):
        with self.assertRaises(ErroFonte):
            ana.ler_sala(texto_sala(dif_itaituba="11"))
        with self.assertRaises(ErroFonte):
            ana.ler_sala("sem data do boletim Código 17730000 03/12/2026 1 Estiagem 1 0")

    def test_registro_limite_e_recusa_de_nao_pdf(self):
        pdf = ana.Pedido("sala_situacao_pdf", "https://www.gov.br/x.pdf", ("application/pdf",),
                         contexto={"tipo": "pdf"})
        with self.assertRaises(ErroFonte):
            ana.normalizar(pdf, b"<html>bloqueio</html>", AGORA)
        orig = ana._texto_pdf
        ana._texto_pdf = lambda raw: texto_sala()
        try:
            regs = ana.normalizar(pdf, b"%PDF-1.7", AGORA)
        finally:
            ana._texto_pdf = orig
        r = next(x for x in regs if x["identidade"] == "ana.limite_17730000|17730000|2026-12-03")
        self.assertEqual(r["valor"], "200")
        self.assertEqual(r["natureza"], "INFORMADO")
        self.assertEqual(r["publicacao"], "2026-12-03")
        self.assertEqual(r["campos"]["estado_referencia"], "Estiagem")


def texto_graficos(cota95="228"):
    """Texto no formato das páginas de gráficos do boletim (valores artificiais)."""
    return ("\fPORTO VELHO (15400000) - RIO MADEIRA\n"
            f"Cota 95% (4000m³/s) = {cota95} cm Cota 5% = 1500 cm Cota Inundação (SGB) = 1700 cm\n"
            "ITAITUBA (17730000) - RIO TAPAJÓS\nCota 95% = 200 cm Cota 5% = 820 cm\n")


class CargaHistorica(unittest.TestCase):
    def test_um_pedido_por_estacao_e_mes_sem_a_sala(self):
        env = {"NIVON_HISTORICO_DESDE": "2020-01-15", "NIVON_HISTORICO_ATE": "2020-03-10"}
        ps = ana.pedidos(AGORA, env)
        self.assertEqual(len(ps), 3 * len(ana.ESTACOES))
        self.assertFalse(any(p.contexto.get("tipo") for p in ps))  # sem Sala de Situação
        jan = next(p for p in ps if p.chave == f"{EST}_2020-01")
        self.assertIn("dataInicio=15/01/2020&dataFim=31/01/2020", jan.url)
        mar = next(p for p in ps if p.chave == f"{EST}_2020-03")
        self.assertIn("dataInicio=01/03/2020&dataFim=10/03/2020", mar.url)
        ps = ana.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2009-12-01", "NIVON_HISTORICO_ATE": "2010-01-31"})
        self.assertEqual(len(ps), len(ana.ESTACOES))
        self.assertTrue(all("dataInicio=01/01/2010" in p.url for p in ps))

    def test_mes_sem_leitura_no_historico_nao_falha(self):
        hist = next(p for p in ana.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2020-01-01",
                                                    "NIVON_HISTORICO_ATE": "2020-01-31"})
                    if p.contexto["estacao"] == EST)
        self.assertEqual(ana.normalizar(hist, xml(), AGORA), [])
        with self.assertRaises(ErroFonte):  # na coleta diária, resposta vazia continua sendo falha
            ana.normalizar(P, xml(), AGORA)

    def test_cotas_de_referencia_das_paginas_de_graficos(self):
        refs = ana.ler_referencias(texto_graficos())
        self.assertEqual(refs["15400000"], {"cota_95": Decimal(228), "cota_5": Decimal(1500),
                                            "cota_inundacao": Decimal(1700)})
        self.assertEqual(refs["17730000"], {"cota_95": Decimal(200), "cota_5": Decimal(820)})

    def test_cotas_entram_no_limite_so_se_batem_com_a_estiagem(self):
        pdf = ana.Pedido("sala_situacao_pdf", "https://www.gov.br/x.pdf", ("application/pdf",),
                         contexto={"tipo": "pdf"})
        orig = ana._texto_pdf
        try:
            for cota95, esperado in (("200", Decimal(200)), ("201", None)):
                # Itaituba está em Estiagem com limite 200: a Cota 95% precisa ser 200
                ana._texto_pdf = lambda raw, c=cota95: texto_sala() + texto_graficos().replace(
                    "Cota 95% = 200", f"Cota 95% = {c}")
                regs = ana.normalizar(pdf, b"%PDF-1.7", AGORA)
                r = next(x for x in regs if x["identidade"] == "ana.limite_17730000|17730000|2026-12-03")
                self.assertEqual(r["campos"].get("cota_95") and Decimal(r["campos"]["cota_95"]), esperado)
        finally:
            ana._texto_pdf = orig


class Relatorio(unittest.TestCase):
    def test_rios_com_ultimos_dias_e_variacao(self):
        obs = [{"serie": f"ana.cota_{EST}", "entidade": EST, "data_referencia": date(2026, 12, d),
                "valor": Decimal(v), "campos": {"rio": "Amazonas", "hora_leitura": "10:00"}}
               for d, v in ((4, 297), (3, 300), (2, 304), (1, 310), (30 % 30 or 1, 310))]
        obs.append({**obs[0], "data_referencia": date(2026, 11, 26), "valor": Decimal(330)})
        itens = boletim.montar(date(2026, 12, 4), obs, fontes_ok_hoje={"ana"}, modo="interno")
        rio = next(i for i in itens if i["item"] == f"ana.cota_{EST}")
        self.assertEqual([d.day for d, _ in rio["historico"]], [4, 3, 2, 1, 26])  # um por dia
        html = eb.render_html([rio], date(2026, 12, 4), repeticao=False, gerado_em=AGORA)
        self.assertIn("Itacoatiara — rio Amazonas", html)
        # pacote visual 16/12 (layout aprovado): Data | Nível | Ref. (limite da Sala) | Dif.; sem a coluna do
        # estado de referência (Estiagem/Normal, pedido de 04/12); hora da leitura na faixa de leitura
        self.assertIn("<td>Data</td><td class='c'>Nível</td><td class='c'>Ref.</td><td class='c'>Dif.</td>", html)
        self.assertIn("<tr class='ult'><td>04/12</td><td class='c'>297</td><td class='c'>—</td><td class='c'>—</td></tr>",
                      html)
        self.assertIn("<span><b>Leitura:</b> 04/12 às 10:00</span>", html)
        self.assertIn("<span><b>Variação:</b> <b><span class='dn'>-3</span> cm</b> (vs. 03/12)</span>", html)
        self.assertIn("<tr><td>26/11</td><td class='c'>330</td>", html)
        self.assertIn("Queda de 33 cm desde 26/11.", html)  # comentário por regra
        self.assertIn("sem boletim da Sala de Situação coletado", html)   # sem boletim da Sala: avisa

    def test_referencia_limite_e_diferenca(self):
        obs = [{"serie": f"ana.cota_{EST}", "entidade": EST, "data_referencia": date(2026, 12, d),
                "valor": Decimal(v), "campos": {"rio": "Amazonas"}} for d, v in ((4, 297), (3, 300), (2, 304))]
        obs += [{"serie": f"ana.limite_{EST}", "entidade": EST, "data_referencia": date(2026, 12, d),
                 "valor": Decimal(lim), "campos": {"estado_referencia": ref}}
                for d, lim, ref in ((3, 310, "Estiagem"), (2, 290, "Normal"))]
        itens = boletim.montar(date(2026, 12, 4), obs, fontes_ok_hoje={"ana"}, modo="interno")
        rio = next(i for i in itens if i["item"] == f"ana.cota_{EST}")
        self.assertFalse(any(i["item"].startswith("ana.limite_") for i in itens))  # não vira item próprio
        html = eb.render_html([rio], date(2026, 12, 4), repeticao=False, gerado_em=AGORA)
        # 04/12 ainda sem boletim: usa o limite de 03/12 (310) -> 297 - 310
        self.assertIn("<tr class='ult'><td>04/12</td><td class='c'>297</td><td class='c'>310</td>"
                      "<td class='c'><span class='dn'>-13</span></td></tr>", html)
        self.assertIn("<tr><td>03/12</td><td class='c'>300</td><td class='c'>310</td>"
                      "<td class='c'><span class='dn'>-10</span></td></tr>", html)
        # cada dia com o próprio limite
        self.assertIn("<tr><td>02/12</td><td class='c'>304</td><td class='c'>290</td>"
                      "<td class='c'><span class='up'>+14</span></td></tr>", html)
        self.assertNotIn("Estiagem", html)  # coluna do estado de referência removida (04/12)
        # comentário por regra: posição contra a referência e troca de referência no período
        self.assertIn("O nível está 13 cm abaixo da referência (310 cm). A referência mudou de 290 para 310 cm "
                      "em 03/12.", html)
        self.assertNotIn("sem boletim da Sala", html)

    def test_sem_boletim_da_sala_avisa_em_vez_de_sumir(self):
        obs = [{"serie": f"ana.cota_{EST}", "entidade": EST, "data_referencia": date(2026, 12, d),
                "valor": Decimal(v), "campos": {}} for d, v in ((4, 297), (3, 300))]
        itens = boletim.montar(date(2026, 12, 4), obs, fontes_ok_hoje={"ana"}, modo="interno")
        rio = next(i for i in itens if i["item"] == f"ana.cota_{EST}")
        html = eb.render_html([rio], date(2026, 12, 4), repeticao=False, gerado_em=AGORA)
        self.assertIn("sem boletim da Sala de Situação coletado", html)
        self.assertIn("<td class='c'>297</td><td class='c'>—</td><td class='c'>—</td>", html)


if __name__ == "__main__":
    unittest.main()
