"""Carga histórica única (NIVON_HISTORICO_DESDE/ATE): Secex, BCB e clima. Dados artificiais."""
import json
import unittest
from datetime import date, datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

from nivon.fontes import anp_lpc as anp, bcb, clima_open_meteo as clima, comexstat, usda
from nivon.fontes.base import ErroFonte, periodo_historico

AGORA = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
HOJE = date(2026, 12, 4)


class Periodo(unittest.TestCase):
    def test_sem_variavel_e_coleta_normal(self):
        self.assertIsNone(periodo_historico({}, date(2015, 1, 1), HOJE))
        self.assertIsNone(periodo_historico(None, date(2015, 1, 1), HOJE))

    def test_desde_e_ate(self):
        self.assertEqual(periodo_historico({"NIVON_HISTORICO_DESDE": "2015-01"}, date(2015, 1, 1), HOJE),
                         (date(2015, 1, 1), HOJE))
        self.assertEqual(periodo_historico({"NIVON_HISTORICO_DESDE": "2015-01-01", "NIVON_HISTORICO_ATE": "2026-11-30"},
                                           date(2015, 1, 1), HOJE), (date(2015, 1, 1), date(2026, 11, 30)))

    def test_recusa_invalido_antes_da_fonte_ou_futuro(self):
        for env in ({"NIVON_HISTORICO_DESDE": "jan/2015"}, {"NIVON_HISTORICO_DESDE": "2014-12-31"},
                    {"NIVON_HISTORICO_DESDE": "2015-01-01", "NIVON_HISTORICO_ATE": "2027-01-01"},
                    {"NIVON_HISTORICO_DESDE": "2020-01-01", "NIVON_HISTORICO_ATE": "2019-01-01"}):
            with self.assertRaises(ErroFonte, msg=env):
                periodo_historico(env, date(2015, 1, 1), HOJE)


    def test_piso_2010(self):
        f = date(1990, 1, 1)
        self.assertEqual(periodo_historico({"NIVON_HISTORICO_DESDE": "2005-06-01", "NIVON_HISTORICO_ATE": "2011-01-01"}, f, HOJE),
                         (date(2010, 1, 1), date(2011, 1, 1)))                       # início cortado em 2010
        self.assertEqual(periodo_historico({"NIVON_HISTORICO_DESDE": "2010-01-01", "NIVON_HISTORICO_ATE": "2010-01-01"}, f, HOJE),
                         (date(2010, 1, 1), date(2010, 1, 1)))                       # o próprio dia do piso vale
        with self.assertRaisesRegex(ErroFonte, "antes de 2010"):
            periodo_historico({"NIVON_HISTORICO_DESDE": "2000-01-01", "NIVON_HISTORICO_ATE": "2009-12-31"}, f, HOJE)
        with self.assertRaisesRegex(ErroFonte, "ATE fora do intervalo"):            # ATE < DESDE: mensagem certa
            periodo_historico({"NIVON_HISTORICO_DESDE": "2015-01-01", "NIVON_HISTORICO_ATE": "2009-06-01"}, f, HOJE)

class Secex(unittest.TestCase):
    def test_um_pedido_por_ano_ate_o_limite(self):
        ps = comexstat.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2015-03", "NIVON_HISTORICO_ATE": "2016-06-30"})
        anos = [json.loads(p.corpo)["period"] for p in ps if p.contexto["tipo"] == "exportacao"]
        self.assertEqual(anos, [{"from": "2015-03", "to": "2015-12"}, {"from": "2016-01", "to": "2016-06"}])


class Bcb(unittest.TestCase):
    def test_ptax_e_selic_por_ano(self):
        ps = bcb.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2010-06-01", "NIVON_HISTORICO_ATE": "2011-03-31"})
        chaves = [p.chave for p in ps]
        self.assertEqual(chaves, ["ptax_2010", "selic_meta_2010", "ptax_2011", "selic_meta_2011"])
        self.assertIn("@dataInicial='06-01-2010'", ps[0].url)
        self.assertIn("dataInicial=01/01/2011&dataFinal=31/03/2011", ps[-1].url)

    def test_piso_2010_corta_o_inicio_e_recusa_periodo_todo_antes(self):
        from nivon.fontes.base import ErroFonte
        ps = bcb.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "1998-06-01", "NIVON_HISTORICO_ATE": "2010-03-31"})
        self.assertEqual([p.chave for p in ps], ["ptax_2010", "selic_meta_2010"])
        self.assertIn("@dataInicial='01-01-2010'", ps[0].url)
        with self.assertRaises(ErroFonte):
            bcb.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "1998-06-01", "NIVON_HISTORICO_ATE": "2000-03-31"})
        for p in ps:
            self.assertTrue(urlsplit(p.url).hostname in bcb.HOSTS)

    def test_diario_inalterado(self):
        self.assertEqual([p.chave for p in bcb.pedidos(AGORA, {})], ["ptax", "selic_meta", "focus"])
        self.assertFalse(any(p.chave == "focus" for p in bcb.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2020-01"})))

    def test_selic_diaria_por_janela_de_datas(self):
        # /dados/ultimos/N do SGS devolve HTTP 304 sem corpo a GET sem cabeçalho condicional
        # (visto em 16/12/2026, intermitente desde 12/12); a janela por datas responde 200.
        p = next(p for p in bcb.pedidos(AGORA, {}) if p.chave == "selic_meta")
        url = urlsplit(p.url)
        self.assertEqual(url.hostname, "api.bcb.gov.br")
        self.assertNotIn("/ultimos/", url.path)
        self.assertEqual(url.path, "/dados/serie/bcdata.sgs.432/dados")
        q = parse_qs(url.query)
        self.assertEqual(q["formato"], ["json"])
        self.assertEqual(q["dataInicial"], ["14/11/2026"])
        self.assertEqual(q["dataFinal"], ["04/12/2026"])


def resposta_arquivo(ini: date, fim: date, chuva_dia=1.0, solo=0.25):
    dias = [(ini + timedelta(days=k)).isoformat() for k in range((fim - ini).days + 1)]
    horas = [f"{d}T{h:02d}:00" for d in dias for h in range(24)]
    loc = {"daily_units": {"precipitation_sum": "mm"},
           "daily": {"time": dias, "precipitation_sum": [chuva_dia] * len(dias)},
           "hourly": {"time": horas, clima.SOLO_ARQUIVO: [solo] * len(horas)}}
    return [loc] * len(clima.MUNICIPIOS)


class Clima(unittest.TestCase):
    def test_inicio_2010_limita_aquecimento_sem_inventar_chuva(self):
        env = {"NIVON_HISTORICO_DESDE": "2009-12-31", "NIVON_HISTORICO_ATE": "2010-01-16",
               "NIVON_CLIMA_MUNICIPIOS": "sorriso"}
        p = clima.pedidos(AGORA, env)[0]
        self.assertEqual(parse_qs(urlsplit(p.url).query)["start_date"], ["2010-01-01"])
        dados = resposta_arquivo(date(2009, 12, 17), date(2010, 1, 16))[:1]
        regs = clima.normalizar(p, json.dumps(dados).encode(), AGORA)
        chuvas = {r["referencia"]: r["valor"] for r in regs if r["campos"]["serie"] == "clima.acum_15d"}
        self.assertNotIn("2009-12-31", chuvas)
        self.assertIsNone(chuvas["2010-01-01"])
        self.assertEqual(chuvas["2010-01-16"], "15.0")

    def test_pedidos_por_ano_com_aquecimento_de_15_dias_e_atraso(self):
        ps = clima.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2025-06-01"})
        self.assertEqual([p.chave for p in ps], ["arquivo_2025_0", "arquivo_2025_1", "arquivo_2026_0", "arquivo_2026_1"])
        # lotes de até 20 locais (limite por minuto da Open-Meteo), cobrindo todos os municípios uma vez por ano
        self.assertEqual(ps[0].contexto["municipios"] + ps[1].contexto["municipios"], list(clima.MUNICIPIOS))
        q = parse_qs(urlsplit(ps[0].url).query)
        self.assertEqual(q["start_date"], ["2025-05-17"])  # 15 dias antes: acumulado do 1º dia completo
        self.assertEqual(urlsplit(ps[0].url).hostname, "archive-api.open-meteo.com")
        self.assertEqual(ps[2].contexto["fim"], "2026-11-28")  # reanálise com ~6 dias de atraso
        self.assertNotIn("forecast", ps[0].url)

    def test_normaliza_um_registro_por_dia_sem_previsao(self):
        p = clima.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2025-01-10", "NIVON_HISTORICO_ATE": "2025-01-11"})[0]
        n = len(p.contexto["municipios"])
        raw = json.dumps(resposta_arquivo(date(2024, 12, 26), date(2025, 1, 11))[:n]).encode()
        regs = clima.normalizar(p, raw, AGORA)
        por = {(r["campos"]["serie"], r["campos"]["entidade"], r["referencia"]): r for r in regs}
        self.assertEqual(len(regs), 2 * 3 * n)
        self.assertEqual(por[("clima.acum_7d", "sorriso", "2025-01-10")]["valor"], "7.0")
        self.assertEqual(por[("clima.acum_15d", "sorriso", "2025-01-10")]["valor"], "15.0")
        u = por[("clima.umidade_solo", "sorriso", "2025-01-11")]
        self.assertEqual(u["valor"], "25.0")
        self.assertTrue(u["campos"]["carga_historica"])
        self.assertIn("reanálise", u["campos"]["camada"])
        self.assertFalse(any(r["campos"]["serie"] == "clima.chuva_7d" for r in regs))

    def test_acumulado_com_dia_faltando_fica_none(self):
        p = clima.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2025-01-10", "NIVON_HISTORICO_ATE": "2025-01-10"})[0]
        dados = resposta_arquivo(date(2024, 12, 26), date(2025, 1, 10))[:len(p.contexto["municipios"])]
        dados = [json.loads(json.dumps(x)) for x in dados]
        dados[0]["daily"]["precipitation_sum"][-2] = None  # 08/01 sem dado em Sorriso
        regs = clima.normalizar(p, json.dumps(dados).encode(), AGORA)
        por = {(r["campos"]["serie"], r["campos"]["entidade"]): r for r in regs}
        self.assertIsNone(por[("clima.acum_7d", "sorriso")]["valor"])
        self.assertEqual(por[("clima.acum_7d", "sinop")]["valor"], "7.0")

    def test_carga_so_dos_municipios_novos(self):
        env = {"NIVON_HISTORICO_DESDE": "2025-01-10", "NIVON_HISTORICO_ATE": "2025-01-10",
               "NIVON_CLIMA_MUNICIPIOS": "santarem,chapeco"}
        p = clima.pedidos(AGORA, env)[0]
        self.assertEqual(p.contexto["municipios"], ["santarem", "chapeco"])
        regs = clima.normalizar(p, json.dumps(resposta_arquivo(date(2024, 12, 26), date(2025, 1, 10))[:2]).encode(),
                                AGORA)
        self.assertEqual({r["campos"]["entidade"] for r in regs}, {"santarem", "chapeco"})
        self.assertEqual({r["campos"]["nome"] for r in regs}, {"Santarém (PA)", "Chapecó (SC)"})
        with self.assertRaises(clima.ErroFonte):
            clima.pedidos(AGORA, {**env, "NIVON_CLIMA_MUNICIPIOS": "atlantida"})


BASE_ANP = "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/shpc/dsan"
CAB = ("Regiao - Sigla;Estado - Sigla;Municipio;Revenda;CNPJ da Revenda;Nome da Rua;Numero Rua;Complemento;Bairro;"
       "Cep;Produto;Data da Coleta;Valor de Venda;Valor de Compra;Unidade de Medida;Bandeira\n")


def csv_anp(dias_precos):
    linhas = [f"CO;MT;SORRISO;POSTO {i};X;R;1;;B;0;DIESEL S10;{d};{p};;R$ / litro;B\n"
              for i, (d, p) in enumerate(dias_precos)]
    return (CAB + "".join(linhas)).encode()


class Anp(unittest.TestCase):
    def _rodada_diesel(self, resposta):
        import subprocess
        from pathlib import Path
        script = (Path(__file__).resolve().parents[1] / "scripts/rodada_cloud_shell.sh").read_text()
        trecho = script.split("  # Diesel (ANP,", 1)[1].split("\n", 1)[1].split("  # MDF-e", 1)[0]
        # Fontes e datas simuladas. Nenhuma chamada de nuvem.
        mock = """set -euo pipefail
FALHARAM=()
bq() { RESPOSTA; }
H() { echo "TESTE $2 $3"; }
date() {
    if [[ "$*" == "+%Y" ]]; then echo 2023
    elif [[ "$*" == "-d 2023-05-01 -1 day +%F" ]]; then echo 2023-04-30
    elif [[ "$*" == "+%Y-%m-01" ]]; then echo 2023-05-01
    else command date "$@"; fi
}
T=ficticia
"""
        comando = mock.replace("RESPOSTA", resposta) + trecho + 'echo "FALHAS ${#FALHARAM[@]}"'
        return subprocess.check_output(["bash", "-c", comando], text=True)

    def test_erro_bq_nao_dispara_recarga_total_anp(self):
        for resposta in ("return 1", "echo mes,semanas; return 1", "echo invalido",
                         "echo 2023-01,4; echo 2023-01,2", "echo 2023-01,9"):
            with self.subTest(resposta=resposta):
                saida = self._rodada_diesel(resposta)
                self.assertNotIn("TESTE", saida)
                self.assertIn("FALHAS 1", saida)

    def test_consulta_sem_semanas_permite_carga_inicial_anp(self):
        saida = self._rodada_diesel('echo "mes,semanas"')
        self.assertIn("TESTE 2023-01-01 2023-01-31", saida)
        self.assertIn("FALHAS 0", saida)

    def test_rodada_diesel_mes_com_semanas_inteiras(self):
        saida = self._rodada_diesel('echo "2023-01,4"')
        cargas = [l.split()[1:] for l in saida.splitlines() if l.startswith("TESTE ")]
        self.assertEqual(cargas, [["2023-01-26", "2023-02-28"], ["2023-02-23", "2023-03-31"],
                                   ["2023-03-26", "2023-04-30"]])

    ENV = {"NIVON_HISTORICO_DESDE": "2026-09-01", "NIVON_HISTORICO_ATE": "2026-10-31"}

    def test_indice_vira_um_csv_por_mes_nos_dois_formatos_de_nome(self):
        p = anp.pedidos(AGORA, self.ENV)[0]
        self.assertEqual(p.contexto["tipo"], "indice")
        html = (f'<a href="{BASE_ANP}/2026/09-dados-abertos-precos-2026-09-diesel-gnv.csv">'
                f'<a href="{BASE_ANP}/2026/10-diesel-gnv.csv"><a href="{BASE_ANP}/2026/08-diesel-gnv.csv">'
                f'<a href="https://outro.host/dsan/2026/10-diesel-gnv.csv">')
        seg = anp.seguintes(p, html.encode(), AGORA)
        self.assertEqual([x.chave for x in seg], ["diesel_2026_09", "diesel_2026_10"])
        self.assertTrue(all(x.url.startswith(BASE_ANP) for x in seg))
        # mês faltando na página da ANP (aconteceu com 04/2026): segue com os outros e avisa no log, nunca em silêncio
        import contextlib
        import io as _io
        saida = _io.StringIO()
        with contextlib.redirect_stdout(saida):
            seg = anp.seguintes(p, f'<a href="{BASE_ANP}/2026/10-diesel-gnv.csv">'.encode(), AGORA)
        self.assertEqual([x.chave for x in seg], ["diesel_2026_10"])
        self.assertIn("ANP_MES_AUSENTE", saida.getvalue())
        with self.assertRaises(ErroFonte):  # nenhum mês: falha
            anp.seguintes(p, b"<html></html>", AGORA)

    def test_mes_ausente_impede_media_parcial_mas_preserva_semana_inteira(self):
        p = anp.pedidos(AGORA, self.ENV)[0]
        html = f'<a href="{BASE_ANP}/2026/10-diesel-gnv.csv">'
        out, = anp.seguintes(p, html.encode(), AGORA)
        amostra = csv_anp([("01/10/2026", "7,00")] * 6 + [("06/10/2026", "8,00")] * 6)
        regs = anp.consolidar(anp.normalizar(out, amostra, AGORA), AGORA)
        self.assertEqual({r["referencia"] for r in regs}, {"2026-10-10"})

    def test_semana_que_cruza_o_mes_junta_os_dois_arquivos(self):
        p = anp.pedidos(AGORA, self.ENV)[0]
        ctx = {"tipo": "mensal", "periodo": p.contexto["periodo"]}
        from nivon.fontes.base import Pedido
        set_ = anp.normalizar(Pedido("a", "u", ("text/csv",), contexto={**ctx, "mes": "2026-09"}),
                              csv_anp([("29/09/2026", "7,00")] * 3 + [("01/09/2026", "9,00")] * 5), AGORA)
        out = anp.normalizar(Pedido("b", "u", ("text/csv",), contexto={**ctx, "mes": "2026-10"}),
                             csv_anp([("01/10/2026", "8,00")] * 3), AGORA)
        regs = anp.consolidar(set_ + out, AGORA)
        por = {r["referencia"]: r for r in regs if r["campos"]["entidade"] != "BR"}
        self.assertEqual(por["2026-10-03"]["valor"], "7.500")  # 3x7 + 3x8 de dois arquivos, 6 postos
        self.assertEqual(por["2026-10-03"]["campos"]["postos"], 6)
        self.assertTrue(por["2026-10-03"]["campos"]["carga_historica"])
        self.assertNotIn("2026-09-05", por)  # semana 30/08-05/09 começa antes do período: amostra parcial
        br = {r["identidade"]: r for r in regs}["anp.diesel_s10|BR|2026-10-03"]  # média nacional na carga histórica
        self.assertEqual((br["valor"], br["campos"]["postos"], br["natureza"]), ("7.500", 6, "INFERIDO"))
        self.assertTrue(br["campos"]["carga_historica"])

    def test_coleta_semanal_inalterada(self):
        self.assertEqual([p.chave for p in anp.pedidos(AGORA, {})], ["ultimas_4_semanas"])


class Usda(unittest.TestCase):
    def test_exige_chave_propria(self):
        with self.assertRaises(ErroFonte):
            usda.pedidos(AGORA, {"NIVON_HISTORICO_DESDE": "2015-01-01"})

    def test_esr_e_psd_ate_a_safra_anterior_a_corrente(self):
        env = {"AGROBR_USDA_API_KEY": "chave-ficticia", "NIVON_HISTORICO_DESDE": "2021-01-01"}
        ps = usda.pedidos(AGORA, env)
        self.assertLessEqual(len(ps), 200)  # cabe no limite de pedidos por execução
        esr = {p.chave for p in ps if p.chave.startswith("esr_soja")}
        self.assertEqual(esr, {f"esr_soja_{a}" for a in range(2021, 2027)})  # 2027 = corrente (coleta diária)
        psd = {p.contexto["ano_safra"] for p in ps if p.contexto["tipo"] == "psd"}
        self.assertEqual(psd, set(range(2021, 2026)))
        self.assertFalse(any(p.contexto.get("corrente") for p in ps))
        self.assertFalse(any("chave-ficticia" in p.url for p in ps))  # chave só no cabeçalho


if __name__ == "__main__":
    unittest.main()
