# ADR-013 — Bens declarados dos candidatos (TSE): fato `bem_declarado`, só como contexto
Status: Proposto · 2026-12-05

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
- A descrição livre do bem **nunca é lida**: `DS_BEM_CANDIDATO` não está na lista de colunas do plugin, então não existe em memória, no
  bruto local (`data/raw/tse/tse_bens_{ano}_{UF}.json`), no banco de trabalho, no banco público nem na API. Também ficam de fora as datas
  de atualização e o resto das colunas administrativas.
- O bruto local guarda as linhas de **todos os cargos** da UF (o arquivo não tem a coluna de cargo), só com as 7 colunas usadas. Só
  entram no banco os bens de candidatos que a resolução ligou a um deputado.
- Defesa em profundidade: se algum texto de `bem_declarado` um dia trouxer CPF, a pseudonimização o troca por hash e a varredura o acusa
  (teste com CPF plantado).

**Quem recebe bens.** Patrimônio é dado sensível, então só se liga ao deputado a candidatura resolvida com certeza **≥ 0,8** (CPF íntegro
igual, ou nome e UF únicos nos dois sentidos). O desempate só por partido (0,7), aceito para a candidatura, **não basta** aqui.
`deputado_cf` acompanha o fato e a API mostra o nível. Deputado sem ligação firme fica sem bens.

**Coleta opt-in.** `--bens-tse` (padrão desligado), dentro do passo `tse`: uma UF por vez, por HTTP Range só do membro da UF,
com `--reusar-raw` e manifesto como nas demais coletas. Em `make ingest-nacional`: `ARGS="--bens-tse"`.

**Exposição.** `GET /deputados/{id}/bens` (somente leitura): bens agrupados por eleição, cada um só com `ordem`, `tipo` (categoria) e
`valor`; `cf` e `nivel` da identificação; `url_fonte` (arquivo oficial) e `url_consulta` (DivulgaCandContas); e um `aviso` fixo: "Bens
declarados à Justiça Eleitoral por quem se candidatou. É autodeclaração e não é verificada por este site. [...] Não indica
irregularidade." Deputado sem bens recebe 200 com lista vazia. Na ficha, o conteúdo fica em "Dados e verificação", **não** entre os
alertas. `bem_declarado` entra em `TIPOS_INTEGRAIS` da publicação (só categoria e valor, só de deputados), para o banco público enxuto
responder igual ao de trabalho.

**O que este ADR proíbe (mudar exige novo ADR).** Regra de "evolução patrimonial" ou qualquer regra, predicado ou finding sobre
patrimônio; somar, comparar, ranquear ou calcular variação de bens (nem dentro de uma eleição, nem entre eleições); nó ou aresta de
patrimônio no grafo; cor, selo ou texto de risco ligado a valor. A API não devolve total.

**Varredura de CPF.** `bem_declarado.chave` e `.id_oficial` entram em `PERMITIDOS` (embutem o SQ_CANDIDATO, id público de 11 dígitos
que em cerca de 1% dos casos fecha como CPF; mesma situação da #55 para `votos_municipio`), e `sq_candidato` já era ignorado. Valor
`float` (reais) deixa de ser lido como texto na varredura: `123456789.12` fecha como CPF em cerca de 1% dos casos e só um bem de mais
de R$ 100 milhões o produziria.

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
