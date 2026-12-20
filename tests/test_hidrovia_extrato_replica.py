"""Extrato das rotas a partir da réplica secundária da ANTAQ. Linhas INVENTADAS no teste, sem rede."""
import csv
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from nivon.experimental import hidrovia_extrato_replica as ex
from nivon.hidrovia import relatorio, relatorio_curto

try:
    import pyarrow as pa
    import pyarrow.parquet as pq
except ImportError:  # pyarrow é dependência só do utilitário, não da suíte
    pa = pq = None

DATAS = {"Data Chegada": "01/03/2025 10:00:00", "Data Atracação": "01/03/2025 12:00:00",
         "Data Início Operação": "01/03/2025 13:00:00", "Data Término Operação": "01/03/2025 20:00:00",
         "Data Desatracação": "01/03/2025 22:00:00"}


def atr(ida, tup, mun, nav="Interior", cap="123", **datas):
    return {"IDAtracacao": ida, "CDTUP": tup, "Município": mun, "Tipo de Navegação da Atracação": nav,
            "Nº da Capitania": cap, **DATAS, **datas}


def car(ida, org, dst, sentido, merc="1005", nav="Interior", peso="2000.5"):
    return {"IDAtracacao": ida, "Origem": org, "Destino": dst, "CDMercadoria": merc, "Tipo Navegação": nav,
            "Sentido": sentido, "VLPesoCargaBruta": peso}


class TestFuncoes(unittest.TestCase):
    def test_normalizar_conserta_latin1_e_acento(self):
        self.assertEqual(ex.normalizar("Santarém"), "SANTAREM")
        self.assertEqual(ex.normalizar("SantarÃ©m"), "SANTAREM")
        self.assertEqual(ex.normalizar("  porto   velho "), "PORTO VELHO")

    def test_mapear_colunas_por_nome_normalizado(self):
        nomes = ["IDATRACACAO", "cdtup", "Municipio", "Tipo de Navegacao da Atracacao", "N da Capitania",
                 *DATAS.keys()]
        a, b = ex.mapear_colunas(nomes, "Atracacao")
        self.assertEqual((a["Município"], b), ("Municipio", {}))
        a, b = ex.mapear_colunas(nomes[:5], "Atracacao", list(DATAS.keys()))
        self.assertEqual(sorted(b), sorted(DATAS))
        with self.assertRaises(ex.ErroExtrato):
            ex.mapear_colunas(nomes[:4], "Atracacao")

    def test_arquivos_do_ano(self):
        todos = ["silver/Atracacao/ano=2024/data.parquet", "silver/TemposAtracacao/ano=2024/data.parquet",
                 "silver/Carga/ano=2024/a.parquet", "silver/Carga/ano=2024/b.parquet",
                 "silver/Carga_Hidrovia/ano=2024/data.parquet"]
        r = ex.arquivos_do_ano(todos, 2024)
        self.assertEqual(r["Carga"], ["silver/Carga/ano=2024/a.parquet", "silver/Carga/ano=2024/b.parquet"])
        with self.assertRaises(ex.ErroExtrato):
            ex.arquivos_do_ano(todos, 2023)

    def test_municipios_e_conflito(self):
        m = ex.municipios([atr(1, "BRPA900", "Itaituba"), atr(2, "BRSP001", "Santos")])
        self.assertEqual(m, {"BRPA900": "ITAITUBA", "BRITB": "ITAITUBA"})
        with self.assertRaises(ex.ErroExtrato):
            ex.municipios([atr(1, "BRPA900", "Itaituba"), atr(2, "BRPA900", "Santarém")])

    def test_filtrar(self):
        a = [atr(1, "BRPA900", "Itaituba"), atr(2, "BRPA901", "Barcarena"), atr(3, "BRPA902", "Barcarena", nav="Longo Curso")]
        m = ex.municipios(a)
        cargas = [car(1, "BRPA900", "BRPA901", "Embarcados"),                 # fica
                  car(2, "BRPA900", "BRPA901", "Desembarcados", merc="10059010"),  # NCM -> SH4, fica
                  car(1, "BRPA900", "BRPA901", "Embarcados", merc="2601"),    # minério
                  car(2, "BRPA900", "BRPA901", "Embarcados"),                 # lado trocado
                  car(3, "BRPA900", "BRPA902", "Desembarcados"),              # atracação de longo curso
                  car(1, "BRPA900", "BRSP001", "Embarcados")]                 # fora das rotas
        linhas, cont = ex.filtrar(a, cargas, m)
        self.assertEqual((cont["linhas"], cont["lado_trocado"], cont["sem_atracacao"], cont["fora"]), (2, 1, 1, 2))
        self.assertEqual(linhas[1]["CDMercadoria"], "1005")
        self.assertEqual(set(linhas[0]), set(ex.SAIDA))


class TestCobertura(unittest.TestCase):
    def test_cobertura_do_ano_vai_da_primeira_a_ultima_data(self):
        linhas = [{"Data Chegada": "05/01/2026 10:00:00", "Data Desatracação": "06/01/2026 02:00:00"},
                  {"Data Chegada": "28/11/2026 08:00:00", "Data Desatracação": ""},
                  {"Data Chegada": "lixo", "Data Desatracação": "30/11/2026 23:00:00"}]
        self.assertEqual(ex.cobertura(linhas), {"primeira_data": "2026-01-05", "ultima_data": "2026-11-30"})
        self.assertEqual(ex.cobertura([]), {"primeira_data": None, "ultima_data": None})

    def test_cobertura_aceita_timestamp_do_parquet(self):
        linhas = [{"Data Chegada": ex._texto(datetime(2026, 2, 3, 10)),
                   "Data Desatracação": ex._texto(datetime(2026, 11, 29, 23, 30))}]
        self.assertEqual(ex.cobertura(linhas), {"primeira_data": "2026-02-03", "ultima_data": "2026-11-29"})

    def test_resumo_curto_mostra_ate_que_dia_vai_o_ano_mais_recente(self):
        man = {"revisao": "abc", "anos": {"2025": {"situacao": "OK", "ultima_data": "2025-12-31",
                                                    "primeira_data": "2025-01-01"},
                                           "2026": {"situacao": "OK", "ultima_data": "2026-11-30",
                                                    "primeira_data": "2026-01-02"}}}
        txt = "\n".join(relatorio_curto.linhas({}, man))
        self.assertIn("ano mais recente: 2026, de 2026-01-02 até 2026-11-30", txt)


class TestValidados(unittest.TestCase):
    def test_so_anos_ok_do_manifesto_atual_entram(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for ano in (2019, 2020, 2021):  # 2019 sobrou de rodada anterior, fora do manifesto atual
                (d / f"eventos_{ano}.csv").write_text("x\n", encoding="utf-8")
            (d / "manifesto.json").write_text(json.dumps({"anos": {
                "2020": {"situacao": "OK"}, "2021": {"situacao": "FALHOU"}}}), encoding="utf-8")
            self.assertEqual(ex.eventos_validados(d), [d / "eventos_2020.csv"])
            (d / "eventos_2020.csv").unlink()
            with self.assertRaises(ex.ErroExtrato):
                ex.eventos_validados(d)


class TestRodadaAnteriorInvalidada(unittest.TestCase):
    def test_falha_ao_listar_a_fonte_nao_deixa_extrato_antigo_como_validado(self):
        import sys
        import types

        class HfApiQueFalha:
            def list_repo_files(self, *a, **kw):
                raise OSError("sem rede")
        falso = types.ModuleType("huggingface_hub")
        falso.HfApi, falso.hf_hub_download = HfApiQueFalha, None
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "eventos_2020.csv").write_text("x\n", encoding="utf-8")  # rodada anterior, que deu certo
            (d / "manifesto.json").write_text(json.dumps({"anos": {"2020": {"situacao": "OK"}}}), encoding="utf-8")
            antes = sys.modules.get("huggingface_hub")
            sys.modules["huggingface_hub"] = falso
            try:
                with self.assertRaises(OSError):
                    ex.extrair(range(2025, 2026), d)
            finally:
                if antes is None:
                    sys.modules.pop("huggingface_hub", None)
                else:
                    sys.modules["huggingface_hub"] = antes
            self.assertFalse((d / "eventos_2020.csv").exists())
            with self.assertRaises(ex.ErroExtrato):
                ex.eventos_validados(d)
            self.assertEqual(ex.main(["--anos", "2025", "--saida", str(d), "--listar-validados"]), 1)


@unittest.skipIf(pq is None, "pyarrow não instalado")
class TestParquet(unittest.TestCase):
    def _gravar(self, pasta, nome, linhas):
        p = Path(pasta) / nome
        pq.write_table(pa.Table.from_pylist(linhas), p)
        return [p]

    def test_datas_no_tempos_atracacao_e_relatorio_ponta_a_ponta(self):
        with tempfile.TemporaryDirectory() as d:
            a_sem_datas = []
            tempos = []
            cargas = []
            for i in range(6):
                ida_e, ida_d = 100 + 2 * i, 101 + 2 * i
                for ida, tup, mun in ((ida_e, "BRPA900", "Itaituba"), (ida_d, "BRPA901", "Barcarena")):
                    linha = atr(ida, tup, mun, cap=str(5000 + i))
                    a_sem_datas.append({k: v for k, v in linha.items() if k not in DATAS})
                    dia = 1 + i if ida == ida_e else 8 + i
                    tempos.append({"IDAtracacao": ida, **{k: v.replace("01/03", f"{dia:02d}/03") for k, v in DATAS.items()}})
                cargas += [car(ida_e, "BRPA900", "BRPA901", "Embarcados"),
                           car(ida_d, "BRPA900", "BRPA901", "Desembarcados")]
            cargas += [car(100, "BRPA900", "BRPA901", "Embarcados", nav="Longo Curso"),
                       car(100, "BRPA900", "BRPA901", "Embarcados", merc="2601")]
            caminhos = {"Atracacao": self._gravar(d, "a.parquet", a_sem_datas),
                        "TemposAtracacao": self._gravar(d, "t.parquet", tempos),
                        "Carga": self._gravar(d, "c.parquet", cargas)}
            atracacoes, cargas_lidas = ex.ler_tabelas(caminhos)
            self.assertEqual(atracacoes[0]["Data Chegada"], "01/03/2025 10:00:00")
            self.assertEqual(len(cargas_lidas), 12)  # longo curso e minério cortados no pyarrow
            m = ex.municipios(atracacoes)
            linhas, _ = ex.filtrar(atracacoes, cargas_lidas, m)
            eventos = Path(d) / "eventos_2025.csv"
            with open(eventos, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=ex.SAIDA)
                w.writeheader()
                w.writerows(linhas)
            (Path(d) / "terminais.json").write_text(json.dumps(m))
            cotas = Path(d) / "cotas.csv"
            cotas.write_text("17730000,2025-03-01,500\n")
            saida = Path(d) / "out"
            relatorio.main(["--eventos", str(eventos), "--terminais", str(Path(d) / "terminais.json"),
                            "--cotas", str(cotas), "--saida", str(saida)])
            r = json.loads((saida / "resumo.json").read_text())
            self.assertEqual(r["diagnostico_vinculos"]["vinculos"], 6)
            self.assertEqual(r["vinculos_por_rota"], {"Miritituba (Itaituba) -> Barcarena": 6})
            self.assertEqual(r["viagem_barcaca_saida_ate_chegada_h"]["Miritituba (Itaituba) -> Barcarena | MILHO"]["p50"],
                             156.0)
            texto = "\n".join(relatorio_curto.linhas(r, {"revisao": ex.HF_REVISAO, "anos": {"2025": {"situacao": "OK"}}}))
            self.assertIn("1/1 anos OK", texto)
            self.assertIn("Miritituba (Itaituba) -> Barcarena 6", texto)
            self.assertNotIn("5000", texto)  # nenhuma inscrição de barcaça no resumo curto

    def test_terminal_conflitante_com_catalogo_falha(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d) / "t.json"
            t.write_text(json.dumps({"BRPA018": "SANTAREM"}))
            with self.assertRaises(SystemExit):
                relatorio.main(["--eventos", str(t), "--terminais", str(t), "--cotas", str(t), "--saida", d])


if __name__ == "__main__":
    unittest.main()
