"""Testes de escrita imutável GCS sem rede, contas Google ou custos."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from nivon.conab_gcs_archive import (
    _guardar,arquivar_lote,ErroArquivoConabGCS
)


class JaExistente(Exception):pass


class BlobFake:
    def __init__(self,bucket,name):
        self.bucket=bucket
        self.name=name
        self.metadata={}
    def upload_from_string(self,data,*,content_type,if_generation_match):
        assert if_generation_match==0
        if self.name in self.bucket.objetos:
            raise JaExistente()
        self.bucket.objetos[self.name]=(bytes(data),dict(self.metadata),content_type)
    def reload(self):
        self.metadata=dict(self.bucket.objetos[self.name][1])
    def download_as_bytes(self):
        data=self.bucket.objetos[self.name][0]
        if self.bucket.corromper:return b'corrompido'
        return data


class BucketFake:
    def __init__(self,name):
        self.name=name
        self.location='southamerica-east1'
        self.objetos={}
        self.corromper=False
    def blob(self,name):return BlobFake(self,name)


class ClienteFake:
    def __init__(self,bucket):self.b=bucket
    def get_bucket(self,name):
        assert name==self.b.name
        return self.b


class TestArquivoConabGCS(TestCase):
    def setUp(self):
        self.bucket=BucketFake('nivon-data-raw-2026')
        self.cliente=ClienteFake(self.bucket)
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.raw=self.root/'raw.xlsx'
        self.raw.write_bytes(b'PK-raw-fixture-sintetica')
        self.ev=self.root/'evidencia.json'
        self.ev.write_bytes(b'{"fixture":true}')
        self.digest=sha256(self.raw.read_bytes()).hexdigest()
        self.path=f'nivon/conab/progresso/v1/CONAB_PROG_2026_10_18/{self.digest}'
        self.item={'id_edicao':'CONAB_PROG_2026_10_18',
                   'sha256_raw':self.digest,
                   'coletado_utc':'2026-10-23T13:00:00+00:00',
                   'raw':str(self.raw),'evidencia':str(self.ev),
                   'observacoes':58,
                   'url_origem':'https://www.gov.br/conab/exemplo/@@download/file',
                   'uri_raw':f'gs://{self.bucket.name}/{self.path}/raw.xlsx',
                   'uri_evidencia':f'gs://{self.bucket.name}/{self.path}/evidencia.json'}
        self.plano={'total_edicoes':1,'edicoes':[self.item],
                    'status':'PREFLIGHT_LOCAL_GCS_SEM_ESCRITA'}

    # Testes trazidos da #371, adaptados à regra da #373/#377:
    # banco ausente é anomalia (o incremental sempre cria o banco) e falha.
    def test_banco_vazio_e_pasta_vazia_retorna_sem_dado_novo_sem_upload(self):
        import sqlite3
        from contextlib import closing
        from nivon import conab_fila_publicacoes, conab_resolver_anexo
        banco=self.root/'conab.sqlite'
        banco.touch(mode=0o600)
        with closing(sqlite3.connect(banco)) as db:
            db.executescript(conab_fila_publicacoes._SCHEMA)
            db.executescript(conab_resolver_anexo._SCHEMA)
        pasta=self.root/'conab_raw'
        pasta.mkdir(mode=0o700)
        saida=arquivar_lote(banco=banco,raw_dir=pasta,bucket=self.bucket.name,executar=True,
            direitos_armazenamento=True,custos_autorizados=True,
            cliente=self.cliente,precondition_failed=JaExistente)
        self.assertEqual(saida['status'],'SEM_DADO_NOVO')
        self.assertIsNone(saida['ultimo_ok'])
        self.assertFalse(saida['cloud_gravado'])
        self.assertEqual(self.bucket.objetos,{})

    def test_banco_ausente_com_pasta_vazia_falha(self):
        from nivon.conab_gcs_archive import preparar_lote
        raw=self.root/'conab_raw'
        raw.mkdir(mode=0o700)
        with self.assertRaises(ErroArquivoConabGCS):
            preparar_lote(banco=self.root/'conab.sqlite',raw_dir=raw,bucket=self.bucket.name)

    def test_banco_ausente_com_arquivo_na_pasta_falha(self):
        from nivon.conab_gcs_archive import preparar_lote
        raw=self.root/'conab_raw'
        raw.mkdir(mode=0o700)
        (raw/'lixo.txt').write_text('x')
        with self.assertRaises(ErroArquivoConabGCS):
            preparar_lote(banco=self.root/'conab.sqlite',raw_dir=raw,bucket=self.bucket.name)

    def _executar(self,**overrides):
        args=dict(banco='nao-acessado-no-mock',raw_dir='privado',
            bucket=self.bucket.name,executar=True,
            direitos_armazenamento=True,custos_autorizados=True,
            cliente=self.cliente,precondition_failed=JaExistente)
        args.update(overrides)
        with patch('nivon.conab_gcs_archive.preparar_lote',return_value=self.plano):
            return arquivar_lote(**args)

    def test_indice_sem_edicoes_encerra_apos_arquivo_sem_dado_novo(self):
        import json
        import sqlite3
        import subprocess
        from nivon.carga.coletor import executar_fonte
        from nivon.carga.registro_fontes import Contexto, FONTES
        from nivon.conab_incremental import atualizar_conab_lote

        base = Path(self.temp.name)
        ctx = Contexto("p", "d", self.bucket.name, base, 2026)
        caminhos = dict(banco=base / "conab.sqlite", raw_dir=base / "conab_raw")
        FONTES["conab"].etapas(ctx)
        lote = atualizar_conab_lote(**caminhos, executar=True, direitos_consulta=True,
            direitos_coleta=True, direitos_armazenamento=True,
            buscar_indice=lambda **kw: {"edicoes_candidatas": []})
        self.assertEqual(lote["status"], "INDICE_SEM_EDICOES")
        args = dict(**caminhos, bucket=ctx.bucket, executar=True, direitos_armazenamento=True,
                    custos_autorizados=True, cliente=self.cliente, precondition_failed=JaExistente)
        resultado = arquivar_lote(**args)
        self.assertEqual(resultado["status"], "SEM_DADO_NOVO")
        self.assertFalse(resultado["cloud_gravado"])
        self.assertEqual(self.bucket.objetos, {})

        etapas = []
        def rodar(cmd, **kwargs):
            etapas.append(cmd[2])
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(resultado).encode())

        self.assertEqual(executar_fonte(FONTES["conab"], ctx, runner=rodar)["status"], "OK")
        self.assertEqual(etapas, ["nivon.conab_gcp_schema", "nivon.conab_incremental", "nivon.conab_gcs_archive"])
        with self.assertRaises(PermissionError):
            arquivar_lote(**{**args, "custos_autorizados": False})
        caminhos["banco"].write_bytes(b"corrompido")
        with self.assertRaises(sqlite3.DatabaseError):
            arquivar_lote(**args)

    def test_preflight_sem_rede_e_sem_upload(self):
        out=self._executar(executar=False)
        self.assertFalse(out['cloud_gravado'])
        self.assertEqual(self.bucket.objetos,{})

    def test_gates_sem_direitos_recusam_upload(self):
        with self.assertRaises(PermissionError):
            self._executar(direitos_armazenamento=False)
        self.assertEqual(self.bucket.objetos,{})

    def test_persiste_uma_edicao_com_readback_e_idempotencia(self):
        out=self._executar()
        self.assertEqual(out['status'],'RAW_CONAB_IMUTAVEL_GCS_COM_READBACK')
        self.assertTrue(out['cloud_gravado'])
        self.assertFalse(out['publicacao_permitida'])
        self.assertEqual(len(self.bucket.objetos),2)
        self.assertEqual(self.bucket.objetos[self.path+'/raw.xlsx'][0],self.raw.read_bytes())
        again=self._executar()
        self.assertTrue(again['cloud_gravado'])
        self.assertEqual(len(self.bucket.objetos),2)

    def _evidencia(self,finalizado,sha=None,edicao='CONAB_PROG_2026_10_18',url=None):
        import json
        self.ev.write_bytes(json.dumps({'bytes_sha256':sha or self.digest,'id_edicao':edicao,
            'url_anexo':url or self.item['url_origem'],
            'transport_evidencia':{'finalizado_utc':finalizado}}).encode())

    def _evidencia_no_bucket(self,conteudo:bytes):
        self.bucket.objetos[self.path+'/evidencia.json']=(conteudo,
            {'sha256':sha256(conteudo).hexdigest()},'application/json')

    def test_nova_coleta_da_mesma_versao_mantem_a_evidencia_original(self):
        # Cada rodada recaptura a edição (carimbo de tempo novo na evidência) e grava no
        # mesmo caminho do RAW já arquivado: antes falhava todo dia sem edição nova.
        self._evidencia('2026-12-14T23:15:39+00:00')
        self._executar()
        original=self.bucket.objetos[self.path+'/evidencia.json'][0]
        self._evidencia('2026-12-16T06:44:50+00:00')
        out=self._executar()
        self.assertTrue(out['cloud_gravado'])
        self.assertEqual(len(self.bucket.objetos),2)
        self.assertEqual(self.bucket.objetos[self.path+'/evidencia.json'][0],original)
        self.assertEqual(out['edicoes'][0]['evidencia']['sha256'],sha256(original).hexdigest())
        self.assertTrue(out['edicoes'][0]['evidencia']['preexistente'])

    def test_evidencia_existente_divergente_bloqueia(self):
        casos={'edicao':dict(edicao='CONAB_PROG_2026_10_11'),
               'url':dict(url='https://www.gov.br/conab/outro/@@download/file')}
        for nome,kw in casos.items():
            with self.subTest(nome):
                self.bucket.objetos.clear()
                self._evidencia('2026-12-14T23:15:39+00:00',**kw)
                self._evidencia_no_bucket(self.ev.read_bytes())
                self._evidencia('2026-12-16T06:44:50+00:00')
                with self.assertRaises(ErroArquivoConabGCS):
                    self._executar()

    def test_evidencia_existente_json_invalido_ou_corrompida_bloqueia(self):
        self._evidencia_no_bucket(b'nao-e-json')
        self._evidencia('2026-12-16T06:44:50+00:00')
        with self.assertRaises(ErroArquivoConabGCS):
            self._executar()
        self.bucket.objetos.clear()
        self._evidencia('2026-12-14T23:15:39+00:00')
        self._executar()
        self._evidencia('2026-12-16T06:44:50+00:00')
        self.bucket.corromper=True
        with self.assertRaises(ErroArquivoConabGCS):
            self._executar()

    def test_evidencia_existente_de_outra_versao_bloqueia(self):
        self._evidencia('2026-12-14T23:15:39+00:00',sha='1'*64)
        self.bucket.objetos[self.path+'/evidencia.json']=(self.ev.read_bytes(),
            {'sha256':sha256(self.ev.read_bytes()).hexdigest()},'application/json')
        self._evidencia('2026-12-16T06:44:50+00:00')
        with self.assertRaises(ErroArquivoConabGCS):
            self._executar()

    def test_objeto_corrompido_no_bucket_bloqueia_sucesso(self):
        self.bucket.corromper=True
        with self.assertRaises(ErroArquivoConabGCS):
            self._executar()

    def test_objeto_antigo_mesmo_path_digest_diferente_bloqueia(self):
        self.bucket.objetos[self.path+'/raw.xlsx']=(b'outro',
                                      {'sha256':'0'*64},'application/octet-stream')
        with self.assertRaises(ErroArquivoConabGCS):
            self._executar()

    def test_bucket_ou_prefixo_estranho_recusado(self):
        with self.assertRaises(ErroArquivoConabGCS):
            _guardar(self.bucket,'gs://other/nivon/conab/progresso/v1/a.xlsx',
                b'xyz',sha=sha256(b'xyz').hexdigest(),mime='application/octet-stream',
                metadata={},precondition_failed=JaExistente)

if __name__=='__main__':
    import unittest
    unittest.main()
