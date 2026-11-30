# Rodada nacional real (27/11/2026): 513 deputados

Primeira ingestão real dos 513 deputados em exercício, sem a Receita Federal. Tudo abaixo foi **medido
nesta rodada**; o que não foi medido está em "Não verificado". Os números que ainda não estão no ar
(site e API de produção seguem com a amostra de 20 deputados até o deploy) não foram propagados para
`README.md`, `docs/HANDOFF.md` nem `docs/conteudo/`.

## Escopo da rodada
- Câmara: 513 deputados em exercício; votos de 2025 pelo dump anual oficial; proposições (PL, PEC, PLP)
  apresentadas em 2025, sem teto, em fatias de 3 meses (a API recusa janela maior, ver #54).
- CEAP 2023, 2024 e 2025; CGU (sanções e emendas); TSE 2022 por UF; OpenSanctions (PEP).
- **Fora**: Receita Federal (cadastro de empresas e sócios). Sem ela, `links_cnpj` de empresa = 0 e as
  regras que dependem de sócio e empresa (circuito R06/R06b, R09) não produzem achado nesta base.
- Pseudonimização (HMAC) ligada em todas as fontes, com o mesmo sal da base de produção.

## O que entrou (origem pseudonimizada, 1.046.016 fatos)
| Fonte | Medido |
|---|---|
| Câmara | 513 deputados, 2.041 votações (428 nominais, 316 com orientação), 159.154 votos, 6.874 proposições listadas (6.624 gravadas), 13.694 autorias |
| CEAP | 609.665 despesas (2023: 207.545; 2024: 208.629; 2025: 193.491), 594.918 com CNPJ |
| CGU | 25.465 sanções; 77.146 emendas lidas, 34.415 ligadas a um dos 513 |
| TSE | 10.630 candidaturas lidas, 513 ligadas; 18.488 doações; 174.926 linhas de votos por município |
| OpenSanctions | 106.405 PEP lidos, 518 ligados |

Duração: a coleta de proposições da Câmara levou cerca de 1 h; as demais fontes, poucos minutos (bruto
de TSE, CGU e OpenSanctions já baixado na rodada). Bruto total em disco: cerca de 1 GB.

## Base pública publicada (`make publicar-nacional`)
- 213.161 de 1.046.016 fatos, **27,8 MB** (gatilho do plano B: 80 MB).
- 57.125 nós e 117.033 arestas no grafo; **1.212 achados** em 505 dos 513 deputados:
  R01 308, R03 24, R04 206, R05 499, R07 175 (R02 não gera achado, R06/R06b/R08/R09 sem dado nesta base).
- `make verifica-nacional` (CEAP 2023–2025 recalculado dos zips): **1.030 conferências, 1.030 ok, 0 divergência,
  0 não verificadas**.
- Varredura de CPF íntegro de terceiro: 0. `make deploy-check-nacional`: ok.

## Medição da API (ADR-011)
| | Medido | Gatilho |
|---|---|---|
| Arquivo | 27,8 MB | > 80 MB |
| Partida a frio local | 1,18 s | > 10 s |
| RAM logo após a partida | 114 MB | |
| RAM de pico (513 fichas, findings, métricas e grafo de profundidade 1 e 2 de todos) | ~500 MB | > 1 GB |

Latência local por rota (513 deputados): ficha p50 5 ms / p95 8 ms; findings p50 1 ms; métricas p50 9 ms;
grafo profundidade 1 p50 198 ms / p95 333 ms / máx 489 ms (maior resposta 1,0 MB); profundidade 2 p50 269 ms /
p95 572 ms / máx 3,3 s (maior resposta 1,4 MB, abaixo do limite de 4,5 MB da Vercel).

Preview da Vercel (deploy de 30/11, API com a base nacional): `/saude` 0,32 s, ficha 0,29 s, grafo de
profundidade 2 do primeiro deputado (502 KB) 0,84 a 1,15 s, medidos do Mac do autor via `vercel curl`.

## Problemas que só a rodada real mostrou (todos corrigidos em PR próprio)
1. A API de proposições recusa janela maior que 3 meses (400): #54.
2. O `SQ_CANDIDATO` do TSE tem 11 dígitos e, em ~1% dos casos, fecha como CPF por coincidência: a pseudonimização
   o trocava por hash e a varredura reprovava a base: #55.
3. Valor em reais cru com 9 dígitos, ponto e 2 casas (`123456789.12`) também fecha como CPF por coincidência
   dentro do JSON de um achado: tratado na varredura de derivados (#55).

## Não verificado
- Produção: a API e o site no ar continuam com a amostra de 20 deputados. Nada foi publicado em produção.
- Tempo de partida a frio **na Vercel** (a medição foi com a função já quente) e consumo de memória da função.
- `e2e` Playwright e `seo-smoke` com as 513 fichas, sitemap e custo de ISR.
- A diferença de 250 proposições listadas e não gravadas: 531 das 6.874 não têm autor entre os 513; a rodada não
  confirmou que as 250 são só as sem autor nem relator entre os 513.
- Se o dump de votos traz voto de quem não é deputado em exercício (o filtro por universo os descarta).
- Qualquer regra que dependa da Receita (sócios e empresas): não há dado.
