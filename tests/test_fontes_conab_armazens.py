"""Conab cadastro de armazéns: recorte de UFs, privacidade, coordenadas e fail-closed (fixture sintético)."""
import io
import unittest
from contextlib import redirect_stderr
from datetime import datetime, timezone

from nivon.fontes import conab_armazens as c
from nivon.fontes.base import ErroFonte

AGORA = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
CAB = ";".join(c.COLUNAS)


def linha(ident="56.0000.0001-1", uf="MT", lat="-12,5", lon="-55.7", cap="10000,0", pessoa="PESSOA JURÍDICA",
          nome="ARMAZEM TESTE LTDA", mun="SORRISO-MT", cod="5107925", exped="100", recep="120"):
    return ";".join([ident, "GRANEL SÓLIDO", "BATERIA DE SILOS", "PRIVADA", pessoa, mun, cod, uf, cap, exped,
                     recep, lat, lon, nome, "RUA FICTICIA 1", "contato@exemplo.invalid"])


# cabeçalho publicado pela Conab a partir de 12/2026 (mesmas 16 colunas, na mesma ordem, nomes novos)
CAB_2026_12 = ["identificacao_armazem", "EspecieArmazem", "Tipo Armazem", "Tipo Entidade", "Tipo Pessoa",
               "Municipio", "CodigoIBGE", "UF", "Qtd Capacidade Estatica (T)", "Qtd Capacidade Expeicao(t/h)",
               "Qtd Capacidade Recepcao(t/h)", "Latitude", "Longitude", "Nome Armazem", "Endereco", "Email"]


def arquivo(linhas, n_mt=1000, enc="latin-1", cab=CAB):
    base = [linha(ident=f"56.0000.{i:04d}-0") for i in range(n_mt)]
    return ("\r\n".join([cab, *base, *linhas]) + "\r\n").encode(enc)


def norm(raw):
    return c.normalizar(c.pedidos(AGORA)[0], raw, AGORA)


class Armazens(unittest.TestCase):
    def test_recorte_privacidade_e_coordenadas(self):
        extra = [linha(ident="56.Z999.0001-0", pessoa="PESSOA FÍSICA", nome="PESSOA FÍSICA"),
                 linha(ident="52.0000.0001-1", uf="GO", lat="-17.8", lon="-50.9", mun="RIO VERDE-GO", cod="5218805"),
                 linha(ident="43.0000.0001-1", uf="RS", lat="-29.8", lon="-53.3", mun="X-RS", cod="4300000")]
        regs = {r["campos"]["entidade"]: r for r in norm(arquivo(extra))}
        self.assertNotIn("43.0000.0001-1", regs)                          # RS fora do recorte
        self.assertIn("52.0000.0001-1", regs)                              # UF vizinha entra
        pf = regs["56.Z999.0001-0"]
        self.assertEqual(pf["campos"]["nome"], "Armazém de produtor (pessoa física)")
        self.assertEqual((pf["valor"], pf["natureza"], pf["unidade"]), ("10000.0", "INFORMADO", "t"))
        self.assertEqual((pf["campos"]["latitude"], pf["campos"]["longitude"]), ("-12.5", "-55.7"))
        self.assertEqual(pf["campos"]["municipio"], "SORRISO")
        self.assertEqual(pf["referencia"], "2026-12-01")
        texto = repr(list(regs.values()))
        self.assertNotIn("FICTICIA", texto)                                # endereço descartado
        self.assertNotIn("exemplo.invalid", texto)                         # e-mail descartado
        self.assertNotIn("data_coleta", pf["campos"])                      # mesma coleta no mês = mesmo registro
        self.assertEqual(pf["campos"]["pessoa"], "pessoa física")

    def test_nome_sem_cpf_cnpj_e_texto_limpo(self):
        extra = [linha(ident="56.0000.9001-0", nome="FULANO DE TAL 12345678900"),
                 linha(ident="56.0000.9002-0", nome="EMPRESA X 12.345.678/0001-90"),
                 linha(ident="56.0000.9003-0", nome="SITIO\u200b BOA <b>VISTA</b>\x07", pessoa="PESSOA JURIDICA"),
                 linha(ident="56.0000.9004-0", pessoa="Pessoa Fisica", nome="NOME VAZADO")]
        regs = {r["campos"]["entidade"]: r["campos"] for r in norm(arquivo(extra, enc="utf-8"))}
        self.assertEqual(regs["56.0000.9001-0"]["nome"], "FULANO DE TAL")
        self.assertEqual(regs["56.0000.9002-0"]["nome"], "EMPRESA X")
        self.assertEqual(regs["56.0000.9003-0"]["nome"], "SITIO BOA <b>VISTA</b>")  # escape fica para quem exibe
        self.assertEqual(regs["56.0000.9004-0"]["nome"], "Armazém de produtor (pessoa física)")
        self.assertEqual(regs["56.0000.9001-0"]["capacidade_recepcao_t"], "120")

    def test_layout_2026_12_mesmos_campos(self):
        """Conab renomeou as colunas em 12/2026; o leitor mapeia pela posição conferida e mantém a semântica."""
        extra = [linha(ident="56.Z999.0001-0", pessoa="PESSOA FÍSICA", nome="FULANO DE TAL"),
                 linha(ident="56.0000.9001-0", nome="EMPRESA X 12.345.678/0001-90")]
        novo = {r["campos"]["entidade"]: r for r in norm(arquivo(extra, cab=";".join(CAB_2026_12)))}
        velho = {r["campos"]["entidade"]: r for r in norm(arquivo(extra))}
        self.assertEqual(novo, velho)                                      # mesmo registro nos dois layouts
        pf, pj = novo["56.Z999.0001-0"], novo["56.0000.9001-0"]
        self.assertEqual(pf["campos"]["nome"], "Armazém de produtor (pessoa física)")  # nome de PF não entra
        self.assertEqual(pj["campos"]["nome"], "EMPRESA X")
        self.assertEqual((pj["valor"], pj["campos"]["capacidade_recepcao_t"], pj["campos"]["capacidade_expedicao_t"]),
                         ("10000.0", "120", "100"))
        self.assertEqual((pj["campos"]["cod_ibge"], pj["campos"]["latitude"]), ("5107925", "-12.5"))
        texto = repr(list(novo.values()))
        self.assertNotIn("FULANO", texto)
        self.assertNotIn("FICTICIA", texto)
        self.assertNotIn("exemplo.invalid", texto)

    def test_coordenada_errada_fica_ausente_com_diagnostico(self):
        err = io.StringIO()
        with redirect_stderr(err):
            regs = {r["campos"]["entidade"]: r for r in
                    norm(arquivo([linha(ident="50.0000.0001-1", uf="MS", lat="-13.1", lon="-57.7", cod="5006408")]))}
        self.assertIsNone(regs["50.0000.0001-1"]["campos"]["latitude"])
        self.assertIn("50.0000.0001-1", err.getvalue())

    def test_fail_closed(self):
        ruins = [[linha(ident="56.0000.0000-0")],                             # repetida com a base
                 [linha(ident="xx")],                                         # identificação inválida
                 [linha(ident="56.0000.9999-9", cap="-1")],                   # capacidade negativa
                 [linha(ident="56.0000.9999-9", cap="9000000")],              # acima da faixa
                 [linha(ident="56.0000.9999-9", cod="51")],                   # código IBGE inválido
                 [linha(ident="56.0000.9999-9", pessoa="ESTRANGEIRO")],       # tipo de pessoa desconhecido
                 [linha(ident="56.0000.9999-9") + ";a mais"]]                 # campo a mais
        for extra in ruins:
            with self.assertRaises(ErroFonte, msg=extra[0][:40]):
                norm(arquivo(extra))
        with self.assertRaises(ErroFonte):
            norm(arquivo([], n_mt=10))                                        # truncado
        with self.assertRaises(ErroFonte):
            norm(b"outra;coluna\r\n1;2\r\n")                                  # colunas mudaram
        with self.assertRaises(ErroFonte):                                    # layout novo com coluna a menos
            norm(arquivo([], cab=";".join(CAB_2026_12[:-1])))
        for ruim in ({"recep": "-1"}, {"exped": "9000000"}, {"recep": "abc"}, {"exped": "NaN"}):
            with self.assertRaises(ErroFonte, msg=str(ruim)):                 # presente: validado na faixa
                norm(arquivo([linha(ident="56.0000.9999-9", **ruim)]))
        with redirect_stderr(io.StringIO()), self.assertRaises(ErroFonte):    # mais de 1% sem coordenada
            norm(arquivo([linha(ident=f"56.9999.{i:04d}-0", lat="0", lon="0") for i in range(20)]))


    def test_recepcao_expedicao_em_branco_sao_ausentes_nao_zero(self):
        """ED-10: em branco vira null nos campos (ausência não é zero); presente segue como antes."""
        extra = [linha(ident="56.0000.9101-0", recep=""), linha(ident="56.0000.9102-0", exped="  "),
                 linha(ident="56.0000.9103-0", recep="", exped=""), linha(ident="56.0000.9104-0", recep="0")]
        regs = {r["campos"]["entidade"]: r for r in norm(arquivo(extra))}
        a, b, ambos, zero = (regs[f"56.0000.910{i}-0"]["campos"] for i in range(1, 5))
        self.assertIsNone(a["capacidade_recepcao_t"])
        self.assertEqual(a["capacidade_expedicao_t"], "100")
        self.assertIsNone(b["capacidade_expedicao_t"])
        self.assertEqual(b["capacidade_recepcao_t"], "120")
        self.assertEqual((ambos["capacidade_recepcao_t"], ambos["capacidade_expedicao_t"]), (None, None))
        self.assertEqual(zero["capacidade_recepcao_t"], "0")              # zero declarado continua zero
        self.assertEqual(regs["56.0000.9101-0"]["valor"], "10000.0")       # capacidade estática intacta
        self.assertEqual(regs["56.0000.9101-0"]["identidade"].split("|")[0], "conab.armazem_capacidade_t")


if __name__ == "__main__":
    unittest.main()


class Canonico(unittest.TestCase):
    def test_mesma_capacidade_escrita_diferente_tem_a_mesma_forma_em_campos(self):
        from decimal import Decimal
        from nivon.fontes import conab_armazens as c
        self.assertEqual(str(c._canon(c._dec("500", "x", "i"))), str(c._canon(c._dec("500,0", "x", "i"))))
        self.assertEqual(str(c._canon(c._dec("12,50", "x", "i"))), "12.5")
        self.assertNotEqual(c._canon(Decimal("10000")), c._canon(Decimal("12000")))   # revisão real muda campos
        self.assertIsNone(c._canon(None))
        self.assertIsNone(c._dec_opcional("", "x", "i"))
        self.assertIsNone(c._dec_opcional(" ", "x", "i"))
        self.assertEqual(str(c._canon(c._dec_opcional("120,0", "x", "i"))), "120")
