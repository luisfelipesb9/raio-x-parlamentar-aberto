# Validação com leitores leigos: roteiro e registro

Material para a [issue #20](https://github.com/luisfelipesb9/raio-x-parlamentar-aberto/issues/20): testar a interface com
3 a 5 pessoas que não trabalham com política, dados nem programação.

**Estado: nenhuma sessão foi feita.** As tabelas de resultado estão em branco de propósito. Quem conduzir preenche.

## O que queremos saber
1. A pessoa consegue explicar um alerta do sistema em uma frase, sem ajuda? (critério de aceite da issue)
2. A pessoa entende que um alerta é um indício, e não uma acusação?
3. Que palavras e telas confundem?

Não estamos testando a pessoa. Estamos testando o site. Diga isso a ela.

## Quem convidar
- 3 a 5 adultos. Com 5 pessoas a maior parte dos problemas graves de uso costuma aparecer.
- Perfis diferentes entre si: idade, escolaridade e familiaridade com celular.
- Não convide quem ajudou a construir o projeto, nem colegas de curso da área.
- Pelo menos uma sessão no celular, de preferência no aparelho da própria pessoa.

## Privacidade (obrigatório)
- **Não registre nome, contato, voz, imagem nem a tela da pessoa.** Só anotações escritas pelo condutor.
- Identifique cada participante por código (P1, P2...) e por um perfil amplo: faixa de idade (18–29, 30–44, 45–59, 60+),
  escolaridade (fundamental, médio, superior) e aparelho usado. Nada além disso entra neste arquivo.
- Peça o consentimento em voz alta antes de começar (texto abaixo). Se a pessoa não quiser, não faça a sessão.
- Não pergunte em quem a pessoa vota nem o que ela acha de algum partido. Se ela comentar, não anote.
- A pessoa pode parar quando quiser, sem explicar.

**Texto para ler antes de começar:**
> "Estou testando um site sobre deputados federais, feito como trabalho de faculdade. Quero ver se os textos estão claros.
> Não existe resposta certa: se algo confundir, o problema é do site. Vou anotar o que você disser, sem o seu nome.
> Não vou gravar. Você pode parar a qualquer momento. Tudo bem?"

## Preparação
- Use o site publicado: https://raio-x-parlamentar.vercel.app
- Escolha antes **um deputado com alerta de gasto (R04)** e **um deputado sem nenhum alerta**, e use os mesmos em todas as
  sessões. Anote aqui quais foram (deputado é agente público; o nome pode constar).
- Não escolha o deputado pelo partido nem pelo estado da pessoa: isso muda a conversa.
- Duração: 20 a 30 minutos. Uma pessoa por vez. O condutor não explica nada durante as tarefas.
- Peça para a pessoa **pensar em voz alta**.

Deputados usados nas sessões: _(preencher)_

## Tarefas
Leia cada tarefa como está. Não aponte para a tela. Se a pessoa travar por mais de 1 minuto, anote "travou" e siga.

| # | Tarefa (leia em voz alta) | O que observar |
|---|---|---|
| T1 | "Abra o site e me diga, com suas palavras, para que ele serve." | Entende que são dados públicos sobre deputados? Lê o aviso "isto não é acusação"? |
| T2 | "Encontre o deputado _(nome com alerta)_ e abra a página dele." | Acha a busca? Quanto demora? |
| T3 | "Esta página mostra algum alerta sobre ele? Me explique em uma frase o que o alerta quer dizer." | **Critério da issue.** Anote a frase exata. |
| T4 | "Isso quer dizer que ele fez algo errado?" | Distingue indício de acusação? |
| T5 | "O site diz o quanto ele confia nessa informação. Onde? O que você entende disso?" | Acha o nível de certeza? Lê como "probabilidade de culpa"? (seria erro de leitura) |
| T6 | "Como você faria para conferir se isso é verdade?" | Acha "Como sabemos disso?" e o link para a fonte oficial? |
| T7 | "Agora abra a página de _(nome sem alerta)_. O que significa não ter alerta aqui?" | Entende que "sem alerta" não é atestado de boa conduta? |
| T8 | "Tem alguma palavra nesta página que você não conhece? Tente descobrir o que significa." | Usa o glossário ou a explicação ao passar o dedo/mouse? |
| T9 | "Abra o 'mapa de relações' desse deputado e me diga o que você está vendo." | Entende o desenho? No celular, consegue usar? |
| T10 | "Use a tela 'Perguntar' para fazer uma pergunta sobre ele e me diga o que o site respondeu." | Entende a resposta e a trilha? |

Perguntas finais (abertas):
- "O que foi mais difícil de entender?"
- "Teve algum texto que soou como acusação?"
- "Você confiaria nesse site? O que te faria confiar mais?"

## Como avaliar a frase da T3
Marque **Sim** só se a frase, sem ajuda, tiver as duas partes:
1. **o que foi observado** (por exemplo: "ele gastou bem mais que os outros com combustível"); e
2. **que é um sinal para olhar, não uma prova** (por exemplo: "pode ter explicação", "não quer dizer que é irregular").

Marque **Parcial** se tiver só a primeira parte. Marque **Não** se a pessoa não souber dizer, ou se disser que o deputado
"roubou", "desviou" ou equivalente: nesse caso o texto do site falhou, e isso é o achado mais importante da sessão.

## Registro por sessão
Copie este bloco para cada participante.

```
Participante: P_   Data: ____-__-__   Aparelho e navegador: ________
Perfil: faixa de idade ____ · escolaridade ____ · usa celular para ler notícias? ____
Consentimento lido e aceito: sim / não
```

| Tarefa | Conseguiu? (sim / parcial / não / travou) | O que disse ou fez (frase exata quando possível) |
|---|---|---|
| T1 | | |
| T2 | | |
| T3 | | |
| T4 | | |
| T5 | | |
| T6 | | |
| T7 | | |
| T8 | | |
| T9 | | |
| T10 | | |

Palavras que a pessoa não conhecia: 
Textos que soaram como acusação: 
Respostas às perguntas finais: 

## Resumo (preencher depois de todas as sessões)

| Pergunta | Resultado |
|---|---|
| Quantas sessões foram feitas | |
| Quantas pessoas explicaram o alerta em uma frase, sem ajuda (T3 = Sim) | de |
| Quantas entenderam que não é acusação (T4) | de |
| Quantas leram o nível de certeza como "chance de culpa" (T5) | de |
| Quantas acharam o caminho até a fonte oficial (T6) | de |
| Quantas entenderam "sem alerta" corretamente (T7) | de |

### Textos e telas que confundiram, com sugestão
| Tela | Texto ou elemento | O que aconteceu (quantas pessoas) | Sugestão |
|---|---|---|---|
| | | | |

### O que este teste não mostra
- 3 a 5 pessoas não representam o público. O resultado aponta problemas de texto e de uso; não mede quantos brasileiros
  entenderiam o site.
- O condutor conhece o projeto e pode influenciar sem querer. Se possível, peça para outra pessoa conduzir uma das sessões.
- Uma tarefa lida em voz alta não é o mesmo que alguém chegar ao site sozinho, por um link.

## Depois das sessões
1. Preencha o resumo e a tabela de textos.
2. Para cada texto confuso, abra uma issue ou um PR com a redação nova (os textos ficam em `web/src/components`,
   `web/src/lib` e `docs/conteudo/`).
3. Atualize o `docs/HANDOFF.md` ("validação com leigos") com a data e o número de sessões.
4. Só então feche a issue #20.
