"""IMEA Boletim Semanal: prêmio Santos lido pela posição das colunas (palavras sintéticas, sem PDF real)."""
import json
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal

from nivon.carga.executar_fonte import url_publica
from nivon.fontes import imea_boletim as m
from nivon.fontes.base import ErroFonte, Pedido

AGORA = datetime(2026, 12, 9, 3, tzinfo=timezone.utc)
XS = (330, 386, 441, 495, 550)  # centros das 5 colunas (segunda a sexta)


def w(texto, x, top):
    return {"text": texto, "x0": x - 15, "x1": x + 15, "top": top}


def palavras(datas, premio=("165,00",) * 5, unidade="₵US$/bu", rotulo=("Prêmio", "portuário", "-", "Santos")):
    out = [w(d, x, 25) for d, x in zip(datas, XS)]
    out += [w(t, 60 + 30 * i, 92) for i, t in enumerate(rotulo)] + [w("Santos", 200, 92), w(unidade, 240, 92),
                                                                     w("Esalq", 280, 92)]
    out += [w(v, x, 92) for v, x in zip(premio, XS) if v]
    out += [w("Cepea", 60, 100), w("165,10", XS[0], 100)]  # linha seguinte não entra
    return out


SEMANA = ["30/11/2026", "01/12/2026", "02/12/2026", "03/12/2026", "04/12/2026"]


class Tabela(unittest.TestCase):
    def test_le_cinco_dias(self):
        r = m.ler_tabela(palavras(SEMANA), "soja")
        self.assertEqual([d for d, _, _ in r], [date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2),
                                                date(2026, 12, 3), date(2026, 12, 4)])
        self.assertEqual({v for _, v, _ in r}, {Decimal("165.00")})

    def test_data_digitada_errada_e_corrigida_pela_segunda(self):
        datas = SEMANA[:2] + ["02/03/2026"] + SEMANA[3:]  # erro real do boletim de 07/12/2026
        r = m.ler_tabela(palavras(datas), "soja")
        self.assertEqual(r[2][0], date(2026, 12, 2))
        self.assertEqual([c for _, _, c in r], [False, False, True, False, False])

    def test_celula_vazia_nao_desloca(self):
        r = m.ler_tabela(palavras(SEMANA, premio=("150,00", "", "160,00", "161,00", "162,00")), "soja")
        self.assertEqual([(d.day, str(v)) for d, v, _ in r],
                         [(30, "150.00"), (2, "160.00"), (3, "161.00"), (4, "162.00")])

    def test_falhas_fechadas(self):
        with self.assertRaises(ErroFonte):  # datas incoerentes
            m.ler_tabela(palavras(["30/11/2026", "05/01/2026", "09/03/2026", "03/07/2026", "04/02/2026"]), "soja")
        with self.assertRaises(ErroFonte):  # unidade
            m.ler_tabela(palavras(SEMANA, unidade="R$/sc"), "soja")
        with self.assertRaises(ErroFonte):  # faixa
            m.ler_tabela(palavras(SEMANA, premio=("9.999,00",) * 5), "soja")
        with self.assertRaises(ErroFonte):  # linha ausente
            m.ler_tabela(palavras(SEMANA, rotulo=("Outra", "linha")), "soja")

    def test_milho_em_dolar(self):
        r = m.ler_tabela(palavras(SEMANA, premio=("1,05",) * 5, unidade="US$/bu"), "milho")
        self.assertEqual(r[0][1], Decimal("1.05"))


def lista(*itens):
    return json.dumps({"PageCount": 1, "Result": list(itens)}).encode()


def item(nome="Boletim Semanal - Soja", data="2026-12-07T00:00:00", publico=True):
    return {"Nome": nome, "Data": data, "IsPublico": publico, "Liberado": True, "MimeType": "application/pdf",
            "Path": f"https://bucket-xiruexterno-2.s3.sa-east-1.amazonaws.com/4/x/{data[:10]}.pdf?X-Amz-Signature=abc",
            "UrlCompleto": "https://imea.com.br/imea-site/arquivo-externo?arquivo=bs-soja&numeropublicacao=926"}


class Lista(unittest.TestCase):
    P = {p.contexto["cadeia"]: p for p in m.pedidos(AGORA)}

    def test_mais_recente_publico(self):
        raw = lista(item(data="2026-11-30T00:00:00"), item(), item(data="2026-12-14T00:00:00", publico=False),
                    item(nome="Boletim Semanal - Milho", data="2026-12-21T00:00:00"))
        self.assertEqual(m.normalizar(self.P["soja"], raw, AGORA), [])
        (pdf,) = m.seguintes(self.P["soja"], raw, AGORA)
        self.assertTrue(pdf.url.endswith("2026-12-07.pdf?X-Amz-Signature=abc"))
        self.assertEqual(pdf.contexto["publicacao"], "2026-12-07")
        self.assertEqual(url_publica(pdf.url), pdf.url.split("?")[0])  # assinatura nunca vai ao RAW/log

    def test_sem_boletim_publico(self):
        with self.assertRaises(ErroFonte):
            m.normalizar(self.P["soja"], lista(item(publico=False)), AGORA)

    def test_resposta_nao_pdf(self):
        p = Pedido("pdf_soja", "https://x", (), contexto={"tipo": "pdf", "cadeia": "soja"})
        with self.assertRaises(ErroFonte):
            m.normalizar(p, b"<html>login</html>", AGORA)


if __name__ == "__main__":
    unittest.main()
