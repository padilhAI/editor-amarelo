# Editor Amarelo

Um agente para o Claude Code que recebe um vídeo de fala (uma aula, um podcast, uma palestra — de 1 minuto ou de 40) e entrega **reels 9:16 prontos no estilo amarelo**: acha os melhores trechos, tira gaguejo e silêncio, enquadra o rosto, põe as legendas e os destaques do estilo, os efeitos sonoros, e confere cada vídeo quadro a quadro antes de entregar. Depois você pede correções em português ("no 03 troca o destaque", "o 02 começa antes") e ele refaz só o que mudou.

## O que precisa

- **Claude Code** instalado e funcionando (https://claude.com/claude-code), com uma assinatura ou conta que você já usa.
- **macOS 14 ou mais novo** (em Mac com Apple Silicon também serve o 13) **ou Windows 10/11 de 64 bits**.
- Uns **2 GB livres** para instalar (ocupa perto de 1 GB) e internet na instalação (baixa de 300 a 400 MB).
- Uma **chave do Deepgram**, o serviço que transcreve a fala. A conta é sua e o uso é pago por minuto de áudio (centavos por vídeo; veja "Custo" abaixo). Cria-se em https://console.deepgram.com, menu *API Keys*.

## Instalar

Descompacte o `.zip` inteiro numa pasta qualquer (no Windows: botão direito, *Extrair tudo*). Depois, um dos dois jeitos:

**Pelo Claude Code (mais simples).** Abra o Claude Code dentro da pasta descompactada e escreva:

> instala o editor amarelo

Ele roda o instalador, mostra o que aconteceu e pede a chave do Deepgram.

**Na mão.**
- macOS: abra o Terminal, arraste o arquivo `instalar.command` para a janela depois de digitar `bash ` (com o espaço) e aperte Enter. Dois cliques no arquivo também funcionam, mas o macOS costuma bloquear arquivo baixado da internet; se bloquear, use o Terminal.
- Windows: dois cliques em `instalar.bat`. Se aparecer o aviso azul "O Windows protegeu o computador", clique em *Mais informações* e *Executar assim mesmo*.

A instalação leva de 3 a 10 minutos, quase tudo download. No fim ela edita sozinha um vídeo de teste de 7 segundos e só diz **PRONTO** se este computador conseguiu fazer um reel inteiro.

O que ela faz: cria a pasta `.editor-amarelo` dentro da sua pasta de usuário e põe tudo lá — um Python próprio, o ffmpeg, o Node.js, um Chrome sem janela usado para desenhar os vídeos, e a ferramenta. Não instala nada no sistema, não pede senha de administrador e não mexe em programas que você já tem. O agente vai para a pasta de agentes do Claude Code (`.claude/agents/editor-amarelo.md`). Cada download tem a assinatura conferida.

A chave do Deepgram pode ser guardada depois:

- macOS (Terminal): `~/.editor-amarelo/amarelo configurar --deepgram SUA_CHAVE`
- Windows (PowerShell, o terminal padrão do Windows 11): `& "$HOME\.editor-amarelo\amarelo.cmd" configurar --deepgram SUA_CHAVE`
- Windows (Prompt de Comando): `"%USERPROFILE%\.editor-amarelo\amarelo.cmd" configurar --deepgram SUA_CHAVE`

O fim da instalação mostra esse comando já com o caminho certo do seu computador. Ou simplesmente peça ao Claude: "guarda a minha chave do Deepgram no Editor Amarelo".

## Usar

Abra o Claude Code (se já estava aberto durante a instalação, feche e abra de novo) e peça:

> edita esse vídeo no estilo amarelo: /caminho/do/video.mp4

Pode dizer quantos cortes quer e o que não pode aparecer ("uns 5 cortes", "não cite o nome do cliente"). Para falar direto com o agente: `@agent-editor-amarelo`, ou abra uma sessão só dele com `claude --agent editor-amarelo`.

Ele trabalha sozinho e avisa quando termina. Num vídeo de 30 a 40 minutos costumam sair de 4 a 8 reels. Para ter uma ideia do tempo: no teste de referência (Mac com processador M4, vídeo de 32 minutos, 3 reels) o trabalho inteiro levou 17 minutos; computador mais antigo e mais cortes levam mais. A entrega fica numa pasta nova **ao lado do vídeo**:

- `REELS/` — os arquivos `.mp4` 1080×1920, prontos para postar;
- `LEIA-ME.md` — a tabela dos cortes, o que ficou de fora e por quê;
- `_trabalho/` — tudo o que ele usou (transcrição, cortes, edição), para as correções saírem rápido.

**Correções:** na mesma conversa ou numa nova, diga a pasta do projeto, o número do corte e o que mudar: "no 02, troca o destaque 'Resultado' por 'Processo'", "o 04 começa uma frase antes", "tira o 05", "sem a pausa preta no 01". A versão anterior de cada arquivo fica guardada em `_trabalho/anteriores/`.

**Quando aprovar tudo**, peça "pode limpar o projeto": ele apaga os arquivos intermediários (ficam os reels e os textos).

O vídeo original nunca é alterado nem apagado.

## O estilo amarelo, em uma frase

Vídeo vertical com close no rosto, legenda corrida branca, palavras-chave grandes em serifa amarela ou em letra larga branca, cartões de fundo grafite com a frase digitada, uma pausa preta depois da frase mais forte, zooms leves e efeitos sonoros. Sem trilha musical: a música você escolhe na hora de postar.

## Perfis (opcional)

Se você edita sempre para as mesmas pessoas, crie um perfil para cada uma: um arquivo de texto em `.editor-amarelo/perfis/` com a pasta de entrega, a cor (LUT), as palavras que a transcrição erra e as regras de conteúdo daquela pessoa. O modelo está em `.editor-amarelo/app/MANUAL.md`, seção "Perfis" — ou peça ao Claude: "cria um perfil do Editor Amarelo para a Maria: entregas em tal pasta, nunca citar clientes".

## Custo

- O Editor Amarelo não cobra nada e não tem servidor: roda no seu computador.
- **Deepgram** (transcrição): na tabela consultada em 02/12/2026, cerca de US$ 0,0043 por minuto de áudio — um vídeo de 40 minutos sai por uns US$ 0,17. O preço é do Deepgram e pode mudar: https://deepgram.com/pricing. A ferramenta mostra a estimativa a cada transcrição.
- **Claude Code**: o agente usa a sua assinatura ou os seus créditos, como qualquer conversa. Um vídeo longo é uma conversa longa.

## Privacidade

- O **áudio** do vídeo é enviado ao Deepgram para ser transcrito.
- O **texto** da transcrição e algumas **imagens** dos cortes (folhas de conferência) são lidos pelo Claude, como qualquer arquivo que você mostra a ele.
- O vídeo em si não é enviado a lugar nenhum pela ferramenta, e nada é publicado: os arquivos ficam na pasta do projeto.

## Atualizar, conferir, remover

- **Atualizar:** rode o instalador da versão nova. A chave, os perfis e os aprendizados ficam.
- **Conferir a instalação:** `amarelo diagnostico` (ou `amarelo diagnostico --teste` para editar o vídeo de teste de novo). "amarelo" é o comando da seção "Instalar".
- **Remover:** apague a pasta `.editor-amarelo` da sua pasta de usuário e o arquivo `.claude/agents/editor-amarelo.md`. Não sobra mais nada.

## Se der problema

- **A instalação parou no meio:** rode de novo; ela continua de onde parou. Rede de empresa pode bloquear os downloads (github.com e githubusercontent.com, nodejs.org, googleapis.com, pypi.org e pythonhosted.org, ffmpeg.martin-riedl.de).
- **No Windows, "o Python baixado não conseguiu rodar" ou um programa some depois de baixado:** antivírus, o *Controle Inteligente de Aplicativos* do Windows 11 ou regra da empresa podem bloquear programas baixados (o Python, o ffmpeg e o Chrome sem janela vêm dos distribuidores, mas não têm assinatura digital da Microsoft). Libere a pasta `.editor-amarelo` e rode o instalador de novo.
- **No Windows, vídeo em pasta com caminho muito comprido** (por exemplo dentro de várias pastas do OneDrive): copie o vídeo para uma pasta curta, como `C:\Videos`, antes de pedir a edição.
- **"Feche o vídeo no player":** no Windows, um reel aberto no player não pode ser substituído; feche e peça de novo.
- **"FALTA" em algum item do diagnóstico:** rode o instalador de novo. No Windows, se o item for "base 9:16" com erro de DLL: nas edições "N" do Windows falta o *Media Feature Pack*; se não for o caso, instale o *Microsoft Visual C++ Redistributable* (https://aka.ms/vs/17/release/vc_redist.x64.exe).
- **O Claude não encontra o agente:** feche e abra o Claude Code; confira se existe `.claude/agents/editor-amarelo.md` na sua pasta de usuário.
- **Deepgram respondeu 401 ou 402:** chave errada ou conta sem crédito.
- **O agente não roda por causa do modelo:** o agente usa o mesmo modelo da conversa. Quanto mais capaz o modelo, melhores as escolhas de corte; se quiser fixar um, edite a linha `model:` no começo de `.claude/agents/editor-amarelo.md` (por exemplo `model: opus`).
- Outro erro: copie a mensagem inteira e mande para quem te passou o Editor Amarelo.

## Limites

- Só o estilo amarelo, e pensado para vídeo de **fala em português** com o rosto de quem fala aparecendo.
- Não publica nem agenda nada, não escreve legenda de post nem faz capa.
- Vídeo sem fala, com áudio muito ruim ou com várias pessoas falando ao mesmo tempo não dá bom resultado.
- Versão 1.0.0. Testado em macOS com Apple Silicon. Em **Windows** e em **Mac com processador Intel**, a instalação e o uso ainda não foram testados em máquina real: se você é o primeiro, o teste do fim da instalação diz se funcionou; se falhar, copie o texto inteiro e mande para quem te passou o pacote.

Licenças dos componentes: `LICENCAS.md`.
