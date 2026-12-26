"""Carga BigQuery explícita e idempotente das observações NIVON em JSONL.

Usa ADC/Workload Identity externo; NUNCA lê chaves JSON do repositório.
Sem provisionar projeto/dataset, sem ações em cron; valida custo e schema.
"""
from __future__ import annotations
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryFile
from uuid import uuid4

from .nucleo.periodo import observacao_anterior_ao_inicio

PROJECT=re.compile(r"^[a-z][a-z0-9-]{4,61}[a-z0-9]$")
DATASET=re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,255}$")
SHA=re.compile(r"^[a-f0-9]{64}$")
COLS=("dataset_id","identidade","fingerprint","referencia","competencia",
      "publicacao","coletado_em","unidade","valor","campos","snapshot_id","natureza")
MAX_BYTES=150_000_000
MAX_ROWS=150000
# BigQuery cobra no mínimo 10 MB por tabela referenciada: MERGE (destino + stage) = 20 MB mínimos.
# 50 MB dá folga sem sair do gratuito (~18 fontes x 5 janelas/dia x 20 MB ~ 54 GB/mês de 1 TB).
LIMITE_MERGE_BYTES=50_000_000
MIB=1_048_576
MINIMO_FATURADO=20*MIB  # BigQuery cobra no mínimo 10 MB por tabela lida (destino + staging)
# Um dia sozinho acima do teto (10/12/2026: 2023-01-01 concentra ~26 mil linhas anuais da CONAB e
# estima 57,6 MB para qualquer fonte, pois o dry-run não enxerga o corte por cluster): esse MERGE de
# um dia usa um teto próprio, fixo, também imposto pelo BigQuery (maximum_bytes_billed). Acima dele
# a carga segue bloqueada. ~10 desses por dia = ~40 GB/mês, dentro do 1 TB gratuito.
LIMITE_MERGE_DIA_BYTES=128*MIB

class ErroCargaBigQuery(ValueError):
    pass

def planejar_carga(*,arquivo,project_id,dataset_id,max_bytes_billed=LIMITE_MERGE_BYTES):
    if not isinstance(project_id,str) or not PROJECT.fullmatch(project_id):
        raise ErroCargaBigQuery("project_id fora do formato permitido")
    if not isinstance(dataset_id,str) or not DATASET.fullmatch(dataset_id):
        raise ErroCargaBigQuery("dataset_id fora do formato permitido")
    if type(max_bytes_billed) is not int or not 1_000_000<=max_bytes_billed<=100_000_000:
        raise ErroCargaBigQuery("limite de bytes faturaveis invalido")
    path=Path(arquivo)
    if path.is_symlink() or not path.is_file() or path.suffix!=".jsonl" or not 1<=path.stat().st_size<=MAX_BYTES:
        raise ErroCargaBigQuery("arquivo ausente, symlink ou acima do limite")
    n=descartadas=0
    seen=set()
    meses={}
    datasets=set()
    menor_referencia=None
    maior_referencia=None
    with path.open(encoding="utf-8") as f:
        for row in f:
            n+=1
            if n>MAX_ROWS:
                raise ErroCargaBigQuery("muitas linhas")
            try:
                obj=json.loads(row)
            except (ValueError,UnicodeError) as exc:
                raise ErroCargaBigQuery("JSONL invalido") from exc
            if not isinstance(obj,dict) or not set(COLS)<=set(obj):
                raise ErroCargaBigQuery("contrato de colunas incompleto")
            if not all(isinstance(obj[k],str) and SHA.fullmatch(obj[k]) for k in ("fingerprint","snapshot_id")):
                raise ErroCargaBigQuery("fingerprint/snapshot invalido")
            ref_txt = obj["referencia"]
            if not isinstance(ref_txt, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", ref_txt):
                raise ErroCargaBigQuery("datas de referencia/publicacao/coleta invalidas")
            try:
                ref = date.fromisoformat(ref_txt)
            except ValueError as exc:
                raise ErroCargaBigQuery("datas de referencia/publicacao/coleta invalidas") from exc
            if observacao_anterior_ao_inicio(obj):
                descartadas += 1
                continue
            key=(obj["dataset_id"],obj["identidade"],obj["fingerprint"])
            if key in seen:
                raise ErroCargaBigQuery("duplicacao em lote")
            seen.add(key)
            datasets.add(obj["dataset_id"])
            if obj["natureza"] not in ("OBSERVADO","INFORMADO","ESTIMADO","PROJETADO","INFERIDO"):
                raise ErroCargaBigQuery("natureza invalida")
            try:
                m=meses.setdefault(ref.strftime('%Y-%m'),[ref,ref])
                m[0],m[1]=min(m[0],ref),max(m[1],ref)
                if menor_referencia is None or ref<menor_referencia:
                    menor_referencia=ref
                if maior_referencia is None or ref>maior_referencia:
                    maior_referencia=ref
                dt = datetime.fromisoformat(obj["coletado_em"].replace("Z","+00:00"))
                if dt.utcoffset() is None:
                    raise ValueError("coleta sem timezone")
                # Data de publicação só com dia (boletim semanal/mensal) é válida e preservada como texto;
                # instante com hora exige fuso.
                if obj["publicacao"] is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}",obj["publicacao"]):
                    pub = datetime.fromisoformat(obj["publicacao"].replace("Z","+00:00"))
                    if pub.utcoffset() is None:
                        raise ValueError("publicacao sem timezone")
            except (ValueError, TypeError, AttributeError, KeyError) as exc:
                raise ErroCargaBigQuery("datas de referencia/publicacao/coleta invalidas") from exc
    return {"tabela":f"{project_id}.{dataset_id}.nivon_observacoes",
         "projeto":project_id,"dataset":dataset_id,"linhas":n-descartadas,
         "linhas_anteriores_ao_inicio":descartadas,
         "referencia_inicio":menor_referencia.isoformat() if menor_referencia else None,
         "referencia_fim":maior_referencia.isoformat() if maior_referencia else None,
         "meses_referencia":[[k,v[0].isoformat(),v[1].isoformat()] for k,v in sorted(meses.items())],
         "datasets_lote":sorted(datasets),
         "arquivo":str(path),"sha256":sha256(path.read_bytes()).hexdigest(),
         "max_bytes_billed":max_bytes_billed,
         "executado":False,"credencial_requerida":"GOOGLE_APPLICATION_CREDENTIALS ou Workload Identity"}

def executar_carga(*,arquivo,project_id,dataset_id,executar=False,
                   max_bytes_billed=LIMITE_MERGE_BYTES,client=None):
    p=planejar_carga(arquivo=arquivo,project_id=project_id,dataset_id=dataset_id,
                    max_bytes_billed=max_bytes_billed)
    if executar is not True:
        raise PermissionError("BIGQUERY_UPLOAD_OFF")
    if not p["linhas"]:
        return {**p, "linhas_enviadas": 0, "dados_publicados": False, "status": "SEM_DADO_NO_PERIODO"}
    # Import tardio evita dependencia GCP em coletores/testes offline.
    try:
        from google.cloud import bigquery
    except ImportError as exc:
        raise RuntimeError("instale extra opcional google-cloud-bigquery; usar ADC") from exc
    cli=client if client is not None else bigquery.Client(project=project_id)
    target=p["tabela"]
    # Validar tabela e dataset existentes. Sem provisionar nuvem automaticamente.
    cli.get_dataset(f"{project_id}.{dataset_id}")
    tabela = cli.get_table(target)
    schema = {f.name: f.field_type.upper() for f in tabela.schema}
    canonicos = {"data_referencia":"DATE","data_coleta":"TIMESTAMP",
                 "data_publicacao":"TIMESTAMP"}
    if not all(schema.get(k)==tipo for k,tipo in canonicos.items()):
        raise ErroCargaBigQuery("tabela BigQuery sem campos temporais canonicos")
    staging=f"{project_id}.{dataset_id}._nivon_stage_{uuid4().hex[:24]}"
    campos=[("dataset_id","STRING"),("identidade","STRING"),("fingerprint","STRING"),
            ("referencia","DATE"),("competencia","STRING"),("publicacao","STRING"),
            ("coletado_em","STRING"),("unidade","STRING"),("valor","STRING"),
            ("campos","JSON"),("snapshot_id","STRING"),("natureza","STRING")]
    # Staging particionado por mês, como o destino: sem partição, cada MERGE relia o staging inteiro e um
    # lote de ~50 MB não cabia no teto em janela nenhuma (IMEA, 12/2026: ~400 MERGEs de um dia por rodada).
    job_config=bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
        schema=[bigquery.SchemaField(k,t) for k,t in campos],
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        time_partitioning=bigquery.TimePartitioning(
            type_=bigquery.TimePartitioningType.MONTH,field="referencia")
    )
    try:
        with open(arquivo,"rb") as fp:
            if p["linhas_anteriores_ao_inicio"]:
                with TemporaryFile() as filtrado:
                    for linha in fp:
                        obj = json.loads(linha)
                        if not observacao_anterior_ao_inicio(obj):
                            filtrado.write(linha)
                    filtrado.seek(0)
                    cli.load_table_from_file(filtrado,staging,job_config=job_config).result(timeout=150)
            else:
                cli.load_table_from_file(fp,staging,job_config=job_config).result(timeout=150)
        inseridos = COLS + ("data_referencia","data_publicacao","data_coleta")
        colunas = ", ".join(inseridos)
        valores = (["CAST(S.referencia AS STRING)" if k=="referencia" else "S."+k for k in COLS] + [
            "CAST(S.referencia AS DATE)",
            "CAST(S.publicacao AS TIMESTAMP)",
            "CAST(S.coletado_em AS TIMESTAMP)",
        ])
        # Janela por ano; se o ano sozinho passar do teto (o ano corrente concentra as
        # observações de todas as fontes), desce para um MERGE por mês com dado no lote. O
        # filtro de partição do destino limita o scan à janela, e o staging entra filtrado
        # pela mesma janela: sem isso, linhas de fora seriam "não encontradas" e inseridas em
        # duplicidade. Destino restrito às fontes do lote (cluster dataset_id): o dry-run não
        # enxerga o corte por cluster, a cobrança real sim. MERGE só insere o que falta:
        # repetir após falha no meio é seguro.
        on=" AND ".join(f"T.{k}=S.{k}" for k in ("dataset_id","identidade","fingerprint"))
        on+=(" AND T.data_referencia = CAST(S.referencia AS DATE)"
             " AND T.data_referencia BETWEEN @ref_inicio AND @ref_fim"
             " AND T.dataset_id IN UNNEST(@datasets)")
        sql=(f"MERGE `{target}` T USING (SELECT * FROM `{staging}`"
             " WHERE CAST(referencia AS DATE) BETWEEN @ref_inicio AND @ref_fim) S"
             f" ON {on} WHEN NOT MATCHED THEN INSERT ({colunas}) VALUES ("+
             ", ".join(valores)+")")

        def params(de,ate):
            return [bigquery.ScalarQueryParameter("ref_inicio","DATE",de),
                    bigquery.ScalarQueryParameter("ref_fim","DATE",ate),
                    bigquery.ArrayQueryParameter("datasets","STRING",p["datasets_lote"])]

        def ensaiar(de,ate):
            # Dry-run BigQuery não modifica dados e deve estimar o custo antes do MERGE.
            estimativa=bigquery.QueryJobConfig(
                dry_run=True,use_query_cache=False,query_parameters=params(de,ate))
            estimado=getattr(cli.query(sql,job_config=estimativa),"total_bytes_processed",None)
            if type(estimado) is not int or estimado<0:
                raise ErroCargaBigQuery("dry-run sem estimativa de bytes; MERGE bloqueado")
            # Cobrança arredonda para MB inteiro por tabela (mín. 10 MB cada): comparar o teto
            # com o faturável, não com o lido, para bloquear antes em vez de falhar no meio.
            return estimado,max(-(-estimado//MIB)*MIB+MIB,MINIMO_FATURADO)

        teto_dia=max(p["max_bytes_billed"],min(LIMITE_MERGE_DIA_BYTES,2*p["max_bytes_billed"]))
        dias_teto_proprio=set()  # só os dias que passaram do teto normal usam o teto de um dia

        def merge(de,ate):
            teto=teto_dia if (de,ate) in dias_teto_proprio else p["max_bytes_billed"]
            cfg=bigquery.QueryJobConfig(
                maximum_bytes_billed=teto,query_parameters=params(de,ate))
            cli.query(sql,job_config=cfg).result(timeout=150)

        def em_dias(de,ate,estimado,faturavel):
            # Subjanelas reduzem as linhas de origem elegíveis ao MERGE. A partição
            # mensal do destino ainda pode ser lida inteira. O dry-run mantém o
            # limite de custo e bloqueia a carga se nem a menor janela couber.
            if faturavel<=p["max_bytes_billed"]:
                return [(de,ate,estimado)]
            if de>=ate and faturavel<=teto_dia:
                dias_teto_proprio.add((de,ate))
                return [(de,ate,estimado)]
            if de>=ate:
                raise ErroCargaBigQuery(
                    f"MERGE bloqueado por custo: {estimado} bytes estimados ({de.isoformat()})")
            meio=de+timedelta(days=(ate-de).days//2)
            fim=meio+timedelta(days=1)
            return em_dias(de,meio,*ensaiar(de,meio))+em_dias(fim,ate,*ensaiar(fim,ate))

        por_ano={}
        for _,de,ate in p["meses_referencia"]:
            por_ano.setdefault(de[:4],[]).append((date.fromisoformat(de),date.fromisoformat(ate)))
        bytes_estimados,janelas=0,[]
        for ano,meses in sorted(por_ano.items()):
            de,ate=meses[0][0],meses[-1][1]
            estimado,faturavel=ensaiar(de,ate)
            if faturavel<=p["max_bytes_billed"]:
                partes=[(de,ate,estimado)]
            elif len(meses)==1:  # já é um mês só: desce para dias
                partes=em_dias(de,ate,estimado,faturavel)
            else:
                partes=[]
                for mde,mate in meses:
                    partes+=em_dias(mde,mate,*ensaiar(mde,mate))
            for de,ate,estimado in partes:
                merge(de,ate)
                bytes_estimados+=estimado
                janelas.append(f"{de.isoformat()}..{ate.isoformat()}")
        p.update({"executado":True,"projeto":project_id,"linhas_enviadas":p["linhas"],
                  "bytes_estimados":bytes_estimados,
                  "particoes_referencia":[p["referencia_inicio"],p["referencia_fim"]],
                  "janelas_merge":janelas,
                  "nuvem":"BIGQUERY","dados_publicados":False})
    finally:
        cli.delete_table(staging,not_found_ok=True)
    return p

def main(argv=None):
    import argparse
    parser=argparse.ArgumentParser(description="NIVON: stage JSONL -> BigQuery")
    parser.add_argument("--arquivo",required=True)
    parser.add_argument("--projeto",required=True)
    parser.add_argument("--dataset",required=True)
    parser.add_argument("--executar",action="store_true")
    args=parser.parse_args(argv)
    kwargs={"arquivo":args.arquivo,"project_id":args.projeto,"dataset_id":args.dataset}
    out=(executar_carga(**kwargs,executar=True) if args.executar else planejar_carga(**kwargs))
    print(json.dumps(out,ensure_ascii=False,indent=2))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
