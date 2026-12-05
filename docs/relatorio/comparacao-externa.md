# Comparação com ferramentas externas (issues #3 e #19)

Este documento tem duas consultas:

1. **Base nacional (issue #19)**, consulta de 2026-12-03: R01 comparada com duas fontes, R05 comparada com uma,
   R04 **não comparada** (a fonte prevista está fora do ar).
2. **Amostra antiga de 20 deputados de MG (issue #3)**, consulta de 2026-11-25: mantida no fim, como histórico.

Os números abaixo são indícios de concordância entre ferramentas, não uma avaliação de nenhum deputado.
Diferença entre duas ferramentas não quer dizer que alguma delas esteja errada, nem diz nada sobre a conduta
de quem aparece na tabela.

# Consulta de 2026-12-03 (base nacional, 513 deputados)

## Resumo
| Regra | Fonte externa | Casos comparados | Concordância | Situação |
|---|---|---|---|---|
| R01 (governismo) | [Radar do Congresso](https://radar.congressoemfoco.com.br/parlamentares/camara) | 19 | **17 de 19** no mesmo lado dos 70% | Comparado |
| R01 (governismo) | [Ranking dos Políticos](https://ranking.org.br/ranking/politicos/todos/acumulado/1) | 18 | **18 de 18** no mesmo lado dos 70% | Comparado |
| R04 (gasto fora do padrão) | Serenata de Amor (Jarbas/Rosie) | 0 | – | **Não foi possível comparar** (painel fora do ar) |
| R05 (produção legislativa) | Ranking dos Políticos ("Total de Proposições de sua Autoria") | 18 | **16 de 18** no mesmo lado da mediana; correlação de postos 0,91 | Comparado, com ressalvas de período e de método |

## Fontes e situação na consulta
| Fonte | Situação em 2026-12-03 | Período que a fonte declara | Uso aqui |
|---|---|---|---|
| [Radar do Congresso](https://radar.congressoemfoco.com.br/parlamentares/camara) (Congresso em Foco) | No ar. "base de dados atualizada em: 02/10/2026" | Painel de governismo: governo Lula, "2023 - 2026", 1444 votações na Câmara. No perfil, o cartão de governismo e presença traz "até 10/02/2026" | R01 |
| [Ranking dos Políticos](https://ranking.org.br/ranking/politicos/todos/acumulado/1) | No ar. "Última atualização: 27/07/2026" | Notas por ano de 2023 a 2026. A página do perfil **não informa** o período da "Taxa de Alinhamento ao Governo" nem do "Total de Proposições de sua Autoria" | R01 e R05 |
| [Basômetro](https://arte.estadao.com.br/politica/basometro/) (Estadão) | No ar, mas parado: "Última atualização: 20 de janeiro de 2020" | Governos de 2003 a 2019–2022 | Não comparável (não cobre 2025) |
| Serenata de Amor: [Jarbas](https://jarbas.serenata.ai/) | Fora do ar: erro HTTP 522 na página e na API de reembolsos. O [repositório](https://github.com/okfn-brasil/serenata-de-amor) teve o último envio de código em 31/01/2024 | – | Não comparável |
| [Índice Legisla Brasil](https://indice.legislabrasil.org/) | O endereço redireciona para um aviso de que a próxima edição está em preparação; sem dados por deputado | – | Não comparável |

Do nosso lado: API pública `https://raio-x-parlamentar-api.vercel.app` (`/cobertura`, `/deputados`,
`/deputados/{id}/metricas` e, para quem ficou abaixo do limiar da R01, `/perguntar`). Cobertura declarada pela API:
votações de 04/02/2025 a 16/12/2025 (428 nominais, 316 com orientação do governo). Segundo `docs/HANDOFF.md`:
proposições (PL, PEC, PLP) de 2025 e CEAP de 2023 a 2025.

## Critério de amostragem
Amostra sistemática, definida antes de olhar qualquer resultado: lista dos 513 deputados na ordem alfabética
devolvida por `/deputados`, tomando o 1º e depois um a cada 25 (posições 1, 26, 51, …, 476). São **20 deputados**.
Os mesmos 20 valem para as três regras. Ninguém foi trocado depois da seleção; quem ficou sem dado de um dos lados
aparece em "fora da tabela", com o motivo.

Em cada fonte externa foi aberta só a lista geral e a página de perfil desses 20 deputados, uma por vez, com pausa.
O casamento entre as bases foi feito pelo identificador da Câmara (Radar) e pelo nome civil dos dados abertos da
Câmara (Ranking).

## R01 (governismo)
Nosso valor: taxa em votações nominais em que o governo orientou Sim ou Não, de 04/02/2025 a 16/12/2025; entre
parênteses, os votos válidos do deputado. A R01 conclui "alinhado" com taxa ≥ 70% e no mínimo 10 votos. A coluna
"mesmo lado" pergunta se as duas ferramentas ficam do mesmo lado desse limite de 70%.

| Deputado | Nossa taxa (votos) | Radar do Congresso | Dif. (p.p.) | Mesmo lado? | Ranking dos Políticos | Dif. (p.p.) | Mesmo lado? |
|---|---|---|---|---|---|---|---|
| Acácio Favacho (MDB-AP) | 76,1% (234) | 82% | −6 | sim | 75,7% | +0,4 | sim |
| Aliel Machado (PV-PR) | 94,9% (176) | 93% | +2 | sim | 92,9% | +2,0 | sim |
| Arthur Lira (PP-AL) | 28,2% (39) | 64% | −36 | sim (ambos abaixo) | 26,9% | +1,3 | sim |
| Carla Dickson (PL-RN) | 38,1% (291) | 38% | 0 | sim | 36,1% | +2,0 | sim |
| Coronel Assis (PL-MT) | 18,6% (269) | 25% | −6 | sim | 21,8% | −3,2 | sim |
| Delegada Adriana Accorsi (PT-GO) | 99,0% (206) | 98% | +1 | sim | 98,8% | +0,2 | sim |
| Erika Kokay (PT-DF) | 98,0% (303) | 96% | +2 | sim | 96,9% | +1,1 | sim |
| Flávio Nogueira (PT-PI) | 96,9% (286) | 97% | 0 | sim | 97,8% | −0,9 | sim |
| Guilherme Uchoa (PSD-PE) | 78,3% (254) | 88% | −10 | sim | 83,1% | −4,8 | sim |
| Jeferson Rodrigues (PSDB-GO) | 78,5% (246) | 82% | −4 | sim | 72,8% | +5,7 | sim |
| Julio Arcoverde (PP-PI) | 85,3% (170) | 86% | −1 | sim | 80,9% | +4,4 | sim |
| Luciano Amaral (PSD-AL) | 84,1% (277) | 92% | −8 | sim | 86,1% | −2,0 | sim |
| Marcelo Queiroz (PSDB-RJ) | 89,8% (147) | 87% | +3 | sim | sem dado | – | – |
| Mauricio Marcon (PL-RS) | 19,8% (293) | 22% | −2 | sim | 18,0% | +1,8 | sim |
| Olival Marques (Podemos-PA) | 61,6% (258) | 73% | −11 | **não** | 62,0% | −0,4 | sim |
| Pedro Aihara (PP-MG) | 68,3% (218) | 74% | −6 | **não** | 68,4% | −0,1 | sim |
| Renilce Nicodemos (MDB-PA) | 79,2% (159) | 87% | −8 | sim | 80,0% | −0,8 | sim |
| Rosangela Moro (PL-SP) | 26,1% (241) | 30% | −4 | sim | 24,0% | +2,1 | sim |
| Soraya Santos (PL-RJ) | 36,3% (223) | 31% | +5 | sim | 29,8% | +6,5 | sim |

- **Radar do Congresso: 17 de 19 no mesmo lado.** Diferença absoluta média de 6,0 p.p. (mediana 3,9). Nossa taxa é
  menor em 13 dos 19 casos (diferença média com sinal: −4,6 p.p.).
- **Ranking dos Políticos: 18 de 18 no mesmo lado.** Diferença absoluta média de 2,2 p.p. (mediana 1,9; maior
  diferença 6,5).

Fora da tabela:
- Dr Flávio (PL-RJ): não tem voto válido na nossa janela, então a R01 não calcula taxa (o Radar mostra 28%; o
  perfil dele no Ranking abriu sem o campo da taxa).
- Marcelo Queiroz: o perfil dele no Ranking dos Políticos abriu sem os campos de taxa e de proposições; ficou só
  na comparação com o Radar.

## R04 (gasto da cota fora do padrão): não foi possível comparar
A fonte prevista na issue é a Serenata de Amor, cujo robô (Rosie) marcava reembolsos suspeitos e os publicava no
Jarbas. Em 2026-12-03 o Jarbas respondeu com erro 522 tanto na página quanto na API de reembolsos, e o repositório
não recebe código desde 31/01/2024. Sem o painel não há lista de suspeitas para o período de 2023 a 2025, então
**não há tabela de concordância para a R04**.

O que foi olhado e por que não serve de substituto:
- O Radar do Congresso e o Ranking dos Políticos mostram gastos da cota, mas só de forma descritiva (totais e lista
  de despesas). Nas páginas consultadas, nenhum dos dois marca gasto fora do padrão, que é o que a R04 conclui.
- Esses painéis partem dos dados abertos da Câmara, como nós. Conferir totais mostraria que lemos o mesmo
  dado, não que a regra acerta. A conferência de dados já é feita por `make verifica`.
- Mesmo com o Jarbas no ar, a comparação seria aproximada: a Rosie avalia cada reembolso; a R04 avalia o total do
  deputado por categoria, comparado com a mediana dos colegas.

Para registro, na amostra de 20 a R04 gerou achado para 8 deputados. Esse número não tem contraparte externa.

## R05 (produção legislativa)
Não se encontrou, nas fontes consultadas, uma pontuação com o mesmo método da R05. O mais próximo que está público
por deputado é o campo "Total de Proposições de sua Autoria" no perfil do Ranking dos Políticos. Ele é uma contagem;
a R05 é uma pontuação de 0 a 40 que pondera autoria, coautoria e relatoria. Por isso a comparação é de **ordem**,
não de valor: quem aparece com mais produção numa ferramenta também aparece na outra?

"Mesmo lado" pergunta se o deputado fica acima ou abaixo da mediana da amostra nas duas ferramentas (mediana dos
nossos pontos: 15,59; mediana da contagem externa: 16).

| Deputado | Autorias / coautorias / relatorias (nossas) | Nossos pontos (de 40) | Ranking dos Políticos: proposições de autoria | Mesmo lado da mediana? |
|---|---|---|---|---|
| Acácio Favacho | 4 / 1 / 1 | 5,72 | 13 | sim |
| Aliel Machado | 3 / 3 / 8 | 8,70 | 13 | sim |
| Arthur Lira | 1 / 1 / 2 | 2,94 | 3 | sim |
| Carla Dickson | 22 / 5 / 17 | 25,77 | 46 | sim |
| Coronel Assis | 18 / 8 / 13 | 23,28 | 44 | sim |
| Delegada Adriana Accorsi | 23 / 8 / 12 | 25,66 | 25 | sim |
| Erika Kokay | 19 / 9 / 25 | 25,57 | 154 | sim |
| Flávio Nogueira | 9 / 4 / 10 | 15,44 | 22 | **não** |
| Guilherme Uchoa | 2 / 2 / 4 | 5,57 | 7 | sim |
| Jeferson Rodrigues | 1 / 3 / 5 | 5,18 | 5 | sim |
| Julio Arcoverde | 7 / 0 / 3 | 9,79 | 14 | sim |
| Luciano Amaral | 3 / 2 / 5 | 7,20 | 11 | sim |
| Mauricio Marcon | 9 / 14 / 8 | 16,84 | 18 | sim |
| Olival Marques | 0 / 2 / 0 | 0,63 | 9 | sim |
| Pedro Aihara | 34 / 4 / 3 | 26,09 | 42 | sim |
| Renilce Nicodemos | 19 / 2 / 3 | 19,31 | 14 | **não** |
| Rosangela Moro | 19 / 8 / 10 | 23,08 | 38 | sim |
| Soraya Santos | 8 / 4 / 15 | 15,74 | 38 | sim |

**Concordância: 16 de 18 no mesmo lado da mediana.** Correlação de postos (Spearman) entre a contagem externa e os
nossos pontos: 0,91 (0,86 se usarmos só as nossas autorias).

Fora da tabela: Dr Flávio e Marcelo Queiroz, cujos perfis no Ranking abriram sem o campo de proposições. Do nosso
lado, Dr Flávio tem 0 autorias, 0 coautorias e 6 relatorias (3,47 pontos); Marcelo Queiroz tem 7 / 4 / 16 (15,00).

## Discrepâncias e causas possíveis
São hipóteses. Onde houve alguma evidência, ela está indicada; nenhuma foi confirmada.

**R01 x Radar do Congresso (2 discordâncias; nossa taxa quase sempre menor)**
- *Janela de dados.* O Radar declara o governo inteiro (2023–2026); nós usamos só 2025. Se o apoio de um deputado
  mudou ao longo do mandato, as taxas diferem. Na consulta de novembro, com menos de dois meses de votos, a nossa
  taxa ficava acima da do Radar em 13 de 14 casos; agora, com o ano de 2025 inteiro, fica abaixo em 13 de 19. O
  sinal da diferença mudou junto com a janela (e com a amostra), o que combina com essa hipótese.
- *Casos perto do limite.* As duas discordâncias (Olival Marques, 61,6% x 73%; Pedro Aihara, 68,3% x 74%) envolvem
  taxas próximas dos 70%. Perto do limite, uma diferença de poucos pontos troca o lado. Nesses dois casos o Ranking
  dos Políticos mostra 62,0% e 68,4%, quase iguais aos nossos.
- *Arthur Lira (28,2% x 64%).* É a maior diferença. Ele tem só 39 votos válidos na nossa janela. As duas
  ferramentas ficam abaixo dos 70%, mas a distância mostra o quanto a janela e o número de votos podem pesar.
- *Método.* O Radar não detalha, nas páginas consultadas, quais votações entram nem como trata abstenção e
  obstrução. Nós deixamos as duas fora da conta. O Basômetro, que inspirou a R01, declara que conta as duas como
  voto contra o governo; se o Radar fizer algo parecido, a taxa dele muda em relação à nossa.
- O perfil do Radar tem um gráfico de barras por período, mas sem rótulo de valor. Não foi usado como número.

**R01 x Ranking dos Políticos (nenhuma discordância)**
- As taxas são próximas (mediana de 1,9 p.p.), mas o perfil não informa o período nem o método da taxa. A
  proximidade sugere janela e critério parecidos com os nossos; isso não está confirmado.
- As maiores diferenças (Soraya Santos, +6,5; Jeferson Rodrigues, +5,7) não trocam o lado dos 70%.

**R05 x Ranking dos Políticos (2 discordâncias)**
- *Janela de dados.* Nossa contagem é de proposições de 2025. O campo externo não informa o período; os valores,
  quase sempre maiores que os nossos, sugerem o acumulado da legislatura.
- *Tipos de proposição.* Contamos só PL, PEC e PLP. O campo externo não diz o que inclui; se entrarem requerimentos
  e outros tipos, o total sobe muito para alguns deputados (Erika Kokay: 154, contra 19 autorias nossas).
- *Método.* A R05 pondera coautoria (peso 0,25) e relatoria e tem teto; a fonte externa é contagem simples de
  autoria. Soraya Santos tem 15 relatorias, que pesam nos nossos pontos e não entram na contagem externa.
- *Flávio Nogueira* troca de lado por margem mínima (15,44 pontos, com a mediana em 15,59).
- *Renilce Nicodemos* é o único caso em que a contagem externa (14) é menor que as nossas autorias (19). Se o campo
  externo fosse um acumulado com o mesmo critério, não poderia ser menor. Causas possíveis: atualização mais antiga
  da fonte externa ou critério de autoria diferente (por exemplo, contar só o primeiro signatário). Fica como ponto
  a investigar.

## Limitações desta consulta
- Amostra pequena (20 deputados; 18 ou 19 comparáveis). Serve para achar divergência grande, não para medir
  precisão.
- R04 continua sem validação externa. R03, R06, R06b, R07 e R09 não foram objeto desta consulta e também continuam.
- Nenhuma fonte externa tem, de forma declarada, o mesmo período e o mesmo método que os nossos. O período e o
  método dos campos do Ranking dos Políticos não foram confirmados em documento da própria fonte.
- Radar e Basômetro declaram usar dados da Câmara, como nós; as fontes não são independentes do dado de origem.
  Concordância entre elas valida o cálculo, não o dado.
- O limite de 70% e a mediana são cortes escolhidos para tornar a comparação legível; outro corte daria outra contagem.
- Os valores externos foram lidos nas páginas públicas em 2026-12-03 e podem mudar a cada atualização das fontes.

# Histórico: consulta de 2026-11-25 (issue #3, amostra de 20 deputados de MG)

Consulta feita em 2026-11-25, sobre a base pública em produção na época (20 deputados de MG).

## O que foi possível comparar
| Ferramenta | Situação na consulta | Regra comparável | Resultado |
|---|---|---|---|
| Basômetro (Estadão) | Última atualização exibida: 20/01/2020; governos até 2019–2022 | R01 | Não comparável (outro período) |
| [Radar do Congresso](https://radar.congressoemfoco.com.br/parlamentares/camara) (Congresso em Foco) | Ativo; base atualizada em 02/10/2026 | R01 | **Comparado** (usado no lugar do Basômetro) |
| [Radar do Voto](https://radardovoto.com) | Ativo; o Radar das Emendas exige criar conta (nome, e-mail, WhatsApp) | R07 | Não comparado (não criamos conta) |
| Serenata de Amor (Jarbas) | Painel fora do ar (erro 522); repositório sem atualizações frequentes | R03, R04 | Não comparável |

Na época, não se encontrou correspondente para a R05 (produção legislativa) nessas ferramentas.

## R01 (governismo) x Radar do Congresso
Nosso valor: votações nominais com orientação do governo entre 04/02/2025 e 27/03/2025. A R01 conclui
"alinhado" com taxa ≥ 70% e no mínimo 10 votos.

| Deputado | Nossa taxa (votos) | Radar do Congresso | Diferença (p.p.) | Mesmo lado dos 70%? |
|---|---|---|---|---|
| Ana Paula Leão | 77% (13) | 52% | +25 | **não** |
| Diego Andrade | 94% (16) | 83% | +11 | sim |
| Dimas Fabiano | 100% (17) | 79% | +21 | sim |
| Leonardo Monteiro | 89% (18) | 97% | −8 | sim |
| Lincoln Portela | 53% (17) | 25% | +28 | sim (ambos abaixo) |
| Luiz Fernando Faria | 92% (12) | 87% | +5 | sim |
| Mário Heringer | 100% (18) | 91% | +9 | sim |
| Padre João | 100% (16) | 99% | +1 | sim |
| Patrus Ananias | 100% (20) | 97% | +3 | sim |
| Paulo Abi-Ackel | 100% (13) | 78% | +22 | sim |
| Reginaldo Lopes | 100% (12) | 98% | +2 | sim |
| Rodrigo de Castro | 100% (21) | 84% | +16 | sim |
| Stefano Aguiar | 88% (17) | 74% | +14 | sim |
| Weliton Prado | 88% (16) | 77% | +11 | sim |

**Concordância na classificação: 13 de 14.** Diferença absoluta média: 12,6 p.p. (mediana 11). Nossa taxa é
maior em 13 dos 14 casos.

Fora da tabela:
- Menos de 10 votos, sem alerta nosso: Aécio Neves (100% em 9; Radar 73%), Lafayette de Andrada (89% em 9;
  Radar 67%), Luis Tibé (100% em 6; Radar 88%). Mostra que o mínimo de votos evita taxas extremas.
- Odair Cunha (100% em 14, com alerta) não aparece na lista do Radar.
- Gilmar Machado e Sergio Santos Rodrigues não têm votos na amostra.

## Leitura (hipóteses, não verificadas)
A diferença sistemática para cima pode vir do período curto da amostra (menos de dois meses) frente a um
período provavelmente mais longo no Radar, e de critérios diferentes na escolha das votações. As páginas
consultadas não detalham o método nem o período do índice por deputado.

## Limitações
- Poucas votações por deputado (12 a 21 nos comparados); a penalidade de CF da R01 (< 30 votos) se aplica.
- A amostra é descrita como "2024", mas as votações são de 2025 (despesas são de 2024). Ajustar o texto do relatório.
- Na época, R07, R03, R04 e R05 ficaram sem validação externa (a R05 foi comparada na consulta de 2026-12-03, acima).
