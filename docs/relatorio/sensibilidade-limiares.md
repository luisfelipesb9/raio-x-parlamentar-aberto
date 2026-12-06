# Sensibilidade dos limiares e dos fatores de certeza, e proposta de calibração (issue #18)

Os limiares das regras (taxa ≥ 0,7; z > 3,5; razão ≥ 3) e os fatores de certeza (CF) foram escolhidos pelo
especialista com base nas metodologias citadas em cada regra. **Não foram calibrados** com casos rotulados.
Este documento faz duas coisas:

1. **Análise de sensibilidade**: conta quantos deputados teriam achado se cada limiar ou CF fosse outro.
2. **Proposta de método** para uma calibração de verdade, que ainda não foi feita.

Nenhuma regra, limiar, CF, predicado ou contrato foi alterado. Os números são só agregados: não há nome,
lista nem ordenação de deputados. Achado é indício para conferência, não acusação. Estar perto de um limiar
não diz nada sobre a conduta de ninguém: diz que a conclusão do sistema, naquele caso, depende de um número
que foi escolhido, e não medido.

## Resumo
| Regra | O que deu para medir | Onde o resultado é mais sensível |
|---|---|---|
| R01 governismo | Base nacional completa (taxa de todos os 513, acima e abaixo do limiar) | Pouco sensível para baixo (0,65: +21 achados), bem mais para cima (0,80: −103). Mínimo de votos e penalidade quase não mudam nada na base nacional, e mudam tudo na amostra de dois meses |
| R04 gasto fora do padrão | Base nacional só para **apertar** (206 achados); afrouxar só na amostra de 20 | 206 de 513 deputados têm achado. O CF penalizado (0,5 × 0,8 = 0,4) cai exatamente no corte entre "media" e "indicio": 49 achados mudam de nível com qualquer redução do CF base |
| R05 produção | Base nacional (499 com pontuação); não tem limiar de disparo | Só a penalidade por poucas proposições: 61 achados com o corte atual (5), 132 com 10 |
| R07 emendas | Base nacional só para **apertar** (175 achados); afrouxar só na amostra de 20 | O nível em texto: 166 de 175 estão em "indicio", e 118 deles passariam a "media" com CF base 0,65 em vez de 0,6 |
| R03 fornecedor sancionado | Base nacional (24 achados) | Exigir 2 despesas em vez de 1 deixaria 10 dos 24 |
| R06b indício de circuito | Base nacional (41 achados, todos com CF 0,34) | Nada muda de nível enquanto o teto de 0,4 valer |
| Combinação (R09) | Base nacional (25 deputados com 2 ou mais regras de risco) | Hoje a combinação não muda o nível de ninguém, mas 8 casos estão em 0,67, perto do corte de "alta" (0,7) |

## De onde vêm os números
- **Base nacional publicada**, somente leitura: `https://raio-x-parlamentar-api.vercel.app`. Consulta de
  **2026-12-05**, entre 16h08 e 16h22 (horário de Brasília), 1.238 respostas guardadas: `/cobertura`,
  `/deputados` (6 páginas), `/deputados/{id}/findings` e `/deputados/{id}/metricas` dos 513 deputados e,
  para os 205 sem achado da R01, `/perguntar?objetivo=alinhado_governo`. Requisições em série, com pausa de
  0,35 s, uma única passada; nenhuma falhou.
- O que a API declarou em `/cobertura`: votações de 04/02/2025 a 16/12/2025 (428 nominais, 316 com
  orientação do governo), dados coletados em 27/11/2026 (Receita em 30/11/2026), 513 deputados e 1.253
  achados. A soma dos achados lidos por deputado também deu 1.253.
- **Amostra local** de 20 deputados de MG (`make sample`; reproduz os 40 achados da seção 8 do
  `relatorio.md`), aberta em modo somente leitura. Ela tem CPF de terceiros e não é versionada; daqui só
  saem contagens.
- Script: `scripts/sensibilidade.py` (ver "Como reproduzir").

### O que a API deixa ver
A API mostra os `valores` de uma regra só para quem **tem achado** nela. Isso limita a análise:

| Regra | Métrica de quem ficou abaixo do limiar | Consequência |
|---|---|---|
| R01 | **Sim**: o diagnóstico de `/perguntar` devolve taxa e votos válidos (184 "abaixo do limiar", 21 "dados insuficientes") | Sensibilidade nacional completa |
| R04 | Não | Na base nacional só dá para apertar o limiar. Afrouxar: só na amostra |
| R05 | Não se aplica: a condição é `pontos >= 0`, todo deputado com registro de autoria tem achado | Não há limiar de disparo para variar |
| R07 | Não | Na base nacional só dá para apertar. Afrouxar: só na amostra |
| R03, R06b | Não se aplica: disparam com 1 ocorrência, o mínimo possível | Só dá para apertar |

Achados na base nacional, com o nível em texto de hoje:

| Regra | Achados | alta | media | indicio | inconclusivo |
|---|---|---|---|---|---|
| R01 | 308 | 305 | 3 | 0 | 0 |
| R03 | 24 | 24 | 0 | 0 | 0 |
| R04 | 206 | 0 | 206 | 0 | 0 |
| R05 | 499 | 438 | 61 | 0 | 0 |
| R06 | 0 | – | – | – | – |
| R06b | 41 | 0 | 0 | 41 | 0 |
| R07 | 175 | 0 | 9 | 166 | 0 |

## R01: taxa de governismo
Regra atual: taxa ≥ 0,7, com no mínimo 10 votos válidos; CF 0,95; × 0,7 se menos de 30 votos.

Dos 513 deputados, 498 têm taxa conhecida e 15 não têm nenhum voto válido no período. 21 têm menos de 10
votos válidos (contando esses 15) e ficam fora da regra; os outros 492 entram na comparação.

| Limiar da taxa | Deputados com achado |
|---|---|
| 0,50 | 351 |
| 0,55 | 345 |
| 0,60 | 338 |
| 0,65 | 329 |
| **0,70 (atual)** | **308** |
| 0,75 | 275 |
| 0,80 | 205 |
| 0,85 | 153 |
| 0,90 | 109 |

**Na fronteira** (entre os 492): com margem de 0,05, 21 deputados estão logo abaixo (0,65 a 0,70) e 33
logo acima (0,70 a 0,75). Com margem de 0,02, são 9 e 9; com 0,01, 6 e 7.

| Métrica | n | mínimo | 1º quartil | mediana | 3º quartil | máximo |
|---|---|---|---|---|---|---|
| Taxa (quem tem ≥ 10 votos) | 492 | 0,14 | 0,421 | 0,768 | 0,887 | 1 |
| Votos válidos | 513 | 0 | 211 | 251 | 278 | 315 |

Leitura: a distribuição tem dois grupos (o 1º quartil está em 0,42 e a mediana em 0,77), e o limiar atual
fica numa região com relativamente pouca gente. Descer o limiar muda pouco; subir muda muito, porque acima
de 0,75 há muitos deputados (de 0,75 para 0,80 saem 70).

**Mínimo de votos** (com o limiar de 0,7):

| Mínimo de votos | Deputados com achado |
|---|---|
| 1 | 310 |
| 5 | 309 |
| **10 (atual)** | **308** |
| 20 | 305 |
| 30 | 305 |
| 50 | 305 |
| 100 | 300 |

**Penalidade por poucos votos** (× 0,7; leva o CF de 0,95 para 0,665 e o nível de "alta" para "media"):

| Penalidade se votos < | Achados penalizados | Sem penalidade |
|---|---|---|
| 10 | 0 | 308 |
| 20 | 3 | 305 |
| **30 (atual)** | **3** | **305** |
| 50 | 3 | 305 |
| 100 | 8 | 300 |

Na base nacional, com quase um ano de votações, o mínimo de votos e a penalidade afetam 3 achados. Isso muda
completamente quando a janela é curta. Na amostra local (votações de dois meses; no máximo 21 votos válidos
por deputado), 15 dos 20 têm 10 votos ou mais, 14 têm achado, e **todos os 14 recebem a penalidade** (CF
0,665). Lá, um mínimo de 20 votos deixaria 2 achados e um mínimo de 30, nenhum. Ou seja: esses dois
parâmetros são sensíveis ao tamanho da janela de votações, não ao deputado.

Observação de medida: a API devolve a taxa arredondada em 3 casas. Um deputado com taxa real a menos de
0,0005 de um valor da grade pode ter sido contado do outro lado; não há como saber quantos pela API.

## R04: gasto da cota fora do padrão
Regra atual: z-score robusto > 3,5 em pelo menos uma categoria de despesa (categoria com no mínimo 5
deputados); CF 0,5; × 0,8 se o maior z for menor que 5.

**Só quem já tem achado aparece na API.** A tabela nacional mostra apenas o que acontece ao apertar.

| z maior que | Deputados com achado (nacional) |
|---|---|
| **3,5 (atual)** | **206** |
| 4 | 191 |
| 4,5 | 169 |
| 5 | 157 |
| 6 | 127 |
| 8 | 84 |
| 10 | 57 |
| 20 | 18 |

**Na fronteira**, lado de cima (z entre 3,5 e 4,0): 15 achados. O lado de baixo não é visível na API.

| Métrica (só achados) | n | mínimo | 1º quartil | mediana | 3º quartil | máximo |
|---|---|---|---|---|---|---|
| Maior z | 206 | 3,53 | 5,133 | 7,02 | 10,935 | 108,34 |
| Vezes a mediana (categoria de destaque) | 206 | 3,3 | 6,825 | 9,1 | 14,25 | 112,5 |

Dos 206 achados, 136 têm uma categoria acima do limiar, 44 têm duas, 21 têm três e 5 têm quatro.

Leitura: 206 de 513 deputados (40%) têm achado da R04. A regra olha o maior z entre várias categorias, então
basta uma categoria fora do padrão. Não medimos quantas categorias entram na comparação nem a distribuição
do z por categoria (a API não expõe). A contagem cai devagar ao apertar: é preciso chegar a z > 8 para
ficar com menos da metade dos achados. Poucos achados estão colados no limiar (15 de 206), então o número de
achados é pouco sensível a pequenos ajustes do 3,5; o que é sensível é o **nível em texto** (ver "Fatores de
certeza").

**Penalidade por desvio moderado**:

| Penalidade se z < | Achados penalizados (CF 0,4) | Sem penalidade (CF 0,5) |
|---|---|---|
| 4 | 15 | 191 |
| **5 (atual)** | **49** | **157** |
| 6 | 79 | 127 |
| 8 | 121 | 85 |

**Amostra local** (20 deputados; z de todos os 18 com despesa em categoria comparável), a única fonte para
ver o efeito de afrouxar:

| z maior que | Deputados com achado (amostra) |
|---|---|
| 2 | 9 |
| 2,5 | 7 |
| 3 | 6 |
| **3,5 (atual)** | **5** |
| 4 | 3 |
| 4,5 | 1 |
| 5 | 0 |

Na amostra, 1 deputado está logo abaixo (3,0 a 3,5) e 2 logo acima (3,5 a 4,0). O maior z vai de 0,44 a
4,72 (quartis 1,107; 2,17; 3,735). Com 18 casos de um só estado e um só ano, isso é ilustração do
procedimento, não estimativa nacional. Note também que o z depende do grupo de comparação: os mesmos gastos
dão z diferente quando comparados com 20 ou com 513 deputados.

## R05: produção legislativa ponderada
A R05 é uma medida, não um alerta: a condição é `pontos >= 0`, então todo deputado com registro de autoria
tem achado (499 de 513). **Não há limiar de disparo para variar.** O que existe é a penalidade no CF: × 0,7
se a soma de autorias, coautorias e relatorias for menor que 5 (CF 0,8 vira 0,56; "alta" vira "media").

| Métrica | n | mínimo | 1º quartil | mediana | 3º quartil | máximo |
|---|---|---|---|---|---|---|
| Pontos (0 a 40) | 499 | 0,32 | 6,085 | 12,64 | 18,615 | 39,98 |
| Proposições (autoria + coautoria + relatoria) | 499 | 1 | 9 | 19 | 33 | 645 |

| Penalidade se proposições < | Achados penalizados | Sem penalidade |
|---|---|---|
| 3 | 31 | 468 |
| **5 (atual)** | **61** | **438** |
| 10 | 132 | 367 |
| 20 | 252 | 247 |

Os pesos da fórmula (0,25 por coautoria, escalas 25 e 10,57, tetos 32 e 8) não foram variados aqui: eles
mudam a pontuação de todos ao mesmo tempo, e avaliar isso pede a contagem bruta por deputado combinada com
uma referência externa (a comparação com o Ranking dos Políticos está em `comparacao-externa.md`).

## R07: concentração eleitoral de emendas
Regra atual: razão ≥ 3 entre a fatia de votos nas cidades que receberam emendas e a fatia nas demais; CF
0,6; × 0,8 se há emenda Pix anterior a 2027; × 0,7 se menos de 3 cidades de destino. O CF ainda é
multiplicado pela certeza da ligação emenda–deputado (0,8 quando feita por nome).

**Só quem já tem achado aparece na API.** A tabela nacional mostra apenas o que acontece ao apertar.

| Razão mínima | Deputados com achado (nacional) |
|---|---|
| **3 (atual)** | **175** |
| 3,5 | 155 |
| 4 | 143 |
| 5 | 126 |
| 7 | 94 |
| 10 | 65 |

**Na fronteira**, lado de cima (razão entre 3,0 e 3,5): 20 achados. O lado de baixo não é visível na API.

| Métrica (só achados) | n | mínimo | 1º quartil | mediana | 3º quartil | máximo |
|---|---|---|---|---|---|---|
| Razão | 175 | 3,007 | 4,665 | 7,742 | 15,884 | 140,33 |

Penalidades nos 175 achados: 160 têm emenda Pix anterior a 2027 e 48 têm menos de 3 cidades de destino. CF
final observado: 0,48 em 9 achados, 0,384 em 118, 0,336 em 6 e 0,269 em 42. Todos esses valores incluem o
fator 0,8 da ligação por nome.

Leitura: como na R04, a contagem cai devagar ao apertar (com razão ≥ 5 ainda ficam 126 dos 175). Razões
muito altas (o máximo é 140) aparecem quando a fatia de votos no resto do estado é muito pequena; a razão é
uma divisão e fica instável com denominador pequeno. Não medimos quantos casos são assim.

**Amostra local** (razão de todos os 17 deputados com comparação possível):

| Razão mínima | Deputados com achado (amostra) |
|---|---|
| 1,5 | 12 |
| 2 | 10 |
| 2,5 | 10 |
| **3 (atual)** | **9** |
| 3,5 | 8 |
| 4 | 8 |
| 5 | 8 |

Na amostra, 1 deputado está logo abaixo (2,5 a 3,0) e 1 logo acima (3,0 a 3,5). A razão vai de 0,948 a
17,147 (quartis 1,435; 3,376; 8,149). Vale a mesma ressalva: 17 casos de um estado ilustram o
procedimento, não medem o país.

## R03 e R06b
**R03** (pagou fornecedor com sanção vigente) dispara com 1 despesa, CF 0,9, sem penalidade. São 24 achados.

| Mínimo de despesas | Deputados com achado |
|---|---|
| **1 (atual)** | **24** |
| 2 | 10 |
| 3 | 7 |
| 5 | 3 |
| 10 | 2 |

| Métrica (só achados) | n | mínimo | 1º quartil | mediana | 3º quartil | máximo |
|---|---|---|---|---|---|---|
| Despesas | 24 | 1 | 1 | 1 | 3 | 38 |
| Valor total (R$) | 24 | 49,60 | 280,78 | 682,48 | 20.503,97 | 151.000,00 |

Mais da metade dos achados (14 de 24) vem de uma única despesa, e a mediana do valor total é R$ 682. A regra
não tem limiar de valor; a tabela só mostra o que um mínimo de despesas faria.

**R06b** (indício de circuito doador–sócio–fornecedor, identidade não confirmada): 41 achados, todos com CF
0,34 (0,85 × 0,4). A R06 (identidade confirmada) tem 0 achados, como o relatório já explica (o CPF do sócio
vem sempre mascarado). Não há limiar numérico para variar além da contagem mínima de 1 circuito.

## Fatores de certeza: o nível em texto
O texto que o leitor vê vem de cortes fixos em `contracts/models.py` (`Nivel.from_cf`): **alta** com CF ≥
0,7; **media** com CF ≥ 0,4; **indicio** com CF ≥ 0,2; **inconclusivo** abaixo disso. O CF final é o CF
base da regra multiplicado pela certeza das premissas e pelas penalidades. Como tudo é multiplicação, dá
para recalcular o nível de cada achado da base nacional para outro CF base, mantendo o resto igual.

| Regra | CF base atual | Níveis hoje | O que mudaria |
|---|---|---|---|
| R01 | 0,95 | 305 alta, 3 media | Nada entre 0,7 e 0,95. Só com CF base 1,0 os 3 penalizados chegariam a "alta" |
| R03 | 0,9 | 24 alta | Nada entre 0,7 e 1,0. Com 0,6, os 24 seriam "media" |
| R04 | 0,5 | 206 media | **Com 0,45 ou 0,4: 49 passam a "indicio"**. Com 0,3: os 206. Com 0,7: 157 "alta" e 49 "media" |
| R05 | 0,8 | 438 alta, 61 media | Nada entre 0,7 e 0,9. Com 0,6: os 499 em "media". Com 0,5: 61 em "indicio" |
| R06b | 0,85 | 41 indicio | Nada entre 0,5 e 0,85. Com 1,0, o CF seria 0,4 e o nível viraria "media" |
| R07 | 0,6 | 9 media, 166 indicio | **Com 0,65 ou 0,7: 127 "media" e 48 "indicio"**. Com 0,4: 133 "indicio" e 42 "inconclusivo" |

Três pontos em que o resultado fica exatamente em cima de um corte:

- **R04 penalizada**: 0,5 × 0,8 = 0,400, o corte entre "media" e "indicio". Os 49 achados com desvio
  moderado são "media" por igualdade; qualquer CF base menor que 0,5 os leva a "indicio".
- **R09 sobre uma R04 sem penalidade**: 0,8 × 0,5 = 0,400, o mesmo corte.
- **Teto da R06b**: o indício tem teto de 0,4 por construção, e 0,4 já é "media" na escala. Hoje o CF é
  0,34 e o nível é "indicio"; o teto e o corte só coincidiriam com CF base 1,0.

Na R07, 118 dos 175 achados têm CF 0,384, a 0,016 do corte de "media". É a regra em que uma variação
pequena do CF base muda o texto de mais gente.

### Combinação quando duas regras apontam para o mesmo objetivo
O objetivo `risco_integridade` é provado por R03, R04, R06 e R06b. Quando mais de uma dispara para o mesmo
deputado, os CFs são combinados por MYCIN (`CF = a + b × (1 − a)`), o que sempre dá um valor maior que o de
cada regra sozinha. A R09 ("merece atenção da fiscalização") vale 0,8 × esse valor combinado e só existe em
`/perguntar`.

| Regras de risco que dispararam | Deputados |
|---|---|
| 0 | 269 |
| 1 | 219 |
| 2 | 23 |
| 3 | 2 |

Combinações observadas nos 25 deputados com 2 ou mais regras:

| Regras | Deputados | CF combinado | Nível combinado | Nível da regra mais forte |
|---|---|---|---|---|
| R03 + R04 | 10 | 0,94 a 0,95 | alta | alta |
| R03 + R06b | 1 | 0,934 | alta | alta |
| R03 + R04 + R06b | 2 | 0,96 a 0,967 | alta | alta |
| R04 (0,5) + R06b | 8 | 0,67 | media | media |
| R04 (0,4) + R06b | 4 | 0,604 | media | media |

Hoje a combinação **não muda o nível de ninguém** em relação à regra mais forte. Mas os 8 casos de R04 sem
penalidade com R06b ficam em 0,67, a 0,03 do corte de "alta". Pela fórmula, bastaria o CF base da R04 ser
0,55 (0,55 e 0,34 combinam em 0,703), ou o indício da R06b chegar ao teto de 0,4 (0,5 e 0,4 combinam em
0,70), para dois sinais fracos somarem "alta". Vale lembrar que a combinação MYCIN supõe evidências
independentes; R04 e R06b partem da mesma fonte (as despesas da cota), então essa independência é
discutível.

Nível da R09 nos 244 deputados com alguma regra de risco: 24 "alta" (todos os que têm R03: 0,8 × 0,9 =
0,72), 151 "media" e 69 "indicio". Esses valores foram calculados aqui com a fórmula do motor; um caso foi
conferido com a API (2 requisições a `/perguntar`) e bateu (0,604 e 0,483).

## Proposta de método de calibração
Sensibilidade responde "o que muda se o número mudar". Calibração responde "o número está certo?", e para
isso é preciso comparar o que o sistema diz com alguma referência. A proposta abaixo ainda não foi
executada.

### O que significaria um CF calibrado
O CF no estilo MYCIN não é probabilidade; o relatório pede que seja lido como grau ordinal. Para calibrar é
preciso dar a ele um significado que se possa conferir. Proposta: **entre os achados com CF próximo de x,
uma fração próxima de x deve ser confirmada por revisão independente**. "Confirmado" quer dizer que o
achado se sustenta como ponto de partida para conferência (o dado está certo e a explicação óbvia não o
desfaz). Nunca quer dizer que houve irregularidade.

### O que é um caso rotulado, regra por regra
| Regra | Existe verdade de referência pública? | O que seria o rótulo |
|---|---|---|
| R01 | Parcial. "Alinhado" é uma definição, não um fato. Há referências externas: a posição declarada do partido (base, oposição, independente) e os painéis comparados em `comparacao-externa.md` | Comparar a classificação pela taxa com essas referências. Dá para fazer com todos os 492, sem julgamento humano caso a caso. O deputado pode divergir do partido, então a referência também erra |
| R03 | Sim, o fato é conferível: a sanção estava vigente na data da despesa e o CNPJ é o mesmo | "Procede" ou "não procede" pela conferência manual no Portal da Transparência. São 24 casos: dá para rotular todos |
| R04 | **Não.** Nenhuma fonte pública diz quais gastos altos são justificados. A referência prevista (Serenata/Jarbas) estava fora do ar na consulta de 03/12/2026 (`comparacao-externa.md`) | Julgamento humano sobre um dossiê: o gasto tem explicação estrutural visível (estado distante, função de liderança, mandato mais longo no período) ou continua merecendo conferência? |
| R05 | Não se aplica do mesmo jeito: é medida, não alerta | Conferir as contagens com o portal da Câmara. O CF aqui expressa confiança no dado, não em uma suspeita |
| R06b | **Não com dado público.** O rótulo seria "mesma pessoa" ou "homônimo", e isso depende do CPF completo, que a Receita não divulga | Só rotulável por quem tem acesso legítimo ao dado. Com dado aberto, o CF 0,34 não tem como ser conferido |
| R07 | **Não.** Concentração de emendas onde se tem voto pode ser atuação regional legítima; não existe lista pública de "casos verdadeiros" | Julgamento humano, mais um modelo de comparação: que razão aparece ao sortear as cidades de destino ao acaso? Isso mede o que é esperado sem intenção, não rotula ninguém |

Para R04 e R07, portanto, o rótulo é opinião informada, não fato. A calibração mede a concordância do
sistema com revisores, e herda os vieses deles. Isso precisa estar escrito em qualquer resultado.

### Quantos casos
A curva de confiabilidade compara, para cada grupo de achados com o mesmo CF, o CF com a fração confirmada.
O sistema produz poucos valores de CF por regra, então a curva terá poucos pontos: R04 tem dois (0,5 e 0,4),
R07 tem quatro, R03 e R06b têm um. A incerteza de cada ponto depende de quantos casos foram rotulados nele.
Pela aproximação normal da binomial, com fração perto de 50% o intervalo de 95% é de cerca de ± 18 pontos
percentuais com 30 casos, ± 14 com 50, ± 10 com 100 e ± 7 com 200.

Com os grupos que existem hoje na base nacional, um plano realista seria:

| Grupo | Achados existentes | Proposta | Precisão esperada |
|---|---|---|---|
| R03 (CF 0,9) | 24 | Todos | Baixa (± 20 pontos no pior caso); serve para achar erro de casamento, não para ajuste fino |
| R04 CF 0,5 | 157 | 50 sorteados | ± 14 pontos |
| R04 CF 0,4 | 49 | Todos | ± 14 pontos |
| R07 CF 0,384 | 118 | 50 sorteados | ± 14 pontos |
| R07 CF 0,269 | 42 | Todos | ± 15 pontos |
| R07 CF 0,48 e 0,336 | 9 e 6 | Todos, sem ponto próprio na curva | Poucos demais para concluir |
| R01 CF 0,665 | 3 | Não calibrável | Poucos demais |
| R06b | 41 | Depende de acesso ao CPF completo | Não rotulável com dado aberto |

São cerca de 230 dossiês só para os CFs. Para avaliar os **limiares** é preciso rotular também quem ficou
abaixo deles (sem isso só se mede acerto entre os que dispararam, nunca o que a regra deixou passar): um
número parecido de casos de R04 e R07, sorteados por faixa da métrica, com mais peso perto do limiar. Isso
exige a base nacional local, porque a API não mostra a métrica de quem não tem achado. O total fica na casa
de 400 a 500 dossiês, cada um lido por duas pessoas. É uma estimativa de ordem de grandeza; um piloto de 20
casos deve medir o tempo por dossiê e a concordância antes de assumir o plano inteiro.

Com essa precisão, a calibração consegue dizer se um CF está muito fora (por exemplo, 0,5 quando a fração
confirmada é 0,2), mas não distingue 0,5 de 0,55. Os pontos sensíveis apontados acima (R04 em 0,4, R07 em
0,384) são diferenças pequenas demais para esse tamanho de amostra resolver. Nesses casos, a decisão é
mais sobre onde pôr o corte do texto do que sobre o CF.

### Quem rotula e como
- **Duas pessoas por caso**, de forma independente, com alguma experiência em controle de gastos públicos
  ou jornalismo de dados, e que não tenham escrito as regras. Uma terceira decide os empates.
- **Às cegas**: o dossiê não mostra o CF, o nível, nem se o caso está acima ou abaixo do limiar. Sempre que
  possível, também sem nome e partido do deputado (para R04, a UF precisa aparecer, porque distância de
  Brasília é uma explicação legítima).
- **Critérios escritos antes**: o que conta como "explicação estrutural", o que é "não dá para dizer". A
  resposta "não sei" é permitida e é contada.
- **Concordância medida** (kappa de Cohen) e publicada. Se dois revisores não concordam entre si, não há
  referência contra a qual calibrar, e esse é o resultado.
- **Plano registrado antes de ver os rótulos**: grades de limiar a testar, critério de decisão e separação
  entre casos de ajuste e casos de teste. Um valor escolhido nos mesmos casos em que é avaliado parece
  melhor do que é.
- **Qualquer mudança de regra** sai por PR próprio, com testes e ADR se tocar o contrato, como a issue #18
  já exige.

### Riscos
- **Viés de confirmação**: quem sabe que o sistema marcou o caso tende a concordar. Por isso a leitura às
  cegas e a mistura com casos abaixo do limiar.
- **O rótulo virar acusação**: uma planilha "deputado X: procede" é, na prática, uma lista de suspeitos
  feita por duas pessoas. Os rótulos individuais não devem ser publicados nem versionados; só os agregados
  (fração confirmada por grupo, concordância). O material de rotulagem segue a mesma regra da base com CPF:
  fica fora do repositório.
- **Viés político do revisor**, mitigado por ocultar nome e partido e por analisar depois se a fração
  confirmada difere por partido ou região.
- **Circularidade na R01**: referências externas de governismo usam métodos parecidos; concordar com elas
  mostra coerência entre ferramentas, não verdade.
- **Dados que mudam**: a calibração vale para a janela e a base em que foi feita. A R01 mostrou isso: a
  penalidade atinge 3 achados com um ano de votos e todos os achados com dois meses.
- **LGPD**: dossiês de R06b envolvem possíveis sócios e doadores. Não rotular com dado que não seja público.

### O que não fazer
- **Não ajustar limiar ou CF para "pegar" ou "poupar" alguém.** Nenhuma decisão de parâmetro pode ser tomada
  olhando quem entra ou sai da lista. Por isso este documento não lista quem está perto dos limiares.
- Não escolher o limiar pelo número de achados que ele produz ("queremos uns 50"). Quantidade de achados não
  é critério de qualidade.
- Não tratar concordância entre revisores como prova de irregularidade, nem discordância como inocência.
- Não calibrar com os mesmos casos usados para escolher o valor.
- Não apresentar um CF como probabilidade enquanto a curva de confiabilidade não existir.
- Não mudar regra dentro de um estudo de calibração: o estudo propõe, um PR separado muda.

## O que esta análise não mostra
- **Sensibilidade não é calibração.** As tabelas dizem quantos achados existiriam com outro número. Não dizem
  qual número é o correto, nem se os achados atuais procedem.
- Não há recomendação de mudar nenhum limiar ou CF aqui. O que se aponta é onde o resultado depende mais da
  escolha: o nível em texto da R04 penalizada e da R07, a combinação R04 + R06b, e os parâmetros de poucos
  votos da R01 em janelas curtas.
- Para R04 e R07, a base nacional só foi vista **acima** do limiar. Quantos deputados entrariam com um limiar
  mais frouxo no país inteiro **não foi medido**; os números da amostra (20 deputados de MG) não devem ser
  extrapolados.
- Não foram variados: o mínimo de 5 deputados por categoria da R04, os pesos da R05, o ano das emendas Pix e
  o mínimo de 3 cidades da R07, os CFs de ligação de entidades (0,8 por nome) e os fatores das penalidades
  em si (só os cortes que as acionam, onde a API permitia).
- Cada parâmetro foi variado sozinho, com os outros no valor atual. Efeitos de mudar dois ao mesmo tempo
  não foram medidos.
- A base é uma fotografia: votos de 2025, coleta de 27/11/2026. Os números mudam com nova coleta.
- A distribuição do z por categoria da R04 e os casos de denominador pequeno na R07 não foram examinados.

## Como reproduzir
```
# 1) coleta: em série, com pausa, guardando as respostas FORA do repositório (não repete o que já baixou)
uv run python -m scripts.sensibilidade coletar --cache /tmp/sens-cache

# 2) tabelas da base nacional, a partir do que foi guardado
uv run python -m scripts.sensibilidade nacional --cache /tmp/sens-cache

# 3) tabelas da amostra local (abre o banco em modo somente leitura; gere-o antes com `make sample`)
uv run python -m scripts.sensibilidade amostra --db data/sample/raio_x_sample.duckdb
```
A saída é Markdown só com contagens e quartis. As grades e as margens de fronteira estão no topo de
`scripts/sensibilidade.py`; os limiares e CFs atuais são lidos de `knowledge/rules/`, não copiados. As contas
puras têm teste em `tests/unit/test_sensibilidade.py`. A coleta deste documento foi feita com um script
temporário equivalente ao modo `coletar` (mesmos endpoints, mesma pausa); os modos `nacional` e `amostra`
geraram as tabelas acima. Os quartis usam o método inclusivo de `statistics.quantiles`.
