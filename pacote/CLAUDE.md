# Pacote do Editor Amarelo

Esta pasta é o pacote de instalação do **Editor Amarelo**: um agente do Claude Code que edita vídeos de fala em reels 9:16 no estilo amarelo. O `LEIA-ME.md` explica tudo para a pessoa; leia antes de responder perguntas sobre o pacote.

## Se a pessoa pedir para instalar ("instala", "instala o editor amarelo", "configura isso")

1. Diga em uma linha o que vai acontecer: a instalação cria a pasta `.editor-amarelo` na pasta de usuário dela, baixa de 300 a 400 MB (Python, ffmpeg, Node.js e um Chrome sem janela, todos de quem distribui, com assinatura conferida), não pede senha de administrador e leva de 3 a 10 minutos.
2. Rode o instalador desta pasta, em segundo plano ou com tempo limite de 10 minutos (600000 ms), sempre com `--sem-perguntas`:
   - macOS: `bash instalar.command --sem-perguntas`
   - Windows pelo PowerShell: `cmd /c "instalar.bat --sem-perguntas"`
   - Windows pelo Bash (Git Bash): `cmd //c "instalar.bat --sem-perguntas"`
3. O fim da saída diz `PRONTO` quando deu certo; antes disso ele edita um vídeo de teste de 7 s. Se aparecer `ERRO` ou `FALTA`, mostre a mensagem inteira à pessoa e siga o que a mensagem pede (quase sempre: rodar de novo, que ele continua de onde parou). Não tente instalar as peças por outro caminho nem editar os arquivos do pacote.
4. Se a saída disser que falta a chave do Deepgram: explique que é o serviço que transcreve a fala, pago por uso na conta dela (centavos por vídeo), e que a chave se cria em https://console.deepgram.com, menu API Keys. Quando ela passar a chave, guarde com o comando abaixo e não repita a chave em nenhum texto. O caminho exato do comando é o que o instalador imprimiu no fim ("O comando da ferramenta"); o normal é:
   - macOS: `"$HOME/.editor-amarelo/amarelo" configurar --deepgram CHAVE`
   - Windows pelo PowerShell: `& "$HOME\.editor-amarelo\amarelo.cmd" configurar --deepgram CHAVE`
   - Windows pelo Bash (Git Bash): o arquivo `amarelo` (sem extensão) da mesma pasta, com barras normais, por exemplo `"C:/Users/NOME/.editor-amarelo/amarelo" configurar --deepgram CHAVE`
5. Avise que o agente `editor-amarelo` só aparece em conversas abertas depois da instalação: ela deve fechar e abrir o Claude Code e pedir "edita esse vídeo no estilo amarelo: <caminho do vídeo>".

## Outras coisas que ela pode pedir aqui

- **Conferir a instalação:** `amarelo diagnostico` (com `--teste`, edita o vídeo de teste de novo). "amarelo" é o comando do item 4.
- **Criar um perfil** para uma pessoa (pasta de entrega, cor, correções de palavras, regras de conteúdo): o formato está na seção "Perfis" de `app/MANUAL.md`; o arquivo vai em `.editor-amarelo/perfis/NOME.json` na pasta de usuário.
- **Remover:** apagar a pasta `.editor-amarelo` da pasta de usuário e o arquivo `.claude/agents/editor-amarelo.md`. Peça confirmação antes de apagar.

Para editar vídeos, o trabalho é do agente `editor-amarelo`, não desta pasta: depois de instalado, ele funciona em qualquer pasta.
