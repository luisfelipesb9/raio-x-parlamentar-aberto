# Roteiro de teste com leitor de tela (VoiceOver, macOS)

Parte manual do critério de aceite da [issue #21](https://github.com/luisfelipesb9/raio-x-parlamentar-aberto/issues/21).
O axe (`tests/e2e/axe.spec.ts`) acha só uma parte dos problemas de acessibilidade. O que ele não alcança, como a ordem em que
as coisas são lidas, se o anúncio faz sentido e se dá para cumprir a tarefa sem olhar, só uma pessoa com leitor de tela confere.

**Estado deste roteiro: nunca executado.** A tabela de resultados no fim está em branco de propósito. Quem fizer o teste
preenche, com data, versão do macOS, do Safari e do VoiceOver.

## Preparação

1. Suba o site e a API (veja `CONTRIBUTING.md`) ou use o endereço publicado. Use dados reais da base de amostra.
2. Abra no **Safari** (é a combinação que o VoiceOver suporta melhor). Se puder, repita no Chrome.
3. Ligue o VoiceOver com `Cmd + F5`. Na primeira vez, aceite o tutorial ou feche-o com `Esc`.
4. Teclas que você vai usar (`VO` = `Ctrl + Option`):
   - `VO + seta direita/esquerda`: próximo/anterior item
   - `VO + Espaço`: ativar o item (clicar)
   - `VO + U`: abre o **Rotor** (listas de títulos, links, botões, campos). Use as setas esquerda/direita para trocar de lista
   - `VO + Shift + seta para baixo/cima`: entrar/sair de um grupo (por exemplo, uma tabela ou uma árvore)
   - `Tab`: próximo controle (botão, link, campo)
5. Use o teste de olhos fechados: abaixe o brilho da tela ou feche os olhos em cada passo. Se você precisou olhar para entender, anote.

Para cada passo: leia o que o VoiceOver diz, compare com **"Deve anunciar"** e marque Passou, Falhou ou Parcial na tabela final.
Anote o texto exato que ouviu quando não for o esperado.

## Tela 1: ficha de um deputado

Abra a lista (`/deputados`) ou busque pelo nome na página inicial e entre na ficha de alguém que tenha alerta.

| # | Passo | Deve anunciar |
|---|---|---|
| F1 | Ao carregar a ficha, abra o Rotor (`VO + U`) na lista de **Títulos** | Um título de nível 1 com o nome do deputado, e títulos de nível 2 nesta ordem: Quem é, Como vota, Quanto gasta, Para onde indicou emendas, Quem financiou, Alertas, Dados e verificação |
| F2 | Leia o início da página com `VO + seta direita` | O aviso de que **isto não é acusação** aparece cedo, antes dos alertas |
| F3 | No Rotor, abra a lista de **Botões** e vá em "Como sabemos disso?" | Um botão, anunciado como "recolhido" (ou "não expandido") |
| F4 | Ative o botão com `VO + Espaço` | Passa a ser anunciado como "expandido". O conteúdo novo (passo a passo, limitações) pode ser lido com a seta direita logo depois do botão |
| F5 | Leia o selo de certeza do alerta | O nível de certeza dito **em palavras** (certeza alta, média, apenas indício ou inconclusivo), nunca só por cor |
| F6 | Ative "Verificar na fonte" e leia | Um link "Abrir na fonte", o identificador oficial e a data de coleta |
| F7 | Chegue a um termo do glossário (por exemplo "votação nominal") com `Tab` | Um botão com o termo. Ao focar ou ativar, a definição é lida, e `Esc` fecha |
| F8 | Na seção "Dados e verificação", veja se há tabelas ou listas | Cada tabela com nome (por exemplo "fontes oficiais usadas") e cabeçalhos lidos junto com as células |

## Tela 2: perguntar

Abra `/perguntar?deputado=<id>` com o id de um deputado com alerta.

| # | Passo | Deve anunciar |
|---|---|---|
| P1 | Vá até o seletor com `Tab` | "O que você quer saber", tipo lista suspensa, com a opção atual |
| P2 | Escolha "merece atenção de fiscalização" (ou a opção equivalente) e vá ao botão "Perguntar" com `Tab` | Botão "Perguntar" |
| P3 | Ative o botão | Um aviso falado de que a resposta ficou pronta ("resposta pronta") e o foco vai para a região **Resposta do sistema** |
| P4 | Leia a resposta com a seta direita | O nível de certeza em palavras, o valor numérico e o aviso de que não é acusação |
| P5 | Entre na **Trilha da prova** (`VO + Shift + seta para baixo`) | Uma árvore com nome "trilha da prova"; cada item diz se tem filhos e se está aberto ou fechado |
| P6 | Dentro da árvore, use seta para baixo/cima, seta direita (abre) e seta esquerda (fecha), `Home` | O foco anda item a item, o estado "expandido/recolhido" muda ao abrir e fechar, e `Home` volta ao primeiro |
| P7 | Saia da árvore (`VO + Shift + seta para cima`) e siga lendo | O resto da resposta (limitações, fontes) vem depois, sem repetir a árvore |

## Tela 3: mapa de relações (grafo)

Abra `/grafo?centro=deputado:<id>`. O desenho é um `<canvas>`: o leitor de tela **não** enxerga os nós dentro dele. A alternativa
acessível é a lista de nós e o painel de detalhes. Este é o ponto mais importante do teste.

| # | Passo | Deve anunciar |
|---|---|---|
| G1 | Chegue ao desenho do mapa | Uma imagem com nome "mapa de relações" e uma descrição curta do que há nele |
| G2 | Procure o botão "Ver os nós como lista" e ative | A lista "Nós do grafo" aparece; cada nó é um botão com o nome e o tipo |
| G3 | Entre na lista e ative o primeiro nó com `VO + Espaço` | O painel "Detalhes do nó" é anunciado (região/complemento) com o nome do nó como título |
| G4 | Leia o painel | Os atributos do nó e uma lista "Ligações do nó" com as ligações de entrada e saída |
| G5 | Volte à lista e escolha **o mesmo nó** de novo | O painel é lido de novo (o foco ou a leitura volta para ele) |
| G6 | Pressione `/` fora de qualquer campo | O foco vai para o campo "Buscar no mapa", que é anunciado como caixa de combinação |
| G7 | Digite parte de um nome, use as setas e `Enter` | As opções são lidas ao navegar, e `Enter` abre o painel do nó. `Esc` limpa o campo |
| G8 | Na legenda, ative um tipo de nó (por exemplo "Empresa") | O botão é anunciado como "ativado/pressionado" ou "não pressionado", e o estado muda ao ativar |
| G9 | Aviso de mapa cortado (se aparecer) | O texto "mostrando N de M nós" e o que ficou de fora é lido sem precisar procurar |

## O que anotar quando algo falhar

- A tela, o passo e o texto exato que o VoiceOver disse (ou o silêncio).
- Se dá para contornar com outra tecla.
- Uma captura do Rotor ou do Inspetor de VoiceOver (`VO + F8`) ajuda muito.
- Abra uma issue nova com a etiqueta de acessibilidade e referencie a #21.

## Tabela de resultados

Preencha uma linha por passo. Resultado: Passou, Falhou ou Parcial.

- Data do teste:
- Pessoa:
- macOS / Safari / VoiceOver (versões):

| # | Resultado | O que o VoiceOver disse (se diferente do esperado) | Observações |
|---|---|---|---|
| F1 | | | |
| F2 | | | |
| F3 | | | |
| F4 | | | |
| F5 | | | |
| F6 | | | |
| F7 | | | |
| F8 | | | |
| P1 | | | |
| P2 | | | |
| P3 | | | |
| P4 | | | |
| P5 | | | |
| P6 | | | |
| P7 | | | |
| G1 | | | |
| G2 | | | |
| G3 | | | |
| G4 | | | |
| G5 | | | |
| G6 | | | |
| G7 | | | |
| G8 | | | |
| G9 | | | |

## Para NVDA (Windows)

O roteiro vale também para o NVDA com Firefox ou Chrome. Troque `VO` pela tecla NVDA (Insert ou Caps Lock), o Rotor pela
lista de elementos (`NVDA + F7`) e a navegação por grupos pelo modo de navegação (setas) e modo de foco (`Tab`). Os anúncios esperados são os mesmos.
