# Avaliação do Editor Amarelo

Adaptado do "eval playbook" da Lauren Tan (pstack). A ideia: avaliação é o teste unitário do agente. Toda mudança
em `editor-amarelo.md`, no `MANUAL.md`, num perfil ou nos aprendizados passa por aqui antes de valer.

## Peças
- `pontuar.py PROJETO…`: nota determinística de 0 a 10 por corte, sem custo:
  - entregue PRONTO;
  - verificador do vídeo final sem problema;
  - gancho no quadro 0;
  - começa e termina em frase completa;
  - duração entre 15 e 90 s.
- `casos.json`: o gabarito, com vídeos brutos fixos e a transcrição já paga. Fica fora do git (caminhos e pedidos de clientes); o formato está em `casos.exemplo.json`.
- `preparar.py RODADA --k 2`: cria pastas com nome neutro (`reels-xxxxxxxx`), copia a transcrição e imprime o pedido de cada uma.
- `juiz.md`: pedido para o juiz de outra família de modelo, comparando às cegas o que é gosto.
- `../../verificar-final/`: o verificador técnico, com os testes que provam que cada checagem falha no defeito certo.

## Como rodar uma comparação (versão atual = controle × versão nova = candidata)
1. **Antes de rodar, escreva a hipótese** em `rodadas/AAAA-MM-DD-assunto/HIPOTESE.md`. Exemplo: "a regra nova de terminar em frase completa sobe `termina_em_fim_de_frase` de 83% para 100% sem baixar o resto".
2. `python3 preparar.py rodadas/AAAA-MM-DD-assunto/controle --k 2` e o mesmo para `candidata`.
3. Rode o agente em cada pasta com o pedido impresso: a versão atual das instruções no controle, a nova na candidata. Use o mesmo modelo nos dois braços. Pelo menos 2 tentativas por caso, porque o agente varia.
4. `python3 pontuar.py rodadas/.../controle/reels-* --json > controle.json` e o mesmo para a candidata. Compare as médias e cada critério.
5. Se a diferença estiver no gosto (gancho, ritmo), mande os pares para o juiz de outra família (`juiz.md`), sorteando A/B e trocando a ordem na segunda tentativa.
6. **Leia o que o agente fez** (as chamadas de ferramenta), para ver se ele seguiu mesmo a regra testada ou se acertou por acaso.
7. Só adote a candidata se ela ganhar na nota determinística sem piorar nenhum critério. Registre o resultado em `rodadas/.../RESULTADO.md`.

## Rodar sozinho, de madrugada (05/12/2026)
`rodar_rodada.py` faz os passos 2 a 4 sem ninguém olhando:
- sorteia os braços como a/b;
- cria as pastas neutras em `~/Movies/edicoes-DDMM/`;
- instala a candidata como agente `editor-amarelo-v2` só durante a rodada;
- roda `claude -p` em ordem alternada;
- dá a nota e escreve `RESULTADO-automatico.md`, que inclui arquivos extras, tamanho do resumo, comandos de rede e permissões negadas.

```
python3 rodar_rodada.py rodadas/AAAA-MM-DD-assunto --candidata rodadas/AAAA-MM-DD-assunto/candidata-editor-amarelo.md --teste-rapido   # 1 min
caffeinate -i python3 rodar_rodada.py rodadas/AAAA-MM-DD-assunto --candidata rodadas/.../candidata-editor-amarelo.md --k 2 > rodadas/.../noite.log 2>&1
python3 rodar_rodada.py rodadas/AAAA-MM-DD-assunto --so-resultado   # recalcula
```
Os passos 5 a 7 (juiz, leitura dos logs, decisão) continuam com você.

## Custo
- **Transcrição:** zero, porque é reaproveitada.
- **Render:** local.
- **O que gasta é o agente:** cada caso é uma edição completa, com os tokens do modelo e cerca de 15 a 20 min de render por vídeo longo. Com 2 casos × k=2 × 2 braços, são 8 edições. Estime antes e avise se passar dos limiares da `REGRA_APIS_E_CREDITOS.md`.
- **Juiz:** um pedido por par de versões.

## Linha de base (04/12/2026, projetos reais já entregues)
- `_teste-editor-amarelo/agente`: média 9,5. O r1 termina em "bem feito, bem construído," (meio de frase), e a checagem do agente não pegou.
- `2026-12-03-stories-noticia`: média 10,0.
