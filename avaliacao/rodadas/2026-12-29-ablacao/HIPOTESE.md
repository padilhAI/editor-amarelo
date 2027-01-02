# Hipótese — ablação: tirar da instrução o que a ferramenta já diz (29/12/2026)

**De onde vem:** post da Lauren Tan de 29/12/2026 ("regra mecânica mora no código; apagar regra que não dá ganho"). Nota em `pesquisas/lauren-tan/notas/2026-12-29_x-tres-skills-e-projeto-novo.md`.

**Mudança:** três trechos saem do `editor-amarelo.md` (−645 caracteres). Os três descrevem o que a própria ferramenta imprime na hora:
1. Passo 2: o que o `cortar` avisa e recusa na primeira frase (a meta de 3 s e o truque do primeiro `span` ficam).
2. Ritmo: o aviso da prévia para mais de 7 s só com legenda (a meta de um destaque a cada 3–5 s fica).
3. Resultado do `finalizar`: a receita de diagnóstico de `FALTA`/`ATRASO` (fica "conserte e rode de novo só esse corte").

**Por que estes três:** são os que os casos exercitam. Nos 8 logs da rodada de 05/12, `PROBLEMA: checagem` apareceu em 5 de 8 edições e `REVISAR` em 5 de 8. Trecho sobre checagem que não dispara nos casos (verificador, escuta, rosto, desfoque) ficou de fora: tirar e não ver diferença não provaria nada.

**Espero:**
1. A nota determinística não cai (diferença ≤ 0,25) e nenhum critério cai.
2. As chamadas de `finalizar` e de `previa` por edição não sobem (05/12: 1,2 e 2,0 em média).
3. Os minutos por edição não sobem mais que 10%.

**Apago os três trechos se:** 1, 2 e 3 forem verdadeiros. Se 2 ou 3 piorarem, o trecho dá ganho: fica, e a receita é candidata a ir para a mensagem da ferramenta. Aí vale repetir tirando um trecho por vez.

**Esta rodada também é a linha de base pendente desde 06/12:** o braço de controle é o agente como está hoje, depois do estilo laranja e do verificador novo.

**Execução:** 2 casos × k=2 × 2 braços = 8 edições, mesmo modelo nos dois braços, ordem alternada, braços sorteados como a/b. Custo medido em 05/12 para a mesma forma de rodada: cerca de 2 h 15 e US$ 17,50 de uso equivalente da assinatura. Precisa do SSD dos casos montado (vídeos e transcrições; os caminhos estão no `avaliacao/casos.json`, que é só desta máquina). Saída dos renders com `--onde` no SSD, não em `~/Movies`.
