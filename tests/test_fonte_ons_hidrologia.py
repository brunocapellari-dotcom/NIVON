"""ONS dados hidrológicos diários (reservatórios). CSV artificial montado no teste, nunca cópia de dado real."""
import json
import unittest
from contextlib import redirect_stderr
from datetime import UTC, date, datetime, timedelta
from io import StringIO
from unittest.mock import patch

from nivon.carga import executar_fonte as ex
from nivon.fontes import ons_hidrologia as ons
from nivon.fontes.base import ErroFonte, Pedido

AGORA = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
CAB = ("id_subsistema;nom_subsistema;tip_reservatorio;nom_bacia;nom_ree;id_reservatorio;nom_reservatorio;"
       "num_ordemcs;cod_usina;din_instante;val_nivelmontante;val_niveljusante;val_volumeutilcon;"
       "val_vazaoafluente;val_vazaoturbinada;val_vazaovertida;val_vazaooutrasestruturas;val_vazaodefluente;"
       "val_vazaotransferida;val_vazaonatural;val_vazaoartificial;val_vazaoincremental;"
       "val_vazaoevaporacaoliquida;val_vazaousoconsuntivo;val_vazaoincrementalbruta")
NOMES = {"AMUSSN": "USINA A", "AMUHJI": "USINA B", "AMUSMA": "USINA C", "AMUHTP": "USINA D", "TOTUCU": "USINA E"}


def linha(rid, dia, *, mont="70.1", jus="", afl="1000.5", defl="1001", nat="999.25"):
    campos = ["N", "NORTE", "FIO", "BACIA X       ", "REE", rid, NOMES.get(rid, "OUTRA"), "1", "1", dia,
              mont, jus, "", afl, "", "", "", defl, "", nat, "", "", "", "", ""]
    return ";".join(campos)


def arquivo(*linhas, todas=True, dia="2026-12-16"):
    base = [linha(r, dia) for r in ons.RESERVATORIOS] if todas else []
    return ("\n".join([CAB, *base, *linhas]) + "\n").encode()


def pedido(ano=2026, desde="2026-11-03", ate="2026-12-18"):
    return Pedido(f"res_{ano}", ons.URL.format(ano=ano), ons.ACEITAR,
                  contexto={"ano": ano, "desde": desde, "ate": ate})


class Pedidos(unittest.TestCase):
    def test_diario_um_arquivo_com_janela_recente(self):
        (p,) = ons.pedidos(AGORA, {})
        self.assertEqual(p.url, ons.URL.format(ano=2026))
        self.assertEqual(p.contexto["desde"], (AGORA.date() - timedelta(days=ons.RECENTES)).isoformat())
        self.assertNotIn("opcional", p.contexto)
        self.assertGreater(p.max_bytes, 10_000_000)

    def test_virada_do_ano_le_os_dois_arquivos_e_o_novo_e_opcional(self):
        a, b = ons.pedidos(datetime(2027, 1, 5, tzinfo=UTC), {})
        self.assertEqual((a.contexto["ano"], b.contexto["ano"]), (2026, 2027))
        self.assertTrue(b.contexto["opcional"])
        self.assertNotIn("opcional", a.contexto)

    def test_historico_um_pedido_por_ano_desde_2010(self):
        ps = ons.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2010-01-01", "NIVON_HISTORICO_ATE": "2015-12-31"})
        self.assertEqual([p.contexto["ano"] for p in ps], list(range(2010, 2016)))
        with self.assertRaises(ErroFonte):
            ons.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2009-01-01", "NIVON_HISTORICO_ATE": "2009-12-31"})

    def test_registrado_no_coletor(self):
        self.assertEqual(ex.ADAPTADORES["ons_hidrologia"], "nivon.fontes.ons_hidrologia")
        self.assertEqual(ons.HOSTS, frozenset({"ons-aws-prod-opendata.s3.amazonaws.com"}))


class Normalizar(unittest.TestCase):
    def test_natureza_unidade_e_identidade(self):
        regs = {r["identidade"]: r for r in ons.normalizar(pedido(), arquivo(), AGORA)}
        d = regs["ons.vazao_defluente|amussn|2026-12-16"]
        n = regs["ons.nivel_montante|amussn|2026-12-16"]
        self.assertEqual((d["valor"], d["natureza"], d["unidade"]), ("1001", "INFORMADO", "m3/s"))
        self.assertEqual((n["valor"], n["natureza"], n["unidade"]), ("70.1", "OBSERVADO", "m"))
        self.assertEqual(d["campos"]["rio"], "madeira")
        self.assertIn("Porto Velho", d["campos"]["papel"])
        self.assertEqual(regs["ons.vazao_natural|totucu|2026-12-16"]["valor"], "999.25")
        self.assertTrue({r["campos"]["serie"] for r in regs.values()} <= ons.SERIES)

    def test_ausencia_nunca_vira_zero(self):
        raw = arquivo(linha("AMUSSN", "2026-12-15", jus="", defl="0.0", afl=""), todas=True)
        regs = {r["identidade"] for r in ons.normalizar(pedido(), raw, AGORA)}
        self.assertNotIn("ons.nivel_jusante|amussn|2026-12-16", regs)   # vazio = ausente
        self.assertNotIn("ons.vazao_defluente|amussn|2026-12-15", regs)  # 0 antes da operação = ausente
        self.assertNotIn("ons.vazao_afluente|amussn|2026-12-15", regs)
        self.assertIn("ons.vazao_natural|amussn|2026-12-15", regs)

    def test_outras_usinas_e_dias_fora_da_janela_ficam_de_fora(self):
        raw = arquivo(linha("ZZZZZ", "2026-12-16"), linha("AMUHJI", "2026-01-02"))
        regs = ons.normalizar(pedido(), raw, AGORA)
        self.assertEqual({r["campos"]["entidade"] for r in regs}, {k.lower() for k in ons.RESERVATORIOS})
        self.assertEqual({r["referencia"] for r in regs}, {"2026-12-16"})

    def test_raw_reduzido_guarda_cabecalho_e_so_as_usinas_lidas(self):
        raw = arquivo(linha("ZZZZZ", "2026-12-16"))
        red = ons.reduzir_raw(pedido(), raw)
        self.assertTrue(red.startswith(CAB.encode()))
        self.assertNotIn(b";ZZZZZ;", red)
        self.assertEqual(red.count(b"\n"), 1 + len(ons.RESERVATORIOS))

    def test_fail_closed(self):
        casos = {
            "cabecalho": b"a;b;c\n1;2;3\n",
            "usina_sumiu": arquivo(linha("AMUSSN", "2026-12-16"), todas=False),
            "dia_repetido": arquivo(linha("AMUSSN", "2026-12-16")),
            "outro_ano": arquivo(linha("AMUSSN", "2025-12-31")),
            "futuro": arquivo(linha("AMUSSN", "2026-12-25")),
            "data_invalida": arquivo(linha("AMUSSN", "16/12/2026")),
            "negativo": arquivo(linha("AMUSSN", "2026-12-15", defl="-5")),
            "absurdo": arquivo(linha("AMUSSN", "2026-12-15", nat="900000")),
            "texto": arquivo(linha("AMUSSN", "2026-12-15", afl="abc")),
            "html": b"<html><body>erro</body></html>",
            "truncada": arquivo(";".join(linha("AMUSSN", "2026-12-15").split(";")[:10])),
            "colunas_a_mais": arquivo(linha("AMUSSN", "2026-12-15") + ";9"),
        }
        for nome, raw in casos.items():
            with self.subTest(nome), self.assertRaises(ErroFonte):
                ons.normalizar(pedido(), raw, AGORA)

    def test_arquivo_do_ano_novo_ainda_sem_as_usinas(self):
        """Nos primeiros dias de janeiro o ONS publica o arquivo com parte das usinas."""
        p = pedido(2027, "2026-11-18", "2027-01-02")
        so_outra = arquivo(linha("ZZZZZ", "2027-01-01"), todas=False)
        parcial = arquivo(linha("AMUHJI", "2027-01-01"), todas=False)
        dia2, dia7 = datetime(2027, 1, 2, 6, tzinfo=UTC), datetime(2027, 1, 7, 23, tzinfo=UTC)
        for agora in (dia2, dia7):
            self.assertEqual(ons.normalizar(p, so_outra, agora), [])
            self.assertEqual({r["campos"]["entidade"] for r in ons.normalizar(p, parcial, agora)}, {"amuhji"})
        # depois da carência, e no arquivo do ano anterior, usina ausente continua sendo falha
        for ped, raw, agora in ((p, parcial, datetime(2027, 1, 8, tzinfo=UTC)),
                                (pedido(), arquivo(linha("AMUHJI", "2026-12-31"), todas=False), dia2)):
            with self.assertRaisesRegex(ErroFonte, "usinas ausentes"):
                ons.normalizar(ped, raw, agora)
        # na carência, as outras travas continuam valendo
        for raw in (b"<html></html>", arquivo(linha("AMUHJI", "2026-12-31"), todas=False)):
            with self.assertRaises(ErroFonte):
                ons.normalizar(p, raw, dia2)

    def test_coleta_na_virada_fica_sem_falha_e_mantem_o_ano_anterior(self):
        corpos = {"res_2026": arquivo(dia="2026-12-31"),
                  "res_2027": arquivo(linha("ZZZZZ", "2027-01-01"), todas=False)}
        with patch.object(ex, "baixar", side_effect=lambda p, *a, **k: (corpos[p.chave], "text/csv")), \
                redirect_stderr(StringIO()) as log:
            c = ex.coletar(ons, agora=datetime(2027, 1, 2, 6, tzinfo=UTC), env={})
        self.assertEqual(c["falhas"], {})
        self.assertEqual({r["referencia"] for r in c["registros"]}, {"2026-12-31"})
        self.assertEqual(len(c["respostas"]), 2)
        self.assertEqual(json.loads(log.getvalue()), {"aviso": "ONS_USINAS_AUSENTES_NA_VIRADA", "ano": 2027,
                                                      "usinas": sorted(ons.RESERVATORIOS)})

    def test_historico_respeita_desde_e_ate(self):
        raw = arquivo(linha("AMUSSN", "2026-03-01"), linha("AMUSSN", "2026-06-01"))
        regs = ons.normalizar(pedido(desde="2026-02-01", ate="2026-04-30"), raw, AGORA)
        self.assertEqual({r["referencia"] for r in regs}, {"2026-03-01"})
        self.assertEqual(date.fromisoformat(min(r["referencia"] for r in regs)), date(2026, 3, 1))


if __name__ == "__main__":
    unittest.main()
