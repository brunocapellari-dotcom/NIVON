"""Fretes informados: leitura por posição da tabela mensal (PDF), CSV semanal, carga e relatório de terça.

Palavras posicionadas SINTÉTICAS no layout da planilha exportada (nenhum número real da tabela do Bruno)."""
import hashlib
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from decimal import Decimal

from nivon.carga import edicao_boletim as e
from nivon.carga import fretes_informados as f
from nivon.fontes.base import ErroFonte
from nivon.ingestao_fontes_reais import gravar_lote

AGORA = datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc)
PRE = lambda **k: {"tabela_validada": True, "bucket_existe": True}  # noqa: E731
GRUPO = 82.4
COL = {"TRO": 65.2, "STOS": 81.2, "TIA": 98.6, "PVH": 109.6, "TIPA": 130.8}


def w(texto, x, y):
    return {"text": texto, "x0": x, "top": y}


def bloco(mes, y, anos, linhas):
    """Mês com grupos `anos` (+ Média no 4º grupo) e linhas {origem: {coluna: [valor por ano]}}."""
    grupos = [0, 1, 2][:len(anos)]
    if len(anos) == 2:
        grupos = [0, 1]
    out = [w(mes, 34, y)]
    pos = grupos + [3]
    for g in pos:
        for c, x in COL.items():
            out.append(w(c, x + g * GRUPO, y + 0.5))
            if c == "PVH":
                out += [w("/MTTba", x + 15 + g * GRUPO, y + 0.5)]
    for n, (origem, cols) in enumerate(linhas.items()):
        yy = y + 14 + n * 9
        out += [w(p, 3 + 12 * k, yy) for k, p in enumerate(origem.split())]
        for c, vals in cols.items():
            media = sum(Decimal(v) for v in vals) / len(vals)
            for g, v in zip(pos, [*vals, f"{media:.2f}"]):
                out.append(w(str(v).replace(".", ","), COL[c] - 1 + g * GRUPO, yy + (1 if g == 3 else 0)))
    return out


ANOS = [w("2022", 90.6, 91), w("2023", 173, 91), w("2024", 255.4, 91), w("Média", 318, 91)]
PALAVRAS = ANOS + bloco("JANEIRO", 105, ["2022", "2023", "2024"], {
    "Sorriso - MT": {"TRO": ["100.00", "110.00", "120.00"], "PVH": ["200.00", "210.00", "230.00"]},
    "Querência - MT": {"TIPA": ["50.00", "60.00", "70.00"]},
    "Sapezal - MT": {"PVH": ["90.00", "91.00", "95.00"]}}) + bloco("AGOSTO", 160, ["2022", "2023"], {
        "Sorriso - MT": {"STOS": ["300.00", "320.00"]}})


class LeituraPdf(unittest.TestCase):
    def test_colunas_por_posicao_anos_e_destinos(self):
        linhas = f.ler_palavras(PALAVRAS)
        regs = {r["identidade"]: r for r in f.registros(linhas, sha256="x" * 64, arquivo="t.pdf", agora=AGORA)}
        self.assertEqual(len(regs), 2 * 3 + 3 + 3 + 2)                    # Média não vira observação
        s = "fretes_informados.frete_historico"
        self.assertEqual(regs[f"{s}|sorriso|rondonopolis|2024-01-01"]["valor"], "120.00")
        self.assertEqual(regs[f"{s}|sorriso|itaituba|2023-01-01"]["valor"], "210.00")      # PVH/MTBA de Sorriso
        self.assertEqual(regs[f"{s}|sapezal|porto_velho|2022-01-01"]["valor"], "90.00")    # PVH de Sapezal
        self.assertEqual(regs[f"{s}|querencia|palmeirante|2022-01-01"]["valor"], "50.00")
        self.assertEqual(regs[f"{s}|sorriso|santos_guaruja|2023-08-01"]["valor"], "320.00")  # mês sem ano corrente
        r = regs[f"{s}|sorriso|itaituba|2023-01-01"]
        self.assertEqual((r["natureza"], r["unidade"], r["campos"]["coluna_pdf"]), ("INFORMADO", "R$/t", "PVH /MTTba"))

    def test_media_que_nao_confere_aborta(self):
        ruim = [dict(x) for x in PALAVRAS]
        alvo = next(x for x in ruim if x["text"] == "110,00")
        alvo["text"] = "111,00"
        with self.assertRaises(ErroFonte):
            f.ler_palavras(ruim)

    def test_numero_sem_coluna_faixa_e_origem_sem_destino_abortam(self):
        casos = [PALAVRAS + [w("10,00", 140 + 3 * GRUPO + 20, 119)],     # fora de qualquer coluna
                 [x if x["text"] != "50,00" else {**x, "text": "4,00"} for x in PALAVRAS]]  # fora de faixa
        for palavras in casos:
            with self.assertRaises(ErroFonte):
                f.ler_palavras(palavras)
        with self.assertRaises(ErroFonte):
            f.destino("querencia", "PVH")
        with self.assertRaises(ErroFonte):
            f.ler_palavras(PALAVRAS[4:])                                   # sem linha de anos

    @staticmethod
    def _com_tiub(palavras, rotulo=("/", "TIUB")):
        """Cabeçalho "TIA / TIUB": insere os tokens depois de cada TIA do cabeçalho (sintético)."""
        out = []
        for x in palavras:
            out.append(x)
            if x["text"] == "TIA":
                out += [w(t, x["x0"] + 6 + 2 * k, x["top"]) for k, t in enumerate(rotulo)]
        return out

    def _regs(self, palavras):
        linhas = f.ler_palavras(palavras)
        return {r["identidade"]: r for r in f.registros(linhas, sha256="x" * 64, arquivo="t.pdf", agora=AGORA)}

    SORRISO_TIA = {"Sorriso - MT": {"TIA": ["150.00", "160.00", "170.00"]}}

    def test_tia_isolado_e_araguari(self):
        regs = self._regs(ANOS + bloco("JANEIRO", 105, ["2022", "2023", "2024"], self.SORRISO_TIA))
        s = "fretes_informados.frete_historico"
        r = regs[f"{s}|sorriso|araguari|2023-01-01"]
        self.assertEqual((r["valor"], r["campos"]["coluna_pdf"], r["campos"]["destino"]), ("160.00", "TIA", "araguari"))
        self.assertNotIn("abrangencia", r["campos"])          # fingerprint das linhas TIA já gravadas não muda
        self.assertEqual(f.destino("sorriso", "TIA"), "araguari")

    def test_tia_tiub_e_corredor_agregado_sem_ratear(self):
        base = ANOS + bloco("JANEIRO", 105, ["2022", "2023", "2024"], self.SORRISO_TIA)
        for rotulo in (("/", "TIUB"), ("/TIUB",)):
            with self.subTest(rotulo=rotulo):
                regs = self._regs(self._com_tiub(base, rotulo))
                self.assertEqual(len(regs), 3)                   # um valor por ano: nem rateio nem cópia
                ents = {r["campos"]["entidade"] for r in regs.values()}
                self.assertEqual(ents, {"sorriso|araguari_uberaba"})
                self.assertFalse({"sorriso|araguari", "sorriso|uberaba"} & ents)
                r = regs["fretes_informados.frete_historico|sorriso|araguari_uberaba|2023-01-01"]
                self.assertEqual(r["valor"], "160.00")
                self.assertEqual((r["campos"]["coluna_pdf"], r["campos"]["abrangencia"], r["campos"]["destino_nome"]),
                                 ("TIA / TIUB", "corredor_agregado", "Araguari/Uberaba (TIA/TIUB)"))
        colado = [w("TIA/TIUB", x["x0"], x["top"]) if x["text"] == "TIA" else x for x in base]
        self.assertEqual({r["campos"]["entidade"] for r in self._regs(colado).values()}, {"sorriso|araguari_uberaba"})

    def test_rotulo_desconhecido_depois_de_tia_aborta(self):
        base = ANOS + bloco("JANEIRO", 105, ["2022", "2023", "2024"], self.SORRISO_TIA)
        with self.assertRaises(ErroFonte):
            f.ler_palavras(self._com_tiub(base, ("/", "TXYZ")))

    def test_pvh_mtba_resolve_pela_origem_e_preserva_rotulo(self):
        regs = self._regs(ANOS + bloco("JANEIRO", 105, ["2022", "2023", "2024"], {
            "Sinop - MT": {"PVH": ["180.00", "190.00", "200.00"]},
            "Sapezal - MT": {"PVH": ["90.00", "91.00", "95.00"]}}))
        s = "fretes_informados.frete_historico"
        sinop, sapezal = regs[f"{s}|sinop|itaituba|2022-01-01"], regs[f"{s}|sapezal|porto_velho|2022-01-01"]
        self.assertEqual((sinop["valor"], sinop["campos"]["coluna_pdf"]), ("180.00", "PVH /MTTba"))
        self.assertEqual((sapezal["valor"], sapezal["campos"]["coluna_pdf"]), ("90.00", "PVH /MTTba"))
        self.assertEqual(len(regs), 6)                            # nenhum valor duplicado entre os destinos
        self.assertEqual(f.NOMES_DESTINO["itaituba"], "Miritituba (Itaituba/PA)")  # chave IBGE mantida

    def test_ler_pdf_recusa_o_que_nao_e_pdf(self):
        with self.assertRaises(ErroFonte):
            f.ler_pdf(b"<html>")


class Carga(unittest.TestCase):
    def test_fingerprint_pdf_e_csv_preserva_apenas_a_linha_revisada(self):
        def montar_pdf(raw, **kwargs):
            palavras = json.loads(raw.removeprefix(b"%PDF-SINTETICO\n"))
            return f.registros(f.ler_palavras(palavras), **kwargs)

        def pdf(valor):
            palavras = ANOS + bloco("JANEIRO", 105, ["2022", "2023", "2024"], {
                "Sorriso - MT": {"TRO": ["100.00", valor, "120.00"]},
            })
            return b"%PDF-SINTETICO\n" + json.dumps(palavras).encode()

        csv = self.CSV.replace(b"sorriso_santos,2026-12-07,,", b"sorriso_santos,2026-12-07,180.00,")
        casos = [
            (f.DATASET, "tabela.pdf", "application/octet-stream", montar_pdf, pdf("110.00"), pdf("111.00"), 3),
            (f.DATASET_CSV, "fretes.csv", "text/csv", f.registros_csv, csv, csv.replace(b"155.50", b"156.50"), 2),
        ]
        for dataset, arquivo, tipo, montar, inicial, revisado, total in casos:
            with self.subTest(arquivo=arquivo), tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                for dia, (raw, esperado) in enumerate(((inicial, total), (inicial, 0), (revisado, 1))):
                    agora = AGORA + timedelta(days=dia)
                    regs = montar(raw, sha256=hashlib.sha256(raw).hexdigest(), arquivo=arquivo, agora=agora)
                    lote = gravar_lote(banco=base / "ledger.sqlite", diretorio_bruto=base / "raw",
                                      dataset_id=dataset, origem=f"https://example.test/{arquivo}", raw=raw,
                                      tipo=tipo, coletado_em=agora, registros=regs)
                    self.assertEqual(lote["novas_observacoes"], esperado)

    def test_cadeia_real_aceita_pdf_e_csv_e_repete_sem_duplicar(self):
        """Ledger + JSONL reais (só GCS/BigQuery simulados): origem https e MIME da lista fechada."""
        import tempfile
        from nivon.carga import cadeia_observacoes as c
        ok = lambda **k: {"executado": True, "manifesto_sha256": "x", "amostras_bigquery_confirmadas": 1}  # noqa: E731
        original = f.ler_pdf
        f.ler_pdf = lambda raw: f.ler_palavras(PALAVRAS)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                for rodada in (1, 2):
                    r = f.executar(base=f"{tmp}/r", projeto="p", dataset="d", bucket="b", agora=AGORA,
                                   ler=lambda b: [("entrada/fretes/MT_Históricos.PDF", b"%PDF-1.4 x"),
                                                  ("entrada/fretes/2026-12-07.csv", self.CSV)],
                                   carregar=lambda **k: c.carregar(**k, raw_upload=ok, stage_upload=ok,
                                                                   bq_load=ok, verificacao=ok),
                                   preflight=PRE)
                    self.assertEqual([x["carga"]["observacoes"] for x in r["cargas"]], [14, 1], rodada)
        finally:
            f.ler_pdf = original


    CSV = ("rota_id,data_referencia,frete_mercado_rs_t,informante\n"
           "sorriso_rondonopolis,2026-12-07,155.50,teste\nsorriso_santos,2026-12-07,,teste\n").encode()

    def test_pdf_e_csv_do_bucket_viram_cargas_separadas(self):
        cargas, original = [], f.ler_pdf
        f.ler_pdf = lambda raw: f.ler_palavras(PALAVRAS)
        try:
            r = f.executar(base="/tmp/nao-usado", projeto="p", dataset="d", bucket="b", agora=AGORA,
                           ler=lambda b: [("entrada/fretes/tabela.pdf", b"%PDF-1.4 x"),
                                          ("entrada/fretes/2026-12-07.csv", self.CSV)],
                           carregar=lambda **k: cargas.append(k) or {"ok": True}, preflight=PRE)
        finally:
            f.ler_pdf = original
        self.assertEqual((r["status"], r["arquivos"]), ("OK", 2))
        pdf, csv = cargas
        self.assertEqual((pdf["dataset_id"], pdf["tipo"], pdf["origem"]),
                         (f.DATASET, "application/octet-stream", "https://storage.googleapis.com/b/entrada/fretes/tabela.pdf"))
        self.assertEqual((csv["dataset_id"], csv["tipo"]), (f.DATASET_CSV, "text/csv"))
        self.assertEqual([x["identidade"] for x in csv["registros"]],
                         ["fretes_informados.frete_mercado|sorriso_rondonopolis|2026-12-07"])  # vazio = sem dado

    def test_sem_arquivo_e_sem_dado_novo_e_csv_fora_do_contrato_falha(self):
        r = f.executar(base="/tmp/x", projeto="p", dataset="d", bucket="b", agora=AGORA, ler=lambda b: [],
                       carregar=None, preflight=PRE)
        self.assertEqual(r["status"], "SEM_DADO_NOVO")
        with self.assertRaises(ErroFonte):
            f.registros_csv(b"a,b\n1,2\n", sha256="x", arquivo="x.csv", agora=AGORA)

    def test_pdf_fora_de_pasta_de_frete_que_nao_e_tabela_e_ignorado(self):
        r = f.executar(base="/tmp/x", projeto="p", dataset="d", bucket="b", agora=AGORA, preflight=PRE,
                       ler=lambda b: [("documentos/contrato.pdf", b"<html>"), ("x.csv", None)], carregar=None)
        self.assertEqual((r["status"], r["ignorados"]), ("SEM_DADO_NOVO", ["documentos/contrato.pdf", "x.csv"]))
        with self.assertRaises(ErroFonte):                                     # pasta de fretes: falha visível
            f.executar(base="/tmp/x", projeto="p", dataset="d", bucket="b", agora=AGORA, preflight=PRE,
                       ler=lambda b: [("entrada/fretes/tabela.pdf", b"<html>")], carregar=None)

    def test_gate_de_escrita_fechado_recusa(self):
        import os
        antes = os.environ.pop("NIVON_FONTES_BOLETIM_WRITE_APPROVED", None)
        try:
            with self.assertRaises(PermissionError):
                f.main(["--base", "/tmp/x", "--executar"])
        finally:
            if antes is not None:
                os.environ["NIVON_FONTES_BOLETIM_WRITE_APPROVED"] = antes


def o(serie, d, valor, entidade, **campos):
    return {"serie": serie, "entidade": entidade, "data_referencia": d, "valor": valor,
            "natureza": "INFORMADO", "campos": campos}


class Relatorio(unittest.TestCase):
    D = date(2026, 12, 8)   # terça

    def test_terca_frete_atual_contra_historico_e_volume_mdfe(self):
        from nivon.terminal import boletim
        s = "fretes_informados.frete_historico"
        obs = [o("imea.frete_graos", date(2026, 12, 5), "150", "sorriso_rondonopolis"),
               o(s, date(2025, 12, 1), "120", "sorriso|rondonopolis"),
               o(s, date(2024, 12, 1), "100", "sorriso|rondonopolis"),
               o(s, date(2023, 12, 1), "110", "sorriso|rondonopolis"),
               o(s, date(2026, 7, 1), "130", "sorriso|rondonopolis"),
               o(s, date(2026, 7, 1), "260", "sorriso|itaituba"),
               o(s, date(2025, 12, 1), "250", "sorriso|itaituba"),
               o("antt_mdfe.rota_t", date(2026, 10, 1), "227702", "sorriso|rondonopolis", nome="sorriso → Rondonópolis")]
        itens = boletim.montar(self.D, obs, fontes_ok_hoje={"imea", "fretes_informados", "antt_mdfe"},
                               modo="interno", modulos=["fretes"])
        html = e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA)
        self.assertIn("vs. Média dez. 2023–2025", html)
        self.assertIn("150,00", html)                         # atual IMEA
        self.assertIn("<td class='c up'>+25,0%</td>", html)   # 150 contra dez/25 (120)
        self.assertIn("<td class='c up'>+36,4%</td>", html)   # 150 contra média 110
        # histórico por origem: 130,00 é o último mês da tabela (jul/26) — o mês aparece no cabeçalho e o valor
        # está na última coluna da linha de Rondonópolis (dez/25 = 120, média de dez. = 110, jul/26 = 130)
        self.assertIn("<td class='v'>Dez/25</td><td class='v'>Média dez. 2023–2025</td><td class='v'>Jul/26</td>", html)
        self.assertIn("<tr><td>Rondonópolis</td><td class='c'>120,00</td><td class='c'>110,00</td>"
                      "<td class='c'>130,00</td></tr>", html)
        self.assertNotIn("MDF-e Out", html)                   # volume MDF-e fora da tabela de preço (pacote 16/12)
        self.assertNotIn(">228<", html)
        self.assertLess(html.index("Rondonópolis"), html.index("Miritituba (Itaituba/PA)"))
        self.assertNotIn("ainda não carregada", html)

    def test_sem_tabela_avisa_e_volume_pequeno_escapado(self):
        from nivon.terminal import boletim
        obs = [o("imea.frete_graos", date(2026, 12, 5), "150", "sorriso_rondonopolis"),
               o("antt_mdfe.rota_t", date(2026, 10, 1), "400", "sorriso|rondonopolis")]
        itens = boletim.montar(self.D, obs, fontes_ok_hoje={"imea", "antt_mdfe"}, modo="interno", modulos=["fretes"])
        html = e.render_html(itens, self.D, repeticao=False, gerado_em=AGORA)
        self.assertIn("Tabela de fretes informada ainda não carregada", html)
        self.assertNotIn("><1<", html)
        self.assertEqual(html.count("<td class='c'>—</td><td class='c'>—</td></tr>"), 9)  # 9 rotas, sem base


if __name__ == "__main__":
    unittest.main()
