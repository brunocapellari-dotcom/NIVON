"""Conab Portal de Informações (TXT abertos). Linhas artificiais no layout publicado; nunca dado real."""
import unittest
from datetime import datetime, timezone

from nivon.carga import executar_fonte as ex
from nivon.fontes import conab_dados as c
from nivon.fontes.base import ErroFonte, Pedido

AGORA = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)  # quarta-feira


def txt(tipo, *linhas):
    cab = ";".join(c.ARQUIVOS[tipo][1])
    return ("\n".join([cab, *linhas]) + "\n").encode("cp1252")


def ler(tipo, raw):
    regs = c.normalizar(Pedido(tipo, c.BASE + c.ARQUIVOS[tipo][0], c.TXT, contexto={"tipo": tipo}), raw, AGORA)
    return {r["identidade"]: r for r in regs}


class ConabDados(unittest.TestCase):
    def test_pedidos_sao_os_seis_arquivos(self):
        ps = c.pedidos(AGORA, {})
        self.assertEqual(len(ps), 6)
        self.assertTrue(all(p.url.startswith("https://portaldeinformacoes.conab.gov.br/") for p in ps))

    def test_frete_por_rota_e_mes(self):
        r = ler("frete", txt("frete",
                             "PESQUISA      ;SORRISO-MT    ;5107925 ;MT ;SANTOS-SP ;3548500 ;SP ;2026;9;2000;400,0;0,2",
                             "CONTRATO      ;SORRISO-MT    ;5107925 ;MT ;SANTOS-SP ;3548500 ;SP ;2026;9;2000;380,5;0,19"))
        x = r["conab.frete|5107925|3548500|pesquisa|2026-09-01"]
        self.assertEqual((x["valor"], x["unidade"]), ("400.0", "R$/t"))
        self.assertEqual(x["campos"]["origem"], "SORRISO-MT")
        self.assertIn("conab.frete|5107925|3548500|contrato|2026-09-01", r)

    def test_preco_semanal_filtra_graos_e_nivel_e_descarta_conflito(self):
        base = "{p};EM GRÃOS;1;MT;CENTRO-OESTE;2026;11;{s};1;{n};{v}"
        r = ler("preco_semanal", txt("preco_semanal",
                                     base.format(p="SOJA", s="23-11-2026 - 27-11-2026", n="PREÇO RECEBIDO P/ PR", v="2,30"),
                                     base.format(p="SOJA", s="23-11-2026 - 27-11-2026", n="VAREJO", v="9,00"),
                                     base.format(p="BANANA", s="23-11-2026 - 27-11-2026", n="ATACADO", v="3,00"),
                                     base.format(p="MILHO", s="23-11-2026 - 27-11-2026", n="ATACADO", v="1,14"),
                                     base.format(p="MILHO", s="23-11-2026 - 27-11-2026", n="ATACADO", v="0,90"),
                                     base.format(p="SOJA", s="16-11-2026 - 20-11-2026", n="PREÇO RECEBIDO P/ PR", v="2,28"),
                                     base.format(p="SOJA", s="16-11-2026 - 20-11-2026", n="PREÇO RECEBIDO P/ PR", v="2,28")))
        self.assertEqual(r["conab.preco_semanal|soja|em_graos|mt|recebido_produtor|2026-11-23"]["valor"], "2.30")
        self.assertIn("conab.preco_semanal|soja|em_graos|mt|recebido_produtor|2026-11-16", r)  # repetida igual
        self.assertFalse(any("milho" in k for k in r))  # dois preços na mesma semana: nenhum escolhido
        self.assertEqual(len(r), 2)

    def test_conflitos_demais_abortam(self):
        linhas = [f"SOJA;EM GRÃOS;1;{uf};X;2026;11;23-11-2026 - 27-11-2026;1;ATACADO;{v}"
                  for uf in ("MT", "PR", "GO", "MS", "BA", "RS", "SP", "MG", "TO", "PI", "MA") for v in ("1", "2")]
        with self.assertRaises(ErroFonte):
            ler("preco_semanal", txt("preco_semanal", *linhas))

    def test_oferta_demanda_vintage_na_segunda_da_semana(self):
        r = ler("oferta_demanda", txt("oferta_demanda", "SOJA ;1;2026/27 ;100,0;180000,5;500;60000;110000;10600,5"))
        x = r["conab.oferta_demanda|soja|2026/27|producao|2026-12-07"]
        self.assertEqual((x["valor"], x["natureza"]), ("180000.5", "ESTIMADO"))
        self.assertEqual(len(r), 6)

    def test_insumo_so_mt_com_id_e_unidade_na_chave(self):
        r = ler("insumo", txt("insumo",
                              "GLIFOSATO;A;10;SORRISO-MT;5107925;MT;CO;2026;9;PREÇO PAGO PELO PRODUTOR;56.93;kg;56,93",
                              "GLIFOSATO;B;11;SORRISO-MT;5107925;MT;CO;2026;9;PREÇO PAGO PELO PRODUTOR;56.92;l;56,92",
                              "UREIA;X;12;CASCAVEL-PR;4104808;PR;S;2026;9;PREÇO PAGO PELO PRODUTOR;3000;t;3,00"))
        self.assertEqual(len(r), 2)
        self.assertEqual(r["conab.preco_insumo_mt|glifosato|10|kg|5107925|preco_pago_pelo_produtor|2026-09-01"]
                         ["unidade"], "R$/kg")

    def test_levantamento_e_serie_sem_produtividade_arredondada(self):
        r = ler("levantamento", txt("levantamento",
                                    "2025/26 ;UNICA ;MT;SOJA ;4744; 012;12º LEV ;13006.2;51621.6;4",
                                    "2025/26 ;2ª SAFRA ;MT;MILHO ;4742; 012;12º LEV ;7000;45000;6",
                                    "2025/26 ;UNICA ;MT;GIRASSOL ;1; 012;12º LEV ;1;1;1"))
        self.assertEqual(r["conab.levantamento_uf|soja|unica|mt|2025/26|12|producao|2025-01-01"]["valor"], "51621.6")
        self.assertIn("conab.levantamento_uf|milho|2a|mt|2025/26|12|area|2025-01-01", r)
        self.assertEqual(len(r), 4)  # girassol fora; produtividade nunca
        s = ler("serie_historica", txt("serie_historica", "1976/77 ;UNICA ;MT;SOJA ;4744;10,5;20;2",
                                       "2010/11 ;UNICA ;MT;SOJA ;4744;6399,0;20412,0;3"))
        self.assertEqual(s["conab.serie_historica_uf|soja|unica|mt|2010/11|area|2010-01-01"]["valor"], "6399.0")
        self.assertEqual(len(s), 2)  # 1976/77 fica só no RAW (corte em 2010, decisão de 07/12)

    def test_arquivo_so_com_anos_antes_de_2010_falha(self):
        with self.assertRaises(ErroFonte):
            ler("serie_historica", txt("serie_historica", "1976/77 ;UNICA ;MT;SOJA ;4744;10,5;20;2"))

    def test_colunas_mudadas_semana_futura_e_faixa(self):
        with self.assertRaises(ErroFonte):
            c.normalizar(Pedido("frete", "x", (), contexto={"tipo": "frete"}), b"a;b\n1;2\n", AGORA)
        with self.assertRaises(ErroFonte):
            ler("preco_semanal", txt("preco_semanal",
                                     "SOJA;EM GRÃOS;1;MT;X;2027;1;04-01-2027 - 08-01-2027;1;ATACADO;2,0"))
        with self.assertRaises(ErroFonte):
            ler("frete", txt("frete", "PESQUISA;A;1;MT;B;2;SP;2026;9;10;9999,0;1"))


class LoteRegistros(unittest.TestCase):
    def test_divide_tambem_pelo_numero_de_registros(self):
        n = ex.LIMITE_LOTE_REGISTROS
        blocos = [({"chave": f"r{i}", "url": f"https://h/{i}", "base64": "A"}, [{}] * (n // 2 + 1)) for i in range(3)]
        out = ex.lotes({"respostas": [b[0] for b in blocos], "registros": [r for b in blocos for r in b[1]],
                        "blocos": blocos})
        self.assertEqual(len(out), 3)
        self.assertTrue(all(len(lt["registros"]) <= n for lt in out))


if __name__ == "__main__":
    unittest.main()
