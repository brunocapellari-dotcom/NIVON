"""Estatísticas mensais dos portos (Santos mensário e Portos do Paraná) e divisão do RAW em lotes.
Números artificiais no layout publicado; nunca cópia de dado real."""
import json
import unittest
from unittest.mock import patch
from datetime import datetime, timezone

from nivon.carga import executar_fonte as ex
from nivon.fontes import porto_paranagua as pr
from nivon.fontes import porto_santos as sa
from nivon.fontes.base import ErroFonte, Pedido

AGORA = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


def por_ent(regs):
    return {r["campos"]["entidade"]: r for r in regs}


# ---------- Santos ----------
INDICE_SANTOS = ("<table class=\"estatisticas\"><tbody><tr><th colspan=\"12\">2026</th></tr>"
                 + "".join(f'<td><a href="https://intranet.portodesantos.com.br/docs_codesp/doc_codesp_pdf_site.asp?id={90000 + i}" '
                           f'target="_blank">{m}</a></td>' for i, m in enumerate(("jan", "fev", "mar")))
                 + "<tr><th colspan=\"12\">2025</th></tr>"
                 + '<td><a href="https://intranet.portodesantos.com.br/docs_codesp/doc_codesp_pdf_site.asp?id=81200">dez</a></td>'
                 + '<td><a href="https://outro.exemplo/x.pdf">nov</a></td></tbody></table>').encode()


def fl24(ref="MAR / 26", extra=()):
    return ["SPA - FL.24", "EM TONELADAS MOVIMENTO GERAL NO PORTO DE SANTOS - NO MÊS",
            f"ESTATÍSTICA - {ref}", "IMPORTAÇÃO EXPORTAÇÃO TOTAL GERAL",
            "Carga Conteinerizada 100 10 110 200 20 220 300 30 330",
            "Açúcar - - - 1.000 5 1.005 1.000 5 1.005",
            "Adubo 700 - 700 - - - 700 - 700",
            "Farelo de Soja - - - 400 - 400 400 - 400",
            "Sólidos Milho - - - 2.000.000 1 2.000.001 2.000.000 1 2.000.001",
            "Granel Soja em Grãos - - - 3.500.000 - 3.500.000 3.500.000 - 3.500.000",
            "Granel Óleo de Origem Vegetal 3 - 3 - - - 3 - 3",
            "Consumo Óleo Diesel - - - 4 1 5 4 1 5",
            "Soma 803 10 813 5.501.600 26 5.501.626 5.502.403 36 5.502.439",
            *extra,
            "TOTAL GERAL 803 10 813 5.501.600 26 5.501.626 5.502.403 36 5.502.439"]


class Santos(unittest.TestCase):
    def test_janeiro_vetorial_confere_acumulado_e_somas(self):
        linhas = [["1", "-", "1", "-", "-", "-", "1", "-", "1"] for _ in range(35)]
        for j, n in ((2, 2), (16, 13), (33, 16), (34, 31)):
            for col in (0, 2, 6, 8):
                linhas[j][col] = str(n)
        copia = [row[:] for row in linhas]
        dados = sa._linhas_jan23(linhas, copia)
        regs = sa.ler(dados, referencia="2023-01-01", agora=AGORA)
        self.assertEqual(len(regs), 36)
        self.assertEqual(por_ent(regs)["total_geral|total"]["valor"], "31")
        copia[1][0] = "2"
        with self.assertRaises(ErroFonte):
            sa._linhas_jan23(linhas, copia)
        with self.assertRaises(ErroFonte):
            sa._linhas_jan23(copia, copia)
        copia[1][2] = copia[1][6] = copia[1][8] = "2"
        with self.assertRaisesRegex(ErroFonte, "subtotal"):
            sa._linhas_jan23(copia, copia)
        with self.assertRaisesRegex(ErroFonte, "link"):
            sa.ler(dados, referencia="2023-02-01", agora=AGORA)
        linhas[3][1] = ""
        with self.assertRaises(ErroFonte):
            sa._linhas_jan23(linhas, linhas)

    def test_grade_vetorial_distingue_traco_de_celula_ausente(self):
        from unittest.mock import Mock
        pagina = Mock()
        pagina.get_contents.return_value.operations = [
            ([], b"q"), ([1, 0, 0, 1, 330, 127], b"cm"), ([0, 0], b"m"),
            ([3.4, 0], b"l"), ([3.4, 1], b"l"), ([0, 1], b"l"), ([], b"h"), ([], b"f*")]
        grade = sa._tabela_jan23(pagina)
        self.assertEqual(grade[0][:2], ["-", ""])
        with self.assertRaises(ErroFonte):
            sa._linhas_jan23(grade, grade)

    def test_indice_por_ano_e_mes(self):
        m = sa.indice(INDICE_SANTOS)
        self.assertEqual(sorted(m), ["2025-12-01", "2026-01-01", "2026-02-01", "2026-03-01"])
        self.assertTrue(m["2025-12-01"].endswith("id=81200"))

    def test_diario_ultimos_dois_meses_e_historico_por_periodo(self):
        p = sa.pedidos(AGORA, {})[0]
        self.assertEqual([x.chave for x in sa.seguintes(p, INDICE_SANTOS, AGORA)],
                         ["mensario_2026-02", "mensario_2026-03"])
        h = sa.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2025-12-01", "NIVON_HISTORICO_ATE": "2026-01-31"})[0]
        self.assertEqual([x.chave for x in sa.seguintes(h, INDICE_SANTOS, AGORA)],
                         ["mensario_2025-12", "mensario_2026-01"])
        antigo = sa.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2009-12-01"})[0]
        self.assertEqual(antigo, sa.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2010-01-01"})[0])

    def test_le_produtos_sentidos_e_partes(self):
        r = por_ent(sa.ler(fl24(), referencia="2026-03-01", agora=AGORA))
        self.assertEqual(r["soja|exportacao"]["valor"], "3500000")
        self.assertEqual(r["milho|exportacao"]["campos"]["cabotagem"], "1")
        self.assertEqual(r["adubo|importacao"]["valor"], "700")
        self.assertEqual(r["acucar|importacao"]["valor"], "0")  # "-" publicado = sem movimento
        self.assertEqual(r["total_geral|total"]["valor"], "5502439")
        self.assertEqual(r["oleo_vegetal|total"]["valor"], "3")
        self.assertNotIn("diesel|total", r)  # consumo de bordo não é diesel movimentado
        self.assertEqual({x["natureza"] for x in r.values()}, {"OBSERVADO"})
        self.assertEqual(r["soja|exportacao"]["referencia"], "2026-03-01")

    def test_farelo_antigo_soma_peletizada(self):
        r = por_ent(sa.ler(fl24(extra=["Soja Peletizada - - - 50 - 50 50 - 50"]),
                           referencia="2026-03-01", agora=AGORA))
        self.assertEqual(r["farelo_soja|exportacao"]["valor"], "450")

    def test_conferencias_fail_closed(self):
        casos = {"mês trocado": (fl24(), "2026-02-01"),
                 "lc+cab": (fl24(extra=["Trigo 5 1 7 - - - 5 1 7"]), "2026-03-01"),
                 "imp+exp": (fl24(extra=["Trigo 5 - 5 - - - 6 - 6"]), "2026-03-01"),
                 "duplicado": (fl24(extra=["Milho - - - 1 - 1 1 - 1"]), "2026-03-01"),
                 "sem soja": ([x for x in fl24() if "Soja em" not in x], "2026-03-01"),
                 "futuro": (fl24(ref="JAN / 27"), "2027-01-01")}
        for nome, (linhas, ref) in casos.items():
            with self.subTest(nome), self.assertRaises(ErroFonte):
                sa.ler(linhas, referencia=ref, agora=AGORA)

    def test_pdf_sem_texto_nao_vira_mes_vazio(self):
        with self.assertRaisesRegex(ErroFonte, "sem texto"):
            sa.linhas_pdf(pdf_sintetico([]))

    def test_resposta_que_nao_e_pdf(self):
        with self.assertRaises(ErroFonte):
            sa.linhas_pdf(b"<html>erro</html>")


# ---------- Portos do Paraná ----------
def resposta(html):
    return json.dumps(html).encode()


PASTAS = resposta('<li class="folder collapsed"><a class="link" id="Atracações Corredor de Exportação">x</a></li>'
                  '<li><a class="link" id="Estatisticas 2025">Estatisticas 2025</a></li>'
                  '<li><a class="link" id="Estatísticas 2026">Estatísticas 2026</a></li>')


def arquivos(*nomes):
    return resposta("".join(
        f'<tr><td><a title="{n}" href="https://www.documentador.pr.gov.br/documentador/pub.do?action=d&uuid='
        f'@gtf-escriba-appa@0000000{i}-0000-0000-0000-000000000000" target="_blank">{n}</a></td></tr>'
        for i, n in enumerate(nomes)))


CAB = "ESTATÍSTICA MARÇO/2026\nCONTEINERES (unid. cheios e vazios)"


def resumo(extra_exp=(), total_exp="1.000.000 1.200.000 20% 2.000.000 2.300.000 15%"):
    return ["RESUMO POR MERCADORIA",
            "MERCADORIA Março.25(T) Março.26(T) % Acum. 2025 (t) Acum. 2026 (t) %",
            "MILHO 100.000 150.000 50% 200.000 250.000 25%",
            "SOJA 600.000 700.000 17% 1.200.000 1.400.000 17%",
            "FARELOS 250.000 300.000 20% 500.000 600.000 20%",
            "al",
            "6 AÇÚCAR (gr. + sc.) 50.000 50.000 0% 100.000 50.000 -50%",
            *extra_exp,
            f"5 Total Exportações (t) {total_exp}",
            "0 TRIGO 10.000 - -100% 10.000 - -100%",
            "% ADUBO 300.000 400.000 33% 600.000 800.000 33%",
            "SAL - 5.000 100% - 5.000 100%",
            "Total Importações (t) 310.000 405.000 3,3% 610.000 805.000 32%",
            "Total Geral (t) 1.310.000 1.605.000 23% 2.610.000 3.105.000 19%"]


def pdf_sintetico(linhas, caixa=(0, 9, 842, 604)):
    """PDF mínimo (Helvetica) com uma linha de texto por item; `caixa` = MediaBox (origem deslocada)."""
    x0, y0, _, y1 = caixa
    corpo = "BT /F1 9 Tf " + " ".join(
        f"1 0 0 1 {x0 + 20} {y1 - 30 - 14 * i} Tm ({ln.encode('latin-1').decode('latin-1')}) Tj"
        for i, ln in enumerate(linhas)) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            f"<< /Type /Page /Parent 2 0 R /MediaBox [{' '.join(map(str, caixa))}] "
            "/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
            f"<< /Length {len(corpo.encode('latin-1'))} >>\nstream\n{corpo}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    out, pos = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        pos.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{q:010d} 00000 n \n".encode() for q in pos)
    out += f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


class Paranagua(unittest.TestCase):
    def test_pastas_anuais_e_arquivos_do_mes(self):
        p = pr.pedidos(AGORA, {})[0]
        self.assertEqual((p.metodo, p.contexto["tipo"]), ("POST", "pasta"))
        anos = pr.seguintes(p, PASTAS, AGORA)
        self.assertEqual([x.chave for x in anos], ["arquivos_2026"])
        self.assertIn(b"pasta=Estat%C3%ADsticas+2026", anos[0].corpo)
        pdfs = pr.seguintes(anos[0], arquivos("01 Janeiro 2026.pdf", "02 Fevereiro 2026.pdf",
                                              "03 Março 2026.pdf", "planilha.xls"), AGORA)
        self.assertEqual([(x.chave, x.contexto["referencia"]) for x in pdfs],
                         [("estatistica_2026-02", "2026-02-01"), ("estatistica_2026-03", "2026-03-01")])
        self.assertNotIn("&amp;", pdfs[0].url)

    def test_janeiro_olha_o_ano_anterior_e_historico_inclui_nome_sem_mes(self):
        jan = datetime(2026, 1, 10, tzinfo=timezone.utc)
        self.assertEqual([x.chave for x in pr.seguintes(pr.pedidos(jan, {})[0], PASTAS, jan)],
                         ["arquivos_2025", "arquivos_2026"])
        h = pr.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2025-11-01", "NIVON_HISTORICO_ATE": "2025-12-31"})[0]
        anos = pr.seguintes(h, PASTAS, AGORA)
        self.assertEqual([x.chave for x in anos], ["arquivos_2025"])
        pdfs = pr.seguintes(anos[0], arquivos("Outubro25.pdf", "Novembro25.pdf", "MovimentacaoMai2025.pdf",
                                              "estatisticas_2025_dez.pdf"), AGORA)
        self.assertEqual([x.contexto["referencia"] for x in pdfs], ["2025-11-01", None, "2025-12-01"])
        # out/2022 sem o bloco RESUMO POR MERCADORIA: ausência conhecida, fora da carga histórica
        h22 = pr.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2022-09-01", "NIVON_HISTORICO_ATE": "2022-11-30"})[0]
        pdfs = pr.seguintes(pr.seguintes(h22, PASTAS.replace(b"2025", b"2022"), AGORA)[0],
                            arquivos("Setembro22.pdf", "Outubro22.pdf", "Novembro22.pdf"), AGORA)
        self.assertEqual([x.contexto["referencia"] for x in pdfs], ["2022-09-01", "2022-11-01"])

    def test_arquivo_sem_extensao_e_o_pdf_do_mes_e_pasta_ausente_falha(self):
        h = pr.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2025-01-01", "NIVON_HISTORICO_ATE": "2025-07-31"})[0]
        anos = pr.seguintes(h, PASTAS, AGORA)
        # nomes reais da APPA sem ".pdf" (01 Janeiro 2025, 06 Junho 2025); .xls segue fora; se o mês
        # também tem ".pdf", fica só o ".pdf"
        pdfs = pr.seguintes(anos[0], arquivos("01 Janeiro 2025", "02 Fevereiro 2025.pdf", "06 Junho 2025",
                                              "Julho2025", "07 Julho 2025.pdf", "resumojunho25.xls"), AGORA)
        self.assertEqual([(x.contexto["referencia"], x.contexto["arquivo"]) for x in pdfs],
                         [("2025-01-01", "01 Janeiro 2025"), ("2025-02-01", "02 Fevereiro 2025.pdf"),
                          ("2025-06-01", "06 Junho 2025"), ("2025-07-01", "07 Julho 2025.pdf")])
        # "Jan.17"/"Abril.20" não são extensão; .xlsx/.csv seguem fora
        nomes = pr.seguintes(anos[0], arquivos("Estatistica Jan.25", "Abril.25", "planilha.XLSX", "dados.csv"), AGORA)
        self.assertEqual([x.contexto["referencia"] for x in nomes], ["2025-01-01", "2025-04-01"])
        diario = pr.seguintes(anos[0], arquivos("05 Maio 2025.pdf", "06 Junho 2025"), AGORA)
        self.assertEqual([x.contexto["referencia"] for x in diario], ["2025-05-01", "2025-06-01"])
        # pasta do ano corrente sumiu do documentador (dez/2026): falha clara, sem cair para outro ano
        sem_2026 = resposta('<li><a class="link" id="Estatísticas 2025">Estatísticas 2025</a></li>')
        with self.assertRaisesRegex(pr.ErroFonte, "Estatísticas 2026' ausente.*2025-2025"):
            pr.seguintes(pr.pedidos(AGORA, {})[0], sem_2026, AGORA)

    def test_formato_2019_total_sem_sentido(self):
        # layout real de 2017-2019 ("Total (t)" duas vezes); números artificiais
        linhas = ["RESUMO POR MERCADORIA", "MERCADORIA Maio.19(T) Acum. 2019 (t) Acum. 2018 (t) %",
                  "MILHO 100.000 300.000 200.000 50%", "SOJA 600.000 2.000.000 2.500.000 -20%",
                  "FARELOS 300.000 1.000.000 1.000.000 0%", "Outros 10.000 50.000 40.000 25%",
                  "Total (t) 1.010.000 3.350.000 3.740.000 -10%",
                  "TRIGO - 200.000 100.000 100%", "ADUBO 700.000 3.000.000 3.500.000 -14%",
                  "CARGA GERAL 300.000 1.400.000 1.400.000 0%",
                  "Total (t) 1.000.000 4.600.000 5.000.000 -8%",
                  "Total Geral (t) 2.010.000 7.950.000 8.740.000 -9%"]
        r = por_ent(pr.ler("ESTATÍSTICA MAIO/2019", linhas, referencia="2019-05-01", agora=AGORA))
        self.assertEqual(r["adubo|importacao"]["valor"], "700000")
        self.assertEqual(r["carga_geral|importacao"]["campos"]["acumulado_ano"], "1400000")
        self.assertEqual((r["total|exportacao"]["valor"], r["total|importacao"]["valor"],
                          r["total|total"]["valor"]), ("1010000", "1000000", "2010000"))
        self.assertNotIn("mesmo_mes_ano_anterior", r["soja|exportacao"]["campos"])
        # jan/2017: mês abreviado no título e "(t)" separado no cabeçalho do quadro
        jan = ["RESUMO POR MERCADORIA", "MERCADORIA Jan.17 (t) Acum. 2017 (t) Acum. 2016 (t) %",
               *[ln for ln in linhas[2:]]]
        r17 = por_ent(pr.ler("ESTATÍSTICA JAN/2017\nTEUs 2017", jan, referencia="2017-01-01", agora=AGORA))
        self.assertEqual((r17["soja|exportacao"]["referencia"], r17["total|importacao"]["valor"]),
                         ("2017-01-01", "1000000"))
        self.assertEqual(pr.referencia_cabecalho("ESTATÍSTICA JAN/2017 OUTROS 60.479"), "2017-01-01")
        # mês por extenso tem precedência sobre abreviação solta
        self.assertEqual(pr.referencia_cabecalho("ESTATÍSTICA MAIO/2019 DEZ 2019"), "2019-05-01")
        # abreviação só no título/cabeçalho do quadro: rodapé "Atualizado em FEV/2017" e "SET 99.999" não contam
        self.assertEqual(pr.referencia_cabecalho("ESTATÍSTICA JAN/2017 Atualizado em FEV/2017 SET 99.999"),
                         "2017-01-01")
        # total repetido com outro valor (quadro vizinho na extração): recusado; com o mesmo valor, ignorado
        with self.assertRaisesRegex(pr.ErroFonte, "repetido"):
            pr.ler("ESTATÍSTICA MAIO/2019", linhas + ["Total Geral (t) 9.000.000 9.000.000 9.000.000 -8%"],
                   referencia="2019-05-01", agora=AGORA)
        igual = pr.ler("ESTATÍSTICA MAIO/2019", linhas + ["Total Geral (t) 2.010.000 7.950.000 8.740.000 -9%"],
                       referencia="2019-05-01", agora=AGORA)
        self.assertEqual(por_ent(igual)["total|total"]["valor"], "2010000")
        # cabeçalho com duas colunas abreviadas: vale a mais recente
        self.assertEqual(pr.referencia_cabecalho("MERCADORIA Jan.16 (t) Jan.17 (t) Acum. 2017"), "2017-01-01")
        # soma que não fecha com o "Total (t)" continua recusada
        with self.assertRaisesRegex(pr.ErroFonte, "soma de importacao"):
            pr.ler("ESTATÍSTICA MAIO/2019", [ln.replace("ADUBO 700.000", "ADUBO 750.000") for ln in linhas],
                   referencia="2019-05-01", agora=AGORA)

    def test_arquivo_sem_mes_no_nome_conferido_pelo_cabecalho(self):
        h = pr.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2025-01-01", "NIVON_HISTORICO_ATE": "2025-06-30"})[0]
        (pasta,) = pr.seguintes(h, PASTAS, AGORA)
        pdfs = pr.seguintes(pasta, arquivos("03 Março 2025.pdf", "Relatorio consolidado"), AGORA)
        sem_mes = next(x for x in pdfs if x.contexto["referencia"] is None)
        self.assertEqual(sem_mes.contexto["meses_nomeados"], ["2025-03-01"])
        cab = lambda m: CAB.replace("MARÇO/2026", m)  # noqa: E731

        def norm(cabecalho):
            linhas = resumo()
            linhas[1] = "MERCADORIA Mês ant. (T) Mês (T) % Acum. ant. (t) Acum. (t) %"  # mês só no título
            with patch.object(pr, "texto_pdf", return_value=(cabecalho, linhas)):
                return pr.normalizar(sem_mes, b"%PDF", AGORA)
        self.assertEqual({r["referencia"] for r in norm(cab("MAIO/2025"))}, {"2025-05-01"})  # mês novo: entra
        self.assertEqual(norm(cab("MARÇO/2025")), [])            # mês que já tem arquivo nomeado: não duplica
        self.assertEqual(norm(cab("DEZEMBRO/2024")), [])       # fora de desde/ate: não grava, não derruba a carga

    def test_le_resumo_com_sentido_e_totais(self):
        r = por_ent(pr.ler(CAB, resumo(), referencia="2026-03-01", agora=AGORA))
        self.assertEqual(r["soja|exportacao"]["valor"], "700000")
        self.assertEqual(r["soja|exportacao"]["campos"]["mesmo_mes_ano_anterior"], "600000")
        self.assertEqual(r["acucar|exportacao"]["campos"]["acumulado_ano"], "50000")
        self.assertEqual(r["adubo|importacao"]["valor"], "400000")
        self.assertEqual(r["trigo|importacao"]["valor"], "0")
        self.assertEqual(r["total|total"]["valor"], "1605000")
        self.assertEqual(r["milho|exportacao"]["referencia"], "2026-03-01")

    def test_layout_2026_sem_titulo_usa_mes_das_colunas(self):
        cab = "CONTÊINERES (Unid. cheios e vazios)\nTEUs Março 2025 75.298\nTEUs Março 2026 79.891"
        r = por_ent(pr.ler(cab, resumo(), referencia="2026-03-01", agora=AGORA))
        self.assertEqual(r["soja|exportacao"]["referencia"], "2026-03-01")
        with self.assertRaises(ErroFonte):  # nome do arquivo diz outro mês
            pr.ler(cab, resumo(), referencia="2026-04-01", agora=AGORA)

    def test_layout_out_2026_farelo_de_soja_quadro_vizinho_e_total_sem_t(self):
        # Linhas como saem do PDF de out/2026 (diagnóstico da rodada): "Farelo de Soja" não pode virar
        # soja; "Milho" vem colado ao quadro RESUMO POR NATUREZA; o quadro por terminal não entra.
        linhas = ["RESUMO POR MERCADORIA (Ton) RESUMO POR NATUREZA (Ton)",
                  "Mercadoria Outubro.25(T) Outubro.26(T) % Acum. 2025 Acum. 2026 %",
                  "Soja 815.327 1.094.940 34% 13.015.446 14.388.022 11%",
                  ("Milho 611.864 309.117 -49% 3.547.433 1.950.425 -45% Carga Geral 1.073.662 778.503 "
                   "1.852.165 15.812.966 16.816.697 6,3%"),
                  "Farelo de Soja 431.989 494.338 14% 5.517.043 5.483.238 -0,6%",
                  "Total Exportações 1.859.180 1.898.395 2,1% 22.079.922 21.821.685 -1,2%",
                  "Fertilizantes 916.109 550.892 -40% 9.533.111 7.379.315 -23%",
                  "Total Importações 916.109 550.892 -40% 9.533.111 7.379.315 -23%",
                  "Total Geral 2.775.289 2.449.287 -12% 31.613.033 29.201.000 -7,6%",
                  "GRÃOS SÓLIDOS EXPORTAÇÃO (Ton)",
                  "Soja - - 277.105 817.835 1.094.940 13.015.446 14.388.022 11%",
                  "Farelo de Soja - - 62.743 431.595 494.338 5.517.043 5.483.238 -0,6%"]
        r = por_ent(pr.ler("CONTÊINERES", linhas, referencia="2026-10-01", agora=AGORA))
        self.assertEqual(r["soja|exportacao"]["valor"], "1094940")
        self.assertEqual(r["farelo_soja|exportacao"]["valor"], "494338")
        self.assertEqual(r["milho|exportacao"]["valor"], "309117")
        self.assertEqual(r["adubo|importacao"]["valor"], "550892")
        self.assertEqual(r["total|total"]["valor"], "2449287")
        self.assertNotIn("carga_geral|exportacao", r)

    def test_produto_composto_nao_vira_o_grao(self):
        self.assertEqual(pr._rotulo("Óleo de Milho"), "OLEO DE MILHO")
        self.assertEqual(pr._rotulo("6 Farelo de Soja"), "FARELO DE SOJA")
        self.assertEqual(pr._rotulo("% SOJA"), "SOJA")

    def test_mercadoria_nova_entra_com_nome_proprio(self):
        r = por_ent(pr.ler(CAB, resumo(extra_exp=["CELULOSE 1 2 100% 3 4 33%"],
                                       total_exp="1.000.001 1.200.002 20% 2.000.003 2.300.004 15%"),
                           referencia=None, agora=AGORA))
        self.assertEqual(r["celulose|exportacao"]["valor"], "2")

    def test_conferencias_fail_closed(self):
        casos = {"total não fecha": (CAB, resumo(total_exp="1.000.000 1.300.000 30% 2.000.000 2.300.000 15%"), None),
                 "mês trocado": (CAB, resumo(), "2026-02-01"),
                 "sem mês/ano": ("RELATÓRIO", [x for x in resumo() if not x.startswith("MERCADORIA")], None),
                 "sem soja": (CAB, [x for x in resumo() if not x.startswith("SOJA")], None),
                 "futuro": ("ESTATÍSTICA JANEIRO/2027", resumo(), None)}
        for nome, (cab, linhas, ref) in casos.items():
            with self.subTest(nome), self.assertRaises(ErroFonte):
                pr.ler(cab, linhas, referencia=ref, agora=AGORA)

    # Formatos encontrados nos PDFs de 2020-2026 (linhas sintéticas no mesmo formato, valores inventados)
    def test_cabecalho_quebrado_e_ajuste_negativo_em_outros(self):
        linhas = ["RESUMO POR MERCADORIA", "Agosto.17", "MERCADORIA Acum. 2017 (t) Acum. 2016 (t) %",
                  "(t)", "MILHO 200 400 400 0%", "SOJA 200 400 400 0%", "FARELOS 200 400 400 0%",
                  "Outros - 30 - 90 100 -190%", "Total (t) 570 1.110 1.300 -15%",
                  "ADUBO 150 300 300 0%", "Total (t) 150 300 300 0%", "Total Geral (t) 720 1.410 1.600 -12%"]
        def ler(texto):
            return por_ent(pr.ler(texto, linhas, referencia="2017-08-01", agora=AGORA))
        outros = ler("ESTATÍSTICA AGOSTO/2017")["outros|exportacao"]
        self.assertEqual(outros["valor"], "-30")
        self.assertEqual(outros["campos"]["acumulado_ano"], "-90")
        titulo = "".join(c * 4 for c in "ESTATÍSTICA AGOSTO/2017")
        linhas[1] = "Julho.17"
        self.assertEqual(ler(titulo)["total|total"]["valor"], "720")
        with self.assertRaises(ErroFonte):
            ler("ESTATÍSTICA JULHO/2017")
        linhas[7] = "Outros 30 - 90 100 -190%"
        with self.assertRaises(ErroFonte):
            ler(titulo)

    def test_layout_ate_2020_com_tres_colunas(self):
        linhas = ["RESUMO POR MERCADORIA",
                  "MERCADORIA Abril.20(T) Acum. 2020 (t) Acum. 2019 (t) %",
                  "MILHO - 300 900 -67%", "SOJA 2.000 5.000 4.000 25%", "FARELOS 500 1.800 1.700 6%",
                  "Total Exportações (t) 2.500 7.100 6.600 8%",
                  "ADUBO 700 2.800 2.500 12%", "Total Importações (t) 700 2.800 2.500 12%",
                  "Total Geral (t) 3.200 9.900 9.100 9%"]
        r = por_ent(pr.ler("ESTATÍSTICA ABRIL/2020", linhas, referencia="2020-04-01", agora=AGORA))
        self.assertEqual(r["soja|exportacao"]["valor"], "2000")
        self.assertEqual(r["soja|exportacao"]["campos"]["acumulado_ano"], "5000")
        self.assertEqual(r["soja|exportacao"]["campos"]["acumulado_ano_anterior"], "4000")
        self.assertNotIn("mesmo_mes_ano_anterior", r["soja|exportacao"]["campos"])
        self.assertEqual(r["total|total"]["valor"], "3200")
        with self.assertRaises(ErroFonte):  # soma do acumulado não fecha: continua fail-closed
            pr.ler("ESTATÍSTICA ABRIL/2020", [x.replace("SOJA 2.000 5.000", "SOJA 2.000 6.000") for x in linhas],
                   referencia="2020-04-01", agora=AGORA)

    def test_digitos_soltos_erro_de_planilha_e_fertilizante(self):
        linhas = ["RESUMO POR MERCADORIA (Ton)",
                  "Mercadoria Setembro 2024 Setembro 2025 % Acum. 2024 Acum. 2025 %",
                  "Milho 100 200 100% 1.000 1.200 20%", "Soja 300 400 33% 3.000 3.400 13%",
                  "Farelo de Soja 5 4 5 . 6 3 7 5 5 9 . 8 3 2 3% 4.000 4.500 #REF!",
                  "Total Exportações 546.037 560.432 3% 8.000 9.100 14%",
                  "FERTILIZANTE 1.000 2 7 . 9 3 2 -67% 5.000 6.000 20%",
                  "Total Importações 1.000 27.932 -67% 5.000 6.000 20%",
                  "Total Geral 547.037 588.364 8% 13.000 15.100 16%"]
        r = por_ent(pr.ler("ESTATÍSTICA", linhas, referencia="2025-09-01", agora=AGORA))
        self.assertEqual(r["farelo_soja|exportacao"]["valor"], "559832")
        self.assertEqual(r["farelo_soja|exportacao"]["campos"]["mesmo_mes_ano_anterior"], "545637")
        self.assertEqual(r["adubo|importacao"]["valor"], "27932")
        self.assertEqual(pr._juntar_digitos("Cevada 84.704 2 7 . 9 3 2 -67%"), "Cevada 84.704 27.932 -67%")

    def test_carga_geral_com_nome_estavel(self):
        embaralhado = ("C A A C R U G C A A R G ( E S R C A . L ) ( E S E C M ON C TE E I L N U E LO R) SE,")
        self.assertEqual(pr._rotulo(embaralhado), "CARGA GERAL (SEM CELULOSE, ACUCAR (SC.) E CONTEINER)")
        self.assertEqual(pr.PRODUTOS[pr._rotulo("CARGA GERAL (Sem Celulose,")],
                         "carga_geral_sem_celulose_acucar_conteiner")
        self.assertEqual(pr.PRODUTOS[pr._rotulo("CARGA GERAL (- Açúcar Sc / - Celulose)")],
                         "carga_geral_sem_acucar_sc_celulose")
        self.assertEqual(pr._rotulo("C A R G A X Y Z W Q"), "C A R G A X Y Z W Q")  # sem casar: fica como veio

    def test_pdf_com_origem_deslocada(self):  # PDFs de 2026: MediaBox com y negativo
        raw = pdf_sintetico([*CAB.splitlines(), *resumo()])
        r = por_ent(pr.normalizar(Pedido("x", "https://www.documentador.pr.gov.br/x", ("application/pdf",),
                                         contexto={"tipo": "pdf", "referencia": "2026-03-01"}), raw, AGORA))
        self.assertEqual(r["soja|exportacao"]["valor"], "700000")

    def test_resposta_que_nao_e_pdf_ou_html(self):
        with self.assertRaises(ErroFonte):
            pr.texto_pdf(b"<html>erro</html>")
        with self.assertRaises(ErroFonte):
            pr.seguintes(pr.pedidos(AGORA, {})[0], json.dumps({"x": 1}).encode(), AGORA)


# ---------- lotes de RAW ----------
class Lotes(unittest.TestCase):
    def c(self, tamanhos, regs, consolidar=False):
        blocos = [({"chave": f"r{i}", "url": f"https://h/{i}", "base64": "A" * t}, [{"id": i}] * n)
                  for i, (t, n) in enumerate(zip(tamanhos, regs))]
        return {"respostas": [b[0] for b in blocos], "registros": [r for b in blocos for r in b[1]],
                "blocos": None if consolidar else blocos}

    def test_pequeno_fica_numa_carga(self):
        self.assertEqual(len(ex.lotes(self.c([10, 10], [0, 3]))), 1)

    def test_grande_divide_sem_perder_registro_nem_resposta(self):
        L = ex.LIMITE_LOTE_B64
        c = self.c([100, L // 2, L // 2, L // 2, 50], [0, 2, 3, 4, 0])
        out = ex.lotes(c)
        self.assertEqual([[r["chave"] for r in lt["respostas"]] for lt in out],
                         [["r0", "r1"], ["r2", "r3", "r4"]])
        self.assertEqual(sum(len(lt["registros"]) for lt in out), 9)
        for lt in out:
            self.assertLessEqual(sum(len(r["base64"]) for r in lt["respostas"]), L + 100)

    def test_consolidar_nunca_divide(self):
        L = ex.LIMITE_LOTE_B64
        self.assertEqual(len(ex.lotes(self.c([L, L], [1, 1], consolidar=True))), 1)


if __name__ == "__main__":
    unittest.main()
