"""`ResultadoCnpj` vive em `sources/rfb` (a fonte não importa o pipeline) e o pipeline o reexporta."""
from ingest.pipeline import ResultadoCnpj as DoPipeline
from sources.rfb.resultado import ResultadoCnpj


def test_pipeline_reexporta_o_mesmo_tipo_da_fonte():
    assert DoPipeline is ResultadoCnpj


def test_resultado_tem_nao_encontrados_e_relatorio_vazios_por_padrao():
    r = ResultadoCnpj(fatos=[])
    assert r.indisponiveis == [] and r.nao_encontrados == [] and r.relatorio == {}
