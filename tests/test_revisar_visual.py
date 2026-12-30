"""Servidor HTTP em memória, sem abrir sockets nem usar credenciais."""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts import revisar_visual as visual

CHAVE = "segredo-ficticio-382"
DEFEITO = dict(pagina=1, relatorio="clima", defeito="Texto cortado", gravidade="alta")


def resposta(conteudo, codigo=200):
    if isinstance(conteudo, list):
        conteudo = json.dumps(conteudo)
    corpo = json.dumps({"choices": [{"message": {"content": conteudo}}]}).encode()
    return f"HTTP/1.1 {codigo} Teste\r\nContent-Length: {len(corpo)}\r\n\r\n".encode() + corpo


class Servidor:
    def __init__(self, respostas):
        self.respostas = iter(respostas)
        self.pedidos = []

    def conectar(self, conexao):
        self.pedidos.append((conexao.host, conexao.timeout, bytearray()))
        conexao.sock = self

    def sendall(self, dados):
        self.pedidos[-1][2].extend(dados)

    def makefile(self, modo):
        return io.BytesIO(next(self.respostas))

    def close(self):
        pass


class Revisao(unittest.TestCase):
    def executar(self, respostas, paginas=1, chave=CHAVE):
        servidor = Servidor(respostas)
        saida, erros = io.StringIO(), io.StringIO()
        with (tempfile.TemporaryDirectory() as pasta,
              patch.dict(os.environ, {"NVIDIA_API_KEY": chave}, clear=True),
              patch("http.client.HTTPSConnection.connect", autospec=True, side_effect=servidor.conectar),
              patch.object(visual, "previas", return_value=[
                  ("clima", p, b"png") for p in range(1, paginas + 1)]) as gerar,
              redirect_stdout(saida), redirect_stderr(erros)):
            self.assertEqual(visual.main(["--saida", pasta, "--relatorio", "clima"]), 0)
            arquivos = {p.name: p.read_text(encoding="utf-8") for p in Path(pasta).iterdir()}
            for texto in [saida.getvalue(), erros.getvalue(), *arquivos.values()]:
                self.assertNotIn(CHAVE, texto)
            if not chave:
                gerar.assert_not_called()
                self.assertEqual(saida.getvalue(), "BLOQUEADO: NVIDIA_API_KEY ausente\n")
                self.assertEqual(arquivos, {})
                return
            gerar.assert_called_once_with("clima", 20)
            self.assertEqual(len(servidor.pedidos), len(respostas))
            for host, timeout, pedido in servidor.pedidos:
                self.assertEqual(host, "integrate.api.nvidia.com")
                self.assertTrue(0 < timeout <= 120)
                self.assertIn(b"POST /v1/chat/completions ", pedido)
                cab, corpo = pedido.split(b"\r\n\r\n", 1)
                self.assertIn(f"Authorization: Bearer {CHAVE}".encode(), cab)
                self.assertNotIn(CHAVE.encode(), corpo)
                self.assertEqual(json.loads(corpo)["model"], "qwen/qwen4-35b-a3b")
                self.assertIn(b"data:image/png;base64,cG5n", corpo)
            return json.loads(arquivos["revisao.json"]), arquivos["revisao.md"]

    def test_sem_chave(self):
        self.executar([], chave="")

    def test_esquema_e_sigilo(self):
        itens = [DEFEITO, dict(DEFEITO, pagina=True), dict(DEFEITO, pagina=2),
                 dict(DEFEITO, relatorio="outro"), dict(DEFEITO, gravidade="critica"),
                 dict(DEFEITO, extra=True), dict(DEFEITO, defeito=CHAVE), dict(DEFEITO, defeito="corte 987"), None]
        resultados, tabela = self.executar([resposta(itens)])
        self.assertEqual(resultados[0]["defeitos"], [DEFEITO])
        self.assertEqual(resultados[0]["descartes"], len(itens) - 1)
        self.assertIn("| alta | Texto cortado |", tabela)

    def test_json_invalido(self):
        resultados, _ = self.executar([resposta("{" + CHAVE)])
        self.assertEqual(resultados[0]["descartes"], 1)
        self.assertEqual(resultados[0]["status"], "INVALIDO")

    def test_indisponivel_continua(self):
        for codigo in (429, 503):
            with self.subTest(codigo=codigo):
                resultados, tabela = self.executar([resposta(CHAVE, codigo)] * 2 + [resposta([])], 2)
                self.assertEqual([r["status"] for r in resultados], ["INDISPONIVEL", "OK"])
                self.assertIn("INDISPONIVEL", tabela)

    def test_esgotado_prazo_da_pagina_nao_repete(self):
        with patch.object(visual, "monotonic", side_effect=[0, 121]):
            resultados, _ = self.executar([resposta([], 503)])
        self.assertEqual(resultados[0]["status"], "INDISPONIVEL")

    def test_saida_no_repositorio_bloqueada(self):
        with (patch.dict(os.environ, {"NVIDIA_API_KEY": CHAVE}), redirect_stderr(io.StringIO()),
              self.assertRaises(SystemExit)):
            visual.main(["--saida", str(visual.RAIZ)])

    def test_previa_filtra_e_limita_antes_da_conversao(self):
        def converter(comando, **opcoes):
            self.assertEqual(comando[comando.index("-l") + 1], "1")
            self.assertEqual(opcoes["input"], b"pdf")
            self.assertNotIn("NVIDIA_API_KEY", opcoes["env"])
            Path(comando[-1] + "-1.png").write_bytes(b"png")

        with (patch.object(visual.edicao, "gerar_pdfs", return_value=({"fretes": b"pdf"}, b"")) as pdf,
              patch.object(visual.subprocess, "run", side_effect=converter),
              patch.dict(os.environ, {"NVIDIA_API_KEY": CHAVE})):
            self.assertEqual(list(visual.previas("fretes", 1)), [("fretes", 1, b"png")])
            pdf.assert_called_once()
            [(slug, pagina)] = pdf.call_args.args[0]
            self.assertEqual(slug, "fretes")
            self.assertNotIn(CHAVE, pagina)
            self.assertIn("Sem cotação na semana", pagina)
            self.assertEqual(pagina.count("Sem dados semanais"), 8)
