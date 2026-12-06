# HANDOFF — estado real do projeto

Última revisão: 2026-12-03. Divisão original: fundação e raciocínio (Luis) e produto (Pedro Rodrigues).

## Estado em 30/11/2026: base nacional no ar
Desde 30/11/2026 o site e a API de produção cobrem os **513 deputados em exercício** (antes: amostra de 20 deputados de MG).
- **Cobertura**: votos de 2025 (04/02/2025 a 16/12/2025; 2.041 votações, 428 nominais, 316 com orientação); proposições (PL, PEC, PLP)
  de 2025; despesas da cota (CEAP) de 2023, 2024 e 2025 (609.665 despesas); sanções e emendas da CGU; eleição de 2022 (TSE); PEP do OpenSanctions.
- **Base publicada**: 1.253 achados em 506 dos 513 deputados (R01 308, R03 24, R04 206, R05 499, R07 175, R06b 41). R02 não gera achado (retira votações
  simbólicas); R08 não remove nada (sem fonte de processos). Conferido em produção em 03/12/2026: `/saude` responde `n_deputados: 513`, `n_findings: 1253`.
- **Receita Federal ingerida em 30/11/2026** dos arquivos mensais do cadastro aberto de CNPJ, competência 2026-11 (foto de nov/2026, sócios atuais):
  36.751 de 36.752 CNPJs pedidos, 78.588 sócios. A R06b gera 41 indícios (nível baixo, CF 0,34; não são acusação nem prova, e pode haver homônimo).
  A R06 (confirmada por CPF íntegro) segue sem achado porque o CPF do sócio vem mascarado; a R09 só roda no encadeamento regressivo.
  Medições e o que não foi verificado: `docs/ampliacao/rodada-nacional.md`, seção "Receita (30/11/2026)".
- **O que ainda não é**: votos só de 2025; só a eleição de 2022; Receita só da competência 2026-11; sem fonte de processos; CF e limiares não calibrados;
  sem validação com leigos. A R04 compara cada deputado com os 513 (sem separar por estado).
- **Verificação independente**: 1.030 conferências do CEAP e do governismo recalculadas dos brutos, todas ok (rodada nacional de 27/11/2026).
- **Não verificado**: memória da função na Vercel com a base nacional (partida a frio: 2,6 a 4,7 s medidos no preview, cerca de 0,3 a 0,5 s depois de aquecida); e2e Playwright e `seo-smoke` com as 513 fichas;
  se as 250 proposições listadas e não gravadas são só as sem autor entre os 513; se o dump de votos traz voto de quem não é deputado em exercício.
- A seção "Resultados na amostra" abaixo e as demais notas de 22 a 26/11/2026 são **histórico da amostra de 20 deputados de MG**.

## Como rodar
```
make setup && make test          # testes Python (pytest); web: `pnpm test` (unit) e `pnpm e2e` (Playwright), em web/
make sample                      # amostra: ingere 20 deputados de MG (votações de fev–mar/2025, CEAP do arquivo de 2024, TSE 2022) + roda o motor -> data/sample/raio_x_sample.duckdb
make verifica                    # confere governismo e CEAP contra os brutos (ver "Cobertura e verificação")
make verifica-publico            # confere o banco público enxuto contra a origem pseudonimizada (depois de `make publicar`)
RAIO_X_DB=data/sample/raio_x_sample.duckdb make dev    # API em http://localhost:8000 (/docs)
cd web && pnpm install && pnpm dev                     # web em http://localhost:3000
```

## Status por componente
| Componente | Status |
|---|---|
| contracts/ (Fact, Finding, Explanation, Graph) v0.2.0 | pronto |
| sources/: camara, ceap, cgu, tse, opensanctions, rfb, ibge | prontos, com testes de fixture (`ibge`, #22: população por município; fora dos alvos do Makefile, ligue com `--fontes ...,ibge`; não rodada na base nacional real) |
| ingest/pipeline + ingest/resolve (candidatura, emenda, pep, cnpj) | pronto; links com CF e tabela de ambiguidades |
| repo/ DuckDB (`Store`, `read_only`, migrations 001/002) | pronto |
| engine: CF MYCIN, loader YAML, forward, backward com `requer` e detecção de ciclo, explain | pronto |
| Regras R01–R09 e R06b | prontas (R09 só no regressivo) |
| graph/ (projeção, subgrafo, backlinks, afinidade de votos) | pronto |
| api/ (endpoints GET somente leitura, ver `api/README.md`; RFC 7807, cache por impressão digital do banco) | pronto |
| Receita em massa (`--rfb-fonte receita`, `ProvedorReceitaMensal`; ver [ingest-nacional](ampliacao/ingest-nacional.md)) | pronta; rodada real em 30/11/2026 com a competência 2026-11 (32 arquivos, 7,2 GB; 199 s; pico de cerca de 2,0 GB). Só essa competência foi lida |
| Pipeline nacional (`--nacional`, `make ingest-nacional`/`publicar-nacional`): flags da Câmara, escopo gravado no bruto, `verifica` com CEAP de vários anos | pronto; rodada nacional real em 27/11/2026 (513 deputados), medições em [rodada-nacional](ampliacao/rodada-nacional.md) |
| Presença em eventos e frentes parlamentares (`--incluir-presenca`, `--incluir-frentes`; fatos `presenca` e `frente`; `GET /deputados/{id}/frentes`; [ADR-014](adr/ADR-014-presenca-e-frentes-da-camara.md)) | backend e testes prontos (sem rede, fixtures sintéticas); **rodada real não feita**; a ficha do site ainda não mostra as frentes; regra de assiduidade só como [proposta](regras/proposta-assiduidade.md) |
| Bens declarados do TSE (`--bens-tse`, `bem_declarado`, `GET /deputados/{id}/bens`, bloco na ficha; [ADR-013](adr/ADR-013-bens-declarados-contexto.md)) | pronto e **opcional**, testado só com zips falsos e fixture sintética: a coleta real do arquivo de 2022 ainda **não foi rodada**. Só categoria e valor (a descrição livre nunca é guardada); só candidato ligado a deputado com cf ≥ 0,8 (conferido de novo na leitura; cf ausente bloqueia); só 2022; linha malformada é descartada e contada; sem regra, finding, soma ou comparação de patrimônio |
| DB de amostra (`data/sample/raio_x_sample.duckdb`) | pronto, gerado por `make sample` |
| web/ (ficha, grafo Cytoscape, perguntar/comparar, glossário) | **pronto**: rotas em `web/src/app` (busca, ficha, grafo, perguntar, comparar, glossário, fontes); lint/test/build e e2e Playwright em desktop, 375px e WebKit (verificados); Firefox opcional (`E2E_FIREFOX=1`) e não verificado (o binário não abriu no macOS 27.0.1); axe sem violações sérias nas telas principais (`tests/e2e/axe.spec.ts`); teste manual com leitor de tela pendente ([roteiro](ux/roteiro-leitor-de-tela.md), issue #21); identidade visual "raio-x" em `web/DESIGN.md` |
| Relatório e roteiro de apresentação | `docs/relatorio/` (este commit) |

## O que falta
1. **web/**: concluído (ver tabela). Resta apenas validação com leigos.
2. **R05**: agora tem dados (`make sample` usa `--incluir-proposicoes`): 10 findings.
3. **CPF do deputado**: resolvido. `CamaraSource.fetch(detalhar_deputados=...)` (flag `--detalhar-deputados`, já em `make sample`) busca `GET /deputados/{id}`; na amostra 20/20 candidaturas ligam por CPF (cf 1,0) e 20/20 PEP por CPF (0,95).
4. **Calibração**: CFs das regras e limiares (z=3,5; razão 3; etc.) são escolhas do especialista, **não** calibradas
   com dados rotulados (ver relatório, seção de limitações). Análise de sensibilidade na base nacional e proposta de
   método em `docs/relatorio/sensibilidade-limiares.md` (`scripts/sensibilidade.py`); a calibração em si segue por fazer (issue #18).
5. Validação com leigos (plano, passo 9): não feita. Comparação externa: parcial, R01 e R05 em amostra
   de 20 deputados da base nacional; R04 não comparada, Jarbas fora do ar (`docs/relatorio/comparacao-externa.md`).
6. Fato `processo` (guardrail R08) ainda sem fonte: o guardrail existe, mas nenhum plugin produz `processo`.
6b. **Presença e frentes (issue #24, ADR-014):** o plugin coleta `presenca` (eventos encerrados) e `frente` (legislatura 57) dos arquivos em lote da Câmara, opt-in (`make ingest-nacional ARGS="--incluir-presenca --incluir-frentes"`); `frente` vai ao banco público e a `GET /deputados/{id}/frentes`, `presenca` não. Falta: rodar a ingestão real (contagens e memória do `publicar` são estimativas, ADR-014), mostrar as frentes na ficha do site, ingerir `orgaosDeputados` e licenças, e decidir a [proposta de assiduidade](regras/proposta-assiduidade.md) (nada de regra, predicado ou achado foi criado).
7. **Pendência da ADR-011:** repetir o teste de escala com dados nacionais reais (`docs/ampliacao/medicoes.md`, seção 5, é sintético).
   A outra pendência, a conferência no banco público enxuto, está implementada: `make verifica-publico` (ver "Cobertura e verificação").
   Ela foi testada só com banco sintético; ainda **não rodou sobre o público nacional real** (`make verifica-publico-nacional`).

8. **Ingest nacional (Onda 4): rodada real feita em 27/11/2026** (513 deputados; medições e o que não foi verificado em `docs/ampliacao/rodada-nacional.md`).
   Receita: ingerida em 30/11/2026 (competência 2026-11; ressalvas sobre o endereço dos arquivos em `docs/ampliacao/ingest-nacional.md`). Para repetir a rodada:
   `make ingest-nacional`, `make publicar-nacional`, `make verifica-nacional` (`RAIO_X_DB=$ORIGEM_NACIONAL` e `--anos-ceap $(ANOS_CEAP)`; zip de CEAP que não fecha com o banco,
   seja sobra em disco ou ano que não entrou, sai "não verificado") e `make deploy-check-nacional` (o arquivo nacional, em `data/nacional/`, tem de ser MOVIDO para
   `data/sample/raio_x_publico.duckdb` para ir à Vercel, e a API sobe só pela CLI). Variáveis: `ORIGEM_NACIONAL`, `DESTINO_NACIONAL`, `RELATORIO_NACIONAL`, `ANOS_CEAP`,
   `JANELA_*`, `FONTE_VOTOS`, `LIMITE_RFB`. Detalhes: `docs/ampliacao/ingest-nacional.md`.
9. **Atualização automática (issue #16), parcial:** `.github/workflows/atualiza-dados.yml` faz a rodada do item 8 no GitHub Actions (semanal; a Receita
   só é baixada no cron mensal e fica no cache) e, atrás de um segundo interruptor e de aprovação, um deploy de **preview** da API. Entra **desligado**
   (variáveis `ATUALIZACAO_AGENDADA` e `PUBLICAR_API`) e **nunca foi executado**. `.github/workflows/frescor-dados.yml` roda todo dia desde o merge:
   lê `/cobertura` da produção (`scripts/checa_frescor.py`) e só avisa se alguma fonte passou de 7 dias. A página "Fontes e método" mostra o intervalo
   das últimas coletas e a fonte mais antiga. O sal é conferido por impressão digital (variável `RAIO_X_ID_SALT_FP`, `scripts/impressao_sal.py`).
   Falta: criar os ambientes `coleta`/`producao` e os segredos, rodar em simulação e depois de verdade, decidir o escopo (ano corrente) e a promoção
   para produção. Runbook, segredos e o que não foi validado: [`operacao-atualizacao.md`](operacao-atualizacao.md).

## Histórico: resultados na amostra de 20 deputados de MG (40 findings no relatório; 38 na base publicada em 26/11/2026)
Nota: a base publicada em 26/11/2026 foi recoletada (CEAP, CGU e OpenSanctions baixados de novo) e deu 38 findings (R01 14, R03 2, R04 3, R05 10, R07 9); `make verifica` confere 44 de 44 contra o bruto. Os números abaixo são os do relatório (coleta anterior).
R01: 14 · R03: 2 · R04: 5 · R05: 10 · R07: 9 (CF médio 0,384 = 0,6 × 0,8 do link por nome × 0,8 Pix) · R02 removeu 121 votações simbólicas e R08 0 processos (guardrails, sem finding). Objetivo da R05: `pontuacao_producao_legislativa`. R06 e R06b: 0 com `--limite-rfb 50` (com 300 surge 1 R06b: o zero era cobertura, não ausência). **R06 confirmado não dispara com dados da RFB**: o QSA vem sempre mascarado (617 sócios mascarados, 96 sem CPF, 0 íntegros), então só a R06b é alcançável.
Escopo da amostra: 2.083 emendas ligadas (o total global da CGU é 37.297 ligadas de 77.113), 1.008 doações, 17.060 votos_municipio.

## Cobertura e verificação
- **Endpoints** (somente leitura, ver `api/README.md`): `GET /cobertura` (janela das votações, agregado por fonte com
  menor/maior `coletado_em`, nº de deputados e findings) e `GET /deputados/{id}/metricas` (votos do deputado e `valores` de
  cada regra; 404 se o deputado não existe). `/perguntar` agora traz `diagnostico` nos passos sem conclusão
  (`dados_insuficientes`, `abaixo_do_limiar`, `sem_regra_aplicavel`; só a R01 tem diagnosticador; regra composta, ciclo e regra sem
  diagnosticador ficam com `diagnostico: null` e mantêm a `nota`; `sem_regra_aplicavel` só quando nenhuma regra conclui o objetivo).
- **Manifest** `data/raw/manifest.json`: sha256, tamanho e data de cada arquivo bruto, gravado por `save_raw`/`registrar_raw`.
  `Evidence.coletado_em` vem do fato; `Evidence.sha256_bruto` só quando a fonte tem UM arquivo no manifest (Câmara, CGU e RFB
  têm vários e ficam sem hash). Findings gravados antes disso são completados pela API na leitura, lendo só o manifesto
  (exceção documentada no ADR-009; o hash é o do manifesto atual, e `python -m engine.run --raw PASTA` o grava na evidência na hora da inferência).
- **`make verifica`** (`scripts/verifica.py`): recalcula, sem usar o motor, o governismo e o total CEAP de cada deputado do
  banco a partir dos brutos e confronta com banco e findings; confere o manifest. Opções via `ARGS=`, por exemplo
  `make verifica ARGS="--gerar-manifesto"`: `--gerar-manifesto` (manifest retroativo para brutos que já existiam,
  `origem: retroativo`), `--online` (amostra a contagem de votos na API da Câmara; desligado por padrão), `--raw PASTA`,
  `--saida ARQUIVO.md`. Escreve `docs/relatorio/verificacao.md`; sai com código 1 se houver divergência.
  Sem `data/raw/manifest.json` (instalação limpa), o manifesto vira UMA linha "não verificado" ("manifesto ausente: rode com
  `--gerar-manifesto`") e não reprova; arquivo fora de um manifesto que existe continua sendo divergência. Com mais de um
  `camara_<início>_<fim>.json`, usa o que cobre a janela das votações do banco e avisa se não houver como decidir.
  Última rodada na amostra: 44 conferências, 0 divergências; ela exigiu `--gerar-manifesto` (a conferência `--online`
  não foi executada).

- **`make verifica-publico`** (`scripts/verifica_publico.py`; `make verifica-publico-nacional` para o nacional): roda **no banco público**, que não
  tem as despesas cruas, e o compara com a origem pseudonimizada de onde saiu (`ORIGEM` e `DESTINO`, as mesmas variáveis do `make publicar`).
  Sai com 1 em divergência e com 2 se um dos arquivos não existir ou não for um banco DuckDB legível. **O que confere:**
  (a) o público tem exatamente as 8 tabelas esperadas (tabela ou view a mais, ou a menos, diverge);
  (b) o sha256 do arquivo de origem bate com `publicacao_meta.origem_sha256`, e todas as chaves que o `publicar` sempre grava estão no meta (chave ausente é divergência);
  (c) `finding` do público tem as mesmas linhas da origem, como multiconjunto (duplicata diverge) e com o conteúdo inteiro (cf, payload e explicação comparados como JSON);
  (d) `inferencia` tem os mesmos findings, com o payload inteiro menos as `evidencias`, que o `publicar` tira de propósito;
  (e) os fatos dos `tipos_integrais` do meta são idênticos aos da origem (contagem e resumo por tipo; em divergência cita ids), salvo o voto de votação não nominal, que o
  `publicar` corta de propósito; os demais fatos do público existem idênticos na origem, são citados como evidência por algum finding (senão estão "fora do corte") e toda evidência dos findings tem o fato no público;
  (f) as contagens do meta batem com a origem (fatos por tipo, total, deputados, findings, janela de votos, cobertura por fonte) e `fatos_publicados_por_tipo`, `n_nos` e `n_arestas` batem com o arquivo público;
  (g) nenhum CPF íntegro no público (a varredura de `ingest.varredura`). Ids citados na saída passam pelo detector de CPF e são mascarados.
  **O que NÃO confere (sai como "não verificado" na tabela, não como ok):** o conteúdo de `graph_node` e `graph_edge` (só a contagem; recalcular o grafo exigiria `graph.project`, que o
  verificador não importa para ficar independente) e o de `entity_link` e `entity_ambiguity` (só passam pela varredura de CPF). Limites que continuam: a janela de votos e a cobertura por fonte usam os mesmos
  métodos do `Store` que o `publicar` (um erro neles apareceria dos dois lados); o resumo dos fatos é um hash de 64 bits do DuckDB, que detecta alteração mas não impede quem refaça o arquivo e o meta juntos;
  e o sha256 só amarra o arquivo de origem informado ao `publicar`. **Não prova que a origem é fiel ao bruto** (isso é do `make verifica`) **nem que o grafo foi calculado certo.**

## Operação e privacidade
- A base de amostra **não é versionada**: contém CPF de terceiros (minimização, LGPD). Gere com `make sample`.
- **Pare a API antes de `make ingest` / `make infer`**: o DuckDB trava o arquivo para escrita enquanto a API o mantém aberto.

## Privacidade e deploy
- `--pseudonimizar` troca CPF por HMAC-SHA256 (`hmac:<32 hex>`, sal em `RAIO_X_ID_SALT`); `doador_cpf_visivel` preserva a R06b; CPF de fornecedor PF dentro de `despesa_ceap.fornecedor` (36 casos) também é substituído. Ver ADR-006.
- `make sample-publico` gera `data/sample/raio_x_publico.duckdb` e roda a varredura (`ingest.varredura`): 0 CPFs íntegros (controle positivo: 752). A varredura **não** cobre `data/raw`.
- API: `/saude`, forward pré-calculado no `/perguntar`; `vercel.json` + `api/index.py` (publicado na Vercel).

## Deploy (publicado em 2026-11-26, Vercel Hobby, dois projetos)
- Site: https://raio-x-parlamentar.vercel.app (projeto `raio-x-parlamentar`, Root Directory `web`, Node 22; **deploy automático
  pelo GitHub a cada merge na `main`**)
- API: https://raio-x-parlamentar-api.vercel.app/saude (projeto `raio-x-parlamentar-api`, raiz do repositório; **deploy
  automático pelo GitHub DESLIGADO**, porque o git não leva a base: só a CLI publica)
- Variáveis do site: `API_URL` e `NEXT_PUBLIC_API_URL` (endereço da API), `NEXT_PUBLIC_SITE_URL` (endereço do site, base do canonical).
  Variáveis da API: `RAIO_X_DB`, `RAIO_X_ID_SALT` (segredo), `RAIO_X_CORS_ORIGINS` (endereço do site).

**O git não leva a base** (`data/` é ignorado): deploy automático pelo GitHub sobe a API sem banco. Publique pela
CLI, **de dentro da pasta que está sendo publicada** (rodando de outra pasta, a CLI lê o `vercel.json` errado).

**Nunca remova `"framework"` dos `vercel.json`.** Sem ele, um projeto novo cai no preset "Other", que serve os
arquivos da árvore como estáticos (código-fonte baixável) e não monta as rotas da API.

1. `RAIO_X_ID_SALT=<segredo> make sample-publico` (a varredura precisa sair 0; gera a origem pseudonimizada em
   `$TMPDIR/raio_x_publico_origem.duckdb` (ou `/tmp`; mude com `ORIGEM=...`; fora da árvore, de propósito) e, por `make publicar`, o banco enxuto `data/sample/raio_x_publico.duckdb`,
   ADR-011). `make verifica` roda sobre a origem
   (`RAIO_X_DB=$TMPDIR/raio_x_publico_origem.duckdb`), porque o banco enxuto não tem as despesas cruas; depois rode `make verifica-publico`
   (confere o enxuto contra essa origem, com a mesma `ORIGEM`; tem de sair 0). Guarde o sal fora do repositório
   e use sempre o mesmo, senão os ids pseudonimizados mudam a cada atualização.
2. Em um clone limpo, copie só `data/sample/raio_x_publico.duckdb` e rode `make deploy-check` (reprova se houver
   outro `.duckdb` na árvore).
3. API (raiz): `vercel link`; envs `RAIO_X_DB=data/sample/raio_x_publico.duckdb`, `RAIO_X_ID_SALT`,
   `RAIO_X_CORS_ORIGINS=<url do web>`. `vercel deploy --dry --json` deve listar a base e nenhum outro arquivo de
   `data/`. No primeiro deploy do projeto, `vercel deploy --prod` (só pode ser de produção). **A API nunca é publicada pelo git:** o `vercel.json` da raiz desliga os deploys por push (`git.deploymentEnabled: false`), porque o git não carrega `data/` e um deploy a cada merge deixaria a API sem banco (`/saude` em `degradado`, `banco: ausente`). Só a CLI, a partir de uma pasta limpa com a base pública. **Nas atualizações**,
   `vercel deploy` (preview, abre logado na Vercel), conferir `/saude` e só então `vercel deploy --prod`.
4. Web (`cd web`): `vercel link`; envs `NEXT_PUBLIC_API_URL=<url da API>` e `NEXT_PUBLIC_SITE_URL=<url do site>`;
   `vercel deploy --prod`. Se a URL do site só for conhecida agora, grave-a em `RAIO_X_CORS_ORIGINS` e republique a API.
   **`RAIO_X_ID_SALT` é obrigatório na API** (sem valor padrão): sem a env a função falha na subida com mensagem
   explicando como defini-la. Confira que ela existe nos ambientes Production e Preview antes de qualquer deploy.
5. Conferir: `/saude` (`status: ok`, `pseudonimizado: true`); `<url da API>/pyproject.toml` deve dar 404.

Validado em produção (2026-11-26, ainda com a amostra de 20 deputados; a produção passou à base nacional em 30/11/2026): `/saude` ok (contrato 0.2.0, 20 deputados, 38 findings; a base foi recoletada nesse dia, veja a nota em "Resultados na amostra"), DuckDB read-only na função Python,
CORS do site, ficha com "Como sabemos disso?", grafo e "perguntar" no navegador, também em emulação de celular
(375 px, sem rolagem horizontal). **Falta** o teste em um celular de verdade. Os CPFs são pseudonimizados, mas os nomes continuam na base (ADR-006). Mapa de
relações: o painel mostra as ligações nos dois sentidos e os municípios usam o nome da votação do TSE (2 de 185
seguem como código). Falta: cadastro da Receita no painel (só 36 das 1.598 empresas o têm) e link para a fonte oficial.

## Windows
- `make test` passa sem ajustes de encoding ou fuso (`tzdata` entrou como dependência só no Windows).
- Sem `make` instalado, rode os comandos do `Makefile` direto com `uv run ...`.
- Clone em um caminho curto (caminho longo falha com "Filename too long").

E2E no Windows (2026-11-24), no Edge instalado (`channel: "msedge"`), com a amostra completa: 50 casos aprovados e
2 pulados de propósito (desktop e 375px). Não foi uma única rodada limpa: em paralelo houve timeouts (máquina
sobrecarregada ou suspensa); com `--workers=1` restaram 3 falhas do mesmo tipo, resolvidas com `--last-failed`
(2 passaram, 1 é pulo intencional).

## Fonte RFB indisponível
Se a BrasilAPI responder 5xx ou timeout para um CNPJ mesmo após as tentativas, ele vai para a chave `indisponiveis`
(com aviso no log e no relatório do pipeline, em `rfb.indisponiveis`) e o lote segue; a empresa fica sem dados da
Receita. Com 3 CNPJs seguidos sem resposta a ingestão aborta (queda do serviço ou da rede). 429 persistente e 4xx
continuam abortando.

## Regra de ouro
Não alterar `contracts/` sem ADR (ver `docs/adr/`). Regras novas: YAML + predicado em `engine/predicates/`.
