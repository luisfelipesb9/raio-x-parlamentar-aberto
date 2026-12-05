# Tipos de fato (contrato de atributos)

Todo `Fact` tem `tipo`, `chave`, `fonte`, `id_oficial`, `url`. Abaixo, os `atributos` obrigatórios
(opcionais entre colchetes). Datas ISO `YYYY-MM-DD`. CNPJ/CPF só dígitos (CNPJ 14, CPF 11; mascarado
mantém `*`, ex. `***123456**`). IDs de deputado sempre string do `id` da Câmara.
Mudar este arquivo = ADR.

| tipo | chave | atributos | fonte (dono) |
|---|---|---|---|
| deputado | id_deputado | nome, partido, uf, [foto, cpf, nome_civil] | camara (A) |
| votacao | id_votacao | data, descricao, nominal(bool), orientacao_governo(Sim/Não/None) | camara (A) |
| voto | `{votacao}:{dep}` | votacao_id, deputado_id, voto | camara (A) |
| proposicao | id_proposicao | sigla_tipo, numero, ano, ementa, data | camara (A) |
| autoria | `{prop}:{dep}:{papel}` | proposicao_id, deputado_id, papel(autor/coautor/relator), [orgao] | camara (A) |
| presenca | `{evento}:{dep}` | evento_id, deputado_id, data, tipo_evento, [orgaos(lista de siglas)] | camara (A), ADR-014; só evento encerrado |
| frente | `{frente}:{dep}` | frente_id, titulo, deputado_id, [papel(membro/coordenador), legislatura] | camara (A), ADR-014 |
| despesa_ceap | id_documento | deputado_id, cnpj (ou cpf), fornecedor, valor(float), categoria, data | ceap (A) |
| sancao | `{cadastro}:{id}` | cnpj, cadastro(CEIS/CNEP), inicio, [fim], orgao | cgu (B) |
| emenda | codigo_emenda | deputado_id ou autor_nome, ano, valor_empenhado, valor_pago, municipio_ibge, [tipo(pix/...)] | cgu (B) |
| candidatura | sq_candidato | ano, cpf, nome, nome_urna, cargo, uf, partido, [deputado_id] | tse (B) |
| doacao | id_receita | sq_candidato, doador_nome, doador_cpf_cnpj, valor, data, tipo_doador(PF/PJ/proprio/partido) | tse (B) |
| votos_municipio | `{ano}:{sq}:{ibge}` | ano, sq_candidato, municipio_ibge, uf, votos, votos_validos_municipio | tse (B) |
| populacao_municipio | `{ano}:{municipio_ibge}` | municipio_ibge (7 dígitos), nome, uf (None se ausente), ano, populacao(int > 0); sem dado = sem fato (ADR-012) | ibge (B) |
| bem_declarado | `{ano}:{sq}:{ordem}` (repetida: `#2`; sem ordem: `sem-ordem`) | ano, sq_candidato, ordem, tipo_bem_codigo, tipo_bem (categoria do TSE), valor(float, None se ausente/ilegível), [deputado_id, deputado_cf]; **sem a descrição livre do bem** (ADR-013) | tse (B) |
| pep | id_opensanctions | nome, [cpf], cargo, orgao, inicio, [fim] | opensanctions (B) |
| empresa | cnpj | razao_social (None se a raiz não consta), situacao, cnae, [municipio_ibge], nome_fantasia, uf, abertura; só na fonte `receita_dados_abertos_cnpj`: municipio_nome, matriz(bool), competencia (`municipio_ibge` é sempre None nela: os arquivos trazem código TOM/SIAFI) | rfb (B): `brasilapi_cnpj` ou `receita_dados_abertos_cnpj` |
| socio | `{cnpj}:{nome_norm}[#n]` | cnpj, nome, cpf_cnpj (CPF sempre mascarado `***NNNNNN**`, ou CNPJ se PJ), qualificacao, tipo_socio, entrada | rfb (B): as mesmas duas fontes |
| processo | id | deputado_id, tipo, transitado_em_julgado(bool), [condenado(bool)] | (futuro) |

`entity_link` (repo, dono C): origem `tipo:chave`, destino `tipo:chave`, metodo (cpf|cnpj|nome_norm), cf.
`deputado_id` em candidatura é preenchido pela resolução (C).

## Notas (Onda 1)
- `despesa_ceap.chave` = sempre `{idDocumento|sem-doc}:{sha1(linha)[:10]}` (estável entre lotes; idênticas ganham -2,-3) (id_oficial mantém o id da Câmara). `data` pode ser None; `valor` pode ser negativo (estorno); placeholder de telefonia não gera cnpj/cpf.
- `autoria` coautor só com `proponente==1` (apoiadores de PEC não contam).
- Atributo `deputado_cf` (float 0–1) acompanha todo `deputado_id` preenchido pela resolução (candidatura, emenda); ausente = 1.0 (id vindo da própria Câmara). Predicados devem propagá-lo em `premissas_cf`.
- Pseudonimização (`--pseudonimizar`, ADR-006): CPF íntegro de terceiro → `hmac:<32hex>` + `*_visivel` (dígitos 4–9: `doador_cpf_visivel` na doação, `cpf_visivel` no sócio). CPF mascarado permanece mascarado (nunca vira hmac). CPF de deputado/candidato fica íntegro.

## Nota (ADR-014): presença e frentes
- `presenca` = o deputado marcou presença num evento ENCERRADO (arquivos em lote `eventos`, `eventosOrgaos`, `eventosPresencaDeputados`). Evento cancelado ou por acontecer não gera fato: para evento futuro o arquivo lista os *esperados*. `data` é a do início do evento; `tipo_evento` é o `descricaoTipo` ("Sessão Deliberativa", "Audiência Pública", ...). Presença registrada não é o mesmo que trabalho nem prova de falta (`docs/regras/proposta-assiduidade.md`).
- `frente` = adesão registrada do deputado a uma frente parlamentar da legislatura (arquivo `frentesDeputados`; hoje só a 57). `papel` vem do cargo na frente, normalizado. Contexto neutro: não mede atuação.
- Os dois usam o id do deputado da Câmara (sem CPF, sem `deputado_cf`). `CONTRACT_VERSION` não mudou (ADR-014). `presenca` não vai ao banco público (só `frente`).

## Nota (Onda 4): CNPJ alfanumérico
- A Receita Federal emite, desde julho/2026, CNPJ de 14 posições com letras (12 primeiras em `A–Z`/`0–9`, 2 últimas de DV numérico; formatos numérico e alfanumérico coexistem). Fonte: [Perguntas e Respostas do CNPJ alfanumérico](https://www.gov.br/receitafederal/pt-br/centrais-de-conteudo/publicacoes/perguntas-e-respostas/cnpj/cnpj-alfanumerico.pdf), pergunta 14.
- O contrato dos tipos **não muda**: `cnpj` (`despesa_ceap`, `sancao`, `empresa`, `socio`), `doador_cpf_cnpj` e `cpf_cnpj` continuam string de 14 caracteres, sem máscara. O "só dígitos" do cabeçalho vale para o CNPJ numérico; o alfanumérico é gravado em maiúsculas, sem `.`, `/` e `-`. CPF segue com 11 dígitos.
- Uma única implementação de forma e DV (módulo 11 sobre `ord(c) - 48`) em `contracts/cnpj.py` (`normalizar_cnpj`, `cnpj_valido`, `dv_cnpj`; puro, só stdlib, sem mudar `CONTRACT_VERSION`; `sources/rfb/normalizacao.py` reexporta). Usam: `sources/ceap`, `tse`, `rfb`, `cgu`, `ingest/resolve` e `graph/build.py`. Fornecedor com CNPJ alfanumérico não perde o documento nem vira CPF (11 posições).
- `engine/predicates/circuito.py` já comparava strings de 14 posições e não precisou mudar (teste de regressão adicionado).

## Nota (ADR-013): bem_declarado
- `bem_declarado` é **contexto**, nunca insumo de regra: sem predicado, sem finding, sem nó no grafo, sem soma nem comparação (nem entre eleições).
- A descrição livre do bem (`DS_BEM_CANDIDATO`) não é guardada (pode ter endereço, placa, conta e nome de terceiros): a linha é lida, mas só categoria e valor são copiados. `valor` é o declarado, em reais; `None` quando o TSE não informa. `deputado_id` só existe quando a candidatura foi ligada ao deputado com `deputado_cf` presente e ≥ 0,8 (a API confere de novo na leitura). Só a eleição de 2022 é coletada e exposta.
- `chave` e `id_oficial` embutem o SQ_CANDIDATO (11 dígitos); a varredura de CPF os aceita (#55). `CONTRACT_VERSION` não muda (ver o ADR).
