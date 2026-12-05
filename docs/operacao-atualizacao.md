# Atualização automática dos dados (issue #16)

Runbook dos dois workflows que cuidam da atualização da base nacional. **Estado em 05/12/2026: o workflow de
atualização foi escrito e revisado, mas NUNCA foi executado** (nem manualmente). Ele entra na `main` desligado.

| Workflow | O que faz | Roda sozinho desde o merge? |
|---|---|---|
| `.github/workflows/frescor-dados.yml` | todo dia 12:00 UTC, `GET /cobertura` da API de produção e confere a idade da última coleta de cada fonte | **sim** (só lê um endpoint público; por padrão só avisa) |
| `.github/workflows/atualiza-dados.yml`, job `atualiza` | coleta nacional, motor, base enxuta e as três verificações | **não**: o agendamento dispara, mas o job sai como *skipped* até a variável `ATUALIZACAO_AGENDADA` = `true`. Execução manual (`workflow_dispatch`) roda sempre |
| `.github/workflows/atualiza-dados.yml`, job `publicar-api` | deploy de **preview** da API na Vercel com a base nova | **não**: precisa de `PUBLICAR_API` = `true` **e** aprovação no ambiente `producao`; promover para produção continua manual |

## O que o `atualiza-dados` faz, passo a passo

1. **Parâmetros.** Decide o modo da Receita e o escopo: na execução manual, pelos *inputs*; no agendamento, `baixar` no
   cron mensal (dia 15) e `cache` no semanal (domingo). Escopo: `ANOS_CEAP`, `JANELA_INICIO`, `JANELA_FIM` (input > variável de
   repositório > padrão `2023,2024,2025` e `2025-01-01` a `2025-12-31`, o mesmo escopo da produção de 30/11/2026). Tudo é validado
   por expressão regular antes de chegar ao `make` (nada de texto livre no shell).
2. **Pré-condições.** Falha cedo, com mensagem clara, se `RAIO_X_ID_SALT` não existir ou tiver menos de 32 caracteres, ou se
   `receita=baixar` sem `RFB_CNPJ_BASE_URL`. O valor nunca é impresso.
3. **Disco.** Com Receita, apaga SDKs pré-instalados que o job não usa (.NET, Android, GHC, CodeQL) e exige 25 GB livres (8 GB sem Receita).
4. **Simulação** (`simular: true`): mostra os comandos com `make -n` no resumo e para. Não coleta nada. É o primeiro teste a fazer.
5. **Receita.** `cache`: restaura os zips da competência mais recente do cache do Actions e roda com `--receita-sem-baixar
   --receita-competencia <AAAA-MM>` (sem tocar no servidor da Receita). Sem cache, falha antes da coleta pedindo `baixar`.
   `baixar`: baixa a competência mais recente (≈7,2 GB, sequencial, com as pausas e retomadas do código) e, depois da coleta, salva só a
   competência completa no cache (`receita-zips-<AAAA-MM>`). `pular`: `LIMITE_RFB=0`; a base fica sem empresas e sócios e **nunca é publicada**.
6. **Coleta**: `make ingest-nacional` (timeout de 240 min), sem `--reusar-raw`: as demais fontes são baixadas de novo a cada rodada.
7. **Motor, varredura de CPF e base enxuta**: `make publicar-nacional`. Ele já roda o motor (`engine.run`) sobre a origem; por isso não
   há um `make infer` separado (`make infer` sem `RAIO_X_DB` apontaria para `data/raio_x.duckdb`, o banco errado).
8. **Verificações**, na ordem, cada uma só se a anterior passou: `make verifica-nacional` (CEAP e governismo contra os brutos),
   `make verifica-publico-nacional` (base enxuta contra a origem), `make deploy-check-nacional` (só a base pública na árvore, sem CPF íntegro, sal forte).
9. **Veredito.** `publicavel=true` só se os cinco passos acima terminaram em `success`, a Receita não foi pulada e não é simulação.
10. **Artefato** (opcional): a base enxuta vira o artefato `base-publica-nacional` (3 dias) só se `publicavel` e (`PUBLICAR_API` = `true`
    ou o input `guardar_artefato`). Ver "Decisões".
11. **Resumo** (`$GITHUB_STEP_SUMMARY`, sempre): situação de cada passo, motivo de não publicar e, se publicável, tamanho, deputados,
    achados, nós e arestas. Nenhum nome, CPF ou trecho de relatório.
12. **`publicar-api`** (segundo job): numa pasta limpa (checkout novo + só o artefato em `data/sample/raio_x_publico.duckdb`, o único caminho
    que o `.vercelignore` reabre), `make deploy-check` e `vercel deploy` (CLI `vercel@66.6.0`) **de preview**. A URL do preview vai para o resumo.

Ordem e travas: `concurrency: atualiza-dados` (nunca duas coletas juntas), `permissions: contents: read`, `timeout-minutes: 345`
no job de coleta (limite do runner: 6 h por job), segredos só no `env` dos passos que os usam, nunca no das actions de terceiros.

## Segredos e variáveis que o mantenedor precisa criar

Settings > Environments e Settings > Secrets and variables > Actions. Nomes exatos:

| Nome | Tipo | Onde | Para quê |
|---|---|---|---|
| `RAIO_X_ID_SALT` | segredo | ambiente **`coleta`** (recomendado; restrinja a branch `main` em *Deployment branches*) | pseudonimização. **Tem de ser o MESMO sal da produção** (o da Vercel), senão os ids pseudonimizados mudam a cada atualização |
| `RFB_CNPJ_BASE_URL` | segredo | ambiente `coleta` | endereço do compartilhamento público da Receita (leva um token; ver `docs/ampliacao/ingest-nacional.md`). Só para `receita=baixar` |
| `RAIO_X_ID_SALT` | segredo | ambiente **`producao`** | o mesmo valor, para o `make deploy-check` da pasta que vai ao ar |
| `VERCEL_TOKEN` | segredo | ambiente `producao` | token da Vercel com acesso ao projeto `raio-x-parlamentar-api` |
| `VERCEL_ORG_ID` | segredo | ambiente `producao` | id do time/conta na Vercel (`.vercel/project.json` depois de um `vercel link` local) |
| `VERCEL_PROJECT_ID` | segredo | ambiente `producao` | id do projeto da API (mesmo arquivo) |
| `ATUALIZACAO_AGENDADA` | variável | repositório | `true` liga o agendamento semanal e mensal |
| `PUBLICAR_API` | variável | repositório | `true` liga o artefato e o job `publicar-api` |
| `ANOS_CEAP`, `JANELA_INICIO`, `JANELA_FIM` | variáveis (opcionais) | repositório | escopo da coleta (ver "Escopo") |
| `FRESCOR_URL`, `FRESCOR_MAX_DIAS`, `FRESCOR_LIMITES`, `FRESCOR_FALHAR` | variáveis (opcionais) | repositório | checagem de frescor (ver abaixo) |

O ambiente `producao` **tem de existir com *Required reviewers*** antes de `PUBLICAR_API` = `true`: se um job referencia um ambiente
que não existe, o GitHub o cria **sem proteção** e o deploy de preview sairia sem aprovação. Segredos de ambiente valem só para jobs
que declaram aquele ambiente; PR de fork não recebe nenhum segredo.

## Como ligar, em ordem

1. Criar o ambiente `coleta` (branch `main`) com `RAIO_X_ID_SALT` e `RFB_CNPJ_BASE_URL`.
2. Actions > atualiza-dados > Run workflow com **`simular: true`**: confere segredos e mostra os comandos.
3. Run workflow com **`receita: baixar`** (rodada completa; enche o cache da Receita). Ler o resumo e o log. Comparar as contagens com
   `docs/ampliacao/rodada-nacional.md`.
4. Run workflow com **`receita: cache`**: confere que a Receita sai do cache sem rede.
5. Só então: variável `ATUALIZACAO_AGENDADA` = `true`.
6. Publicação: criar o ambiente `producao` **com revisores** e os quatro segredos; variável `PUBLICAR_API` = `true`. Na rodada seguinte,
   aprovar o job, abrir o preview logado na Vercel e conferir `/saude` (`status: ok`, `pseudonimizado: true`, `n_deputados`, `n_findings`).
7. Promover (manual): `vercel promote <url-do-preview> --scope <time>` ou pelo painel (Deployments > ... > Promote to Production).
8. Com tudo isso estável, `FRESCOR_FALHAR` = `true` para a checagem de frescor reprovar de verdade.

**Rollback do deploy**: `vercel rollback` (ou Deployments > deploy anterior > Promote to Production) e conferir `/saude`. Desligar tudo:
apagar (ou pôr `false` em) `ATUALIZACAO_AGENDADA` e `PUBLICAR_API`; os workflows voltam a sair como *skipped*.

## Rodar manualmente

Actions > **atualiza-dados** > Run workflow (branch `main`). Inputs: `receita` (`cache` | `baixar` | `pular`), `simular`,
`guardar_artefato`, `anos_ceap`, `janela_inicio`, `janela_fim`. Pela linha de comando:

```bash
gh workflow run atualiza-dados.yml --repo luisfelipesb9/raio-x-parlamentar-aberto -f simular=true
gh workflow run atualiza-dados.yml --repo luisfelipesb9/raio-x-parlamentar-aberto -f receita=baixar
gh workflow run frescor-dados.yml --repo luisfelipesb9/raio-x-parlamentar-aberto
```

Local, sem GitHub: `RAIO_X_ID_SALT=<sal> make ingest-nacional publicar-nacional verifica-nacional verifica-publico-nacional deploy-check-nacional`
(ver `docs/HANDOFF.md`, item 8 de "O que falta").

## Quando falha

O resumo do job diz o primeiro passo que não terminou em `success`. Nada é publicado e nenhum artefato é guardado.

| Passo | O que olhar |
|---|---|
| Parâmetros / Pré-condições | input ou variável fora do formato; segredo ausente ou curto (o sal tem de ser o da produção) |
| Espaço mínimo | o runner mudou de imagem; ajuste a lista do passo "Liberar disco" |
| Argumentos da Receita | cache vazio (expira após 7 dias sem uso, ou foi despejado pelo limite de 10 GB): rode com `receita=baixar` |
| Coleta | log do passo (CPF mascarado). Fonte fora do ar ou 429: rode de novo mais tarde; o código já tenta de novo com espera. Timeout de 240 min: veja qual fonte demorou |
| `publicar-nacional` | varredura achou CPF íntegro: **não** contorne; investigue a fonte nova (#55 foi um caso assim) |
| `verifica-nacional` | divergência entre banco e brutos: abra issue com a linha do relatório (rode local para ver o relatório completo, que fica só no runner) |
| `verifica-publico-nacional` / `deploy-check-nacional` | base enxuta diferente da origem, `.duckdb` a mais, `.env` na árvore ou sal fraco |
| `publicar-api` | segredo ausente no ambiente `producao`, token sem acesso, ou `vercel deploy` falhou; nada foi promovido |

Logs de repositório público são públicos: toda saída do pipeline passa por uma máscara (`MASCARA_CPF`) que troca qualquer sequência
com formato de CPF por `<11-digitos>`. Os relatórios completos (`data/nacional/verificacao.md`, o JSON do pipeline) não são publicados.

## Checagem de frescor (`frescor-dados.yml`, `scripts/checa_frescor.py`)

`python -m scripts.checa_frescor` (só biblioteca padrão) lê `GET /cobertura` e compara o `coletado_em_max` de **cada** fonte com o
relógio. Toda fonte precisa estar dentro do limite: olhar só a mais fresca esconderia uma CEAP parada atrás de uma Câmara recente.
Saída: 0 ok, 1 fonte vencida (ou sem data), 2 resposta inválida ou API fora do ar; `--so-avisar` sai 0 e deixa o aviso.

- `FRESCOR_MAX_DIAS` (padrão 7, o critério da issue). Com coleta semanal, a idade chega a 7 dias + a duração da rodada + o tempo até
  aprovar e promover o preview: **8 ou 9 é o limite realista**; 7 só se a publicação for automática e no mesmo dia.
- `FRESCOR_LIMITES`: limites por fonte separados por espaço, ex.: `receita_dados_abertos_cnpj=40`.
- `FRESCOR_FALHAR` = `true`: reprova (vermelho). Sem ela, só avisa: em 05/12/2026 a produção já tinha 8 dias (coleta de 27/11/2026),
  então a checagem reprovaria todo dia até a atualização ser ligada.
- O que `coletado_em` mede: quando a base foi montada a partir da fonte, não a data de referência do dado. A Receita é uma foto mensal
  (competência) e a eleição é de 2022: a rodada semanal renova `coletado_em` delas sem mudar o conteúdo.

## Respeito às fontes (`DATA_LICENSES.md`)

- **Frequência**: coleta semanal, domingo de madrugada (baixa carga), e nunca duas rodadas juntas (`concurrency`).
- **Sem paralelismo de download**: o pipeline baixa uma fonte por vez, com as pausas, novas tentativas e `Retry-After` que cada plugin já
  tem (Câmara: pausa e 429; Receita: sequencial, retomada por `Range`). O workflow não muda nada disso.
- **Receita**: publica uma vez por mês, então **só o cron mensal (dia 15) baixa** os 7,2 GB; as rodadas semanais usam os zips do cache do
  GitHub, sem tocar no servidor. O endereço com token (`RFB_CNPJ_BASE_URL`) é segredo, nunca vai para log (o código silencia o `httpx`).
  Ressalvas da fonte (token de compartilhamento, `robots.txt`) continuam valendo: ver `docs/ampliacao/ingest-nacional.md`.
- **BrasilAPI** não é usada (pede para não fazer *crawling*). **OpenSanctions** (CC BY-NC) entra como hoje: uso não comercial.
- **TSE 2022** é baixado de novo toda semana (leitura por `Range`, por UF) porque o bruto dele tem CPF e não pode ir para o cache. Se
  isso pesar para a fonte, a saída é uma rodada sem `tse` com a candidatura da produção anterior, o que exige reaproveitar a origem (pendência).

## Decisões

- **Desligado por padrão, com variável e não só `workflow_dispatch`**: ao entrar na `main`, o `schedule` passa a disparar. Com
  `if: vars.ATUALIZACAO_AGENDADA == 'true'` no job, cada disparo é um no-op visível (*skipped*), e ligar não exige outro PR.
- **Cache só dos zips oficiais da Receita**: o GitHub avisa que "qualquer pessoa com acesso de leitura pode abrir um PR e acessar o
  conteúdo de um cache". Por isso nunca vão para o cache a origem pseudonimizada, o bruto de outras fontes (tem CPF íntegro) nem a base.
  Os zips da Receita são exatamente o que a Receita publica (CPF de sócio já mascarado na origem).
- **Artefato só quando vai ser publicado** (ou pedido no input): artefato de repositório público é baixável por qualquer pessoa logada.
  O conteúdo é a mesma base enxuta que a API serve, mas uma base nova ainda não aprovada não precisa ficar exposta; retenção de 3 dias.
- **Publicação só em preview, com aprovação**: o caminho CLI no CI nunca foi validado; promover para produção é decisão humana.
- **Limites do runner** (documentação do GitHub, lida em 05/12/2026): `ubuntu-latest` em repositório público tem 4 CPUs, 16 GB de RAM e
  14 GB de SSD; job de até 6 h; cache de 10 GB por repositório, despejado após 7 dias sem uso. Medido na rodada real: pico de ~2,0 GB
  de RAM; bruto ~1 GB; Receita 7,2 GB; proposições ~1 h. A RAM sobra; o disco é o gargalo (por isso a limpeza de SDKs).

## Escopo: decisão pendente do mantenedor

Os padrões repetem o escopo da produção (CEAP 2023 a 2025, votos de 2025). Com ele, quase tudo é dado fechado: a rodada semanal
renova as datas de coleta, mas o conteúdo muda pouco (correções da CEAP 2025, CGU, PEP, Receita mensal). Para a atualização trazer o
**ano corrente**, mude `ANOS_CEAP` (ex.: `2024,2025,2026`) e `JANELA_INICIO`/`JANELA_FIM` (ex.: `2026-01-01`/`2026-12-31`). Isso muda
achados (R01, R04, R05) e a comparação entre deputados: é decisão de produto, não de operação.

## O que não foi validado

- **O workflow `atualiza-dados` nunca rodou**, nem em simulação. Sintaxe: YAML lido por parser, cada bloco `run` passou em `bash -n`,
  alguns blocos (parâmetros, pré-condições, Receita, competência, resumo) foram executados localmente com variáveis falsas; `actionlint`
  não estava disponível. `make -n` confere os comandos.
- Tempo real no runner hospedado (a medição foi no Mac do autor), espaço livre real depois da limpeza, e se a coleta inteira cabe em 240 min.
- Download da Receita a partir do IP do GitHub (o servidor pode recusar ou ser mais lento), e o tempo do download.
- Salvar e restaurar 7,2 GB no cache do Actions (tamanho por entrada, tempo, despejo pelo limite de 10 GB).
- A máscara de log: cobre o formato do CPF, não nomes; os logs do pipeline foram lidos no código, não numa rodada real.
- O job `publicar-api`: `vercel deploy` com `VERCEL_ORG_ID`/`VERCEL_PROJECT_ID` no CI, o tamanho do envio e o preview com a base nova.
- A checagem de frescor rodou localmente contra a produção (resultado: 9 de 10 fontes com 8 dias), não no GitHub.
- "Dados publicados com no máximo 7 dias" **não está garantido**: depende de ligar a atualização, validar a publicação e automatizar a promoção.
