"""Executor comum + adaptadores de mercado (Yahoo, B3), sem rede: respostas artificiais."""
import base64
import hashlib
import io
import json
import unittest
from datetime import date, datetime, timezone
from urllib.error import HTTPError

from nivon.carga import executar_fonte as ex
from nivon.fontes import b3_ajustes as b3
from nivon.fontes import mercado_yahoo as y
from nivon.fontes.base import ErroFonte, Pedido, baixar, decimal, obs

AGORA = datetime(2026, 12, 3, 9, 15, tzinfo=timezone.utc)  # 06:15 BRT de quinta


class Resp:
    def __init__(self, corpo, mime="application/json", status=200):
        self.corpo, self.headers, self.status = corpo, {"Content-Type": mime}, status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=-1):
        return self.corpo


class Abridor:
    def __init__(self, respostas):
        self.respostas, self.urls = respostas, []

    def open(self, req, timeout=None):
        self.urls.append(req.full_url)
        r = self.respostas.get(req.full_url)
        if isinstance(r, int):
            raise HTTPError(req.full_url, r, "erro", {}, io.BytesIO())
        if r is None:
            raise HTTPError(req.full_url, 404, "nao encontrado", {}, io.BytesIO())
        return r


def chart(ts_precos, tz="America/Chicago"):
    ts = [int(t.timestamp()) for t, _ in ts_precos]
    return json.dumps({"chart": {"error": None, "result": [{
        "meta": {"exchangeTimezoneName": tz},
        "timestamp": ts,
        "indicators": {"quote": [{"close": [p for _, p in ts_precos], "volume": [10] * len(ts)}]}}]}}).encode()


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


class Base(unittest.TestCase):
    def test_decimal_ausencia_nunca_zero(self):
        for vazio in ("", "-", "n.d.", None):
            self.assertIsNone(decimal(vazio))
        self.assertEqual(str(decimal("1.234,50", decimal_br=True)), "1234.50")
        with self.assertRaises(ErroFonte):
            decimal("abc")

    def test_host_fora_da_lista_e_http_recusados(self):
        for url in ("http://cotacao.b3.com.br/x", "https://evil.example/x", "https://u:p@cotacao.b3.com.br/x"):
            with self.assertRaises(ErroFonte):
                baixar(Pedido("x", url, ("application/json",)), b3.HOSTS, abridor=Abridor({}))

    def test_mime_inesperado_e_retry_429(self):
        url = "https://cotacao.b3.com.br/a"
        with self.assertRaises(ErroFonte):
            baixar(Pedido("x", url, ("application/json",)), b3.HOSTS,
                   abridor=Abridor({url: Resp(b"<html>", "text/html")}))
        ab = Abridor({url: 429})
        esperas = []
        with self.assertRaises(ErroFonte) as c:
            baixar(Pedido("x", url, ("application/json",)), b3.HOSTS, abridor=ab, espera=esperas.append)
        # 429 = limite de taxa: 4 tentativas com recuo longo (15, 30, 45 s) quando não há Retry-After
        self.assertEqual((len(ab.urls), esperas, c.exception.codigo), (4, [15, 30, 45], 429))

    def test_429_com_espera_longa_falha_na_hora(self):
        url = "https://cotacao.b3.com.br/a"

        class Cota:
            urls = []

            def open(self, req, timeout=None):
                self.urls.append(req.full_url)
                raise HTTPError(req.full_url, 429, "erro", {"Retry-After": "29745"}, io.BytesIO())

        ab, esperas = Cota(), []
        with self.assertRaises(ErroFonte) as c:
            baixar(Pedido("x", url, ("application/json",)), b3.HOSTS, abridor=ab, espera=esperas.append)
        self.assertEqual((len(ab.urls), esperas, c.exception.codigo), (1, [], 429))
        self.assertIn("cota do provedor esgotada (liberada em ~8.3 h)", str(c.exception))

    def test_gzip_nao_pedido_e_descompactado_com_teto(self):
        import gzip
        url = "https://cotacao.b3.com.br/a"
        corpo = b'{"ok": 1}'
        raw, _ = baixar(Pedido("x", url, ("application/json",)), b3.HOSTS,
                        abridor=Abridor({url: Resp(gzip.compress(corpo), "application/json")}))
        self.assertEqual(raw, corpo)
        bomba = gzip.compress(b"0" * 5_000_000)  # 5 MB descompactados num pedido com teto de 1 MB
        with self.assertRaises(ErroFonte):
            baixar(Pedido("x", url, ("application/json",), max_bytes=1_000_000), b3.HOSTS,
                   abridor=Abridor({url: Resp(bomba, "application/json")}))
        zipado = gzip.compress(corpo)  # arquivo compactado pedido como tal fica como veio
        raw, _ = baixar(Pedido("x", url, ("application/gzip",)), b3.HOSTS,
                        abridor=Abridor({url: Resp(zipado, "application/gzip")}))
        self.assertEqual(raw, zipado)

    def test_download_cortado_vira_errofonte_com_motivo(self):
        import http.client
        url = "https://cotacao.b3.com.br/a"

        class Cortado:
            urls = []

            def open(self, req, timeout=None):
                self.urls.append(req.full_url)
                raise http.client.IncompleteRead(b"parcial", 10_000_000)

        ab, esperas = Cortado(), []
        with self.assertRaises(ErroFonte) as c:
            baixar(Pedido("x", url, ("application/zip",)), b3.HOSTS, abridor=ab, espera=esperas.append)
        self.assertEqual(len(ab.urls), 4)  # repete como erro de rede
        self.assertIn("IncompleteRead", str(c.exception))

    def test_obs_contrato(self):
        o = obs(fonte="b3", serie="b3.etanol", entidade="ETHF27", referencia=date(2026, 12, 2),
                valor=None, unidade="R$/m³")
        self.assertIsNone(o["valor"])
        self.assertEqual((o["identidade"], o["competencia"]), ("b3.etanol|ETHF27|2026-12-02", "2026-12"))
        with self.assertRaises(ErroFonte):
            obs(fonte="b3", serie="s", entidade="e", referencia="2026-12-02", valor=1, unidade="u", natureza="X")


class Yahoo(unittest.TestCase):
    def test_proximos_vencimentos(self):
        self.assertEqual(y.proximos_vencimentos(date(2026, 12, 3), "FHKNQUX"), [("F", 2027), ("H", 2027), ("K", 2027)])
        self.assertEqual(y.proximos_vencimentos(date(2026, 12, 3), "HKNUZ"), [("Z", 2026), ("H", 2027), ("K", 2027)])

    def test_so_sessao_encerrada_e_c1_c2(self):
        # Contrato Z26 vencido (só negociou há semanas); H27 e K27 vivos.
        antigo = chart([(utc(2026, 11, 10, 14), 440.0)])
        h = chart([(utc(2026, 12, 1, 14), 450.25), (utc(2026, 12, 2, 14), 452.5), (utc(2026, 12, 3, 8), 999.0)])
        k = chart([(utc(2026, 12, 1, 14), 460.0), (utc(2026, 12, 2, 14), 461.0), (utc(2026, 12, 2, 15), None)])
        regs = []
        for chave, corpo, venc in (("ZCZ26.CBT", antigo, "2026-12"), ("ZCH27.CBT", h, "2027-03"),
                                   ("ZCK27.CBT", k, "2027-05")):
            p = Pedido(chave, "https://query1.finance.yahoo.com/x", ("application/json",),
                       contexto={"tipo": "contrato", "fonte": "cbot", "produto": "milho",
                                 "unidade": "US¢/bu", "vencimento": venc})
            regs += y.normalizar(p, corpo, AGORA)
        # 03/12 ainda em andamento (999) não entra; preço None não vira 0.
        self.assertNotIn("999", [r["valor"] for r in regs])
        self.assertEqual(len([r for r in regs if r["campos"]["entidade"] == "ZCK27.CBT"]), 2)
        out = y.consolidar(regs, AGORA)
        c1 = {r["referencia"]: (r["campos"]["contrato"], r["valor"]) for r in out if r["campos"]["serie"] == "cbot.milho_c1"}
        c2 = {r["referencia"]: r["campos"]["contrato"] for r in out if r["campos"]["serie"] == "cbot.milho_c2"}
        self.assertEqual(c1["2026-12-02"], ("ZCH27.CBT", "452.5"))
        self.assertEqual(set(c2.values()), {"ZCK27.CBT"})

    def test_dolar_17h_e_brent(self):
        corpo = chart([(utc(2026, 12, 2, 18), 5.40), (utc(2026, 12, 2, 19), 5.41), (utc(2026, 12, 2, 20), 5.42)],
                      tz="Europe/London")
        p = Pedido("BRL=X", "https://query1.finance.yahoo.com/x", ("application/json",), contexto={"tipo": "dolar17h"})
        regs = y.normalizar(p, corpo, AGORA)
        self.assertEqual([(r["referencia"], r["valor"]) for r in regs], [("2026-12-02", "5.41")])  # 19h UTC = 16h BRT
        self.assertIn("não é PTAX", regs[0]["campos"]["fonte_cotacao"])
        p = Pedido("BZ=F", "https://query1.finance.yahoo.com/x", ("application/json",),
                   contexto={"tipo": "continuo", "serie": "brent.brent_c1", "fonte": "brent", "unidade": "US$/bbl"})
        regs = y.normalizar(p, chart([(utc(2026, 12, 2, 5), 63.1)], tz="America/New_York"), AGORA)
        self.assertEqual((regs[0]["campos"]["serie"], regs[0]["valor"]), ("brent.brent_c1", "63.1"))
        # float32 do Yahoo não vira ruído no boletim (270.3500061035156 -> 270.35)
        regs = y.normalizar(p, chart([(utc(2026, 12, 2, 5), 270.3500061035156)], tz="America/New_York"), AGORA)
        self.assertEqual(regs[0]["valor"], "270.35")

    def test_erro_yahoo(self):
        p = Pedido("x", "https://query1.finance.yahoo.com/x", ("application/json",), contexto={"tipo": "continuo"})
        with self.assertRaises(ErroFonte):
            y.normalizar(p, json.dumps({"chart": {"error": {"code": "Not Found"}, "result": None}}).encode(), AGORA)


def b3_resp(itens, carimbo="2026-12-03 06:15:00"):
    return json.dumps({"BizSts": {"cd": "OK"}, "Msg": {"dtTm": carimbo}, "Scty": itens}).encode()


def fut(simbolo, ajuste, venc, abertos):
    return {"SctyQtn": {"prvsDayAdjstmntPric": ajuste}, "mkt": {"cd": "FUT"}, "symb": simbolo,
            "asset": {"AsstSummry": {"mtrtyCode": venc, "opnCtrcts": abertos}}}


class B3(unittest.TestCase):
    def test_ajuste_referencia_e_escolha(self):
        di = b3_resp([fut("DI1F27", 13.67, "2027-01-01", 900), fut("DI1F28", 13.5, "2028-01-01", 1200),
                      {"mkt": {"cd": "SPOT"}, "symb": "X", "SctyQtn": {}}])
        eth = b3_resp([fut("ETHZ26", 3137, "2026-12-30", 10), fut("ETHF27", None, "2027-01-29", 5),
                       fut("ETHH27", 3000, "2027-03-31", 5)], carimbo="2026-12-07 06:15:00")  # segunda
        regs = b3.normalizar(Pedido("DI1", b3.URL, (), contexto={"ativo": "DI1"}), di, AGORA)
        regs += b3.normalizar(Pedido("ETH", b3.URL, (), contexto={"ativo": "ETH"}), eth, AGORA)
        self.assertEqual({r["referencia"] for r in regs}, {"2026-12-02", "2026-12-04"})  # segunda -> sexta
        self.assertTrue(all(r["campos"]["data_referencia_inferida"] for r in regs))
        self.assertNotIn("ETHF27", [r["campos"]["entidade"] for r in regs])  # sem ajuste: ausente, não 0
        out = {r["campos"]["serie"]: r for r in b3.consolidar(regs, AGORA)}
        self.assertEqual((out["b3.di_futuro"]["campos"]["contrato"], out["b3.di_futuro"]["valor"]), ("DI1F28", "13.5"))
        self.assertEqual(out["b3.etanol"]["campos"]["contrato"], "ETHZ26")

    def test_cafe_e_soja_b3_vencimento_mais_proximo(self):
        icf = b3_resp([fut("ICFZ26", 327.95, "2026-12-18", 20), fut("ICFH27", 336.5, "2027-03-23", 4793)])
        sjc = b3_resp([fut("SJCF27", 27.877, "2027-01-14", 1564), fut("SJCH27", 27.78, "2027-03-12", 1828)])
        regs = b3.normalizar(Pedido("ICF", b3.URL, (), contexto={"ativo": "ICF"}), icf, AGORA)
        regs += b3.normalizar(Pedido("SJC", b3.URL, (), contexto={"ativo": "SJC"}), sjc, AGORA)
        out = {r["campos"]["serie"]: r for r in b3.consolidar(regs, AGORA)}
        self.assertEqual((out["b3.cafe_b3"]["campos"]["contrato"], out["b3.cafe_b3"]["unidade"]), ("ICFZ26", "US$/sc"))
        self.assertEqual((out["b3.soja_b3"]["campos"]["contrato"], out["b3.soja_b3"]["valor"]), ("SJCF27", "27.877"))
        self.assertTrue({"b3.cafe_b3", "b3.soja_b3"} <= b3.SERIES)

    def test_referencia_do_ajuste_pelo_horario(self):
        # 20h15 já traz o ajuste do dia (09/12/2026); 14h15 e a madrugada, o do pregão anterior
        self.assertEqual(b3.referencia(datetime(2026, 12, 8, 20, 16)), date(2026, 12, 8))
        self.assertEqual(b3.referencia(datetime(2026, 12, 8, 14, 16)), date(2026, 12, 7))
        self.assertEqual(b3.referencia(datetime(2026, 12, 7, 6, 16)), date(2026, 12, 4))
        self.assertEqual(b3.referencia(datetime(2026, 12, 5, 20, 16)), date(2026, 12, 4))  # sábado

    def test_historico_precos_referenciais(self):
        import io as _io
        import zipfile as _zip
        xml = ("<?xml version='1.0'?><Document xmlns='urn:bvmf.052.01.xsd'>"
               + "".join(f"<PricRpt><TradDt><Dt>{d}</Dt></TradDt><SctyId><TckrSymb>{t}</TckrSymb></SctyId>"
                         f"<FinInstrmAttrbts><OpnIntrst>5</OpnIntrst><AdjstdQt Ccy='USD'>{v}</AdjstdQt>"
                         "</FinInstrmAttrbts></PricRpt>"
                         for d, t, v in (("2026-12-07", "ICFZ26", "327.3"), ("2026-12-07", "ICFH27", "336.5"),
                                         ("2026-12-07", "DI1F27", "99089.53"), ("2026-12-07", "ICFZ26C300", "1"),
                                         ("2026-12-04", "CCMF27", "68"))) + "</Document>")
        interno, externo = _io.BytesIO(), _io.BytesIO()
        with _zip.ZipFile(interno, "w") as z:
            z.writestr("BVBG.086.01_BV0001.xml", "<Document/>")  # versão antiga do dia
            z.writestr("BVBG.086.01_BV0002.xml", xml)
        with _zip.ZipFile(externo, "w") as z:
            z.writestr("PR261207.zip", interno.getvalue())
        p = Pedido("pr", b3.URL_PR, (), contexto={"tipo": "pr", "dia": "2026-12-07"})
        regs = b3.normalizar(p, externo.getvalue(), AGORA)
        self.assertEqual(sorted(r["campos"]["entidade"] for r in regs), ["ICFH27", "ICFZ26"])  # sem DI1/opção/outro dia
        out = {r["campos"]["serie"]: r for r in b3.consolidar(regs, AGORA)}
        self.assertEqual((out["b3.cafe_b3"]["campos"]["contrato"], out["b3.cafe_b3"]["referencia"]), ("ICFZ26", "2026-12-07"))
        vazio = _io.BytesIO()
        _zip.ZipFile(vazio, "w").close()
        self.assertEqual(b3.normalizar(p, vazio.getvalue(), AGORA), [])  # feriado
        ps = b3.pedidos(datetime(2026, 12, 9, 12), {"NIVON_HISTORICO_DESDE": "2026-12-04"})
        self.assertEqual([x.chave for x in ps], ["pr_261204", "pr_261207", "pr_261208"])
        # caso real de 10/12/2026: semana de ZIPs (~10 MB cada) num RAW só passava do teto de 25 MB;
        # com a consolidação por arquivo cada pregão vira um lote e as séries do boletim continuam lá
        resps = {x.url: Resp(externo.getvalue(), "application/zip") for x in ps}  # mesmo ZIP serve aos 2 dias
        c = ex.coletar(b3, agora=datetime(2026, 12, 9, 12, tzinfo=timezone.utc), abridor=Abridor(resps),
                       espera=lambda s: None, env={"NIVON_HISTORICO_DESDE": "2026-12-04"})
        self.assertIsNotNone(c["blocos"])
        self.assertIn("b3.cafe_b3", {r["campos"]["serie"] for r in c["registros"]})
        grande = dict(c, respostas=[dict(r, base64="x" * 13_000_000) for r in c["respostas"]],
                      blocos=[(dict(r, base64="x" * 13_000_000), regs) for r, regs in c["blocos"]])
        self.assertEqual(len(ex.lotes(grande)), len(c["respostas"]))

    def test_status_nao_ok(self):
        with self.assertRaises(ErroFonte):
            b3.normalizar(Pedido("DI1", b3.URL, (), contexto={"ativo": "DI1"}),
                          json.dumps({"BizSts": {"cd": "NOK"}}).encode(), AGORA)


class Executor(unittest.TestCase):
    def test_coletar_parcial_envelope_e_opcional(self):
        urls = {p.url: p for p in b3.pedidos(AGORA)}
        resp = {b3.URL.format(a="DI1"): Resp(b3_resp([fut("DI1F27", 13.67, "2027-01-01", 9)])),
                b3.URL.format(a="ETH"): 503}
        c = ex.coletar(b3, agora=AGORA, abridor=Abridor(resp), espera=lambda s: None)
        self.assertEqual(set(c["falhas"]), {"ETH", "CCM", "ICF", "SJC"})
        self.assertEqual(len(c["respostas"]), 1)
        env = json.loads(ex.envelope("b3", AGORA, c["respostas"]))
        bruto = base64.b64decode(env["respostas"][0]["base64"])
        self.assertEqual(hashlib.sha256(bruto).hexdigest(), env["respostas"][0]["sha256"])
        self.assertIn("b3.di_futuro", {r["campos"]["serie"] for r in c["registros"]})
        self.assertEqual(len(urls), 5)

    def test_vencido_404_nao_e_falha(self):
        c = ex.coletar(y, agora=AGORA, abridor=Abridor({}), espera=lambda s: None)
        self.assertEqual(set(c["falhas"]), {"BZ=F", "BRL=X"})  # contratos opcionais 404 ignorados

    def test_executar_status_e_sem_carga_sem_registros(self):
        chamadas = []
        ok = lambda **k: {"tabela_validada": True, "bucket_existe": True}
        resp = {b3.URL.format(a=a): Resp(b3_resp([fut(a + "F27", 1, "2027-01-01", 1)])) for a in b3.ATIVOS}
        orig = ex.cadeia_observacoes.carregar
        ex.cadeia_observacoes.carregar = lambda **k: chamadas.append(k) or {"observacoes": 1}
        try:
            r = ex.executar("b3", base="/tmp/x", projeto="nivon-data", dataset="nivon_raw", bucket="b",
                            agora=AGORA, abridor=Abridor(resp), preflight=ok)
        finally:
            ex.cadeia_observacoes.carregar = orig
        self.assertEqual(r["status"], "OK")
        self.assertEqual(len(chamadas), 1)  # um RAW combinado por execução
        self.assertEqual(chamadas[0]["dataset_id"], "B3_AJUSTES_FUTUROS")

    def test_fonte_sem_adaptador_e_gate(self):
        with self.assertRaises(ErroFonte):
            ex.adaptador("inexistente")
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"NIVON_FONTES_BOLETIM_WRITE_APPROVED": "false"}):
            with self.assertRaises(PermissionError):
                ex.main(["--fonte", "b3", "--base", "/tmp/x", "--executar"])


if __name__ == "__main__":
    unittest.main()
