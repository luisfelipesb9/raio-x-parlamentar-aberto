# ADR-012 — Fonte IBGE de população por município e "emendas por habitante" na R07
Status: Aceito · 2026-12-05 (aceito em 2026-12-06: a decisão está implementada e mesclada na `main`)

## Contexto
A R07 compara os votos do deputado nas cidades que receberam emendas dele com os votos nas demais cidades do estado, mas o valor
das emendas aparece sem relação com o tamanho da cidade: R$ 200 mil em uma cidade de mil habitantes e em uma de 300 mil querem
dizer coisas diferentes. A issue #22 pede a população por município para mostrar "emendas por habitante". Nenhuma fonte atual
traz população. O código de município das emendas (CGU, 7 dígitos, `\d{7}`) e dos votos (`votos_municipio`, vindo da API de
localidades do IBGE) é o do IBGE com dígito verificador, então o casamento é direto.

## Decisão
1. **Fonte** `sources/ibge` (`IbgeSource`, registro `ibge`; `Fact.fonte` = `ibge_agregados_populacao`). Usa a API de agregados do IBGE:
   tabela **6579** (Estimativas de População), variável **9324** (População residente estimada), nível **N6** (município), em
   **uma única requisição** (`/api/v3/agregados/6579/periodos/{ano}/variaveis/9324?localidades=N6[all]`, ~690 KB; a resposta de 2026-12-05 trouxe 5.571 entradas no nível N6, número que não conferi contra contagem oficial).
   Timeout de 60 s e até 5 tentativas com espera exponencial em 429, 5xx e erro de rede (outro 4xx aborta). Resposta fora do formato
   ou com menos de 5.000 entradas (folga abaixo das 5.571 observadas) é recusada e nada é gravado (resposta cortada geraria uma base que parece completa).
   O bruto fica em `data/raw/ibge/ibge_populacao_{ano}.json` com hash no manifesto; `--reusar-raw` o reaproveita se estiver legível e completo.
2. **Por que a tabela 6579 e não o Censo 2022** (tabelas 4714/9514): as estimativas são anuais e acompanham a população atual; o Censo é
   de 2022 e já tem três anos de defasagem em relação às emendas mais recentes. As estimativas são projeções do IBGE para 1º de julho,
   não contagem; por isso o achado mostra o **ano** da população e o texto fala em "estimativa". O Censo continua possível como alternativa
   (outra fonte de `populacao_municipio` com o mesmo contrato), sem mudar este ADR.
3. **Ano**: padrão **2026** (a última estimativa publicada na consulta de 2026-12-05; a API devolveu 2026 com o período `-1`). O ano é
   parâmetro (`--ano-populacao`, `fetch(ano=)`) e vem dentro do fato; atualizar é trocar o ano e coletar de novo. A população usada pode ser de
   ano diferente do ano de cada emenda: é uma ressalva registrada em `limitacoes` da R07, não um erro. Com mais de um ano no banco, a R07 usa a
   mais recente de cada cidade e informa o mais antigo usado em `ano_populacao`.
4. **Novo tipo de fato** `populacao_municipio` (linha em `docs/fact_types.md`): chave `{ano}:{municipio_ibge}`, `id_oficial` igual à
   chave (o par ano e município é o que o IBGE publica; assim duas edições não colidem na evidência), `url` aponta para o valor daquele
   município na própria API. Atributos: `municipio_ibge` (7 dígitos), `nome`, `uf` (None se o nome vier sem a sigla), `ano`, `populacao` (int).
   Valor ausente (`...`, `-`, `X`), zero ou código sem 7 dígitos não vira fato: falta de dado não é população zero.
5. **Pipeline**: passo `ibge` (`--fontes ...,ibge`), sem dependência de deputado; com `--uf` grava só a UF. Regravar o mesmo ano não duplica; outro ano permanece.
   Se o IBGE estiver indisponível (403, 5xx esgotado, erro de rede ou resposta inválida), o passo **não derruba a rodada** (mesmo precedente da Receita, `indisponiveis`):
   avisa no log, grava `relatorio["ibge"] = {"indisponivel": motivo}`, mantém a população já gravada e a rodada segue (ligação de CNPJ e relatório incluídos).
   Não entra por padrão em nenhum alvo do Makefile; quem quer a métrica acrescenta `ibge` a `--fontes`.
6. **R07**: acrescenta aos `valores` do achado a conta por habitante **inteira**, para ela não ser lida junto de números que somam outra coisa:
   `emendas_por_habitante` (R$, guardado com 6 casas; a tela mostra 2 e escreve "menos de R$ 0,01" quando é menor que isso),
   `valor_emendas_com_populacao` (o numerador), `populacao_destino` (o denominador), `n_municipios_populacao`, `ano_populacao`,
   `ano_emenda_min` e `ano_emenda_max` (período das emendas da conta; somem se nenhuma tem ano). Cita a população como evidência (até 5 cidades).
   - A conta é (soma do valor empenhado das emendas) / (soma da população) **só das cidades que receberam emenda e têm população**. Ela
     **não** é o `valor_emendas` do achado, que soma também emendas sem cidade identificada (parte relevante das emendas não tem município identificado: a CGU grava `None`; a revisão independente viu cerca de 80% na amostra, número que não refiz) e
     de cidades sem população; os dois números aparecem lado a lado no painel, com o numerador rotulado.
   - É a **soma de todos os anos** das emendas (o arquivo da CGU traz muitos anos; a revisão viu 2015 a 2026 na amostra) dividida pela população de **um** ano: não é valor anual, e o rótulo diz isso.
   - `n_municipios_populacao` conta cidades com emenda e população, **mesmo as sem voto registrado**; "Cidades que receberam emendas" (`n_municipios_destino`) conta só as que
     têm voto registrado. Os dois podem diferir (ex.: 9 e 8) e o rótulo avisa.
   - Cidade sem população fica fora das duas somas; sem nenhuma, as chaves não aparecem.
   **Limiar (`razao_minima`), CF, penalidades e texto da conclusão não mudam**; mudar a regra é assunto da #18.
   O casamento é **exato pelo código de 7 dígitos**, o único que a CGU grava (código com outro tamanho vem como `None`, e `votos_municipio` usa os ids de 7 dígitos
   da API de localidades). Não há casamento por prefixo de 6 dígitos: seria código sem uso.
7. **Contrato**: `CONTRACT_VERSION` **continua 0.2.0**. O modelo `Fact` não muda (`atributos` é um dicionário aberto) e `Finding.valores` também é aberto;
   o precedente é o dos tipos de fato anteriores (`empresa`, `socio`, `votos_municipio`) e do CNPJ alfanumérico, adicionados sem bump. O que muda
   é só o contrato de atributos de `docs/fact_types.md`, por isso este ADR. Quem lê `valores` deve tratar as quatro chaves novas como opcionais.
8. **Publicação**: `populacao_municipio` não entra em `TIPOS_INTEGRAIS`; no banco público ficam só os fatos citados como evidência (por isso a R07 cita a população).
   O web ganha rótulos para as quatro chaves e para a fonte (em linguagem simples, "R$ X por habitante", sem juízo).

## Consequências
- Um achado antigo da R07 (sem população) continua válido; a métrica aparece depois de `make ingest`/`infer` com a fonte ligada.
- A métrica descreve o tamanho das emendas frente à cidade; **não** diz se o valor é adequado ou justo, e não é critério de acusação.
- Empresa não tem código IBGE de município (arquivos da Receita trazem TOM/SIAFI), então a população só serve ao destino das emendas.
- Termos de uso da API do IBGE continuam **não confirmados** (ver `DATA_LICENSES.md`); o uso se limita a um número por município, com crédito ao IBGE.
- Pendências: ingestão nacional real com a fonte ligada não foi rodada; exibir a métrica em destaque na ficha (hoje ela aparece nos números da verificação do achado) fica para depois.
