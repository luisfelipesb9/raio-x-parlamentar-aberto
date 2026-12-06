# ADR-014 — Presença em eventos e frentes parlamentares (arquivos em lote da Câmara)
Status: Aceito · 2026-12-05 (aceito em 2026-12-06: a decisão está implementada e mesclada na `main`)

## Contexto
A issue #24 pede dois fatos novos, `presenca` e `frente`, e uma proposta (só proposta) de regra de assiduidade. A Câmara publica os dados em
arquivos em lote (`dadosabertos.camara.leg.br/arquivos/<conjunto>/csv/...`, seção "arquivos" da documentação oficial), o mesmo caminho dos
dumps de votações. A API v2 exigiria uma chamada por evento ou por frente e já devolveu HTTP 429.

O que se confirmou na documentação e nos próprios arquivos (cabeçalho e fatias de poucos KB a 3 MB, 2026-12-05; nada disso foi versionado):

| arquivo | tamanho | colunas usadas |
|---|---|---|
| `eventos/csv/eventos-<ano>.csv` | 2,4 MB (2025: 3.225 eventos) | `id`, `uri`, `dataHoraInicio`, `situacao`, `descricaoTipo` |
| `eventosOrgaos/csv/eventosOrgaos-<ano>.csv` | 0,4 MB (3.228 linhas) | `idEvento`, `siglaOrgao` (um evento pode ter mais de um órgão) |
| `eventosPresencaDeputados/csv/eventosPresencaDeputados-<ano>.csv` | 17,4 MB | `idEvento`, `uriEvento`, `idDeputado` |
| `frentesDeputados/csv/frentesDeputados.csv` | 98 MB, **um** arquivo com as legislaturas 52 a 57 | `id`, `uri`, `titulo`, `deputado_.id`, `deputado_.idLegislatura`, `deputado_.titulo` |

Pontos que mudam o desenho:
1. **Evento futuro lista os esperados, não os presentes.** A documentação oficial do conjunto diz que, para evento futuro já cadastrado, o
   arquivo traz os membros dos órgãos realizadores. Só vale presença de evento com situação `Encerrada*`. As situações vistas em 2025 foram
   `Encerrada (Final)` 2.063, `Encerrada` 699, `Encerrada (Termo)` 86 e `Cancelada` 377; uma fatia de 12.678 linhas de presença trouxe 2 de evento cancelado.
2. **Frentes de legislaturas antigas não têm id de deputado** (só o nome); a legislatura 57 ocupa o começo do arquivo, ~25% dele (24,6 MB, medido
   por bisseção com requisições de 3 KB). A coluna do cargo vem como `Membro` ou `Coordenador` (e `Coordernador` nos arquivos antigos); `dataInicio` e `dataFim` vieram vazias em todas as linhas vistas.
3. A fatia lida de 2025 não tinha id de deputado vazio nem linha repetida; os casos existem nos arquivos de frentes antigas, e o leitor os trata.

## Decisão
1. **Dois tipos de fato** (`docs/fact_types.md`). `fonte` = `camara_api_v2` (a mesma dos demais fatos da Câmara, inclusive os de votos que vêm do dump),
   `id_oficial` = id do evento ou da frente, `url` = registro do evento ou da frente na API de Dados Abertos (o próprio CSV traz a `uri`).
   - `presenca`: chave `{evento_id}:{deputado_id}`; atributos `evento_id`, `deputado_id`, `data` (do início do evento), `tipo_evento`
     (`descricaoTipo`), [`orgaos`: siglas dos órgãos realizadores]. É o registro de que o deputado marcou presença num evento encerrado.
   - `frente`: chave `{frente_id}:{deputado_id}`; atributos `frente_id`, `titulo`, `deputado_id`, [`papel`: `membro` ou `coordenador`, `legislatura`].
     É a adesão registrada à frente (assinatura do pedido de criação, segundo a documentação do conjunto).
   - O mesmo par repetido vira um fato só (na frente, vale o papel de coordenador). Identidade vem do id da Câmara: sem resolução de entidade e sem CPF.
2. **`CONTRACT_VERSION` fica em 0.2.0.** Nenhum modelo de `contracts/` muda: `Fact.tipo` é texto livre, e o precedente são os campos que a Receita em massa (#62)
   acrescentou a `empresa` e `socio` e o ADR-011, item 3 (só mudança de modelo exige bump, como no ADR-007). A mudança de `docs/fact_types.md` fica registrada aqui. A API
   ganha modelos novos e opcionais em `api/schemas.py`, que não são do contrato.
3. **Plugin**: extensão de `sources/camara` (e não uma fonte nova), porque reaproveita a pausa, a nova tentativa e o download em streaming do dump de votos.
   `sources/camara/lote.py` lê os CSV (funções puras, sem rede) e `CamaraSource.fetch_presenca_frentes` baixa para `data/raw/camara/dumps/`, registra cada arquivo
   no manifesto e devolve as linhas; `normalize` ganha as chaves `presencas` e `frentes`. O CSV é o bruto: não se grava JSON por cima.
   - Pausa entre arquivos e nova tentativa em 429, 5xx e erro de rede (`Retry-After` respeitado), como no resto do plugin. Arquivo truncado ou sem coluna é erro com o nome do arquivo.
   - Presença: só evento encerrado, dentro da janela de votos (`--janela-inicio`/`--janela-fim`). Cancelado, por acontecer, fora da janela, sem registro no arquivo de eventos,
     linha malformada, repetida e deputado fora do escopo são descartados e **contados por motivo** no relatório (`lote_descartadas`).
   - A situação do evento é comparada sem espaço nem caixa (`strip().casefold()`), então " Encerrada" e "ENCERRADA (Final)" contam.
   - Frentes: só a legislatura 57 (`LEGISLATURA_PADRAO`), os deputados do escopo.
   - **Resultado vazio não apaga.** Frente vazia nunca é legítima (centenas por deputado): se nenhuma frente do escopo for lida (ex.: a Câmara muda `deputado_.idLegislatura`), o pipeline mantém o que já estava gravado, escreve `ATENÇÃO` no log e põe o motivo em `camara.lote_alertas`. O mesmo vale para a presença quando a janela tinha eventos encerrados (`eventos_encerrados_na_janela` > 0) e nenhuma presença chegou; janela sem nenhum evento encerrado (recesso) é vazia de verdade e recarrega normalmente.
   - A recarga (apagar o recorte e regravar) **não é atômica**, como no resto do pipeline: uma queda entre o `delete` e a gravação deixa o recorte vazio até repetir a rodada (idempotente).
   - Flags opt-in no pipeline: `--incluir-presenca` e `--incluir-frentes`. Recarga cirúrgica: a presença apaga só a janela pedida (`delete_facts(data_entre=)`), as frentes só a legislatura.
     `make ingest-nacional ARGS="--incluir-presenca --incluir-frentes"` (o Makefile não muda).
4. **O motor não carrega `presenca`.** Nenhuma regra a usa e são ~110 mil fatos por ano: `engine.run`, `publicar` e o snapshot do banco de trabalho da API leem os fatos sem os tipos de `engine.factbase.TIPOS_FORA_DO_MOTOR` (`("presenca",)`). Os findings não mudam (teste); outro teste falha se uma regra ou predicado passar a citar `presenca`, para tirar o tipo da lista.
5. **Banco público**: `frente` entra em `TIPOS_INTEGRAIS` (a ficha lista as frentes do deputado); `presenca` **não vai**, só é contada em `publicacao_meta` e na cobertura.
   Motivos: nenhuma regra nem a API usa a linha crua; a linha crua convida a um "ranking de faltas" que a presença registrada não sustenta (ver a proposta);
   e o custo cresce por ano. O limite de 80 MB do ADR-011 **não** obriga a decisão (ver o volume abaixo). Quando houver regra de assiduidade, ela publica um
   **agregado** (por deputado e ano, por tipo de evento), em tabela própria e com ADR própria, nunca a linha.
6. **API**: `GET /deputados/{id}/frentes` (paginado, ordem de título sem acento nem caixa, como `/deputados`, com uma nota de que constar numa frente não mede atuação). Não há endpoint de presença.
7. **Regra de assiduidade: só proposta**, em `docs/regras/proposta-assiduidade.md`. Nenhum predicado, regra ou finding nasce deste ADR.

## Volume (estimativas rotuladas; a ingestão nacional real não foi rodada)
- Presença: ~110 mil linhas em 2025 (estimado: 17.357.896 bytes ÷ 157,7 bytes por linha, média de uma fatia de 2 MB do meio do arquivo). Para os 513 deputados, da ordem de 100 mil por ano; uma legislatura inteira passaria de 400 mil.
- Frentes da legislatura 57: ~65 mil linhas (24,6 MB ÷ ~375 bytes por linha vistos nos primeiros 3 MB), para os 878 que passaram pela legislatura; da ordem de 39 mil para os 513 em exercício (proporção, não medida).
- Download: ~20 MB por ano de janela para a presença e **98 MB** para as frentes (o arquivo é um só e muda todo dia; `--reusar-dumps` o reaproveita do disco).
- Memória: a base nacional tem ~1,05 M fatos (ADR-011 mediu ≈ 4,1 KB por fato no snapshot): cada ano de presença soma cerca de 10% de fatos no banco. O motor, o `publicar` e o snapshot do banco de trabalho **não** os carregam (decisão 4), então o custo ficou no disco e no ingest. Os demais caminhos que leem todos os fatos (`ingest.varredura`, `scripts/escala_sintetica.py`) continuam lendo. Não medido aqui; a coleta é opt-in e a janela padrão continua sendo a das votações.
- Banco público, **medição sintética** (fatos gerados, repetitivos, o que favorece a compressão do DuckDB; o real tende a ficar acima): frente 39 mil linhas +1,8 MB; 66 mil linhas +3,4 MB; presença 110 mil linhas +4,7 MB. A base pública nacional medida é de 35,1 MB (limite de 80 MB): as frentes cabem com folga, e a presença crua também caberia por um ano, mas não por quatro.

## Alternativas descartadas
- **API v2 por evento e por frente**: milhares de chamadas, 429.
- **Publicar a presença crua**: ver a decisão 5; fica aberta a um agregado.
- **Fato `evento` próprio**: a presença já carrega tipo, data e órgãos; o denominador de uma regra (eventos possíveis) pode ser derivado das próprias presenças, ou ganhar o fato quando a regra existir.
- **`frentes.csv` (cadastro das frentes)**: o título já vem no arquivo de deputados; o resto (situação em texto livre, coordenador, site) não é usado.
- **Presença de evento por `/eventos/{id}/orgaos`**: o arquivo `eventosOrgaos` entrega o mesmo em lote.

## Consequências
- Dois tipos novos no banco de trabalho, sem efeito no grafo nem nos findings (teste: grafo e findings idênticos com e sem os fatos). Depois de uma ingestão com as flags, `/cobertura` passa a listar os tipos novos na fonte `camara_api_v2`.
- `make verifica-publico` continua válido: confere `frente` como tipo integral e `presenca` como contagem do meta.
- **Não verificado**: a rodada nacional real (contagens, memória do `publicar`, tempo de download dos 98 MB); a série histórica de situações de evento (só 2025 foi vista); se a presença de Plenário vem do mesmo arquivo que a das comissões em todos os anos; os termos de uso dos arquivos (os da Câmara continuam "a confirmar", ver `DATA_LICENSES.md`).
- Falta, e fica como "Refs #24": mostrar as frentes na ficha do site (o endpoint existe), ingerir `orgaosDeputados` e a regra de assiduidade, se a proposta for aceita.

## Verificação (critérios de aceite)
Testes sem rede com fixtures sintéticas de cabeçalho real: caso normal, deputado fora do escopo, evento sem lista de presença, evento cancelado e por acontecer, linha malformada,
linha repetida, arquivo truncado, 429 seguido de sucesso (e 5xx, e esgotamento das tentativas), pipeline opt-in e idempotente, banco público (frente sim, presença não, grafo e
findings iguais), API (banco de trabalho e público respondem igual) e `make verifica-publico`.
