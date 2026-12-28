"""ANEC Shipment Flow: leitura por posição de coluna, sem rede e sem o PDF real (palavras artificiais)."""
import unittest
from datetime import datetime, timezone

from nivon.fontes import anec
from nivon.fontes.base import ErroFonte, Pedido

AGORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
PROD = ["Soybean", "Soybean meal", "Maize", "Wheat", "DDGS", "Sorghum"]


def w(texto, x, top, largura=None):
    largura = largura or 4.5 * len(texto)
    return {"text": texto, "x0": float(x), "x1": float(x + largura), "top": float(top)}


def linha(top, rotulo, valores, centros):
    """valores: {indice_coluna: '1.234'}; número centrado na coluna."""
    ws = [w(p, 11 + 30 * i, top) for i, p in enumerate(rotulo.split())] if rotulo else []
    for k, v in valores.items():
        lg = 4.5 * len(v)
        ws.append(w(v, centros[k] - lg / 2, top, lg))
    return ws


def cabecalho(top, nomes, x0, passo):
    ws, centros = [], []
    for i, n in enumerate(nomes):
        partes = n.split()
        x = x0 + passo * i
        if len(partes) == 2:
            ws += [w(partes[0], x, top, 24), w(partes[1], x + 26, top, 14)]
            centros.append((x + x + 40) / 2)
        else:
            ws.append(w(n, x, top, 20))
            centros.append(x + 10)
    return ws, centros


def pagina_semanal(total_soja_ultima="300.000"):
    cab, c = cabecalho(140, PROD + PROD, 92, 63)
    ws = [w("Weekly", 382, 88), w("shipments", 428, 88),
          w("Last", 248, 124), w("Week", 260, 124), w("Current", 559, 124), w("Week*", 580, 124)]
    ws += [w(t, x, 133) for t, x in (("(08th", 237), ("to", 252), ("14th", 259), ("Nov", 272), (")", 284),
                                     ("(15th", 555), ("to", 569), ("21st", 576), ("Nov", 587), (")", 600))]
    ws += [w("PORT", 32, 140)] + cab
    ws += linha(149, "SANTOS", {0: "200.000", 2: "50.000", 6: "318.218"}, c)
    ws += linha(158, "RIO GRANDE", {0: "100.000", 6: "1"}, c)          # célula vazia não desloca
    ws += linha(166, "ILHÉUS", {}, c)
    ws += linha(312, "TOTAL", {6: "318.219"}, c)
    ws += linha(313, "", {0: total_soja_ultima, 2: "50.000", 3: "-"}, c)  # TOTAL quebrado em 2 linhas
    ws += [w("*Based", 11, 322), w("on", 30, 322)]
    return anec._linhas(ws)


def pagina_mensal(rotulo_total="Total Products", total_abril="16.245.682"):
    ws = [w("Monthly", 334, 289), w("shipments", 387, 289), w("2026", 451, 289)]
    cab, c = cabecalho(315, ["Soybean", "Soybean Meal", "Maize", "Wheat", "DDGS", "Sorghum", "Total Products"], 173, 87)
    ws += cab if rotulo_total else cab[:-2]
    meses = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
             "October", "November*", "December"]
    for i, m in enumerate(meses):
        top = 327 + 12 * i
        if m == "December":
            ws += linha(top, m, {6: "-"}, c)
        elif m == "April":
            ws += linha(top, m, {0: "16.245.682", 3: "-", 6: total_abril}, c)
        else:
            ws += linha(top, m, {0: "1.000.000", 2: "500.000", 6: "1.500.000"}, c)
    ws += [w("Total", 58, 471), w("of", 79, 471), w("the", 88, 471), w("Year", 102, 471)]
    return anec._linhas(ws)


def pdf_com_espacos_sobrepostos():
    """PDF mínimo: os espaços de uma célula caem, na posição, entre as letras de outra (semana 50/2026)."""
    texto = (b"BT /F1 6 Tf 1 0 0 1 30 400 Tm 0.3 Tc (PORT) Tj "
             b"1 0 0 1 90 400 Tm (Soybean meal) Tj 1 0 0 1 200 400 Tm (133.926) Tj "
             b"1 0 0 1 20 398 Tm (" + b" " * 110 + b") Tj ET")
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 842 595]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>stream\n%s\nendstream" % (len(texto), texto),
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    pdf, pos = b"%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        pos.append(len(pdf))
        pdf += b"%d 0 obj%s\nendobj\n" % (n, o)
    tabela = b"".join(b"%010d 00000 n \n" % x for x in pos)
    return (pdf + b"xref\n0 6\n0000000000 65535 f \n" + tabela
            + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % len(pdf))


def por(regs, serie, ent, ref):
    return next(r for r in regs if r["campos"]["serie"] == serie and r["campos"]["entidade"] == ent
                and r["referencia"] == ref)


class Descoberta(unittest.TestCase):
    def test_sitemap_escolhe_semana_mais_recente_e_um_pdf(self):
        xml = ("<loc>https://anec.com.br/biblioteca/estatisticas-semana-9-2026/</loc>"
               "<loc>https://anec.com.br/biblioteca/estatisticas-semana-45-2026/</loc>"
               "<loc>https://anec.com.br/biblioteca/estatisticas-semana-52-2025/</loc>")
        self.assertEqual(anec.escolher_pagina(xml)[1:], (45, 2026))
        p = Pedido("pagina", "https://anec.com.br/biblioteca/x/", ("text/html",),
                   contexto={"tipo": "pagina", "semana": 45, "ano": 2026})
        html = b'<a href="https://anec.com.br/redeilpf_content/Shipment-Flow-ANEC-Week-45-2026.pdf">b</a>'
        seg = anec.seguintes(p, html, AGORA)
        self.assertEqual((seg[0].contexto["tipo"], seg[0].url.endswith("Week-45-2026.pdf")), ("pdf", True))
        with self.assertRaises(ErroFonte):
            anec.seguintes(p, html + html.replace(b"45-2026", b"44-2026"), AGORA)
        with self.assertRaises(ErroFonte):
            anec.escolher_pagina("<loc>https://anec.com.br/biblioteca/outra/</loc>")

    def test_sitemap_novo_de_estatisticas_com_dois_nomes_de_pagina(self):
        # Em 12/2026 a ANEC moveu as páginas para /estatistica/ (sitemap cpt_estatistica) e passou a
        # usar também o nome "shipment-flow-anec-week-NN-AAAA"; compilados de várias semanas não contam.
        self.assertIn("cpt_estatistica", anec.SITEMAP)
        xml = ("<loc>https://anec.com.br/estatistica/anec-estatisticas-de-2026-compilado-semana-32-a-41/</loc>"
               "<loc>https://anec.com.br/estatistica/estatisticas-semana-45-2026/</loc>"
               "<loc>https://anec.com.br/estatistica/shipment-flow-anec-week-49-2026/</loc>"
               "<loc>https://anec.com.br/estatistica/soybeans-soja-2009/</loc>")
        self.assertEqual(anec.escolher_pagina(xml),
                         ("https://anec.com.br/estatistica/shipment-flow-anec-week-49-2026/", 49, 2026))
        with self.assertRaises(ErroFonte):
            anec.escolher_pagina("<loc>https://anec.com.br/estatistica/soybeans-soja-2009/</loc>")


class Leitura(unittest.TestCase):
    def test_numero_partido_e_juntado(self):
        ln = anec._linhas([w("1", 193, 351, 3), w("5.768.042", 196, 351, 31)])
        self.assertEqual([x["text"] for x in ln[0]], ["15.768.042"])

    def test_semanal_por_posicao_total_e_natureza(self):
        regs = anec.ler_semanal(pagina_semanal(), 2026, AGORA, {})
        s = por(regs, "anec.embarque_semanal", "soja|santos", "2026-11-08")
        self.assertEqual((s["valor"], s["natureza"]), ("200000", "INFORMADO"))
        s = por(regs, "anec.embarque_semanal", "soja|santos", "2026-11-15")
        self.assertEqual((s["valor"], s["natureza"]), ("318218", "PROJETADO"))
        self.assertEqual(por(regs, "anec.embarque_semanal", "soja|rio_grande", "2026-11-08")["valor"], "100000")
        self.assertEqual(por(regs, "anec.embarque_semanal", "trigo|total", "2026-11-08")["valor"], "0")  # "-"
        self.assertFalse([r for r in regs if "ilheus" in r["campos"]["entidade"]])  # vazio não vira zero

    def test_semanal_total_divergente_falha(self):
        with self.assertRaises(ErroFonte):
            anec.ler_semanal(pagina_semanal(total_soja_ultima="900.000"), 2026, AGORA, {})

    def test_mensal_projetado_e_mes_futuro_ignorado(self):
        regs = anec.ler_mensal(pagina_mensal(), 2026, AGORA, {})
        nov = por(regs, "anec.embarque_mensal", "soja", "2026-11-01")
        self.assertEqual((nov["valor"], nov["natureza"]), ("1000000", "PROJETADO"))
        self.assertEqual(por(regs, "anec.embarque_mensal", "trigo", "2026-04-01")["valor"], "0")
        self.assertFalse([r for r in regs if r["referencia"] == "2026-12-01"])  # dezembro ainda não existe

    def test_espacos_de_outra_celula_nao_partem_as_palavras(self):
        linhas = anec._paginas(pdf_com_espacos_sobrepostos())[0]
        self.assertEqual([[x["text"] for x in ln] for ln in linhas], [["PORT", "Soybean", "meal", "133.926"]])

    def test_mensal_sem_rotulo_do_total_so_vale_se_for_a_soma_dos_produtos(self):
        self.assertEqual(anec.ler_mensal(pagina_mensal(rotulo_total=None), 2026, AGORA, {}),
                         anec.ler_mensal(pagina_mensal(), 2026, AGORA, {}))
        with self.assertRaisesRegex(ErroFonte, "soma do mês 4"):
            anec.ler_mensal(pagina_mensal(rotulo_total=None, total_abril="16.300.000"), 2026, AGORA, {})
        with self.assertRaisesRegex(ErroFonte, "não conferida no mês 4"):
            anec.ler_mensal(pagina_mensal(rotulo_total=None, total_abril=""), 2026, AGORA, {})

    def test_mensal_sem_rotulo_e_sem_numero_na_coluna_do_total_falha(self):
        linhas = pagina_mensal(rotulo_total=None)
        cab = next(i for i, ln in enumerate(linhas) if ln[0]["text"] == "January")
        linhas[cab] = linhas[cab][:-1]
        with self.assertRaisesRegex(ErroFonte, "cabeçalho de 7 colunas"):
            anec.ler_mensal(linhas, 2026, AGORA, {})

    def test_semana_que_vira_o_mes(self):
        self.assertEqual([d.isoformat() for d in anec._datas_semana("(29th Nov to 05th Dec )", 2026)], ["2026-11-29"])
        self.assertEqual([d.isoformat() for d in anec._datas_semana("(27th Dec to 02nd Jan )", 2027)], ["2026-12-27"])
        with self.assertRaises(ErroFonte):
            anec._datas_semana("(01st to 21st Nov )", 2026)


if __name__ == "__main__":
    unittest.main()
