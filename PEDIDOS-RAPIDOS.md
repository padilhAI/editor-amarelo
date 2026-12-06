# Pedidos rápidos ao Editor Amarelo (com a prova embutida)

Formato da Lauren Tan: curto, sem cerimônia, e **sempre dizendo como provar o resultado**. Copie, troque o que está entre `<>` e mande. Se o agente pode dizer "pronto" sem mostrar nada, o pedido está incompleto.

## Trabalho novo
```
edita no estilo amarelo: <caminho do vídeo>. perfil <cliente>. <3> reels. fora: <dados da cliente / nomes / valores>.
antes de renderizar, me diz em uma linha o gancho de cada corte.
```
No estilo laranja (B-roll da pasta indicada; sem pasta, sai sem B-roll e o resumo avisa):
```
edita no estilo laranja: <caminho do vídeo>. b-roll em <pasta>. <3> reels.
me mostra a folha de prévia de cada corte com os B-rolls marcados antes de renderizar.
```
Para deixar rodando de madrugada e revisar de manhã:
```
~/Documents/IA/ferramentas/video/editor-amarelo/noite.sh "<caminho do vídeo>" "<3 reels, sem dados da cliente>" cliente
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
