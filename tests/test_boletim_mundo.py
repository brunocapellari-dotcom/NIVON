"""Boletim Mundo e Agro: recusa preço, excesso e item sem fonte; lista de candidatas (dados inventados)."""
import copy
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import patch

from nivon.fontes.base import ErroFonte
from nivon.terminal import boletim_mundo as b

EXEMPLO = Path(__file__).parent / "fixtures" / "boletim_mundo_exemplo.json"
AGORA = datetime(2030, 1, 2, 9, tzinfo=timezone.utc)


class Edicao(unittest.TestCase):
    def setUp(self):
        self.e = json.loads(EXEMPLO.read_text(encoding="utf-8"))

    def recusa(self, trecho):
        with self.assertRaisesRegex(ValueError, trecho):
            b.gerar(self.e)

    def test_exemplo_gera_pagina(self):
        html = b.gerar(self.e)
        self.assertIn("02/01/2030", html)
        self.assertIn("https://example.com/noticia", html)

    def test_recusa_preco(self):
        for t in ("Adubo a US$ 10", "Diesel a R$ 7", "Subiu por barril", "Frete em 90/t", "A cotação subiu", "Vale 5 dólares", "Custa 2 milhões de reais"):
            with self.subTest(t):
                self.e["itens"][0]["fato"] = t
                self.recusa("tem preço")

    def test_volume_e_percentual_nao_sao_preco(self):
        self.e["itens"][0]["fato"] = "Compra de 700 mil toneladas; embarques caíram 64% entre julho/outubro. São dados reais."
        self.assertEqual(b.validar(self.e), [])

    def test_limites_e_campos(self):
        base = copy.deepcopy(self.e)
        for campo, valor, trecho in (("fato", "a" * 111, "longo"), ("agro", " ", "vazio"), ("fontes", [], "fonte"),
                                     ("fontes", [{"nome": "X", "link": "http://example.com"}], "fonte")):
            with self.subTest(campo=campo, trecho=trecho):
                self.e = copy.deepcopy(base)
                self.e["itens"][0][campo] = valor
                self.recusa(trecho)
        for itens in ([], base["itens"] * 7):
            self.e = {**base, "itens": itens}
            self.recusa("de 1 a 6")
        self.e = {**base, "data": "02/01/2030"}
        self.recusa("data")

    def test_escapa_html(self):
        self.e["itens"][0]["fato"] = "<script>x</script>"
        self.assertNotIn("<script>", b.gerar(self.e))

    def test_comando_recusado_nao_grava(self):
        with tempfile.TemporaryDirectory() as d:
            entrada, saida = Path(d, "e.json"), Path(d, "s.html")
            self.assertEqual(b.main(["gerar", str(EXEMPLO), str(saida)]), 0)
            saida.unlink()
            entrada.write_text(json.dumps({**self.e, "destaque": "US$ 1"}), encoding="utf-8")
            self.assertEqual(b.main(["gerar", str(entrada), str(saida)]), 1)
            self.assertFalse(saida.exists())


class Candidatas(unittest.TestCase):
    def test_janela_repetida_e_falha_parcial(self):
        itens = [("Porto fictício para", 1), ("PORTO FICTÍCIO PARA", 2), ("Notícia velha", 90), ("Navio inventado", 0.5)]
        corpo = "".join(f"<item><title>{t}</title><link>https://example.com/{i}</link>"
                        f"<pubDate>{format_datetime(AGORA - timedelta(hours=h))}</pubDate></item>" for i, (t, h) in enumerate(itens))
        raw = f"<rss><channel>{corpo}</channel></rss>".encode()

        def baixar(pedido, hosts, **_):
            if pedido.chave == "rotas":
                raise ErroFonte("HTTP 503")
            return raw, "text/xml"

        with patch.object(b, "baixar", baixar):
            lista, falhas = b.noticias(AGORA)
        self.assertEqual([x["titulo"] for x in lista], ["Navio inventado", "Porto fictício para"])
        self.assertEqual(falhas, ["rotas: HTTP 503"])

    def test_tudo_fora_do_ar_falha(self):
        with patch.object(b, "baixar", side_effect=ErroFonte("HTTP 503")), self.assertRaises(ErroFonte):
            b.noticias(AGORA)


if __name__ == "__main__":
    unittest.main()
