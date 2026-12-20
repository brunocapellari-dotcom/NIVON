import unittest
from datetime import date
from unittest.mock import patch

from scripts import agentes_nivon as agentes, monitor_homologacao as monitor


DIA = date(2026, 12, 21)


def evento(job, **payload):
    return {'resource': {'labels': {'job_name': 'nivon-' + job}}, 'jsonPayload': payload}


class Equipe(unittest.TestCase):
    def test_perfis_e_rotas(self):
        agentes.verificar()
        self.assertEqual(len(agentes.PERFIS), 15)
        self.assertEqual(agentes.responsaveis('desconhecido'), ['engenheiro-testes'])
        self.assertIn('engenheiro-bigquery', agentes.responsaveis('tests/test_bigquery_merge_simulado.py'))

    def test_modelo_por_perfil(self):
        for campo, valor in [('modelo', 'gpt-inexistente'), ('esforco', 'maximo')]:
            codex = dict(agentes.PERFIS['revisor-dados']['codex'], **{campo: valor})
            with patch.dict(agentes.PERFIS['revisor-dados'], codex=codex):
                with self.assertRaises(ValueError):
                    agentes.verificar()
        toml = agentes.gerar('vigia-divulgacoes', agentes.PERFIS['vigia-divulgacoes'])
        self.assertIn('model = "gpt-6-luna"', toml)
        self.assertIn('model_reasoning_effort = "low"', toml)

    def test_proibe_edicao_do_revisor(self):
        with patch.dict(agentes.PERFIS['revisor-dados'], editar=True):
            with self.assertRaises(ValueError):
                agentes.verificar()

    def test_ausencia_alerta_e_repeticao(self):
        ok = evento('coletor', fonte='a', status='OK')
        envio = evento('boletim', status='OK', boletim=dict(edicao=DIA.isoformat(), email='ENVIADO', email_anexos=1, teste=False))
        self.assertEqual(monitor.avaliar([ok, envio], {'a'}, True, DIA)['estado'], 'LOGS_COMPATIVEIS')
        self.assertEqual(monitor.avaliar([ok], {'a'}, False, DIA)['estado'], 'LOGS_COMPATIVEIS')
        parcial = evento('boletim', status='PARCIAL', boletim=envio['jsonPayload']['boletim'])
        antigo = evento('boletim', status='OK', boletim=dict(envio['jsonPayload']['boletim'], edicao='2026-12-20'))
        for registros in [[ok, parcial], [ok, antigo], [], [envio], [ok], [ok, envio, envio], [ok, envio, dict(ok, severity='ERROR')],
                          [ok, envio, evento('coletor', fonte='a', status='PARCIAL')]]:
            self.assertEqual(monitor.avaliar(registros, {'a'}, True, DIA)['estado'], 'CONFERIR')

    def test_teste_nao_comprova_entrega(self):
        r = monitor.avaliar([evento('boletim', status='OK', boletim=dict(edicao=DIA.isoformat(), teste=True, email='ENVIADO',
                                                             email_anexos=1))], {'a'}, True, DIA)
        self.assertEqual(r['envios_com_anexo'], 0)
        self.assertEqual(r['fontes_ausentes'], ['a'])
        with self.assertRaises(ValueError):
            monitor.avaliar([{}] * monitor.MAXIMO, {'a'}, True, DIA)
