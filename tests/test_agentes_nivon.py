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
        self.assertEqual(len(agentes.PERFIS), 18)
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

    def test_perfil_nao_pode_omitir_requisito_ou_pedir_ferramenta_extra(self):
        for nome, requisitos in (("revisor-dados", ["web"]), ("revisor-codex", []),
                                 ("vigia-divulgacoes", ["bigquery"]), ("revisor-dados", ["desconhecido"])):
            with self.subTest(nome=nome), patch.dict(agentes.PERFIS[nome], requisitos=requisitos):
                with self.assertRaises(ValueError):
                    agentes.verificar()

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

    def test_monitor_separa_recarga_historica_da_operacao(self):
        marca = evento('coletor', carga_historica={'desde': '2023-01-01'})
        antigo = evento('coletor', fonte='anp', status='OK')
        for e in (marca, antigo):
            e['labels'] = {'run.googleapis.com/execution_name': 'historico-1'}
        r = monitor.avaliar([antigo, marca], {'anp'}, False, DIA)
        self.assertEqual(r['fontes_ausentes'], ['anp'])
        atual = evento('coletor', fonte='anp', status='OK')
        antigo['jsonPayload']['status'] = 'FALHA'
        r = monitor.avaliar([atual, antigo, marca], {'anp'}, False, DIA)
        self.assertEqual(r['estado'], 'LOGS_COMPATIVEIS')
        self.assertEqual(r['execucoes_historicas_apartadas'], 1)

    def test_monitor_distingue_inicio_e_resultado_final(self):
        inicio = evento('coletor', fonte='a', etapa=1, modulo='teste')
        fim = evento('coletor', resultados=[dict(fonte='a', status='OK')])
        for eventos in ([inicio, fim], [fim, inicio]):
            self.assertEqual(monitor.avaliar(eventos, {'a'}, False, DIA)['estado'], 'LOGS_COMPATIVEIS')
        self.assertEqual(monitor.avaliar([inicio], {'a'}, False, DIA)['estado'], 'CONFERIR')
        falha = evento('coletor', resultados=[dict(fonte='a', status='FALHA')])
        parcial = evento('coletor', fonte='a', status='PARCIAL')
        aviso = evento('coletor', fonte='a', aviso='SAUDE_NAO_REGISTRADA')
        for problema in (falha, parcial, aviso):
            self.assertEqual(monitor.avaliar([fim, problema], {'a'}, False, DIA)['estado'], 'CONFERIR')

    def test_consulta_monitor_pede_apenas_campos_de_controle(self):
        with patch.object(monitor.subprocess, "run") as run:
            run.return_value.stdout = "[]"
            self.assertEqual(monitor.consultar(DIA), [])
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[:3], ["gcloud", "logging", "read"])
        self.assertIn("jsonPayload.resultados:*", cmd[3])
        for campo in ("resultados[].fonte", "resultados[].status", "etapa", "aviso"):
            self.assertIn("jsonPayload." + campo, cmd[-1])
        for campo in ("detalhe", "textPayload", "erro_email", "erro_pdf", "arquivos"):
            self.assertNotIn(campo, cmd[-1])

    def test_teste_nao_comprova_entrega(self):
        r = monitor.avaliar([evento('boletim', status='OK', boletim=dict(edicao=DIA.isoformat(), teste=True, email='ENVIADO',
                                                             email_anexos=1))], {'a'}, True, DIA)
        self.assertEqual(r['envios_com_anexo'], 0)
        self.assertEqual(r['fontes_ausentes'], ['a'])
        with self.assertRaises(ValueError):
            monitor.avaliar([{}] * monitor.MAXIMO, {'a'}, True, DIA)
