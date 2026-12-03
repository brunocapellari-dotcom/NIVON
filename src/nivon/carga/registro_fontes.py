"""Registro das fontes do coletor `nivon-coletor` (primeira meta: 4 fontes).

Fica em `nivon.carga` para não colidir com os subpacotes de `nivon.fontes` (F2).

Cada fonte reaproveita, sem reescrever, o pipeline que já roda no GitHub
Actions: mesmos módulos e argumentos dos workflows `ptax-bcb-direto-gcp`,
`antt-ferrovia-gcp`, `conab-gcp-operacao` e `fontes-agro-gcp`.
A lista de fontes ativas deve bater com `config/fontes.yaml` (teste).
Bruto com hash, carga idempotente e readback ficam com esses pipelines.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path


@dataclass(frozen=True)
class Contexto:
    projeto: str
    dataset: str
    bucket: str
    trabalho: Path
    ano: int


@dataclass(frozen=True)
class Fonte:
    nome: str
    descricao: str
    etapas: object  # Callable[[Contexto], list[list[str]]]
    intervalo: timedelta  # só roda se a última execução OK for mais antiga
    env: dict = field(default_factory=dict)


def _py(*args):
    return [sys.executable, "-m", *map(str, args)]


def _ptax(c):
    # O payload OData não é preservado byte a byte (origem_sha256=None no script).
    return [_py("scripts.ptax_bcb_bigquery_direto", "--arquivo", c.trabalho / "ptax.jsonl",
                "--dias", 10, "--carregar")]


def _antt(c):
    return [_py("nivon.antt_gcp_pipeline", "--staging", c.trabalho / "antt",
                "--projeto", c.projeto, "--dataset", c.dataset, "--bucket", c.bucket,
                "--inicio", c.ano - 1, "--fim", c.ano, "--live")]


def _conab(c):
    banco, raw, stage = c.trabalho / "conab.sqlite", c.trabalho / "conab_raw", c.trabalho / "conab.jsonl"
    # conab_execucao_edicao exige a pasta RAW já existente e privada (0700);
    # o workflow antigo criava a pasta antes; a verificação do módulo é mantida.
    raw.mkdir(mode=0o700, exist_ok=True)
    os.chmod(raw, 0o700)  # mkdir respeita umask e não corrige pasta já existente
    return [
        # Sem --aplicar: só verifica a tabela existente, nunca cria.
        _py("nivon.conab_gcp_schema", "--projeto", c.projeto, "--dataset", c.dataset),
        _py("nivon.conab_incremental", "--banco", banco, "--pasta-raw", raw, "--quantidade", 2,
            "--executar", "--direitos-consulta", "--direitos-coleta", "--direitos-armazenamento"),
        _py("nivon.conab_gcs_archive", "--banco", banco, "--pasta-raw", raw, "--bucket", c.bucket,
            "--executar", "--direitos-armazenamento", "--custos-autorizados"),
        _py("nivon.agro_bigquery_stage", "--banco", banco, "--saida", stage),
        _py("nivon.agro_bigquery_loader", "--arquivo", stage, "--projeto", c.projeto,
            "--dataset", c.dataset, "--executar", "--custos-autorizados",
            "--armazenamento-autorizado", "--licencas-conferidas"),
    ]


def _selic(c):
    # Meta Selic Copom (SGS 432) -> nivon_observacoes, com RAW por SHA no GCS e readback.
    return [_py("nivon.sgs11_gcp", "--executar", "--serie", 432, "--base", c.trabalho / "sgs432")]


def _ana(c):
    # Cotas das 4 estações do boletim; credenciais via Secret Manager (--set-secrets no deploy).
    return [_py("nivon.ana_gcp", "--executar", "--base", c.trabalho / "ana")]


def _agro(c, fonte, *extra):
    return _py("scripts.coletar_agro_google_cloud", "--fonte", fonte,
               "--base", c.trabalho / "agro" / fonte, "--executar", "--gcs", *extra)


def _cepea(c):
    # CEPEA CC BY-NC: direito_uso=uso_interno_ia (config/fontes.yaml); nunca no modo externo.
    return [_agro(c, f, "--homologar-cepea", "--bigquery") for f in ("CEPEA_SOJA", "CEPEA_MILHO")]


def _imea(c):
    # IMEA entra em staging (agro_publicacoes_staging); não vira canônico sem homologação.
    return [_agro(c, "IMEA", "--staging-bigquery")]


def _boletim(nome):
    """Adaptadores de src/nivon/fontes via nivon.carga.executar_fonte (RAW por SHA -> nivon_observacoes)."""
    return lambda c: [_py("nivon.carga.executar_fonte", "--fonte", nome, "--base", c.trabalho / nome, "--executar")]


_GATE_BOLETIM = {"NIVON_FONTES_BOLETIM_WRITE_APPROVED": "true"}
# nome -> (descrição, intervalo mínimo entre coletas)
_FONTES_BOLETIM = {
    "mercado": ("CBOT/ICE 1º e 2º contratos, Brent e dólar 17h (Yahoo chart) -> nivon_observacoes", 5),
    "b3": ("B3 ajustes DI, etanol e milho -> nivon_observacoes", 5),
    "noticias": ("Notícias RSS Top 8 com sentimento e tags -> nivon_observacoes", 1),
    "clima": ("Previsão de chuva 7/15 dias em 10 municípios de MT (Open-Meteo)", 12),
    "portos": ("Line-up de exportação Santos e Paranaguá", 12),
    "secex": ("Secex/ComexStat exportação mensal do agro", 24),
    "anp": ("ANP diesel S10/S500 por UF (semanal)", 24),
    "deral": ("DERAL-PR situação das lavouras (semanal)", 24),
    "usda": ("USDA Export Sales, WASDE (PSD) e Crop Progress", 24),
}


_GATES_AGRO = {"NIVON_AGRO_FONTE_AUTORIZADA": "true", "NIVON_RAW_ARCHIVE_APPROVED": "true",
               "NIVON_ZERO_COST_BQ_APPROVED": "true"}


FONTES = {
    # O script só carrega com os dois gates; ficam restritos à fonte ptax no job implantado.
    "ptax": Fonte("ptax", "PTAX BCB -> nivon_core.ptax_quotes (MERGE por quote_id)", _ptax,
                  timedelta(hours=6), env={"NIVON_GCP_WRITE_APPROVED": "true",
                                           "NIVON_GCP_COST_REVIEWED": "true"}),
    "antt_ferrovia": Fonte("antt_ferrovia", "ANTT SIADE ferroviário -> GCS por SHA + BigQuery",
                           _antt, timedelta(days=7)),
    "conab": Fonte("conab", "CONAB XLSX oficiais -> GCS por SHA + BigQuery só novos", _conab,
                   timedelta(hours=24)),
    "selic": Fonte("selic", "Meta Selic BCB SGS 432 -> nivon_observacoes (boletim)", _selic,
                   timedelta(hours=24), env={"NIVON_SGS11_GCP_WRITE_APPROVED": "true",
                                             "NIVON_RAW_ARCHIVE_APPROVED": "true",
                                             "NIVON_ZERO_COST_BQ_APPROVED": "true",
                                             "NIVON_SGS11_EVIDENCIA_USO":
                                                 "BCB dados abertos SGS, uso proprio com citacao da fonte"}),
    "ana": Fonte("ana", "ANA 4 estações (Itacoatiara, Porto Velho, Itaituba, Santarém) -> nivon_observacoes",
                 _ana, timedelta(hours=24), env={"NIVON_ANA_GCP_WRITE_APPROVED": "true"}),
    "cepea": Fonte("cepea", "CEPEA soja/milho -> GCS + nivon_observacoes (uso_interno_ia)", _cepea,
                   timedelta(hours=24), env={**_GATES_AGRO, "NIVON_CEPEA_HOMOLOGACAO_APROVADA": "true"}),
    "imea": Fonte("imea", "IMEA cotações MT -> GCS + agro_publicacoes_staging", _imea,
                  timedelta(hours=24), env={**_GATES_AGRO, "NIVON_AGRO_STAGING_BIGQUERY_APPROVED": "true"}),
}
FONTES.update({n: Fonte(n, desc, _boletim(n), timedelta(hours=h), env=dict(_GATE_BOLETIM))
               for n, (desc, h) in _FONTES_BOLETIM.items()})
