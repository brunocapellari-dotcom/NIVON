"""Notícias RSS: janela, Top 8, sentimento, tags e recusa de XML perigoso (RSS artificial)."""
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

from nivon.fontes import noticias_rss as n
from nivon.fontes.base import ErroFonte, Pedido

AGORA = datetime(2026, 12, 3, 9, 15, tzinfo=timezone.utc)


def rss(itens):
    corpo = "".join(f"<item><title>{t}</title><link>{l}</link><pubDate>{format_datetime(d)}</pubDate></item>"
                    for t, l, d in itens)
    return f'<?xml version="1.0"?><rss><channel>{corpo}</channel></rss>'.encode()


P = Pedido("canal_rural", n.FEEDS["canal_rural"], n.MIME)


class Noticias(unittest.TestCase):
    def test_regras_lexicas(self):
        self.assertEqual(n.tags("R$ 18 milhões para aeroportos"), [])
        self.assertEqual(n.tags("Frete do milho sobe na BR-163"), ["logistica", "milho"])
        self.assertEqual(n.sentimento("Soja cai e milho sobe"), 0)
        self.assertEqual(n.sentimento("Exportação de soja bate recorde"), 1)
        self.assertEqual(n.sentimento("Seca provoca quebra na safra"), -1)
        self.assertEqual(n.relevancia("Bolsa Família antecipa parcelas"), 0)

    def test_janela_link_https_e_registro_inferido(self):
        r = n.normalizar(P, rss([
            ("Soja sobe em Chicago", "https://www.canalrural.com.br/a", AGORA - timedelta(hours=2)),
            ("Milho antigo", "https://www.canalrural.com.br/b", AGORA - timedelta(days=3)),
            ("Soja sem https", "http://www.canalrural.com.br/c", AGORA),
        ]), AGORA)
        self.assertEqual(len(r), 1)
        self.assertEqual((r[0]["natureza"], r[0]["valor"], r[0]["campos"]["conteudo"]),
                         ("INFERIDO", "1", "UNTRUSTED_EXTERNAL"))
        self.assertEqual(r[0]["referencia"], "2026-12-03")

    def test_xml_com_entidade_recusado(self):
        mal = b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "x">]><rss><channel></channel></rss>'
        with self.assertRaises(ErroFonte):
            n.normalizar(P, mal, AGORA)

    def test_xml_malformado_vira_erro_da_fonte(self):
        # ErroFonte derruba só este feed; ParseError cru derrubava o adaptador inteiro
        with self.assertRaises(ErroFonte):
            n.normalizar(P, b"\xef\xbb\xbf<html><body>erro</body>", AGORA)

    def test_top8_sem_repeticao_e_limite_por_veiculo(self):
        regs = []
        for i in range(6):
            regs += n.normalizar(P, rss([(f"Soja e frete notícia {i}", f"https://www.canalrural.com.br/{i}",
                                          AGORA - timedelta(minutes=i))]), AGORA)
        g = Pedido("globo_rural", n.FEEDS["globo_rural"], n.MIME)
        for i in range(6):
            regs += n.normalizar(g, rss([(f"Milho safra {i}", f"https://globorural.globo.com/{i}",
                                          AGORA - timedelta(minutes=i))]), AGORA)
        regs += n.normalizar(g, rss([("Soja e frete notícia 0", "https://globorural.globo.com/dup", AGORA)]), AGORA)
        top = [r for r in n.consolidar(regs, AGORA) if r["campos"]["serie"] == "noticias.manchetes"]
        self.assertEqual(len(top), 6)  # 3 por veículo
        self.assertEqual([r["campos"]["posicao"] for r in top], list(range(1, 7)))
        self.assertEqual(len({r["campos"]["titulo"].lower() for r in top}), 6)


    def test_safras_tag_do_produto_e_um_veiculo_so(self):
        self.assertEqual(len([k for k in n.FEEDS if k.startswith("safras_")]), 7)
        self.assertIn("safras.com.br", n.HOSTS)
        # título sem palavra de tema: o produto do feed garante a tag e a relevância
        f = Pedido("safras_fertilizantes", n.FEEDS["safras_fertilizantes"], n.MIME)
        r = n.normalizar(f, rss([("Line-up aponta importação de 8,7 mi de t em novembro",
                                  "https://safras.com.br/x", AGORA)]), AGORA)[0]
        self.assertIn("insumos", r["campos"]["tags"])
        self.assertGreater(r["campos"]["relevancia"], 0)
        regs = []
        for i, k in enumerate(("safras_milho", "safras_soja", "safras_trigo", "safras_algodao", "safras_clima")):
            p = Pedido(k, n.FEEDS[k], n.MIME)
            regs += n.normalizar(p, rss([(f"Mercado de soja notícia {i}", f"https://safras.com.br/{i}",
                                          AGORA - timedelta(minutes=i))]), AGORA)
        top = [r for r in n.consolidar(regs, AGORA) if r["campos"]["serie"] == "noticias.manchetes"]
        self.assertEqual(len(top), 3)  # 5 feeds da Safras = 1 veículo, no máximo 3 no Top 8


if __name__ == "__main__":
    unittest.main()
