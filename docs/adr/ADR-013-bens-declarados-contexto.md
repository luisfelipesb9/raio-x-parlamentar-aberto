# ADR-013 — Bens declarados dos candidatos (TSE): fato `bem_declarado`, só como contexto
Status: Aceito · 2026-12-05 (aceito em 2026-12-06: a decisão está implementada e mesclada na `main`)

## Contexto
A issue #23 pede o patrimônio que o deputado declarou ao se candidatar, como contexto na ficha. O TSE publica o conjunto "Bens de
candidatos" de 2022 (arquivo `bem_candidato_2022.zip`, um CSV por UF e todos os cargos, em latin-1, `;`, vírgula decimal).
Duas coisas pesam mais que o resto:
1. **Privacidade.** Cada linha traz uma descrição livre do bem (`DS_BEM_CANDIDATO`) que o candidato digita: pode ter endereço, placa de
   veículo, número de conta e agência, nome de cônjuge ou sócio. Isso é dado de terceiros e, no caso de endereço e conta, risco para o
   próprio candidato.
2. **Ética.** Patrimônio não é indício de nada. Comparar ou somar o que alguém declarou em eleições diferentes convida a ler
   "enriquecimento" onde pode haver só mudança de critério, atualização de valor ou erro de preenchimento (princípios do projeto:
   processo ou número sem prova não é culpa).

## Decisão
**Tipo de fato `bem_declarado`** (`docs/fact_types.md`): `chave` = `{ano}:{sq_candidato}:{ordem}`, `fonte` = `tse_bem_candidato`,
`id_oficial` = `{sq_candidato}:{ordem}`, `url` = o zip oficial do ano. Atributos: `ano`, `sq_candidato`, `ordem` (número do bem na
declaração, ou `None`), `tipo_bem_codigo`, `tipo_bem` (categoria do TSE, ex.: "Casa"), `valor` (float em reais; `None` se o TSE não
informa, é ilegível ou negativo) e, quando o candidato foi ligado a um deputado, `deputado_id` e `deputado_cf`. Ordem repetida na
mesma declaração ganha `#2`, `#3` na chave; sem ordem válida a chave usa `sem-ordem`.

**O que é gravado e o que não é.**
- A descrição livre do bem **nunca é guardada**: `DS_BEM_CANDIDATO` não está na lista de colunas do plugin. O leitor de CSV lê a linha
  inteira do arquivo, mas copia só as 7 colunas listadas e descarta o resto na hora; por isso a descrição não chega ao bruto local
  (`data/raw/tse/tse_bens_{ano}_{UF}.json`), ao banco de trabalho, ao banco público, à API nem a log (o descarte registra só uma
  contagem). Também ficam de fora as datas de atualização e as demais colunas administrativas.
- **Leitura estrita.** Só vale a linha com exatamente as colunas do cabeçalho: aspas internas sem escape somadas a um `;` na descrição
  criam colunas a mais e deslocariam um trecho da descrição para outro campo (valor, ou categoria se as colunas viessem em outra
  ordem). Linha com número de colunas diferente, SQ não numérico, código de categoria não numérico ou categoria vazia ou com mais de 120
  caracteres é descartada e contada (`linhas_descartadas` no bruto e uma linha de aviso no pipeline). O valor vai ao bruto já
  normalizado (número em reais ou `None`; negativo vira `None`), nunca como texto cru. Limite: um deslocamento que preserve o número de
  colunas e passe nessas validações não seria detectado; a garantia é a de que só texto curto e plausível de categoria chega ao banco.
- O bruto local guarda as linhas de **todos os cargos** da UF (o arquivo não tem a coluna de cargo), só com as 7 colunas usadas. Só
  entram no banco os bens de candidatos que a resolução ligou a um deputado.
- Defesa em profundidade: se algum texto de `bem_declarado` um dia trouxer CPF, a pseudonimização o troca por hash e a varredura o acusa
  (teste com CPF plantado).

**Quem recebe bens.** Patrimônio é dado sensível, então só se liga ao deputado a candidatura resolvida com certeza **≥ 0,8** (CPF íntegro
igual, ou nome e UF únicos nos dois sentidos). O desempate só por partido (0,7), aceito para a candidatura, **não basta** aqui, e
`deputado_cf` **ausente bloqueia** (nunca vale 1,0). Deputado sem ligação firme fica sem bens. A identidade é conferida em dois lugares,
para não sobreviver a uma mudança: (1) a **API deriva a ligação na leitura**, da candidatura de hoje (mesmo SQ e ano, `deputado_id` do
deputado e `deputado_cf` ≥ 0,8), e usa o `cf` dela, não o carimbo gravado no bem; (2) o passo `tse` **apaga**, mesmo sem `--bens-tse`,
os bens dos SQ que não têm mais dono firme (por exemplo, quando aparece um homônimo na mesma UF e a candidatura cai para 0,7).

**Só a eleição de 2022.** É a única coletada e exposta (`ANO_BENS`): `--bens-tse` com outro `--ano-eleicao` é recusado antes de coletar
e a API só devolve 2022, mesmo que haja fato de outro ano na base. Mostrar mais de uma declaração exige decidir antes como apresentá-las
sem convidar à comparação; isso é um novo ADR.

**Coleta opt-in.** `--bens-tse` (padrão desligado), dentro do passo `tse`: uma UF por vez, por HTTP Range só do membro da UF,
com `--reusar-raw` e manifesto como nas demais coletas. Em `make ingest-nacional`: `ARGS="--bens-tse"`.

**Exposição.** `GET /deputados/{id}/bens` (somente leitura): bens agrupados por eleição, cada um só com `ordem`, `tipo` (categoria) e
`valor`; `cf` e `nivel` da identificação; `url_fonte` (arquivo oficial) e `url_consulta` (DivulgaCandContas); e um `aviso` fixo: "Bens
declarados à Justiça Eleitoral por quem se candidatou. É autodeclaração e não é verificada por este site. [...] Não indica
irregularidade." Deputado sem bens recebe 200 com lista vazia, e `fonte_na_base` diz se a base tem algum bem ingerido: com a coleta desligada (o padrão)
é `false`, e a ficha **esconde o bloco**, porque lista vazia não quer dizer que o deputado não declarou nada. Com a fonte na base e sem
bens ligados ao deputado, a ficha diz que isso não permite concluir nada (pode não ter sido possível ligar a candidatura com certeza). Na ficha, o conteúdo fica em "Dados e verificação", **não** entre os
alertas. `bem_declarado` entra em `TIPOS_INTEGRAIS` da publicação (só categoria e valor, só de deputados), para o banco público enxuto
responder igual ao de trabalho.

**O que este ADR proíbe (mudar exige novo ADR).** Regra de "evolução patrimonial" ou qualquer regra, predicado ou finding sobre
patrimônio; somar, comparar, ranquear ou calcular variação de bens (nem dentro de uma eleição, nem entre eleições); nó ou aresta de
patrimônio no grafo; cor, selo ou texto de risco ligado a valor. A API não devolve total.

**Varredura de CPF.** `bem_declarado.chave` e `.id_oficial` entram em `PERMITIDOS` (embutem o SQ_CANDIDATO, id público de 11 dígitos
que em cerca de 1% dos casos fecha como CPF; mesma situação da #55 para `votos_municipio`), e `sq_candidato` já era ignorado. Um
`float` em `bem_declarado.valor` (reais) deixa de ser lido como texto na varredura: `123456789.12` fecha como CPF em cerca de 1% dos
casos e só um bem de mais de R$ 100 milhões o produziria. A exceção é **exatamente** `(bem_declarado, valor)` com valor `float`: CPF
gravado como float em qualquer outro tipo ou campo continua sendo acusado (testado). Observação fora do escopo: a pseudonimização
da ingestão também não troca CPF que chegue como float; isso já era assim.

**Versão do contrato.** `CONTRACT_VERSION` **permanece 0.2.0**. Nada em `contracts/` muda (`Fact.tipo` é texto livre) e o endpoint é novo
e aditivo; o precedente é a nota da Onda 4 (CNPJ alfanumérico), que mudou `fact_types.md` sem subir a versão. A ADR-007 subiu a versão
porque alterou modelos que já existiam em `contracts/`. Os novos modelos de resposta (`BensDeclaradosResposta`, `DeclaracaoBens`,
`BemDeclarado`) estão em `api/schemas.py` e foram exportados para o web (`pnpm gen:types`). Se alguém preferir tratar modelo novo de
resposta como mudança de contrato, o passo é só subir para 0.3.0 e ajustar o teste de `/saude`.

## Consequências
- O leitor vê categoria e valor declarados, com fonte, nível de identificação e aviso; não vê endereço, placa, conta nem nome de terceiros.
- Valor `None` aparece como "valor não informado", nunca como zero.
- Quem precisar da descrição (jornalista, por exemplo) deve consultar a declaração original no DivulgaCandContas; o número sequencial do
  candidato vai na resposta para facilitar.
- A licença do conjunto é CC BY (campo "Licença" da página, lido em 05/12/2026); a LGPD continua valendo (`DATA_LICENSES.md`).

## Não verificado
- A coleta foi testada com zips falsos e uma fixture sintética. Em 05/12/2026 só foram lidos, por HTTP Range, o diretório do zip real e a
  linha de cabeçalho do CSV de uma UF (para conferir nomes de coluna); nenhum dado real foi baixado, processado ou gravado.
- O endereço profundo do DivulgaCandContas não foi confirmado (o site bloqueou o acesso automatizado): a API aponta para a página
  inicial do sistema e informa o número sequencial do candidato.
