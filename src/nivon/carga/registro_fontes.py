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


def _ana(c):
    # Cotas das 4 estações do boletim; credenciais via Secret Manager (--set-secrets no deploy).
    return [_py("nivon.ana_gcp", "--executar", "--base", c.trabalho / "ana")]


def _boletim(nome):
    """Adaptadores de src/nivon/fontes via nivon.carga.executar_fonte (RAW por SHA -> nivon_observacoes)."""
    return lambda c: [_py("nivon.carga.executar_fonte", "--fonte", nome, "--base", c.trabalho / nome, "--executar")]


_GATE_BOLETIM = {"NIVON_FONTES_BOLETIM_WRITE_APPROVED": "true"}
# nome -> (descrição, intervalo mínimo entre coletas)
_FONTES_BOLETIM = {
    "mercado": ("CBOT/ICE 1º e 2º contratos, Brent e dólar 17h (Yahoo chart) -> nivon_observacoes", 5),
    "b3": ("B3 ajustes DI, etanol, milho, café arábica e soja -> nivon_observacoes", 5),
    "noticias": ("Notícias RSS Top 8 com sentimento e tags -> nivon_observacoes", 1),
    "clima": ("Previsão de chuva 7/15 dias em 10 municípios de MT (Open-Meteo)", 12),
    "clima_grade": ("Open-Meteo em grade de 1° do Brasil: chuva 15 dias passados/previstos, temperatura e solo", 24),
    "portos": ("Line-up de 6 portos por fluxo e produto (oficial + agência)", 12),
    "secex": ("Secex/ComexStat exportação mensal do agro", 24),
    "anp": ("ANP diesel S10/S500 por UF + média nacional (semanal)", 24),
    "usda": ("USDA Export Sales, WASDE (PSD) e Crop Progress", 24),
    "bcb": ("BCB PTAX venda (Olinda), meta Selic (SGS 432) e Focus (câmbio/Selic)", 6),
    "cepea": ("CEPEA soja Paranaguá, milho ESALQ/B3, açúcar cristal SP e Santos, trigo PR, algodão, café, etanol hidratado e prêmio implícito", 24),
    "imea": ("IMEA preços Sorriso, pluma, paridade, comercialização e frete de grãos", 24),
    "imea_boletim": ("IMEA Boletim Semanal (PDF público): prêmio portuário Santos soja e milho, dia a dia", 24),
    "conab_boletim": ("Conab levantamento mensal (Brasil/MT) e progresso semanal por UF", 24),
    "antt_boletim": ("ANTT SIADE: TU mensal Rondonópolis <-> Baixada Santista por produto", 168),
    "argentina": ("MAGyP Informe Semanal: avance de siembra/cosecha Argentina", 24),
    "brent_eia": ("EIA Brent spot (API v2, série RBRTE): reserva do Brent BZ=F", 24),
    "antt_mdfe": ("ANTT painel MDF-e: chegadas rodoviárias nos terminais/portos, saídas de MT por produto, fertilizantes por origem e mercado interno (MT para todo município, NCM 8 dígitos)", 24),
    "enso": ("NOAA CPC ONI: anomalia trimestral do Niño 3.4 (El Niño/La Niña)", 24),
    # inpe_queimadas: pausada em 17/12/2026 (fora do relatório de Clima); código e histórico guardados
    "cftc": ("CFTC COT desagregado: posição dos fundos (managed money) por mercado", 24),
    "anec": ("ANEC Shipment Flow: embarques semanais por porto e mensais por produto", 24),
    "noticias_agricolas": ("Notícias Agrícolas: itens da página inicial com nota de relevância", 1),
    "ana_telemetria": ("ANA telemetria pública: cota diária das 4 estações, últimos 10 dias", 6),
    "porto_santos": ("Porto de Santos, Mensário Estatístico: movimento mensal por mercadoria (PDF FL.24)", 24),
    "porto_paranagua": ("Portos do Paraná, estatística mensal: resumo por mercadoria (PDF do documentador)", 24),
    # arquivos completos atualizados aos domingos; semanal mantém o RAW pequeno (~25 MB por coleta)
    "conab_dados": ("Conab dados abertos: frete por rota, preços semanais, oferta e demanda, insumos MT, "
                    "levantamentos e série histórica por UF", 168),
    # boletim mensal (sai na 2ª quinzena); diário pega a edição nova sem esperar o mês inteiro
    "conab_logistico": ("Conab Boletim Logístico mensal: fretes por rota nomeada (tabelas estaduais do PDF)", 24),
    # cadastro de armazéns (SICARM, ~8 MB): retrato mensal; semanal pega a atualização sem RAW diário
    "conab_armazens": ("Conab cadastro de armazéns: capacidade e coordenadas em MT e UFs vizinhas", 168),
    # ZIPs mensais completos (~1 MB); semanal pega a competência nova sem RAW diário repetido
    "anp_biocombustiveis": (("ANP produtores de etanol e biodiesel: matéria-prima por UF (milho x cana), "
                             "produção e capacidade por planta de MT"), 168),
    "ibge_sidra": (("IBGE SIDRA: LSPA mensal (6588), estoques (255) e capacidade de armazenagem (259) "
                    "de MT e municípios"), 24),
    "abiove": ("ABIOVE painel mensal: esmagamento e balanço de grão, farelo e óleo de soja (Brasil)", 24),
    "portwatch": (("IMF PortWatch: navios graneleiros atracados por dia (AIS) em Itacoatiara, Santarém, "
                   "Vila do Conde, Itaqui, Tubarão e São Francisco do Sul"), 24),
    # um relatório por mês; diário só baixa o CSV quando o ESMIS mostra edição nova (identidade evita duplicar)
    "wasde": ("USDA WASDE como publicado em cada mês (ESMIS): oferta e demanda de soja, milho, trigo e algodão", 24),
    # arquivo anual do ONS atualizado 1x/dia; diário com janela de 45 dias cobre as revisões
    "ons_hidrologia": (("ONS dados hidrológicos diários: vazão e nível de Santo Antônio, Jirau, São Manoel, "
                        "Teles Pires e Tucuruí (rios das rotas de barcaças)"), 24),
}


# selic, cepea e imea legados foram substituídos pelos adaptadores bcb, cepea e imea
# (mesmas fontes, gravando as séries do catálogo lidas pelo boletim).
FONTES = {
    # O script só carrega com os dois gates; ficam restritos à fonte ptax no job implantado.
    "ptax": Fonte("ptax", "PTAX BCB -> nivon_core.ptax_quotes (MERGE por quote_id)", _ptax,
                  timedelta(hours=6), env={"NIVON_GCP_WRITE_APPROVED": "true",
                                           "NIVON_GCP_COST_REVIEWED": "true"}),
    "antt_ferrovia": Fonte("antt_ferrovia", "ANTT SIADE ferroviário -> GCS por SHA + BigQuery",
                           _antt, timedelta(days=7)),
    "conab": Fonte("conab", "CONAB XLSX oficiais -> GCS por SHA + BigQuery só novos", _conab,
                   timedelta(hours=24)),
    # ANA HidroWebService (nivon.ana_gcp, login SSO) saiu do job em 04/12/2026: as cotas do boletim
    # vêm da telemetria pública (adaptador ana_telemetria). _ana fica para backfill consistido.
}
FONTES.update({n: Fonte(n, desc, _boletim(n), timedelta(hours=h), env=dict(_GATE_BOLETIM))
               for n, (desc, h) in _FONTES_BOLETIM.items()})
# Tabela de fretes do Bruno (PDF privado na raiz ou em entrada/ do bucket): sem rede externa, só GCS -> BigQuery.
FONTES["fretes_informados"] = Fonte(
    "fretes_informados", "Fretes informados (PDF MT Históricos no GCS) -> nivon_observacoes",
    lambda c: [_py("nivon.carga.fretes_informados", "--base", c.trabalho / "fretes_informados", "--executar")],
    timedelta(hours=24), env=dict(_GATE_BOLETIM))
# Históricos enviados pelo Bruno (planilhas CEPEA/IMEA na raiz ou em entrada/ do bucket, reconhecidas pelo conteúdo): só GCS -> BigQuery.
FONTES["historico_informado"] = Fonte(
    "historico_informado", "Históricos enviados (planilhas no GCS, reconhecidas pelo conteúdo) -> nivon_observacoes",
    lambda c: [_py("nivon.carga.historico_informado", "--base", c.trabalho / "historico_informado", "--executar")],
    timedelta(hours=24), env=dict(_GATE_BOLETIM))
