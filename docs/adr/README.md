# Índice de ADRs
| # | Título | Status |
|---|---|---|
| [001](ADR-001-fundacao.md) | Fundação do projeto | Aceito |
| [002](ADR-002-fontes-e-chaves.md) | Fontes de dados e chaves de ligação | Aceito |
| [003](ADR-003-separacao-r06-r06b.md) | Separação R06/R06b e teto de CF para identidade não confirmada | Aceito |
| [004](ADR-004-encadeamento-regressivo.md) | Encadeamento regressivo com `requer` e detecção de ciclo | Aceito |
| [005](ADR-005-excecao-direcao-dependencia.md) | Exceção à direção de dependência (ingest/engine importam repo) | Aceito |
| [006](ADR-006-pseudonimizacao.md) | Pseudonimização da base pública | Aceito |
| [007](ADR-007-contrato-v0-2-0.md) | Contrato v0.2.0: transparência do corte, diagnóstico, proveniência e cobertura | Aceito |
| [008](ADR-008-jev-juiz-consultivo.md) | Jev como juiz consultivo opcional (extensão proposta) | Proposto |
| [009](ADR-009-api-le-manifesto-do-bruto.md) | A API lê o manifesto do bruto (exceção a "a API só lê o banco") | Aceito |
| [010](ADR-010-web-le-conteudo-no-build.md) | O web lê o conteúdo e as regras no build (exceção a "web só lê o banco") | Aceito |
| [011](ADR-011-publicacao-enxuta-e-leitura-sob-demanda.md) | Banco público enxuto e API sem snapshot global de fatos | Aceito |
| [012](ADR-012-fonte-ibge-populacao-e-emendas-por-habitante.md) | Fonte IBGE de população por município e "emendas por habitante" na R07 | Aceito |
| [013](ADR-013-bens-declarados-contexto.md) | Bens declarados dos candidatos (TSE): fato `bem_declarado`, só como contexto | Aceito |
| [014](ADR-014-presenca-e-frentes-da-camara.md) | Presença em eventos e frentes parlamentares (arquivos em lote da Câmara) | Aceito |

"Aceito" quer dizer que a decisão está implementada e mesclada na `main`. A 008 (Jev) segue "Proposto": o juiz não foi implementado (`engine/judge.py`).
