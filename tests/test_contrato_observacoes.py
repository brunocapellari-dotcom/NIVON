"""Contrato pandera dos registros de nivon_observacoes (fixtures inventados)."""
import unittest
from datetime import datetime, timezone

from nivon.carga import contrato_observacoes as co
from nivon.carga import executar_fonte as ex
from nivon.fontes.base import Pedido, obs

AGORA = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def reg(**k):
    base = {"fonte": "t", "serie": "s.x", "entidade": "e", "referencia": "2026-12-09", "valor": "1.5", "unidade": "t"}
    base.update(k)
    return obs(**base)


class Contrato(unittest.TestCase):
    def test_registros_bons_passam(self):
        regs = [reg(), reg(entidade="f", valor=None), reg(natureza="PROJETADO", referencia="2026-12-25"),
                reg(entidade="g", publicacao="2026-12-10T08:00:00+00:00"), reg(entidade="h", referencia="2026-11")]
        regs.append({**reg(entidade="i"), "identidade": "s.x|2026-12-09"})  # série-resumo sem entidade
        regs.append(reg())  # repetido com o mesmo valor: tolerado
        self.assertEqual(co.validar(regs, coletado_em=AGORA), ([], []))

    def test_cada_regra_barra_so_o_registro_ruim(self):
        bons = [reg(entidade="ok")]
        ruins = [
            {**reg(entidade="a"), "referencia": "2026-13-01"},
            {**reg(entidade="b"), "competencia": "2026-11"},
            {**reg(entidade="c"), "natureza": "CHUTE"},
            {**reg(entidade="d"), "unidade": ""},
            {**reg(entidade="e2"), "valor": "NaN"},
            {**reg(entidade="f2"), "valor": "abc"},
            {**reg(entidade="g2"), "identidade": "outra|g2|2026-12-09"},
            reg(entidade="h2", referencia="2026-12-20"),  # observado no futuro
            reg(entidade="i2", natureza="PROJETADO", publicacao="2027-01-01"),  # publicação no futuro
            {**reg(entidade="j2"), "publicacao": "ontem"},
        ]
        idx, motivos = co.validar(bons + ruins, coletado_em=AGORA)
        self.assertEqual(idx, list(range(1, 1 + len(ruins))))
        self.assertTrue(motivos)
        self.assertFalse(any("1.5" in m for m in motivos))  # motivo sem valores da fonte

    def test_conflito_de_valor_barra_as_duas_copias(self):
        idx, motivos = co.validar([reg(valor=1), reg(valor=2), reg(entidade="z")], coletado_em=AGORA)
        self.assertEqual(idx, [0, 1])
        self.assertIn("valores diferentes", " ".join(motivos))

    def test_tolerancia_de_dois_dias(self):
        self.assertEqual(co.validar([reg(referencia="2026-12-12")], coletado_em=AGORA)[0], [])
        self.assertEqual(co.validar([reg(referencia="2026-12-13")], coletado_em=AGORA)[0], [0])

    def test_coletor_nao_grava_registro_invalido_e_fica_parcial(self):
        class Resp:
            headers = {"Content-Type": "text/html"}
            status = 200

            def read(self, n):
                return b"x"

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        class Abridor:
            def open(self, req, timeout):
                return Resp()

        class Mod:
            HOSTS = frozenset({"x.example"})

            @staticmethod
            def pedidos(agora, env):
                return [Pedido("p", "https://x.example/p", ("text/html",))]

            @staticmethod
            def normalizar(p, raw, agora):
                return [reg(entidade="bom"), {**reg(entidade="ruim"), "natureza": "CHUTE"}]

        c = ex.coletar(Mod, agora=AGORA, env={}, abridor=Abridor())
        self.assertEqual([r["campos"]["entidade"] for r in c["registros"]], ["bom"])
        self.assertEqual([[r["campos"]["entidade"] for r in regs] for _, regs in c["blocos"]], [["bom"]])
        self.assertIn("1 registro(s) barrado(s)", c["falhas"]["contrato"])


if __name__ == "__main__":
    unittest.main()
