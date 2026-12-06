# Atualização automática dos dados (issue #16)

Runbook dos dois workflows que cuidam da atualização da base nacional. **Estado em 06/12/2026: o workflow de
atualização foi escrito e revisado, mas NUNCA foi executado** (nem manualmente). Ele entra na `main` desligado.

| Workflow | O que faz | Roda sozinho desde o merge? |
|---|---|---|
| `.github/workflows/frescor-dados.yml` | todo dia 12:00 UTC, `GET /cobertura` da API de produção e confere a idade da última coleta de cada fonte | **sim** (só lê um endpoint público; por padrão só avisa) |
| `.github/workflows/atualiza-dados.yml`, jobs `decide` e `atualiza` | coleta nacional, motor, base enxuta e as três verificações | **não**: o agendamento dispara, mas o `decide` sai como *skipped* até a variável `ATUALIZACAO_AGENDADA` = `true`. A execução manual (`workflow_dispatch`, só da `main`) roda sempre |
| `.github/workflows/atualiza-dados.yml`, job `publicar-api` | deploy de **preview** da API na Vercel com a base nova | **não**: precisa de `PUBLICAR_API` = `true` **e** aprovação no ambiente `producao`; promover para produção continua manual |

Os três jobs só rodam na branch `main` (`github.ref == 'refs/heads/main'`) e só neste repositório (nunca em fork). Nas expressões do
Actions a comparação de texto ignora maiúsculas (`TRUE` vale como `true`); no shell, os interruptores são passados para minúsculas.

## O que o `atualiza-dados` faz, passo a passo

1. **`decide`** (sem segredo, sem ambiente): escolhe o modo da Receita e o escopo. Manual: pelos *inputs*. Agendado: `baixar` no cron
   mensal (dia 15) e `cache` no semanal (domingo); **se o domingo cair no dia 15, a semanal não roda** (o mensal do mesmo dia já faz a
   coleta completa). Escopo: `ANOS_CEAP`, `JANELA_INICIO`, `JANELA_FIM` (input > variável de repositório > padrão `2023,2024,2025` e
   `2025-01-01` a `2025-12-31`, o escopo da produção de 30/11/2026). Tudo, inclusive `simular` e `guardar_artefato`, é validado por
   expressão regular antes de virar saída do job (nada de texto livre no shell).
2. **Pré-condições** (job `atualiza`, antes de qualquer coleta): falha com mensagem clara se faltar `RAIO_X_ID_SALT`, se faltar a variável
   `RAIO_X_ID_SALT_FP` ou se **o sal não bater com essa impressão digital** (ver "Impressão digital do sal"), e se `receita=baixar` vier
   sem `RFB_CNPJ_BASE_URL`. O valor do sal nunca é impresso. `RFB_CNPJ_BASE_URL` só entra no ambiente dos passos na rodada que baixa a Receita.
3. **Disco.** Com Receita, apaga SDKs pré-instalados que o job não usa (.NET, Android, GHC, CodeQL) e exige 25 GB livres (8 GB sem Receita).
4. **Simulação** (`simular: true`): confere segredos e impressão do sal, mostra os comandos com `make -n` no resumo e para. Não coleta nada.
   É o primeiro teste a fazer.
5. **Receita.** `cache`: restaura os zips da competência mais recente do cache do Actions e roda com `--receita-sem-baixar
   --receita-competencia <AAAA-MM>` (sem tocar no servidor da Receita). Sem cache, falha antes da coleta pedindo `baixar`.
   `baixar`: baixa a competência mais recente (≈7,2 GB, sequencial, com as pausas e retomadas do código) e, depois da coleta, salva só a
   competência completa no cache (`receita-zips-<AAAA-MM>`), descoberta por `ProvedorReceitaMensal.competencias_completas_no_disco()`
   (método público do provedor, com teste). `pular`: `LIMITE_RFB=0`; a base fica sem empresas e sócios e **nunca é publicada**.
6. **Coleta**: `make ingest-nacional` (timeout de 240 min), sem `--reusar-raw`: as demais fontes são baixadas de novo a cada rodada.
7. **Idade da Receita**: a competência usada vai para o resumo do job. **Mais de 2 meses antes do mês da rodada** (variável de workflow
   `RECEITA_MAX_MESES`), ou competência desconhecida, e a base **não é publicada**: o job termina vermelho mesmo com as verificações ok.
   É o que pega o download mensal falhando e o cache servindo a mesma competência para sempre.
8. **Motor, varredura de CPF e base enxuta**: `make publicar-nacional`. Ele já roda o motor (`engine.run`) sobre a origem; por isso não
   há um `make infer` separado (`make infer` sem `RAIO_X_DB` apontaria para `data/raio_x.duckdb`, o banco errado).
9. **Verificações**, na ordem, cada uma só se a anterior passou: `make verifica-nacional` (CEAP e governismo contra os brutos),
   `make verifica-publico-nacional` (base enxuta contra a origem), `make deploy-check-nacional` (só a base pública na árvore, sem CPF íntegro, sal forte).
10. **Veredito.** `publicavel=true` só se os cinco passos acima terminaram em `success`, a Receita não foi pulada nem está velha e não é simulação.
11. **Artefato**: a base enxuta vira o artefato `base-publica-nacional` (3 dias) se `publicavel` e (`PUBLICAR_API` = `true` ou o input
    `guardar_artefato`). Ver "Decisões": ele é enviado **antes** da aprovação.
12. **Resumo** (`$GITHUB_STEP_SUMMARY`, sempre): competência da Receita, situação de cada passo, **as contagens das duas verificações**
    (`N conferências: X ok, Y com divergência, Z não verificadas`, a última linha da saída de cada uma), o motivo de não publicar e, se
    publicável, tamanho, deputados, achados, nós e arestas. Nenhum nome, CPF ou trecho de relatório.
13. **`publicar-api`** (terceiro job): confere de novo segredos e a impressão do sal (agora do ambiente `producao`), monta uma pasta limpa
    (checkout novo + só o artefato em `data/sample/raio_x_publico.duckdb`, o único caminho que o `.vercelignore` reabre), roda
    `make deploy-check` e `vercel deploy` (CLI `vercel@66.6.0`) **de preview**. A URL do preview vai para o resumo.

Concorrência: o job `atualiza` tem o grupo `atualiza-dados-coleta` (nunca duas coletas juntas; a segunda espera). O `publicar-api` tem
grupo próprio, `atualiza-dados-publicar`, com `cancel-in-progress`: uma base mais nova substitui a que ainda espera aprovação, e uma
publicação parada na aprovação não segura as coletas seguintes. Demais travas: `permissions: contents: read`, `timeout-minutes: 345` na
coleta (limite do runner: 6 h por job), segredos só no `env` dos passos que os usam, nunca no das actions de terceiros.

## Segredos e variáveis que o mantenedor precisa criar

Settings > Environments e Settings > Secrets and variables > Actions. Nomes exatos:

| Nome | Tipo | Onde | Para quê |
|---|---|---|---|
| `RAIO_X_ID_SALT` | segredo | ambiente **`coleta`** | pseudonimização. **Tem de ser o MESMO sal da produção** (o da Vercel), senão os ids pseudonimizados mudam a cada atualização |
| `RFB_CNPJ_BASE_URL` | segredo | ambiente `coleta` | endereço do compartilhamento público da Receita (leva um token; ver `docs/ampliacao/ingest-nacional.md`). Só usado com `receita=baixar` |
| `RAIO_X_ID_SALT` | segredo | ambiente **`producao`** | o mesmo valor, para o `make deploy-check` da pasta que vai ao ar |
| `VERCEL_TOKEN` | segredo | ambiente `producao` | token da Vercel com acesso ao projeto `raio-x-parlamentar-api` |
| `VERCEL_ORG_ID` | segredo | ambiente `producao` | id do time/conta na Vercel (`.vercel/project.json` depois de um `vercel link` local) |
| `VERCEL_PROJECT_ID` | segredo | ambiente `producao` | id do projeto da API (mesmo arquivo) |
| `RAIO_X_ID_SALT_FP` | variável | repositório | **obrigatória**: impressão digital do sal da produção (abaixo). Ausente, os dois jobs falham antes de coletar ou publicar |
| `ATUALIZACAO_AGENDADA` | variável | repositório | `true` liga o agendamento semanal e mensal |
| `PUBLICAR_API` | variável | repositório | `true` liga o artefato e o job `publicar-api` |
| `ANOS_CEAP`, `JANELA_INICIO`, `JANELA_FIM` | variáveis (opcionais) | repositório | escopo da coleta (ver "Escopo") |
| `FRESCOR_URL`, `FRESCOR_MAX_DIAS`, `FRESCOR_LIMITES`, `FRESCOR_FALHAR` | variáveis (opcionais) | repositório | checagem de frescor (ver abaixo) |

**Ambientes:** `coleta` **e** `producao` devem ser restritos à branch `main` (*Deployment branches and tags* > *Selected branches* > `main`).
`producao` precisa de **Required reviewers** e tem de ser criado **antes** de `PUBLICAR_API` = `true`: se um job referencia um ambiente
que não existe, o GitHub o cria **sem proteção** e o deploy de preview sairia sem aprovação. Segredos de ambiente valem só para jobs
que declaram aquele ambiente; PR de fork não recebe nenhum segredo.

### Impressão digital do sal (`RAIO_X_ID_SALT_FP`)

Tamanho não prova que o sal é o da produção. Os dois jobs comparam a impressão do sal do ambiente com a variável `RAIO_X_ID_SALT_FP`
(`python3 -m scripts.impressao_sal --conferir`, comparação em tempo constante) e falham se não baterem. A impressão é
HMAC-SHA256 com o sal como chave sobre o texto fixo `raio-x-parlamentar:impressao-do-sal:v1`, em hex. Não é reversível na prática (seria
preciso adivinhar o sal inteiro, e o `deploy-check` exige 32+ caracteres aleatórios), por isso pode ser variável e não segredo.

Gerar localmente, com o sal da produção (o mesmo da Vercel), sem gravá-lo em arquivo nem no histórico:

```bash
read -rs RAIO_X_ID_SALT && export RAIO_X_ID_SALT   # cole o sal; nada aparece na tela
python3 -m scripts.impressao_sal                    # imprime só a impressão (64 caracteres hex)
unset RAIO_X_ID_SALT
```

Cole a saída em Settings > Secrets and variables > Actions > Variables > `RAIO_X_ID_SALT_FP`. Se o sal for trocado (o que invalida todos os
pseudônimos, ADR-006), gere a impressão de novo.

## Como ligar, em ordem

1. Criar o ambiente `coleta` (branch `main`) com `RAIO_X_ID_SALT` e `RFB_CNPJ_BASE_URL`, e a variável `RAIO_X_ID_SALT_FP`.
2. Actions > atualiza-dados > Run workflow com **`simular: true`**: confere segredos e impressão e mostra os comandos.
3. Run workflow com **`receita: baixar`** (rodada completa; enche o cache da Receita). Ler o resumo e o log. Comparar as contagens com
   `docs/ampliacao/rodada-nacional.md`.
4. Run workflow com **`receita: cache`**: confere que a Receita sai do cache sem rede.
5. Só então: variável `ATUALIZACAO_AGENDADA` = `true`.
6. Publicação: criar o ambiente `producao` (branch `main`, **com revisores obrigatórios**) e os quatro segredos; variável `PUBLICAR_API` = `true`.
   Na rodada seguinte, **aprovar o job em até 3 dias** (o artefato com a base expira depois disso e o job falha sem publicar; a próxima
   rodada traz outro), abrir o preview logado na Vercel e conferir `/saude` (`status: ok`, `pseudonimizado: true`, `n_deputados`, `n_findings`).
7. Promover (manual): `vercel promote <url-do-preview>` ou pelo painel (Deployments > ... > Promote to Production).
8. Com tudo isso estável, `FRESCOR_FALHAR` = `true` para a checagem de frescor reprovar de verdade.

**Rollback do deploy**: `vercel rollback` (ou Deployments > deploy anterior > Promote to Production) e conferir `/saude`. Desligar tudo:
apagar (ou pôr `false` em) `ATUALIZACAO_AGENDADA` e `PUBLICAR_API`; os workflows voltam a sair como *skipped*.

## Rodar manualmente

Actions > **atualiza-dados** > Run workflow (branch `main`; de outra branch os jobs saem *skipped*). Inputs: `receita` (`cache` | `baixar` |
`pular`), `simular`, `guardar_artefato`, `anos_ceap`, `janela_inicio`, `janela_fim`. Pela linha de comando:

```bash
gh workflow run atualiza-dados.yml --repo luisfelipesb9/raio-x-parlamentar-aberto --ref main -f simular=true
gh workflow run atualiza-dados.yml --repo luisfelipesb9/raio-x-parlamentar-aberto --ref main -f receita=baixar
gh workflow run frescor-dados.yml --repo luisfelipesb9/raio-x-parlamentar-aberto --ref main
```

Local, sem GitHub: `RAIO_X_ID_SALT=<sal> make ingest-nacional publicar-nacional verifica-nacional verifica-publico-nacional deploy-check-nacional`
(ver `docs/HANDOFF.md`, item 8 de "O que falta").

## Quando falha

O resumo do job diz o primeiro passo que não terminou em `success`. Nada é publicado e nenhum artefato é guardado.

| Passo | O que olhar |
|---|---|
| `decide` | input ou variável fora do formato |
| Pré-condições | segredo ausente; `RAIO_X_ID_SALT_FP` ausente; sal que não confere (não é o da produção, ou a impressão foi gerada de outro sal) |
| Espaço mínimo | o runner mudou de imagem; ajuste a lista do passo "Liberar disco" |
| Argumentos da Receita | cache vazio (expira após 7 dias sem uso, ou foi despejado pelo limite de 10 GB): rode com `receita=baixar` |
| Coleta | log do passo (CPF mascarado). Fonte fora do ar ou 429: rode de novo mais tarde; o código já tenta de novo com espera. Timeout de 240 min: veja qual fonte demorou |
| Idade da Receita | competência com mais de 2 meses: o download mensal falhou (servidor da Receita, token do `RFB_CNPJ_BASE_URL` vencido); rode com `receita=baixar` |
| `publicar-nacional` | varredura achou CPF íntegro: **não** contorne; investigue a fonte nova (#55 foi um caso assim) |
| `verifica-nacional` | divergência entre banco e brutos: abra issue com a linha do relatório (rode local para ver o relatório completo, que fica só no runner) |
| `verifica-publico-nacional` / `deploy-check-nacional` | base enxuta diferente da origem, `.duckdb` a mais, `.env` na árvore ou sal fraco |
| `publicar-api` | segredo ausente ou sal que não confere no ambiente `producao`, artefato expirado (aprovação depois de 3 dias), token sem acesso ou `vercel deploy` falhou; nada foi promovido |

Logs de repositório público são públicos. A saída do pipeline passa por uma máscara (`MASCARA_CPF`) que troca sequências com formato de
CPF (11 dígitos, com ou sem pontuação) por `<11-digitos>`. É uma **rede de segurança, não garantia**: não pega CPF escrito de outro jeito
nem nomes; a proteção principal continua sendo a pseudonimização e a varredura do pipeline. Os relatórios completos
(`data/nacional/verificacao.md`, o JSON do pipeline) não são publicados.

## Checagem de frescor (`frescor-dados.yml`, `scripts/checa_frescor.py`)

`python -m scripts.checa_frescor` (só biblioteca padrão) lê `GET /cobertura` e compara o `coletado_em_max` de **cada** fonte com o
relógio. Toda fonte precisa estar dentro do limite: olhar só a mais fresca esconderia uma CEAP parada atrás de uma Câmara recente.
Saída: 0 ok; 1 fonte vencida (ou sem data); 2 erro de uso (URL que não é `https`, `nan`, `inf` ou número <= 0); 3 resposta inválida
(JSON fora do formato, data ilegível ou **no futuro**, que não conta como "fresca"), resposta cortada ou API fora do ar. `--so-avisar`
transforma 1 e 3 em 0 e deixa o aviso; erro de uso continua 2 (configuração errada reprova sempre).

- `FRESCOR_MAX_DIAS` (padrão 7, o critério da issue). Com coleta semanal, a idade chega a 7 dias + a duração da rodada + o tempo até
  aprovar e promover o preview: **8 ou 9 é o limite realista**; 7 só se a publicação for automática e no mesmo dia.
- `FRESCOR_LIMITES`: limites por fonte separados por espaço, ex.: `receita_dados_abertos_cnpj=40`.
- `FRESCOR_FALHAR` = `true`: reprova (vermelho). Sem ela, só avisa: em 06/12/2026 a produção já tinha 9 dias (coleta de 27/11/2026),
  então a checagem reprovaria todo dia até a atualização ser ligada.
- O que `coletado_em` mede: quando a base foi montada a partir da fonte, não a data de referência do dado. A Receita é uma foto mensal
  (competência) e a eleição é de 2022: a rodada semanal renova `coletado_em` delas sem mudar o conteúdo.

A página "Fontes e método" do site mostra o mesmo dado ao leitor: o intervalo das últimas coletas ("Dados coletados entre 27/11/2026 e
30/11/2026"), quantas fontes estão na data mais antiga e quais fontes não têm data de coleta.

## Respeito às fontes (`DATA_LICENSES.md`)

- **Frequência**: coleta semanal, domingo de madrugada (baixa carga), nunca duas rodadas juntas e nunca duas no mesmo dia (domingo dia 15).
- **Sem paralelismo de download**: o pipeline baixa uma fonte por vez, com as pausas, novas tentativas e `Retry-After` que cada plugin já
  tem (Câmara: pausa e 429; Receita: sequencial, retomada por `Range`). O workflow não muda nada disso.
- **Receita**: publica uma vez por mês, então **só o cron mensal (dia 15) baixa** os 7,2 GB; as rodadas semanais usam os zips do cache do
  GitHub, sem tocar no servidor. O endereço com token (`RFB_CNPJ_BASE_URL`) é segredo, só entra na rodada que baixa e nunca vai para log
  (o código silencia o `httpx`). Ressalvas da fonte (token de compartilhamento, `robots.txt`): ver `docs/ampliacao/ingest-nacional.md`.
- **BrasilAPI** não é usada (pede para não fazer *crawling*). **OpenSanctions** (CC BY-NC) entra como hoje: uso não comercial.
- **TSE 2022** é baixado de novo toda semana (leitura por `Range`, por UF) porque o bruto dele tem CPF e não pode ir para o cache. Se
  isso pesar para a fonte, a saída é uma rodada sem `tse` com a candidatura da produção anterior, o que exige reaproveitar a origem (pendência).

## Limites do GitHub que afetam a operação

- **Runner** (documentação do GitHub, lida em 05/12/2026): `ubuntu-latest` em repositório público tem 4 CPUs, 16 GB de RAM e 14 GB de
  SSD; job de até 6 h. Medido na rodada real: pico de ~2,0 GB de RAM; bruto ~1 GB; Receita 7,2 GB; proposições ~1 h. A RAM sobra; o disco
  é o gargalo (por isso a limpeza de SDKs).
- **Cache**: 10 GB por repositório; entrada **sem uso por 7 dias é despejada**. A rodada semanal restaura o cache da Receita a cada 7 dias,
  ou seja, **no limite**: uma semana pulada (rodada que falhou antes de restaurar, domingo dia 15 em que o mensal falhou) pode apagar o
  cache e a rodada seguinte falha pedindo `receita=baixar`. Duas competências (2 × 7,2 GB) não cabem juntas; a mais antiga é despejada.
- **Agendamento**: em repositório público, o GitHub **desliga os workflows agendados depois de 60 dias sem atividade no repositório**
  (sem commit). Os dois workflows param em silêncio; reative em Actions > (workflow) > *Enable workflow*. A checagem de frescor também para,
  então ela não avisa disso: confira de vez em quando a data do último run.
- **Artefato**: 3 dias de retenção, baixável por qualquer conta logada no GitHub enquanto existir.

## Decisões

- **Desligado por padrão, com variável e não só `workflow_dispatch`**: ao entrar na `main`, o `schedule` passa a disparar. Com
  `if: vars.ATUALIZACAO_AGENDADA == 'true'` no `decide`, cada disparo é um no-op visível (*skipped*), e ligar não exige outro PR.
- **Cache só dos zips oficiais da Receita**: o GitHub avisa que "qualquer pessoa com acesso de leitura pode abrir um PR e acessar o
  conteúdo de um cache". Por isso nunca vão para o cache a origem pseudonimizada, o bruto de outras fontes (tem CPF íntegro) nem a base.
  Os zips da Receita são exatamente o que a Receita publica (CPF de sócio já mascarado na origem).
- **Artefato antes da aprovação (exposição conhecida)**: com `PUBLICAR_API` = `true`, a base enxuta é enviada como artefato pelo job
  `atualiza`, **antes** de alguém aprovar o `publicar-api`, e fica **baixável por qualquer conta logada no GitHub durante 3 dias**, aprovada
  ou não. O conteúdo é do mesmo tipo da base que a API pública já serve (pseudonimizada, conferida pela varredura e pelas três verificações),
  mas uma base nova, ainda não aprovada, fica exposta. Sem `PUBLICAR_API` (e sem o input `guardar_artefato`), nenhum artefato é enviado.
  Cifrar o artefato fica como melhoria futura (não feito).
- **Publicação só em preview, com aprovação**: o caminho CLI no CI nunca foi validado; promover para produção é decisão humana.
- **Impressão do sal**: confere que o sal é o da produção sem expor o sal (o tamanho mínimo sozinho não prova nada).

## Escopo: decisão pendente do mantenedor

Os padrões repetem o escopo da produção (CEAP 2023 a 2025, votos de 2025). Com ele, quase tudo é dado fechado: a rodada semanal
renova as datas de coleta, mas o conteúdo muda pouco (correções da CEAP 2025, CGU, PEP, Receita mensal). Para a atualização trazer o
**ano corrente**, mude `ANOS_CEAP` (ex.: `2024,2025,2026`) e `JANELA_INICIO`/`JANELA_FIM` (ex.: `2026-01-01`/`2026-12-31`). Isso muda
achados (R01, R04, R05) e a comparação entre deputados: é decisão de produto, não de operação.

## O que não foi validado

- **O workflow `atualiza-dados` nunca rodou**, nem em simulação. Sintaxe: YAML lido por parser, cada bloco `run` passou em `bash -n`,
  e os blocos de decisão, pré-condições (com impressão do sal certa, errada e ausente), Receita, competência, idade da Receita, veredito e
  resumo foram executados localmente com variáveis falsas (bash 5); `actionlint` não estava disponível. `make -n` confere os comandos.
- Tempo real no runner hospedado (a medição foi no Mac do autor), espaço livre real depois da limpeza, e se a coleta inteira cabe em 240 min.
- Download da Receita a partir do IP do GitHub (o servidor pode recusar ou ser mais lento), e o tempo do download.
- Salvar e restaurar 7,2 GB no cache do Actions (tamanho por entrada, tempo, despejo pelo limite de 10 GB).
- Como o `concurrency` do job interage com a espera de aprovação de ambiente (se o job à espera conta no grupo).
- A máscara de log: cobre o formato do CPF, não nomes; os logs do pipeline foram lidos no código, não numa rodada real.
- O job `publicar-api`: `vercel deploy` com `VERCEL_ORG_ID`/`VERCEL_PROJECT_ID` no CI, o tamanho do envio e o preview com a base nova.
- A checagem de frescor rodou localmente contra a produção (9 de 10 fontes com 9 dias em 06/12/2026), não no GitHub.
- O e2e de "Fontes e método" (`tests/e2e/fontes.spec.ts`) foi ajustado, mas não rodou.
- "Dados publicados com no máximo 7 dias" **não está garantido**: depende de ligar a atualização, validar a publicação e automatizar a promoção.
