"""Notícias Agrícolas: leitura da home, desafio anti-robô falha sem contornar, seleção por relevância e
reserva RSS no boletim. Manchetes artificiais."""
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

    def test_itens_com_relevancia_por_titulo_resumo_e_editoria(self):
        regs = na.normalizar(P, home(extra=artigo(50, cat="granjeiros", resumo="Ovos estáveis")
                                     + artigo(51, cat="logistica", resumo="Fila no terminal")), AGORA)
        por_id = {r["campos"]["entidade"]: r["campos"] for r in regs}
        self.assertTrue(all(r["campos"]["serie"] == "noticias_agricolas.item" for r in regs))
        self.assertGreater(por_id["100001"]["relevancia"], 0)    # editoria soja
        self.assertGreater(por_id["100051"]["relevancia"], 0)    # editoria logística
        self.assertEqual(por_id["100050"]["relevancia"], 0)      # ovos: fora do negócio
        self.assertEqual(regs[0]["natureza"], "INFERIDO")
        self.assertEqual(regs[0]["campos"]["conteudo"], "UNTRUSTED_EXTERNAL")

def o(serie, d, ent, titulo, rel=5, cat="soja", pos=1):
    return {"serie": serie, "data_referencia": d, "valor": "0", "entidade": ent,
            "campos": {"titulo": titulo, "relevancia": rel, "categoria": cat, "posicao_home": pos}}


ITEM = "noticias_agricolas.item"


class Relevancia(unittest.TestCase):
    SEX, SEG = date(2026, 12, 4), date(2026, 12, 7)

    def titulos(self, d, obs):
        itens = boletim.montar(d, obs, fontes_ok_hoje={"noticias_agricolas"}, modo="interno")
        return [i["detalhe"]["titulo"] for i in itens if i["modulo"] == "noticias"]

    def test_relevantes_primeiro_e_sem_tema_fora(self):
        obs = [o(ITEM, self.SEX, "1", "Frango recua", rel=0, cat="granjeiros", pos=1),
               o(ITEM, self.SEX, "2", "Café recua", rel=1, cat="cafe", pos=2),
               o(ITEM, self.SEX, "3", "Soja cai em Chicago", rel=5, pos=3),
               o(ITEM, self.SEX, "4", "Frete sobe no MT", rel=6, cat="logistica", pos=4)]
        obs.append(o(ITEM, self.SEX, "5", "Café sobe com preço", rel=3, cat="cafe", pos=5))
        self.assertEqual(self.titulos(self.SEX, obs), ["Frete sobe no MT", "Soja cai em Chicago", "Café sobe com preço"])

    def test_pool_desde_dia_util_anterior_e_limite_por_editoria(self):
        qui, qua = date(2026, 12, 3), date(2026, 12, 2)
        obs = [o(ITEM, self.SEX, str(i), f"Soja hoje {i}", rel=9, pos=i) for i in range(1, 5)]
        obs += [o(ITEM, qui, "10", "Milho ontem", rel=4, cat="milho"),
                o(ITEM, qua, "11", "Milho anteontem", rel=9, cat="milho")]
        self.assertEqual(self.titulos(self.SEX, obs), ["Soja hoje 1", "Soja hoje 2", "Soja hoje 3", "Milho ontem"])

    def test_segunda_inclui_sexta_e_fim_de_semana(self):
        obs = [o(ITEM, self.SEX, "1", "Soja na sexta", rel=5),
               o(ITEM, date(2026, 12, 6), "2", "Milho no domingo", rel=5, cat="milho"),
               o(ITEM, date(2026, 12, 3), "3", "Algodão na quinta", rel=9, cat="algodao")]
        self.assertEqual(self.titulos(self.SEG, obs), ["Milho no domingo", "Soja na sexta"])

    def test_mesma_noticia_em_dois_dias_conta_uma_vez(self):
        qui = date(2026, 12, 3)
        obs = [o(ITEM, qui, "1", "Soja sobe", rel=5), o(ITEM, self.SEX, "1", "Soja sobe", rel=5),
               o(ITEM, self.SEX, "2", "Soja  SOBE", rel=5)]
        self.assertEqual(self.titulos(self.SEX, obs), ["Soja sobe"])


class Reserva(unittest.TestCase):
    SEX = date(2026, 12, 4)

    def noticias(self, obs, frescas):
        itens = boletim.montar(self.SEX, obs, fontes_ok_hoje=frescas, modo="interno")
        return [i for i in itens if i["modulo"] == "noticias"]

    def test_referencia_principal_quando_fresca(self):
        obs = [o(ITEM, self.SEX, str(i), f"NA {i}", rel=5, pos=i) for i in (2, 1)]
        obs += [o("noticias.manchetes", self.SEX, "1", "RSS 1")]
        ns = self.noticias(obs, {"noticias_agricolas", "noticias"})
        self.assertEqual([n["detalhe"]["titulo"] for n in ns], ["NA 1", "NA 2"])  # empate: ordem da página
        self.assertFalse(any(n["reserva"] for n in ns))

    def test_rss_vira_reserva_identificada_quando_na_falha(self):
        ontem = date(2026, 12, 3)
        obs = [o(ITEM, ontem, "1", "NA velha")]
        obs += [o("noticias.manchetes", self.SEX, str(i), f"RSS {i}") for i in (1, 2)]
        ns = self.noticias(obs, {"noticias"})
        self.assertEqual([n["detalhe"]["titulo"] for n in ns], ["RSS 1", "RSS 2"])
        self.assertTrue(all(n["reserva"] and n["etiqueta"].startswith("Reserva:") for n in ns))
        self.assertEqual(ns[0]["fonte"], "noticias")


if __name__ == "__main__":
    unittest.main()
