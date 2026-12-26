# Pedidos rápidos ao Editor Amarelo (com a prova embutida)

Formato da Lauren Tan: curto, sem cerimônia, e **sempre dizendo como provar o resultado**. Copie, troque o que está entre `<>` e mande. Se o agente pode dizer "pronto" sem mostrar nada, o pedido está incompleto.

## Trabalho novo
```
edita no estilo amarelo: <caminho do vídeo>. perfil <nome>. <3> reels. fora: <dados da cliente / nomes / valores>.
antes de renderizar, me diz em uma linha o gancho de cada corte.
```
No estilo laranja (B-roll da pasta indicada; sem pasta, sai sem B-roll e o resumo avisa):
```
edita no estilo laranja: <caminho do vídeo>. b-roll em <pasta>. <3> reels.
me mostra a folha de prévia de cada corte com os B-rolls marcados antes de renderizar.
```
Para deixar rodando de madrugada e revisar de manhã:
```
~/Documents/IA/ferramentas/video/editor-amarelo/noite.sh "<caminho do vídeo>" "<3 reels, sem dados da cliente>" <perfil>
```

## Revisar assistindo (sem escrever o pedido)
```
amarelo revisar -p "<projeto>"
```
Abre os cortes no navegador. Viu algo? `N`, escreve (ou dita com Fn Fn) e `Enter`: o tempo e o quadro vão junto. No fim, mande ao agente: `atende o PEDIDO.md da revisão de <projeto>.`

Para ver o que se repete em todos os projetos antes de corrigir:
```
amarelo fila
```

## Correções (as mais comuns)
| Quero | Pedido |
|---|---|
| Começar antes | `o 02 começa em "<primeiras palavras>". me mostra a prévia do 02.` |
| Terminar em outro ponto | `o 03 termina em "<últimas palavras>", fechando a frase. prévia do 03.` |
| Tirar um corte | `tira o 05.` |
| Trocar o destaque | `no 01 troca o destaque "<X>" por "<Y>". prévia do 01.` |
| Sem pausa preta | `sem a pausa preta no 04.` |
| Mais curto | `o 02 com no máximo <40> s, sem perder o gancho. me diz o que saiu.` |
| Comparar com uma referência | `o 01 está certo. deixa o 03 igual a ele no ritmo dos blocos. prévia do 03.` |
| Algo quebrado | `o 04 trava em <0:12>. reproduz, corrige e me mostra o quadro antes e depois.` |
| Vários de uma vez | `no 01 começa antes em "<…>"; tira o 05; no 03 sem pausa preta. prévia de cada um que mudou.` |

## Palavras de ofício (uma palavra no lugar de um parágrafo)
O agente conhece o jargão de edição. Um termo certo no pedido diz o que fazer sem explicar. Use junto com os pedidos acima e peça a prova, como sempre.

| Termo | O que pede ao agente | Exemplo |
|---|---|---|
| gancho | os 3 primeiros segundos com a frase que prende, não a apresentação | `o 02 sem gancho. abre no gancho, mostra a primeira frase.` |
| loop aberto | começar com a pergunta ou a promessa e pagar só no fim | `o 01 com loop aberto: começa na pergunta, a resposta fica no final.` |
| payoff | o fim entrega o que o começo prometeu | `o 03 corta antes do payoff. estica até a resposta.` |
| quebra de padrão | mudar algo na tela a cada 3 a 5 s (zoom, B-roll, destaque) | `o 04 fica parado do 0:08 ao 0:20. quebra de padrão ali.` |
| respiro | pausa curta antes da frase de impacto (a única pausa que fica) | `respiro antes de "<frase>" no 02.` |
| J-cut / L-cut | o som da próxima cena entra antes da imagem (J) ou continua depois (L) | `no 03 L-cut na saída do B-roll.` |
| ducking | a trilha abaixa sozinha quando a voz entra | `a trilha brigando com a voz no 05. ducking.` |
| prioridade de áudio | voz > efeito > trilha; nada cobre a voz | `o whoosh cobre a palavra no 0:04. prioridade de áudio.` |
| safe area | nada embaixo dos botões e da legenda do Reels | `o destaque do 01 está na safe area? me mostra o quadro com a grade.` |
| legibilidade | ler em tela de celular, de longe, em 1 s | `legenda do 02 ilegível no 0:12. mostra o quadro.` |
| fecha a frase | o corte termina em ponto final, não em vírgula | `o 04 não fecha a frase. termina em "<…>".` |
| loop sem emenda | o fim emenda no começo quando o Reels repete | `o 06 com loop sem emenda. me mostra o último e o primeiro quadro.` |

Se um termo não muda o resultado, tire da lista. Se o mesmo termo for pedido duas vezes para o mesmo erro, é hora de virar aviso no `previa`/`finalizar`.

## Fechar
```
aprovado. limpa o projeto e me diz quantos MB saíram.
```

## Quando corrigir a mesma coisa duas vezes
Não repita a correção. Peça a checagem:
```
é a segunda vez que <corte termina no meio da frase>. isso dá para virar aviso no previa/finalizar? propõe em uma linha.
```
Na revisão de segunda, a faxina de correções mostra o que mais se repetiu:
```
python3 ~/Documents/IA/scripts/faxina-correcoes.py --dias 7
```
