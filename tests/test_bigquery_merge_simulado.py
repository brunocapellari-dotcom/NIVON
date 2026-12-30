"""Execução simulada do MERGE BigQuery: confirma SQL, schema e cleanup."""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from nivon.carga_bigquery_fontes import executar_carga, ErroCargaBigQuery


class FakeJob:
    def __init__(self,bytes_processados=1024):
        self.total_bytes_processed=bytes_processados
    def result(self,timeout=None):
        return self


class FakeClient:
    def __init__(self,bytes_processados=1024):
        self.sql=None
        self.stage_bytes=0
        self.deleted=False
        self.bytes_processados=bytes_processados
        self.queries=[]
    def get_dataset(self, ref):
        assert ref=="nivon-data.agro"
    def get_table(self, ref):
        assert ref=="nivon-data.agro.nivon_observacoes"
        schema=[types.SimpleNamespace(name=n,field_type=t)
                for n,t in (("data_referencia","DATE"),
                            ("data_coleta","TIMESTAMP"),
                            ("data_publicacao","TIMESTAMP"))]
        return types.SimpleNamespace(schema=schema)
    def load_table_from_file(self, fileobj, table, job_config=None):
        payload = fileobj.read()
        self.stage_bytes=len(payload)
        self.referencias_stage = [json.loads(linha)["referencia"] for linha in payload.splitlines()]
        assert self.stage_bytes>0 and "._nivon_stage_" in table
        self.load_config = job_config
        return FakeJob()
    def query(self, sql, job_config=None):
        self.sql=sql
        assert job_config is not None
        self.queries.append(job_config)
        if getattr(job_config,"dry_run",False):
            b=self.bytes_processados
            return FakeJob(b(job_config) if callable(b) else b)
        return FakeJob()
    def delete_table(self, name, not_found_ok=False):
        assert not_found_ok
        self.deleted=True


def modulos_gcp():
    bigquery=types.ModuleType("google.cloud.bigquery")
    bigquery.SourceFormat=types.SimpleNamespace(NEWLINE_DELIMITED_JSON="JSONL")
    bigquery.WriteDisposition=types.SimpleNamespace(WRITE_TRUNCATE="WRITE_TRUNCATE")
    bigquery.LoadJobConfig=lambda **kw: types.SimpleNamespace(**kw)
    bigquery.QueryJobConfig=lambda **kw: types.SimpleNamespace(**kw)
    bigquery.SchemaField=lambda name,t: types.SimpleNamespace(name=name,field_type=t)
    bigquery.TimePartitioning=lambda **kw: types.SimpleNamespace(**kw)
    bigquery.TimePartitioningType=types.SimpleNamespace(MONTH="MONTH")
    bigquery.ScalarQueryParameter=lambda name,t,value: types.SimpleNamespace(name=name,type_=t,value=value)
    bigquery.ArrayQueryParameter=lambda name,t,values: types.SimpleNamespace(name=name,type_=t,value=values)
    cloud=types.ModuleType("google.cloud")
    cloud.bigquery=bigquery
    google=types.ModuleType("google")
    google.cloud=cloud
    return {"google":google,"google.cloud":cloud,"google.cloud.bigquery":bigquery}


class BigQueryMERGETest(unittest.TestCase):
    def test_merge_temporal_e_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"stage.jsonl"
            row={
                "dataset_id":"ARG_BCRA_V1","identidade":"BCRA_1|2026-10-01",
                "fingerprint":"a"*64,"referencia":"2026-10-01",
                "competencia":None,"publicacao":None,
                "coletado_em":"2026-10-23T03:22:18+00:00",
                "unidade":None,"valor":"42","campos":{"x":42},
                "snapshot_id":"b"*64,"natureza":"INFORMADO"}
            p.write_text(json.dumps(row)+"\n",encoding="utf-8")
            client=FakeClient()
            with patch.dict(sys.modules,modulos_gcp()):
                result=executar_carga(arquivo=p,project_id="nivon-data",
                  dataset_id="agro",executar=True,client=client)
            self.assertTrue(result["executado"])
            self.assertTrue(client.deleted)
            self.assertIn("data_referencia",client.sql)
            self.assertIn("CAST(S.referencia AS DATE)",client.sql)
            self.assertIn("CAST(S.coletado_em AS TIMESTAMP)",client.sql)
            self.assertIn("MERGE `nivon-data.agro.nivon_observacoes`",client.sql)
            self.assertIn("fingerprint",client.sql)
            self.assertIn("T.data_referencia BETWEEN @ref_inicio AND @ref_fim",client.sql)
            self.assertIn("T.data_referencia = CAST(S.referencia AS DATE)",client.sql)
            self.assertEqual(result["referencia_inicio"],"2026-10-01")
            self.assertEqual(result["referencia_fim"],"2026-10-01")
            self.assertEqual(result["bytes_estimados"],1024)
            self.assertEqual(len(client.queries),2)
            self.assertTrue(client.queries[0].dry_run)
            self.assertEqual(client.queries[1].maximum_bytes_billed,50_000_000)
            self.assertGreaterEqual(client.queries[1].maximum_bytes_billed,20_971_520)  # mínimo cobrado no MERGE
            self.assertEqual(
                {p.name for p in client.queries[1].query_parameters},
                {"ref_inicio","ref_fim","datasets"})



    def test_dry_run_acima_do_limite_bloqueia_e_limpa_stage(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"stage.jsonl"
            row={
                "dataset_id":"BR_CCEE_PLD_HORARIO","identidade":"2026|NORDESTE|23|00",
                "fingerprint":"a"*64,"referencia":"2026-10-23",
                "competencia":"202610","publicacao":None,
                "coletado_em":"2026-10-23T04:00:00+00:00",
                "unidade":"R$/MWh","valor":"60",
                "campos":{"submercado":"NORDESTE"},"snapshot_id":"b"*64,
                "natureza":"INFORMADO"}
            p.write_text(json.dumps(row)+"\n",encoding="utf-8")
            # um dia só: acima do teto de um dia (100 MB, decisão de 11/12/2026) bloqueia
            for estimate in (100_000_001,None):
                with self.subTest(estimate=estimate):
                    client=FakeClient(bytes_processados=estimate)
                    with patch.dict(sys.modules,modulos_gcp()):
                        with self.assertRaises(ErroCargaBigQuery):
                            executar_carga(arquivo=p,project_id="nivon-data",
                               dataset_id="agro",executar=True,client=client)
                    self.assertTrue(client.deleted)
                    self.assertEqual(len(client.queries),1)
                    self.assertTrue(client.queries[0].dry_run)

    def test_carga_de_varios_anos_faz_um_merge_por_ano_com_staging_filtrado(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"stage.jsonl"
            base={"dataset_id":"X_HIST","fingerprint":"a"*64,"competencia":None,"publicacao":None,
                  "coletado_em":"2026-12-07T10:00:00+00:00","unidade":"t","valor":"1",
                  "campos":{},"snapshot_id":"b"*64,"natureza":"INFORMADO"}
            refs=("2009-12-31","2010-01-01","2010-05-01","2026-09-01")
            p.write_text("".join(json.dumps({**base,"identidade":f"s|{r}","referencia":r})+"\n"
                                 for r in refs),encoding="utf-8")
            client=FakeClient()
            with patch.dict(sys.modules,modulos_gcp()):
                result=executar_carga(arquivo=p,project_id="nivon-data",
                  dataset_id="agro",executar=True,client=client)
            # um MERGE por ano com dado, janela do 1º ao último dia com dado naquele ano
            self.assertEqual(result["janelas_merge"],["2010-01-01..2010-05-01","2026-09-01..2026-09-01"])
            self.assertEqual(client.referencias_stage, list(refs[1:]))
            self.assertEqual(result["linhas_anteriores_ao_inicio"], 1)
            self.assertEqual(len(client.queries),4)
            janela={q.name:q.value for q in client.queries[1].query_parameters}
            self.assertEqual(janela["datasets"],["X_HIST"])
            self.assertIn("T.dataset_id IN UNNEST(@datasets)",client.sql)
            self.assertIn("WHERE CAST(referencia AS DATE) BETWEEN @ref_inicio AND @ref_fim) S",client.sql)
            self.assertEqual(result["bytes_estimados"],2*1024)
            self.assertTrue(client.deleted)

            p.write_text(p.read_text(encoding="utf-8").splitlines()[0] + "\n", encoding="utf-8")
            sem_dados = FakeClient()
            result = executar_carga(arquivo=p, project_id="nivon-data", dataset_id="agro",
                                     executar=True, client=sem_dados)
            self.assertEqual(result["status"], "SEM_DADO_NO_PERIODO")
            self.assertEqual(result["linhas_enviadas"], 0)
            self.assertEqual(sem_dados.stage_bytes, 0)
            self.assertFalse(sem_dados.queries)

    def test_ano_acima_do_teto_desce_para_meses(self):
        # caso real de 07/12/2026: só 2026 da tabela passava de 50 MB num MERGE
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"stage.jsonl"
            base={"dataset_id":"X","fingerprint":"a"*64,"competencia":None,"publicacao":None,
                  "coletado_em":"2026-12-07T10:00:00+00:00","unidade":"t","valor":"1",
                  "campos":{},"snapshot_id":"b"*64,"natureza":"INFORMADO"}
            refs=("2025-12-31","2026-01-05","2026-01-20","2026-11-02")
            p.write_text("".join(json.dumps({**base,"identidade":f"s|{r}","referencia":r})+"\n"
                                 for r in refs),encoding="utf-8")

            def custo(cfg):  # 60 MB por janela de mais de um mês; 5 MB por mês
                v={q.name:q.value for q in cfg.query_parameters}
                return 60_000_000 if (v["ref_fim"]-v["ref_inicio"]).days>31 else 5_000_000
            client=FakeClient(bytes_processados=custo)
            with patch.dict(sys.modules,modulos_gcp()):
                result=executar_carga(arquivo=p,project_id="nivon-data",
                  dataset_id="agro",executar=True,client=client)
            self.assertEqual(result["janelas_merge"],["2025-12-31..2025-12-31","2026-01-05..2026-01-20",
                                                      "2026-11-02..2026-11-02"])
            reais=[c for c in client.queries if not getattr(c,"dry_run",False)]
            self.assertEqual(len(reais),3)
            self.assertTrue(all(c.maximum_bytes_billed==50_000_000 for c in reais))

        with tempfile.TemporaryDirectory() as d:  # mês e dia sozinhos acima dos tetos: bloqueia sem MERGE
            p=Path(d)/"stage.jsonl"
            p.write_text("".join(json.dumps({**base,"identidade":f"s|{r}","referencia":r})+"\n"
                                 for r in ("2026-01-05","2026-03-01")),encoding="utf-8")
            client=FakeClient(bytes_processados=120_000_000)
            with patch.dict(sys.modules,modulos_gcp()), self.assertRaisesRegex(ErroCargaBigQuery,"2026-01"):
                executar_carga(arquivo=p,project_id="nivon-data",dataset_id="agro",executar=True,client=client)
            self.assertFalse([c for c in client.queries if not getattr(c,"dry_run",False)])
            self.assertTrue(client.deleted)

    def test_staging_grande_nao_e_relido_inteiro_em_cada_janela(self):
        # caso real de 20 a 23/12/2026: zip do IMEA com 49,6 MB de staging sem partição. Relido inteiro
        # em cada MERGE, nenhuma janela cabia em 50 MB e a carga virava um MERGE por dia (~400 por rodada),
        # estourava os 840 s e recomeçava do zero: nada depois de 05/2024 chegava ao banco.
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"stage.jsonl"
            base={"dataset_id":"X","fingerprint":"a"*64,"competencia":None,"publicacao":None,
                  "coletado_em":"2026-12-22T10:00:00+00:00","unidade":"t","valor":"1",
                  "campos":{},"snapshot_id":"b"*64,"natureza":"INFORMADO"}
            refs=[f"{ano}-{mes:02d}-{dia:02d}" for ano in (2023,2024) for mes in range(1,13) for dia in (2,15,28)]
            p.write_text("".join(json.dumps({**base,"identidade":f"s|{r}","referencia":r})+"\n"
                                 for r in refs),encoding="utf-8")

            def custo(cfg):  # destino: 1 MB por mês da janela; staging: só os meses da janela, se particionado
                v={q.name:q.value for q in cfg.query_parameters}
                de,ate=v["ref_inicio"],v["ref_fim"]
                meses=(ate.year-de.year)*12+ate.month-de.month+1
                particao=getattr(client.load_config,"time_partitioning",None)
                por_data=particao is not None and (particao.type_,particao.field)==("MONTH","referencia")
                return meses*1_000_000+(49_633_196*meses//24 if por_data else 49_633_196)
            client=FakeClient(bytes_processados=custo)
            with patch.dict(sys.modules,modulos_gcp()):
                result=executar_carga(arquivo=p,project_id="nivon-data",
                  dataset_id="agro",executar=True,client=client)
            self.assertEqual(result["janelas_merge"],["2023-01-02..2023-12-28","2024-01-02..2024-12-28"])
            tipos={c.name:c.field_type for c in client.load_config.schema}
            self.assertEqual(tipos["referencia"],"DATE")  # coluna de partição do staging
            # no destino, `referencia` continua texto AAAA-MM-DD
            self.assertIn("CAST(S.referencia AS STRING)",client.sql)

    def test_mes_acima_do_teto_desce_para_dias(self):
        # caso real de 10/12/2026: 2023-01 sozinho estimava 58 MB e bloqueava conab, usda e notícias
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"stage.jsonl"
            base={"dataset_id":"X","fingerprint":"a"*64,"competencia":None,"publicacao":None,
                  "coletado_em":"2026-12-10T10:00:00+00:00","unidade":"t","valor":"1",
                  "campos":{},"snapshot_id":"b"*64,"natureza":"INFORMADO"}
            refs=("2023-01-01","2023-01-31")
            p.write_text("".join(json.dumps({**base,"identidade":f"s|{r}","referencia":r})+"\n"
                                 for r in refs),encoding="utf-8")

            def custo(cfg):  # ~1,9 MB por dia da janela: o mês passa do teto, metade dele não
                v={q.name:q.value for q in cfg.query_parameters}
                return 1_900_000*((v["ref_fim"]-v["ref_inicio"]).days+1)
            client=FakeClient(bytes_processados=custo)
            with patch.dict(sys.modules,modulos_gcp()):
                result=executar_carga(arquivo=p,project_id="nivon-data",
                  dataset_id="agro",executar=True,client=client)
            self.assertEqual(result["janelas_merge"],["2023-01-01..2023-01-16","2023-01-17..2023-01-31"])
            reais=[c for c in client.queries if not getattr(c,"dry_run",False)]
            self.assertEqual(len(reais),2)
            self.assertTrue(all(c.maximum_bytes_billed==50_000_000 for c in reais))

    def test_dia_sozinho_acima_do_teto_usa_teto_de_um_dia(self):
        # caso real de 10/12/2026: 2023-01-01 sozinho estimava 57,6 MB (linhas anuais da CONAB)
        # e bloqueava conab, secex, usda, Paranaguá e histórico informado
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"stage.jsonl"
            base={"dataset_id":"X","fingerprint":"a"*64,"competencia":None,"publicacao":None,
                  "coletado_em":"2026-12-10T10:00:00+00:00","unidade":"t","valor":"1",
                  "campos":{},"snapshot_id":"b"*64,"natureza":"INFORMADO"}
            p.write_text("".join(json.dumps({**base,"identidade":f"s|{r}","referencia":r})+"\n"
                                 for r in ("2023-01-01","2023-03-01")),encoding="utf-8")

            def custo(cfg):  # o dia 01/01 pesa 57,6 MB; o resto, 1 MB por dia
                v={q.name:q.value for q in cfg.query_parameters}
                dias=(v["ref_fim"]-v["ref_inicio"]).days+1
                return dias*1_000_000+(56_603_638 if v["ref_inicio"].isoformat()=="2023-01-01" else 0)
            client=FakeClient(bytes_processados=custo)
            with patch.dict(sys.modules,modulos_gcp()):
                result=executar_carga(arquivo=p,project_id="nivon-data",
                  dataset_id="agro",executar=True,client=client)
            self.assertEqual(result["janelas_merge"],["2023-01-01..2023-01-01","2023-03-01..2023-03-01"])
            reais={next(q.value for q in c.query_parameters if q.name=="ref_inicio").isoformat():
                   c.maximum_bytes_billed for c in client.queries if not getattr(c,"dry_run",False)}
            # só o dia pesado usa o teto próprio (100 MB, imposto pelo BigQuery); o resto segue em 50 MB
            self.assertEqual(reais,{"2023-01-01":100_000_000,"2023-03-01":50_000_000})

        with tempfile.TemporaryDirectory() as d:  # dia sozinho acima do teto de um dia: bloqueia
            p=Path(d)/"stage.jsonl"
            p.write_text(json.dumps({**base,"identidade":"s","referencia":"2023-01-01"})+"\n",encoding="utf-8")
            client=FakeClient(bytes_processados=99_000_000)
            with patch.dict(sys.modules,modulos_gcp()), self.assertRaisesRegex(ErroCargaBigQuery,"custo"):
                executar_carga(arquivo=p,project_id="nivon-data",dataset_id="agro",executar=True,client=client)
            self.assertFalse([c for c in client.queries if not getattr(c,"dry_run",False)])
            self.assertTrue(client.deleted)

    def test_arredondamento_da_cobranca_bloqueia_antes_do_merge(self):
        # caso real de 07/12/2026 (49,9 MB lidos viram 48 MiB cobrados), levado ao teto de um dia de
        # 11/12/2026: 99,9 MB lidos viram 97 MiB (101.711.872 bytes) cobrados, acima dos 100 MB
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"stage.jsonl"
            row={"dataset_id":"X","identidade":"i","fingerprint":"a"*64,"referencia":"2026-10-01",
                 "competencia":None,"publicacao":None,"coletado_em":"2026-10-23T03:22:18+00:00",
                 "unidade":None,"valor":"1","campos":{},"snapshot_id":"b"*64,"natureza":"INFORMADO"}
            p.write_text(json.dumps(row)+"\n",encoding="utf-8")
            client=FakeClient(bytes_processados=99_900_000)
            with patch.dict(sys.modules,modulos_gcp()), self.assertRaises(ErroCargaBigQuery):
                executar_carga(arquivo=p,project_id="nivon-data",
                               dataset_id="agro",executar=True,client=client)
            self.assertTrue(all(c.dry_run for c in client.queries))  # nenhum MERGE real
            self.assertTrue(client.deleted)

if __name__=="__main__":
    unittest.main()
