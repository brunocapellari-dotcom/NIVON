"""Notícias Agrícolas: destaques da home, desafio anti-robô falha sem contornar, reserva RSS no boletim."""
import unittest
from datetime import date, datetime, timezone

from nivon.fontes import noticias_agricolas as na
from nivon.fontes.base import ErroFonte, Pedido
from nivon.terminal import boletim

AGORA = datetime(2026, 12, 4, 11, 0, tzinfo=timezone.utc)
P = Pedido("home", na.BASE + "/", ("text/html",))


def artigo(i, cat="soja", resumo="Resumo artificial da notícia de teste"):
    href = f"/noticias/{cat}/{100000 + i}-manchete-teste-{i}.html"
    return (f'<a href="{href}"><figure><img alt="x"></figure></a>'
            f'<a class="t" href="{href}"><h2>Manchete artificial número {i} sobe forte</h2><p>{resumo}</p></a>')


def home(n=9, extra=""):
    return ("<html><body><a href='/noticias/soja/'>Soja</a>"
            + "".join(artigo(i) for i in range(1, n + 1)) + extra + "</body></html>").encode()


class Leitura(unittest.TestCase):
    def test_ordem_da_home_resumo_e_sem_repeticao(self):
        itens = na.ler_home(home(extra=artigo(99, cat="informe-publicitario")))
        self.assertEqual([i["id"] for i in itens][:2], ["100001", "100002"])
        self.assertEqual(len(itens), 9)  # foto+texto do mesmo artigo viram 1; publicidade fora
        self.assertEqual(itens[0]["resumo"], "Resumo artificial da notícia de teste")
        self.assertTrue(itens[0]["link"].startswith("https://www.noticiasagricolas.com.br/noticias/soja/"))

    def test_desafio_cloudflare_falha_sem_contornar(self):
        with self.assertRaises(ErroFonte):
            na.normalizar(P, b"<html><title>Just a moment...</title></html>", AGORA)

    def test_layout_mudou_falha(self):
        with self.assertRaises(ErroFonte):
            na.ler_home(home(n=3))

    def test_top8_com_entidade_por_posicao(self):
        regs = na.consolidar(na.normalizar(P, home(), AGORA), AGORA)
        top = [r for r in regs if r["campos"]["serie"] == "noticias_agricolas.manchetes"]
        self.assertEqual([r["campos"]["entidade"] for r in top], [str(i) for i in range(1, 9)])
        self.assertEqual(top[0]["natureza"], "INFERIDO")
        self.assertEqual(top[0]["campos"]["conteudo"], "UNTRUSTED_EXTERNAL")


def o(serie, d, ent, titulo):
    return {"serie": serie, "data_referencia": d, "valor": "0", "entidade": ent, "campos": {"titulo": titulo}}


class Reserva(unittest.TestCase):
    SEX = date(2026, 12, 4)

    def noticias(self, obs, frescas):
        itens = boletim.montar(self.SEX, obs, fontes_ok_hoje=frescas, modo="interno")
        return [i for i in itens if i["modulo"] == "noticias"]

    def test_referencia_principal_quando_fresca(self):
        obs = [o("noticias_agricolas.manchetes", self.SEX, str(i), f"NA {i}") for i in (2, 1)]
        obs += [o("noticias.manchetes", self.SEX, "1", "RSS 1")]
        ns = self.noticias(obs, {"noticias_agricolas", "noticias"})
        self.assertEqual([n["detalhe"]["titulo"] for n in ns], ["NA 1", "NA 2"])  # ordem pela posição
        self.assertFalse(any(n["reserva"] for n in ns))

    def test_rss_vira_reserva_identificada_quando_na_falha(self):
        ontem = date(2026, 12, 3)
        obs = [o("noticias_agricolas.manchetes", ontem, "1", "NA velha")]
        obs += [o("noticias.manchetes", self.SEX, str(i), f"RSS {i}") for i in (1, 2)]
        ns = self.noticias(obs, {"noticias"})
        self.assertEqual([n["detalhe"]["titulo"] for n in ns], ["RSS 1", "RSS 2"])
        self.assertTrue(all(n["reserva"] and n["etiqueta"].startswith("Reserva:") for n in ns))
        self.assertEqual(ns[0]["fonte"], "noticias")


if __name__ == "__main__":
    unittest.main()
