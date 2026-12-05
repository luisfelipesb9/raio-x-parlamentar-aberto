# Proposta: regra de assiduidade (não implementada)

Status: **proposta para discussão**. Pedido da [issue #24](https://github.com/luisfelipesb9/raio-x-parlamentar-aberto/issues/24); dados no
[ADR-014](../adr/ADR-014-presenca-e-frentes-da-camara.md). Nenhuma regra, predicado ou achado foi criado: não existe arquivo em
`knowledge/rules/` para ela, e o site não mostra nada sobre presença.

> **Falta de presença registrada não é acusação.** O registro da Câmara diz em quais eventos o deputado marcou presença. Não diz
> por que ele não marcou, nem o que fez no lugar. Esta proposta existe para dizer, com franqueza, o que dá e o que não dá para concluir.

## O que a regra mediria
Uma coisa só, descritiva: **em quantos dos eventos de uma categoria o registro da Câmara mostra o deputado presente**, num período.

- Medida candidata (fase 1): sessões **deliberativas do Plenário** encerradas na janela (`tipo_evento` = "Sessão Deliberativa", órgão `PLEN`).
  É a única categoria em que se espera o comparecimento de todos, e a de dado mais limpo.
- Denominador: sessões encerradas com ao menos uma presença registrada de qualquer deputado (derivado dos próprios fatos `presenca`; não há fato `evento`).
- Resultado: "presente em X de Y sessões (Z%)", com a mediana dos colegas só como **contexto**, nunca como nota ou posição (como a média do partido na R05).
- Fica fora da fase 1: presença em comissões. Exige saber de quais órgãos o deputado é membro (arquivo `orgaosDeputados-L57`, ainda não ingerido) e quais reuniões eram de comparecimento esperado.

## Por que presença em evento não é o mesmo que trabalho
| situação | o que acontece | está nos dados? |
|---|---|---|
| Licença médica, de saúde ou maternidade | o deputado fica ausente de forma prevista em lei | **não** |
| Missão oficial, representação do Brasil, viagem autorizada | ausência justificada pela própria Casa | **não** |
| Suplente que assumiu no meio do período | só poderia estar presente depois da posse | **não** (data de posse não ingerida) |
| Eventos ao mesmo tempo | plenário e comissões acontecem em paralelo; estar em um impede o outro | **não** (o `eventos-<ano>.csv` tem `dataHoraFim`, às vezes vazia, que o plugin ainda não guarda; o fato traz só a data) |
| Sessão não deliberativa (discursos, solenidades) | a presença não é obrigatória | sim, pelo `tipo_evento` |
| Registro de presença x permanência | o registro marca que o deputado esteve ali, não quanto tempo ficou | **não** |
| "Teste do Painel Eletrônico" | evento técnico; em 2025 foram 73 | sim, pelo `tipo_evento` |
| Evento cancelado ou por acontecer | o arquivo lista presença em cancelado (raro) e, no futuro, os *esperados* | sim, o plugin já só aceita evento encerrado |
| Trabalho fora de evento | relatoria, gabinete, articulação, base eleitoral, reunião de líderes | **não existe como evento** |
| Cargo da Mesa, liderança, ministro licenciado | agenda própria | parcial (cargo na Mesa vem de `orgaosDeputados`) |

Duas notas sobre os arquivos (ADR-014): presença é o que o arquivo lista como "marcou presença"; e o que o arquivo traz de evento futuro (os esperados) **nunca** entra como presença.

## Que dados faltam
1. **Ausência justificada.** Não encontramos, entre os arquivos em lote, um conjunto de ausências justificadas, licenças ou afastamentos. Perguntar à Câmara onde estão. Sem ele, não dá para separar "faltou" de "estava de licença".
2. **Período de exercício** (posse, licença, suplência), para limitar o denominador ao que o deputado poderia ter frequentado.
3. **Duração e saída** da presença, para distinguir registro de permanência.
4. **Pauta e quórum** de cada sessão, para saber se houve votação nominal naquele dia (a presença em votação nominal já existe como `voto`).
5. **Órgãos de que o deputado é membro** (`orgaosDeputados`), para a fase 2.

## Guardrails necessários
Seguiriam o padrão da R02 e da R08 (rodam antes da regra e **retiram** o que não pode contar):
- **G1, mínimo de eventos**: menos de 30 sessões deliberativas na janela (valor a calibrar) = "dados insuficientes", sem percentual.
- **G2, tipos de evento**: só sessão deliberativa do Plenário; retira teste de painel, solenidades, seminários, cancelados e por acontecer.
- **G3, exercício parcial**: sem data de posse e de licença, só calcula para quem aparece em exercício na janela inteira, e declara isso; quem entrou ou saiu fica de fora.
- **G4, lista de presença ausente**: evento sem nenhuma linha de presença (ou ano sem arquivo) **não** vira "ninguém foi"; sai do denominador e a falha é contada.
- **G5, simultaneidade**: com horário de início e de fim guardados, descartar o evento que ocorre ao mesmo tempo que uma sessão deliberativa em que o deputado consta presente.
- **G6, sem ranking**: nenhuma ordenação, "pior" ou "melhor"; a comparação com os colegas só como faixa de contexto.
- **G7, texto fixo**: o texto ao leitor repete que licença, missão oficial e eventos simultâneos não estão no cálculo e que isso não é acusação.

## Por que o fator de certeza teria de ser baixo
Proposta de partida: **CF base 0,3**, com penalidades que o mantenham entre "inconclusivo" e "indício" (abaixo de 0,4), **nunca "alta" nem "média"**.
1. **Validade**: presença registrada mede comparecimento, que é só uma parte do trabalho parlamentar.
2. **Dado que falta** (licença, missão, posse): o erro é sempre no mesmo sentido, o de fazer o deputado parecer mais ausente.
3. **Sem calibração**: limiares e CF seriam escolha do especialista, como nas outras regras (ver o relatório).
4. **Registro, não permanência**, e eventos simultâneos.
5. **Risco de uso errado**: um percentual solto vira manchete. O CF baixo e o texto leigo existem para impedir isso.

Penalidades sugeridas: `n_sessoes < 60` ×0,7; `exercicio_parcial` ×0,5 (se a G3 for relaxada); `evento_sem_horario_de_fim` ×0,8.

## Esboço (não é um arquivo de regra)
```yaml
# ESBOÇO. Não está em knowledge/rules/ e não é carregado pelo motor.
id: R10
nome: Participação em sessões deliberativas do Plenário
tipo: inferencia
categoria: producao
predicado: assiduidade_plenario      # a escrever, em engine/predicates/assiduidade.py
parametros: {minimo_sessoes: 30, tipo_evento: "Sessão Deliberativa", orgao: "PLEN"}
cf: 0.3
entao: "O registro da Câmara mostra presença em {presentes} de {sessoes} sessões deliberativas do Plenário em {periodo} ({pct}%). Isso não considera licenças, missões oficiais nem eventos simultâneos."
por_que: "Mostra, sem julgar, um dos modos de participar do trabalho da Casa."
limitacoes:
  - "Presença registrada não é o mesmo que trabalho: relatoria, gabinete e articulação não são eventos."
  - "Licença, missão oficial e posse de suplente não estão nos dados: quem esteve afastado pode aparecer com presença baixa."
  - "O registro marca que o deputado esteve na sessão, não quanto tempo ficou."
  - "Falta de presença registrada não é acusação."
```

## O que seria preciso para implementar
1. Resolver a pergunta (1) com a Câmara e, de preferência, ingerir licenças e posse.
2. Decidir o agregado publicável (ADR própria): por deputado e ano, sem a linha crua (ADR-014, decisão 4).
3. Escrever predicado e guardrails com teste de caso positivo, negativo e de cada guardrail (CONTRIBUTING).
4. Comparar com os números de frequência que a própria Câmara publica no portal, se existirem, e com a validação de leigos e especialistas já prevista no roteiro.
5. Revisar a linguagem com quem não é do projeto antes de qualquer exibição na ficha.

## Perguntas abertas
- A fase 1 (só Plenário) é suficiente para ter valor, ou a regra só faz sentido com licenças?
- Vale publicar o percentual, ou só a contagem ("presente em X de Y sessões") sem a razão?
- Quem decide o texto final: o dono do projeto, ou a validação com especialistas?
