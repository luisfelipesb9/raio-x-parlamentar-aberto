# Roteiro

Próximos passos, escritos como convite. "Bom para começar?" indica se a tarefa serve de porta de entrada.
Antes de começar, abra uma issue (modelos "Nova fonte" ou "Nova regra") e leia o [CONTRIBUTING](../CONTRIBUTING.md).

| Item | O que é | Bom para começar? |
|---|---|---|
| Fonte IBGE | Dados de municípios para contextualizar emendas e votos por município | Sim |
| Bens declarados no TSE | Patrimônio declarado na candidatura, só como contexto na ficha, sem regra de evolução patrimonial (issue #23) | Não (exige tipo de fato novo e cuidado com identidade) |
| Presença e frentes parlamentares da Câmara | Novos fatos da API da Câmara para a ficha | Sim |
| Calibração dos fatores de certeza | Hoje são escolhas do especialista; calibrar com dados rotulados e documentar o método | Não |
| `make verifica` no banco público enxuto | Pendência da [ADR-011](adr/ADR-011-publicacao-enxuta-e-leitura-sob-demanda.md), não implementada: conferir no público que findings, contagens e ausência de CPF batem com a origem | Sim |
| Ampliar a janela da base nacional | Os 513 deputados já estão no ar (desde 30/11/2026), mas só com votos de 2025, a eleição de 2022 e uma competência da Receita; ampliar a janela e medir o desempenho | Não |
| Regressivo interativo | Deixar a pessoa escolher o objetivo e responder perguntas que faltam para o motor | Não |
| Validação com especialistas e leigos | Testar a linguagem e as regras com jornalistas, analistas e cidadãos; ver [HANDOFF](HANDOFF.md) | Sim (não exige código) |
| Fonte para o fato `processo` | O guardrail R08 existe, mas nenhum plugin produz `processo` ainda | Não |
| Comparação externa das demais regras | Hoje só a R01 foi comparada, ver [comparação externa](relatorio/comparacao-externa.md) | Sim |
