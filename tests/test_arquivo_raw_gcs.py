"""RAW GCS: integridade, imutabilidade e idempotência sem rede."""
import base64
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime,timezone

from nivon.ingestao_fontes_reais import gravar_lote
from nivon.arquivo_raw_gcs import (
    preparar_manifesto,arquivar_gcs,ErroArquivoCloud
)


class Blob:
    def __init__(self,bucket,key):
        self.bucket=bucket
        self.key=key
        self.metadata=None
    def upload_from_filename(self,path,*,content_type,if_generation_match,checksum,timeout):
        assert if_generation_match==0 and checksum=="crc32c"
        self.bucket.existing[self.key]=(Path(path).read_bytes(),dict(self.metadata))


class Stored:
    def __init__(self,raw,metadata):
        self.size=len(raw)
        self.metadata=metadata
        self.md5_hash=base64.b64encode(hashlib.md5(raw,usedforsecurity=False).digest()).decode()


class BlobRepetido(Blob):
    """1º envio grava, a resposta se perde e a repetição recebe 412 (if_generation_match=0)."""
    def upload_from_filename(self,path,**kw):
        super().upload_from_filename(path,**kw)
        raise RuntimeError("412 PRECONDITION_FAILED")


class BlobCorrida(Blob):
    """Outro processo gravou conteúdo diferente com metadados iguais: tem de continuar falhando."""
    def upload_from_filename(self,path,**kw):
        self.bucket.existing[self.key]=(b"X"*Path(path).stat().st_size,dict(self.metadata))
        raise RuntimeError("412 PRECONDITION_FAILED")


class Bucket:
    def __init__(self):
        self.existing={}
    def blob(self,key):
        return Blob(self,key)
    def get_blob(self,key):
        tup=self.existing.get(key)
        return Stored(*tup) if tup else None


class Client:
    def __init__(self):
        self.value=Bucket()
    def bucket(self,name):
        assert name=="nivon-raw-archive"
        return self.value


class ArquivoRawTest(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.db=self.root/"stage.sqlite"
        self.raw=self.root/"raw"
        self.payload=b'{"results":[{"value":1}]}'
        self.record=gravar_lote(
           banco=self.db,diretorio_bruto=self.raw,
           dataset_id="ARG_BCRA_V1",
           origem="https://api.bcra.gob.ar/estadisticas/v4.0/Monetarias/1",
           raw=self.payload,tipo="application/json",
           coletado_em=datetime(2026,10,23,tzinfo=timezone.utc),
           registros=[],estado="RAW_RECEIVED")

    def test_end_to_end_manifesto_gcs_idempotencia(self):
        manifest=preparar_manifesto(banco=self.db,raw_dir=self.raw,bucket="nivon-raw-archive")
        self.assertEqual(manifest["quantidade"],1)
        self.assertEqual(manifest["objetos"][0]["sha256"],self.record["sha256"])
        client=Client()
        with self.assertRaises(PermissionError):
            arquivar_gcs(banco=self.db,raw_dir=self.raw,bucket="nivon-raw-archive")
        a=arquivar_gcs(banco=self.db,raw_dir=self.raw,bucket="nivon-raw-archive",
                      client=client,executar=True)
        b=arquivar_gcs(banco=self.db,raw_dir=self.raw,bucket="nivon-raw-archive",
                      client=client,executar=True)
        self.assertEqual((a["novos"],b["ja_existiam"]),(1,1))
        self.assertEqual(len(client.value.existing),1)
        self.assertTrue(a["executado"])
        self.assertFalse(a["bigquery_executado"])

    def test_412_da_repeticao_conta_so_se_o_objeto_e_este_raw(self):
        client=Client()
        client.value.blob=lambda key:BlobRepetido(client.value,key)
        a=arquivar_gcs(banco=self.db,raw_dir=self.raw,bucket="nivon-raw-archive",client=client,executar=True)
        self.assertEqual((a["novos"],a["ja_existiam"]),(1,0))
        outro=Client()
        outro.value.blob=lambda key:BlobCorrida(outro.value,key)
        with self.assertRaises(ErroArquivoCloud):
            arquivar_gcs(banco=self.db,raw_dir=self.raw,bucket="nivon-raw-archive",client=outro,executar=True)
        nada=Client()
        def falha(path,**kw):
            raise RuntimeError("403")
        nada.value.blob=lambda key:type("B",(Blob,),{"upload_from_filename":lambda self,p,**kw:falha(p)})(nada.value,key)
        with self.assertRaises(ErroArquivoCloud):
            arquivar_gcs(banco=self.db,raw_dir=self.raw,bucket="nivon-raw-archive",client=nada,executar=True)

    def test_rejeitar_fraude_e_tampering(self):
        client=Client()
        m=preparar_manifesto(banco=self.db,raw_dir=self.raw,bucket="nivon-raw-archive")
        blob=m["objetos"][0]["objeto"]
        client.value.existing[blob]=(b"WRONG",{"sha256":self.record["sha256"]})
        with self.assertRaises(ErroArquivoCloud):
            arquivar_gcs(banco=self.db,raw_dir=self.raw,bucket="nivon-raw-archive",
                         client=client,executar=True)
        Path(self.record["arquivo_raw"]).write_bytes(b"MUTATED")
        with self.assertRaises(ErroArquivoCloud):
            preparar_manifesto(banco=self.db,raw_dir=self.raw,bucket="nivon-raw-archive")
        for bucket in ("http://localhost","GOOGLE_SECRET",".abc","not/valid","gg"):
            with self.subTest(bucket=bucket),self.assertRaises(ErroArquivoCloud):
                preparar_manifesto(banco=self.db,raw_dir=self.raw,bucket=bucket)


class MD5SoParaIntegridade(unittest.TestCase):
    """MD5 só confere integridade do GCS; toda chamada declara usedforsecurity=False (Bandit B324)."""
    def test_todo_md5_declara_que_nao_e_seguranca(self):
        import re
        raiz=Path(__file__).resolve().parents[1]
        # Arquivo inteiro (chamada quebrada em várias linhas) e espaços livres em volta do "=".
        chamada=re.compile(r"hashlib\.md5\((?![^)]*usedforsecurity\s*=\s*False)[^)]*\)")
        faltando=[]
        for pasta in ("src","scripts","tests"):
            for a in sorted((raiz/pasta).rglob("*.py")):
                texto=a.read_text(encoding="utf-8")
                faltando+=[f"{a.relative_to(raiz)}:{texto.count(chr(10),0,m.start())+1}"
                           for m in chamada.finditer(texto)]
        self.assertEqual(faltando,[])

if __name__=="__main__":
    unittest.main()
