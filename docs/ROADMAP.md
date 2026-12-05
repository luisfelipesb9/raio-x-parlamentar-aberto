# Roteiro

Próximos passos, escritos como convite. "Bom para começar?" indica se a tarefa serve de porta de entrada.
Antes de começar, abra uma issue (modelos "Nova fonte" ou "Nova regra") e leia o [CONTRIBUTING](../CONTRIBUTING.md).

| Item | O que é | Bom para começar? |
|---|---|---|
| Fonte IBGE | Feito (#22, ADR-012): população estimada por município e emendas por habitante na R07. Falta: ligar `ibge` na ingestão nacional real, destacar a métrica na ficha e, se quiser, trazer área e outros dados de município | Sim |
| Bens declarados no TSE | Feito (ADR-013): contexto na ficha (`--bens-tse`, só categoria e valor), sem regra de evolução patrimonial. Falta rodar a coleta real e conferir a identificação; só 2022 é coletado e exposto; outros anos (2018, 2020) exigem decidir como mostrar mais de uma declaração (issue #23) | Não (cuidado com identidade e com a ética do tema) |
| Presença e frentes parlamentares da Câmara | Feito no backend (issue #24, [ADR-014](adr/ADR-014-presenca-e-frentes-da-camara.md)): fatos `presenca` e `frente`, `GET /deputados/{id}/frentes`, [proposta de regra de assiduidade](regras/proposta-assiduidade.md). Falta: mostrar as frentes na ficha do site, rodar a ingestão real e decidir a regra | Sim (frentes na ficha) |
| Calibração dos fatores de certeza | Hoje são escolhas do especialista; calibrar com dados rotulados e documentar o método | Não |
| Ampliar a janela da base nacional | Os 513 deputados já estão no ar (desde 30/11/2026), mas só com votos de 2025, a eleição de 2022 e uma competência da Receita; ampliar a janela e medir o desempenho | Não |
| Regressivo interativo | Deixar a pessoa escolher o objetivo e responder perguntas que faltam para o motor | Não |
| Validação com especialistas e leigos | Testar a linguagem e as regras com jornalistas, analistas e cidadãos; ver [HANDOFF](HANDOFF.md) | Sim (não exige código) |
| Fonte para o fato `processo` | O guardrail R08 existe, mas nenhum plugin produz `processo` ainda | Não |
| Comparação externa das demais regras | Hoje só a R01 foi comparada, ver [comparação externa](relatorio/comparacao-externa.md) | Sim |
