# Editor Amarelo — manual da ferramenta

A ferramenta `amarelo` é o que o agente `editor-amarelo` usa para transformar um vídeo de fala (curto ou de 40 min+) em reels 9:16 no **estilo amarelo**, com checagem quadro a quadro. Tudo fica salvo na pasta do projeto, para corrigir depois refazendo só o que mudou.

Nos exemplos, `amarelo` é o comando instalado na pasta do usuário: `~/.editor-amarelo/amarelo` no macOS e `%USERPROFILE%\.editor-amarelo\amarelo.cmd` no Windows. `amarelo onde` mostra as pastas e os perfis deste computador; `amarelo diagnostico` confere a instalação.

## Fluxo (6 comandos)

```
amarelo iniciar "<video>" [--perfil NOME] [--estilo amarelo|laranja] [--broll PASTA]   # áudio, transcrição (Deepgram), texto com tempos
#   -> ler _trabalho/transcricao-<id>.txt e escrever _trabalho/cortes.json
amarelo cortar -p "<projeto>"               # picks.json + falas no tempo do corte
amarelo base -p "<projeto>"                 # base 9:16 com close no rosto + quadros (pode rodar em segundo plano)
#   -> escrever _trabalho/edicao.json enquanto a base roda
amarelo previa -p "<projeto>"               # confere os textos contra a fala e monta a folha de prévia
amarelo finalizar -p "<projeto>" [key ...]  # render + checagem quadro a quadro + conferência do arquivo
amarelo limpar -p "<projeto>" [--tudo]      # cache de quadros; --tudo (depois da aprovação) apaga bases, áudios e versões anteriores
```

Refazer um corte não sobrescreve a entrega: o `finalizar` move a versão anterior para `_trabalho/anteriores/` (com data e hora no nome) e, se o render falhar, devolve o arquivo ao lugar. Só é guardada a versão que tinha passado na checagem: um render que deu `REVISAR` não é entrega e o `finalizar` seguinte o substitui.

Cada corte tem um id, `AAMMDD-fonte-key` (data da gravação, que a câmera grava no arquivo, + nome do bruto + chave do corte; ex.: `261209-c0842-s1-padroes`). O `finalizar` grava esse id no `entregas.json` e atualiza uma linha por corte no registro geral, `~/.editor-amarelo/registro-cortes.csv` (outro caminho: `"registro_cortes"` no `config.json`). A linha traz o bruto, o trecho usado (início e fim no bruto), as primeiras palavras, o arquivo e se passou. As colunas `post_link`, `postado_em`, `visualizacoes`, `retencao_3s`, `refacoes` e `obs` são preenchidas depois, à mão, e um novo render não apaga o que já estiver nelas. Para que serve: cruzar o desempenho do post com a decisão de corte (por onde começou, quanto durou). A retenção oscila muito, então esses números não mudam as regras sem uma amostra grande e sem a aprovação do dono.

Outros:
- `palavras -p P INICIO FIM`: palavras da fonte com tempo (`<1.2>` = silêncio, `[S1]` = outro falante).
- `buscar -p P "assunto" [-k 5] [--fonte ID]`: trechos da transcrição sobre um assunto, pelo significado (acha "quanto cobra" mesmo que a fala diga "o preço é"). Roda no computador, sem custo. Precisa do projeto busca-transcricoes: `configurar --busca PASTA`. Com ela configurada, o `iniciar` já põe a transcrição no índice geral da busca, em segundo plano (registro em `_trabalho/qa/busca-indexar.log`).
- `falas -p P [key] [--palavras]`: falas do corte no tempo do corte.
- `imagens -p P [--pasta PASTA] [--n 24]`: estilo laranja. Folhas de contato da gravação e de cada vídeo da pasta de B-roll, com o segundo de cada quadro, para escolher o `"de"` de cada B-roll. `--pasta` fica guardada no projeto.
- `revisar -p P [key ...] [--sem-abrir]`: abre os finais no navegador, só neste computador. Apertar `N` pausa e abre uma nota no ponto atual; `Enter` salva o tempo, o texto e o quadro em `_trabalho/revisao/` (`notas.json`, `quadros/`) e reescreve o `PEDIDO.md`, já no formato dos pedidos rápidos. `Ctrl+C` encerra e mostra o pedido. O botão *Copiar o pedido* põe o texto na área de transferência. Em cada nota, *atendida* tira do pedido e guarda no histórico; *apagar* é para engano e some dos dois. Quando o mesmo assunto aparece em mais de um corte, ou já foi corrigido antes, o `PEDIDO.md` abre com ele, para procurar uma causa só.
- `fila [-p P] [--atendida CÓDIGO ...]`: as notas abertas de todos os projetos, juntas por assunto. O agrupamento é por palavra, só uma pista. O código é o que aparece entre colchetes no pedido. Fica em `~/.editor-amarelo/fila-revisao.json` (muda com `fila_revisao` no `config.json`).
- `estado -p P`: situação de cada corte — PRONTO, REVISAR (com o problema), DESATUALIZADO (o corte ou a base mudou depois do render) ou SEM FINAL — e o resultado da checagem de enquadramento.
- `folha -p P <key> [--de base|final] [--n 24] [--inicio s --fim s] [--recorte x0,y0,x1,y1]`: folha de contato sob medida. O recorte amplia uma região (frações do quadro), por exemplo uma TV ao fundo, para ver se dá para ler o que está nela.
- `configurar --deepgram CHAVE` (ou `--deepgram -` para digitar sem aparecer no histórico), `--workers N`, `--mostrar`.
- `diagnostico [--teste] [--estilo laranja]`: confere cada peça da instalação; com `--teste`, edita um vídeo de teste de 7 s de ponta a ponta, sem custo.

## cortes.json (o que entra em cada corte)

```json
[
 {"key": "r1-combinado-escrito", "title": "O combinado tem que estar escrito",
  "spans": [
   {"a": 742.3, "de": "Por que a sua equipe", "ate": "em lugar nenhum."},
   {"a": 815.0, "b": 846.0, "de": "Toda tarefa que se repete", "ate": "delegar de verdade.",
    "sem": ["prazo, padrão. [Tá bom?] Se faltar", "todo mundo vê [e, e] e revisa"]}
  ]}
]
```

- `key`: minúsculas, números e hífen. `a`: segundo aproximado na fonte onde o trecho começa; `de`/`ate`: primeiras e últimas palavras **exatas** (como na transcrição). `b` (opcional): segundo aproximado do fim, obrigatório quando o trecho passa de ~100 s.
- `sem`: o que sai de dentro do trecho (gaguejo, repetição, "entendeu?", nome ou número sensível). O que está entre `[colchetes]` sai; as palavras de fora são só contexto para achar o lugar.
- Abertura (Reels, TikTok e Shorts; a pasta `STORIES` fica fora): a primeira frase do corte fecha em até 3 s. O `cortar` mostra o tempo e avisa acima de 3 s; acima de 4 s a prévia e o `finalizar` param com `ERRO`. Os `spans` entram na ordem da lista, então a frase de abertura pode vir de um ponto mais adiante da fala. Se a frase fecha antes e a transcrição pôs vírgula, corrija a pontuação no `correcoes.json` (`[["topo", ["topo."]]]`).
- Desfoque da fonte: o `cortar` mede a nitidez da gravação nos trechos de cada corte (no rosto, 10 quadros por segundo, contra a mediana do próprio corte) e avisa `DESFOQUE na fonte` quando ela fica abaixo de 50% por 0,3 s ou mais, com o tempo no corte e na fonte. Corte em volta ou cubra esse tempo com um cartão (zoom não esconde desfoque). A primeira medida leva ~0,35x a duração dos trechos (4K, Mac M4); fica em `_trabalho/nitidez/` e o `cortar` seguinte só mede o que mudou.
- `ini` e `fim` (opcionais, por trecho): o segundo exato da fonte em que o trecho começa ou termina, para acertar uma emenda quando sobra um resto da palavra vizinha ou o corte come o começo da palavra. Ex.: `{"a": 815.0, "de": "Toda tarefa que se repete", "ate": "delegar de verdade.", "ini": 815.12}`. Só acertam a emenda: valem até 0,6 s de distância da palavra de `de` (ou de `ate`); mais longe, o `cortar` para com `ERRO` (para mudar o trecho, mude `de`/`ate`).
- `silencio`: pausas maiores que 0,8 s entre palavras são encurtadas para ~0,25 s por padrão; `"silencio": 0.6` aperta mais, `"silencio": false` desliga.
- `fonte`: id da fonte, só quando o projeto tem mais de um vídeo.
- `enquadramento` (opcional, por corte): `{"centrar": true, "folga": 1.3}` força o close centrado na cabeça e/ou mais aberto. O normal é não usar: a base confere e corrige sozinha (abaixo).
- Correções de palavra só deste projeto: `_trabalho/correcoes.json`, no formato `[["Binae", ["Gemini"]], ["um por 100", ["1%"]], ["estar pronto", ["está", "pronto"]]]` (as palavras como vieram na transcrição e, na lista, uma palavra corrigida por item). Vale a partir do próximo `cortar`.

## edicao.json (o estilo em cima de cada corte)

Tempos = **tempo do corte** (os que o `cortar`/`falas` mostram). Servem só para dizer perto de onde está a fala; o motor acha as palavras e calcula entrada e saída.

```json
[
 {"key": "r1-combinado-escrito", "nome": "01 - O combinado tem que estar escrito", "pasta": "REELS",
  "blocos": [
   {"t": 0.0,  "cima": "Por que a sua equipe", "grande": "Esquece", "tipo": "serifa"},
   {"t": 4.2,  "cima": "está só na sua", "grande": "Cabeça,", "tipo": "larga"}
  ],
  "cartoes": [
   {"t": 11.6, "palavras": ["RESPONSÁVEL,", "PRAZO,", "PADRÃO."]},
   {"t": 24.7, "digitado": ["Isso é o mínimo para", "delegar de verdade."]}
  ],
  "pausas": [{"apos": "ninguém cobra."}],
  "zooms": [[5.9, 8.0, 1.12]]}
]
```

- `blocos`: `serifa` = palavra grande em serifa amarela que acende (precisa de `cima`); `larga` = palavra larga branca letra a letra. Alternar os dois. `cima` + `grande` são **palavras exatas e seguidas da fala** (pra/para e pro/para valem como iguais); `grande` com 1–3 palavras.
- `cartoes`: `palavras` = fundo grafite com uma palavra amarela por vez; `digitado` = linha fina branca + linha amarela embaixo, digitadas. Também palavras exatas.
- `pausas`: pausa preta de 0,75 s em silêncio depois da frase forte (`{"apos": "frase"}`, com `"t"` se a frase se repete, ou um número no tempo do corte). No máximo uma por corte.
- `zooms`: `[início, fim, escala]` (1.10–1.15) em trechos sem bloco, para dar ritmo.
- O que não estiver em bloco nem cartão vira legenda corrida sozinho (1–2 palavras por vez). Nada de trilha: só voz e efeitos sonoros.

### Formato com título (vale nos dois estilos)

```json
 {"key": "r1-combinado-escrito", "nome": "01 - O combinado tem que estar escrito", "pasta": "REELS",
  "titulo": ["O combinado tem", "que estar escrito"],
  "convite": {"pergunta": "NA SUA EQUIPE ESTÁ ESCRITO?", "t": 31.5},
  "blocos": [...]}
```

- `titulo`: faixa fixa no topo, do primeiro ao último quadro. Até 6 palavras, em 1 ou 2 linhas (a segunda sai na cor do estilo); um texto só (`"titulo": "O combinado tem que estar escrito"`) é dividido em duas linhas parecidas. Não precisa ser palavra exata da fala e não entra na checagem palavra a palavra. Linha com mais de 20 letras sai com letra menor. Com título, o vídeo desce 250 px (fica uma tarja preta no topo, zona que a interface das redes já cobre; o verificador não a conta como barra), a legenda e os blocos descem junto e a legenda fica grossa.
- `legenda`: `"grossa"` (peso 800, 74 px) ou `"fina"`. Sem o campo: grossa quando há título; senão, a do estilo.
- `convite`: faixa na cor do estilo com uma pergunta e a linha "Comenta aqui embaixo" (`"linha"` troca o texto; `"linha": ""` tira). Entra em `t` (tempo do corte; sem `t`, nos últimos 5 s) e fica até o fim, no mínimo 2 s. Tem de entrar depois do último bloco ou cartão.
- No perfil: `"titulo_fixo": true` faz o `previa` e o `finalizar` avisarem quando um corte de `REELS` vem sem título; `"legenda": "grossa"` vale para todos os cortes da pessoa.
- `nome`: nome do arquivo final (sem `:` nem parênteses); `pasta`: `REELS` ou `STORIES`.

## Cartão atrás da cabeça (os dois estilos, só no macOS)

Um cartão escuro entre a pessoa e a parede: a cabeça passa na frente dele e o texto fica acima. **O normal é não usar.** Só entra quando a pessoa faz uma conta ou explica uma fórmula que não dá para acompanhar só ouvindo. Enquanto ele está na tela **não há legenda**: o cartão é o único texto. Por isso ele fica só no trecho da conta, e a legenda corrida volta quando ele sai. O texto não precisa ser a fala exata.

```json
"atras": [{"t": 9.3, "ate": 18.0, "passos": [
  {"t": 9.3,  "fracao": ["Receita", "Vendas"], "nota": "só as do mês"},
  {"t": 12.2, "fracao": ["R$ 420", "10"]},
  {"t": 15.0, "fracao": ["R$ 420", "10"], "resultado": "42"}]}]
```

- `t` e `ate`: quando o cartão entra e sai (mínimo 1,5 s; acima de 10 s sai um aviso). Um cartão por corte. Cada passo troca o conteúdo no seu `t`; o que se repete do passo anterior fica parado. Ponha o `t` do passo no momento em que a pessoa diz aquilo.
- Passo com `linhas` (1 ou 2) ou com `fracao` (em cima e embaixo; `""` deixa vazio). `nota` é a linha pequena embaixo da fração; `resultado` entra à direita, depois do sinal de igual. Pelo menos um passo tem de ter `fracao`: sem conta, use bloco ou só a legenda.
- O vídeo desce o corte inteiro para abrir espaço acima da cabeça, e o topo é completado com a própria parede. Se a cabeça estiver colada na borda, o comando para e pede a base mais aberta (`"enquadramento": {"folga": 1.3}`). Parede com desenho, quadro ou texto perto do topo aparece espelhada: confira na folha da prévia.
- Não combina com `titulo`, e nenhum bloco, cartão ou B-roll pode entrar enquanto ele está na tela. O `finalizar` confere quadro a quadro que nenhum outro texto aparece junto.
- O recorte da pessoa é feito no próprio Mac, pelo sistema, e fica no cache de quadros. Na primeira vez ele é compilado e precisa das ferramentas da Apple (`xcode-select --install`).

## Estilo laranja (mesmo fluxo, outro edicao.json)

O estilo vem de `iniciar --estilo laranja` ou do campo `"estilo": "laranja"` do perfil; fica guardado no projeto. O motor e a checagem são os mesmos. Muda o `edicao.json`:

```json
[
 {"key": "r1-socios", "nome": "01 - Pros sócios", "pasta": "REELS",
  "blocos": [
   {"t": 0.0,  "cima": "Fui mostrar", "grande": "Pros sócios", "baixo": "o produto"},
   {"t": 12.1, "cima": "Teve que", "grande": "Construir", "baixo": "tudo aqui", "check": true}
  ],
  "cartoes": [
   {"t": 7.8, "antes": ["precisa de", "pelo menos"], "grande": "1 milhão", "depois": "de reais"}
  ],
  "brolls": [
   {"t": 1.9, "ate": 3.0, "de": 92.0, "clarao": true},
   {"t": 11.3, "ate": 13.5, "de": 4.0, "arquivo": "fabrica.mp4"}
  ],
  "zooms": [[15.0, 17.2, 1.12]]}
]
```

- `blocos`: sempre a palavra larga, em laranja (`"branca": true` para branca). Três linhas: `cima` (fina, à esquerda), `grande`, `baixo` (fina, à direita). `"check": true` põe o check laranja no canto da palavra (use na conclusão ou no resultado, não em todo bloco). A serifa não existe no laranja.
- `cartoes`: fundo marrom. `antes` = rótulos brancos, um por vez; `grande` = a palavra laranja; `depois` = rótulo que fica embaixo dela. Também vale `palavras`. `digitado` não existe no laranja. A onda circular antes de cada cartão é automática.
- `brolls`: imagem cobrindo a fala, com a legenda por cima. `t` e `ate` no tempo do corte (0,6 a 4 s; a referência usa 1 a 3); `de` = segundo do vídeo de onde vem a imagem: da própria gravação (sem `arquivo`) ou de um vídeo da pasta de B-roll (`arquivo`, relativo à pasta). `"clarao": true` abre com o clarão de papel. Foto (`.jpg`, `.png`, `.webp`) vai em `arquivo`, sem `de`. Foto ou vídeo de qualquer proporção cobre a área inteira (o motor amplia e recorta; nada de barra ou caixa menor); `"cx"` e `"cy"` (0 a 1) escolhem a parte que fica (padrão 0,5 e 0,4). `"tela": "dividida"` põe quem fala em cima e a imagem na metade de baixo. O LUT do perfil vale também no B-roll.
- `pausas` não existem no laranja (a pausa preta é do amarelo).
- B-roll da própria gravação só onde não aparece o rosto falando: senão a boca não bate com a voz.

## Perfis (o que vale para os vídeos de uma pessoa)

Um perfil é um arquivo `NOME.json` na pasta `perfis` da pasta do usuário (`~/.editor-amarelo/perfis/`). Usa-se com `amarelo iniciar ... --perfil NOME`. Sem `--perfil`, vale o `padrao` (sem cor, entrega ao lado do vídeo). Todos os campos são opcionais:

```json
{
 "nome": "Maria Souza",
 "quando": "vídeos em que quem fala é a Maria",
 "entregas": "/Users/voce/Videos/Maria",
 "lut": {"file": "luts/minha-cor.cube", "opacidade": 0.8},
 "idioma": "pt-BR",
 "estilo": "amarelo",
 "regras": [
  "Só trecho em que ela ensina; nada de bastidor.",
  "Não citar nome de cliente."
 ],
 "correcoes": [
  ["Marya", ["Maria"]],
  ["1º passo", ["primeiro", "passo"]]
 ]
}
```

- `quando`: aparece no `amarelo onde`; é por ele que o agente escolhe o perfil.
- `estilo`: `amarelo` (padrão) ou `laranja`; o `iniciar --estilo` vale por cima.
- `entregas`: pasta onde os projetos dessa pessoa são criados (se não existir, o projeto fica ao lado do vídeo). No Windows, escreva as barras dobradas (`"C:\\Videos\\Maria"`) ou para a frente (`"C:/Videos/Maria"`).
- `lut`: arquivo `.cube` de cor aplicado ao vídeo; caminho relativo parte da pasta do usuário (ponha o arquivo em `~/.editor-amarelo/luts/`). `opacidade` de 0 a 1.
- `idioma`: idioma da fala para a transcrição (padrão `pt-BR`). O estilo foi feito e testado em português.
- `regras`: o `iniciar` mostra ao agente como regras do dono do vídeo (o que aceita e recusa em corte, título e tom).
- `correcoes`: palavras que a transcrição erra sempre, no formato `["como vem", ["como", "deve", "ficar"]]`.
- `titulo_fixo` e `legenda`: o formato com título e a legenda grossa como padrão da pessoa (veja "Formato com título").
- `destaque`: cor da identidade da pessoa (`"#ff8c1a"`). Pinta cartões, linha da tela dividida, moldura do título e faixa do convite; blocos e legendas ficam na cor do estilo.

Os perfis, os aprendizados (`aprendizados.md`) e a chave da transcrição ficam na pasta do usuário e continuam lá quando a ferramenta é atualizada.

## Enquadramento (checagem automática da base)

O close centraliza no rosto. Quando a pessoa fica de perfil ou de costas para a câmera, o detector marca só a frente do rosto e o close cortaria a nuca. Por isso, depois de renderizar a base, a ferramenta passa o detector de rostos na base pronta (4 amostras por segundo), estima a cabeça inteira e:

1. se a cabeça passa da borda em 2 amostras seguidas ou mais, renderiza de novo com o close centrado na cabeça (o tamanho do close não muda);
2. se ainda assim sobrar, renderiza mais uma vez com o close 20% mais aberto;
3. o que sobrar vira `AVISO: cabeça possivelmente cortada em X–Y s`, para conferir no olho.

Sem cabeça cortada, a base sai numa renderização só. O resultado fica em `base/<key>.json` e aparece no `estado`. A checagem é uma estimativa; a folha da base (um quadro a cada ~2,5 s) continua sendo conferida.

Sala com TV ao fundo: `base --rosto-h-min 0.18 --rosto-cx-max 0.68` ignora rostos pequenos e os da direita (rostos na TV puxam o enquadramento); `folha --recorte` mostra se o que está na tela dá para ler.

## Escuta das emendas (opcional)

A transcrição marca o começo e o fim de cada palavra com erro de até uns 0,2 s. Numa emenda isso deixa passar um resto da palavra vizinha ("…e", "mas", o fim de um "é"), que a conferência da legenda não vê, porque a legenda está certa. Com a escuta ligada, o `finalizar` transcreve o áudio do vídeo pronto neste computador (sem custo, nada é enviado) e compara com a legenda: palavra ouvida que a legenda não tem, em cima de uma emenda, no começo ou colada no fim do vídeo, vira `PROBLEMA: escuta: …` e o corte não sai `PRONTO`. Diferença no meio de um trecho contínuo é divergência entre transcritores e não entra. O que foi ouvido fica em `_trabalho/qa/<key>-escuta.txt`.

- Ligar: `"whisper"` no `config.json`, com a pasta de um modelo faster-whisper (ou o nome de um, ex. `"small"`, que é baixado no primeiro uso), e o pacote `faster-whisper` instalado no Python da ferramenta. Sem a chave, a escuta não roda e não diz nada. Medido num Mac M4 com o modelo `small`: 4 s para um corte de 24 s.
- Consertar: `ini` ou `fim` no trecho daquela emenda (`cortes.json`), andando de 0,05 em 0,05 s, e `cortar`, `base` e `finalizar` de novo. `amarelo palavras -p P INICIO FIM` mostra os tempos das palavras em volta.
- A palavra que o transcritor escreve para a sobra pode não ser a que foi dita (um resto de 0,1 s vira qualquer coisa), e ele às vezes ouve o que não existe. Se alguém ouviu o trecho e não há sobra, a palavra entra em `"escuta_aceita": ["mas"]` no corte, no `edicao.json`, e deixa de reprovar.
- `AVISO: escuta: não ouvi "…"` numa emenda: confira se o corte não comeu a palavra.
- Arquivo solto: `python3 verificar-final/escuta.py VIDEO --palavras palavras.json --modelo PASTA [--emendas 3.2,7.85]`.

## Rosto da abertura (opcional)

Um corte pode abrir com outra pessoa na tela: a pergunta de quem entrevista antes da resposta, ou o enquadramento preso no rosto de quem ouve. Com esta conferência ligada, o `finalizar` lê os rostos do vídeo pronto neste computador (sem custo, nada é enviado), acha o que mais aparece no corte e confere se é ele que está na tela nos primeiros 3 s: outro rosto por 1 s ou mais vira `PROBLEMA: abertura com outra pessoa: …` e o corte não sai `PRONTO`. Não usa foto nem nome de ninguém e não guarda nada sobre os rostos.

- Ligar: `"sface"` no `config.json`, com o caminho do modelo de reconhecimento `face_recognition_sface_2021dec.onnx` (38,7 MB, licença Apache 2.0), baixado do [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface). O detector de rostos é o que já vem com a ferramenta. Sem a chave, a conferência não roda e não diz nada. Medido num Mac M4: 26 cortes em 105 s (4 s por corte).
- Consertar: se quem abre é outra pessoa falando, comece o corte pela fala da pessoa principal (`cortes.json`); se a fala é da pessoa principal e o enquadramento escolheu o rosto errado, refaça a base com `amarelo base -p P <key> --refazer` e `--rosto-cx-min`, `--rosto-cx-max` ou `--rosto-h-min` (o filtro fica gravado no projeto e vale para as bases refeitas dali em diante; `--sem-filtro-rosto` tira).
- Abrir com outra pessoa de propósito (a pergunta que arma a resposta): `"abre_com_outra_pessoa": true` no corte, no `edicao.json`, e esse corte não é conferido.
- Limites: a conferência só compara rostos, não sabe quem está falando. A comparação é com quem mais aparece no corte, então o corte que mostra a pessoa errada do começo ao fim passa. Rosto pequeno (plateia), borrado (transição) ou de costas não entra na conta, e B-roll fica fora. Quando nenhum rosto domina o corte (duas pessoas se alternando, palestra com a pessoa de costas), sai só `AVISO: abertura: …`, para conferir na folha.
- Limiar medido em 26 cortes reais (3.660 quadros com rosto): contra o rosto que mais aparece, 96% dos quadros deram semelhança de 0,52 ou mais e 3,6% deram menos de 0,30; só 5 ficaram entre 0,30 e 0,45. O limite entre a mesma pessoa e outra é 0,363, o publicado para o modelo.
- Arquivo solto: `python3 verificar-final/rosto.py VIDEO --modelo face_recognition_sface_2021dec.onnx`.

## Regras que a ferramenta cobra

- Toda palavra falada aparece na tela na hora em que é dita. `finalizar` só diz PRONTO com **faltando 0, atrasadas 0, fora da área segura 0**.
- Abertura nítida com a frase-gancho na tela desde o quadro 0 (primeiro bloco em `t: 0`).
- Um destaque (bloco ou cartão) a cada 3–5 s; muito tempo só de legenda gera aviso.
- Saída 1080×1920, estéreo, perto de −14 LUFS (aceito de −16 a −12), com os dois lados iguais.
- Dois cortes não podem ter o mesmo nome de arquivo.

## Tempo, espaço e custo

- Referência medida num Mac com processador M4, vídeo 4K de 32 min: `iniciar` ~10 s; `base` ~1,3x a duração de cada corte (dois por vez); `previa` ~10 s por corte; `finalizar` de 2 a 2,7x a duração do corte. Em computador mais lento, proporcionalmente mais.
- O render abre vários Chromes em paralelo (metade dos núcleos, de 2 a 5). `amarelo configurar --workers N` muda.
- Quadros de um reel de 60 s ≈ 0,5 GB enquanto o corte é renderizado; o `finalizar` apaga os quadros de cada corte que passa na checagem. Bases, áudios e versões anteriores ficam para ajustes até a aprovação; depois, `limpar --tudo`.
- A única coisa paga é a transcrição (Deepgram, modelo nova-3): a tabela consultada em 02/12/2026 era de cerca de US$ 0,0043 por minuto de áudio (um vídeo de 40 min ≈ US$ 0,17). A ferramenta mostra a estimativa a cada transcrição e registra em `_trabalho/consumo-transcricao.md` (ou na pasta `consumo_dir` do `config.json`, quando houver). O preço é do Deepgram e pode mudar: confira em https://deepgram.com/pricing.
- O áudio do vídeo é enviado ao Deepgram para ser transcrito; o vídeo em si não sai do computador pela ferramenta.

## Peças da instalação

Pasta do usuário (`~/.editor-amarelo`): `config.json` (chave da transcrição e caminhos), `python/` (Python próprio com numpy e OpenCV), `ferramentas/` (ffmpeg, Node.js e o Chrome de render), `app/` (esta ferramenta: `amarelo.py`, `enquadramento/`, `motor/`, `_fontes/`, `sfx/`, `perfis/padrao.json`), `perfis/`, `luts/` e `aprendizados.md`. As instruções do agente ficam em `~/.claude/agents/editor-amarelo.md`.

Os efeitos sonoros (`app/sfx/*.wav`) são gerados por síntese pelo `gerar_sfx.py` que vem junto; para trocar um som, substitua o `.wav` e ajuste volume (`db`) e instante do ataque (`pico`, em segundos) no `sfx.json`.
