# Editor Amarelo — notas desta máquina (cópia de desenvolvimento)

Ferramenta do agente `editor-amarelo` (criada em 02/12/2026): recebe um vídeo de fala (curto ou de 40 min+), acha os cortes e entrega reels 9:16 no **estilo amarelo**, com checagem quadro a quadro. Desde 02/12/2026 esta pasta é também a **fonte do pacote** que vai para outras pessoas (Mac e Windows).

- **Manual da ferramenta** (fluxo, `cortes.json`, `edicao.json`, perfis, regras): `MANUAL.md` — é o mesmo que vai no pacote.
- **Controle de versão (desde 05/12/2026):** git, com remoto **público** em https://github.com/padilhAI/editor-amarelo (aberto em 06/12/2026; dados de clientes ficam só no `local.json`, nos perfis e no `avaliacao/casos.json`, todos fora do git). Antes de mudar algo, faça um commit; para voltar, use `git log` e `git restore`. Não crie mais cópias `.bak` (o `.gitignore` já as ignora). O histórico de 02 a 04/12 foi reconstruído a partir das antigas cópias `.bak`.
- **Pedidos prontos** (com a prova embutida) e o comando para deixar rodando de madrugada (`noite.sh`): `PEDIDOS-RAPIDOS.md`.
- **Como chamar:** numa sessão do Claude Code, "edita esse vídeo no estilo amarelo: <caminho>", `@agent-editor-amarelo <pedido>`, ou `claude --agent editor-amarelo`.

## Como está instalado aqui

- O agente chama `~/.editor-amarelo/amarelo`, que nesta máquina é um atalho para `amarelo.py` **desta pasta** (criado pelo `./instalar.sh`). Não há cópia da ferramenta em `~/.editor-amarelo`.
- O `local.json` desta máquina aponta para `motor/` e para sete efeitos originais em `sons-locais/`, com os volumes e pontos de ataque do motor de produção. O enquadramento usa o Pad Cut AI local. O pacote distribuído usa os sons sintetizados de `sfx/`.
- Agente: `agente/editor-amarelo.md` (texto genérico, `model: inherit`). O `./instalar.sh` copia para `~/.claude/agents/` e `~/.claude-conta2/agents/` trocando para `model: opus` (o validado aqui). Rodar de novo sempre que o texto mudar; sessões abertas antes só enxergam a mudança depois de reabertas.
- `~/.editor-amarelo/aprendizados.md`: preferências gerais que saíram de correções; o agente lê antes de cada trabalho.
- Perfis: `perfis/padrao.json` (vai no pacote) e os perfis de clientes (só nesta máquina, fora do git: LUT em `luts/`, pasta de entrega, correções de nomes e regras de conteúdo). `amarelo onde` lista.

## O pacote para outras pessoas

```
python3 pacote/empacotar.py --saida <pasta>     # gera editor-amarelo-<versão>.zip (≈8 MB)
```

- Entra só o que está na lista do `empacotar.py`: `amarelo.py`, `MANUAL.md`, `enquadramento/` (a parte de enquadramento do Pad Cut AI, separada em 02/12/2026; saída idêntica quadro a quadro à do Pad Cut no corte de teste), `motor/` (cópia do motor do SSD com `node_modules`), `_fontes/`, `sfx/` (sons gerados por síntese pelo `sfx/gerar_sfx.py`, sem gravação de terceiros), `perfis/padrao.json`, o agente e `pacote/` (instalador, LEIA-ME de quem recebe, licenças).
- Nunca entra: `local.json`, perfis de clientes, `luts/`, cópias `.bak`. O empacotador varre tudo atrás de caminhos, nomes e chaves desta máquina e não gera o zip se achar. Os nomes de clientes que ele procura ficam no `local.json` (`termos_privados` e `termos_proprios`), fora do git.
- Quem recebe roda `instalar.command` (Mac) ou `instalar.bat` (Windows): tudo vai para `~/.editor-amarelo` (Python 3.12.14 próprio, numpy, OpenCV, ffmpeg 8.1.2, Node 24.14.1, chrome-headless-shell 158.0.8127.88, com sha256 conferido) e o agente para `~/.claude/agents/`. No fim, `amarelo diagnostico --teste` edita um vídeo de 7 s de ponta a ponta.
- Versões e assinaturas dos componentes: tabela no começo de `pacote/instalar.py`. FFmpeg 9.x fica de fora de propósito (falha intermitente com RNNoise+AAC registrada no Pad Cut).
- O motor executado neste Mac é `motor/render.mjs`. O motor de outro projeto, no SSD de trabalho, tem manutenção independente.
- `VERSAO` em `amarelo.py` e em `pacote/instalar.py` têm de ser iguais.
- Testado: instalação do zero em macOS arm64 (pasta de usuário vazia, sem as ferramentas desta máquina no PATH). **Não testado em máquina real:** Windows e Mac Intel.

## Velocidade (medido em 02/12/2026, M4, vídeo 4K de 32 min)

- `iniciar`: 7 s para tirar o áudio; a transcrição leva mais alguns segundos (Deepgram nova-3, ~US$ 0,0043/min; 30 s de áudio = 3 s).
- `base`: ~1,2–1,3x a duração do corte, dois cortes por vez, + ~0,4 s por segundo de vídeo para extrair os quadros. Se a checagem de enquadramento refizer o corte, dobra.
- `previa`: ~10 s por corte.
- `finalizar`: 2 a 2,7x a duração do corte (27 s em 57–69 s; 35 s em 77 s; 52 s em 105–139 s), com a checagem quadro a quadro incluída. O gargalo é processador (Chrome desenhando + x264): renderizar pela placa de vídeo (`--use-angle=metal`) foi testado e não mudou nada.
- Cada Chrome demora ~5 s para abrir por causa das 1.121 fontes instaladas em `~/Library/Fonts`, e eles abrem em fila; por isso o padrão é 5 Chromes e não 10.
- Trabalho inteiro feito pelo agente no primeiro teste (32 min de vídeo → 3 reels, sem ninguém acompanhar): ~17 min.

## Espaço

Quadros de um reel de 60 s ≈ 0,5 GB; `finalizar` apaga os quadros de cada corte que passa na checagem. Bases, áudios e versões anteriores ficam para ajustes até a aprovação; depois, `limpar --tudo`.

## Vídeo HDR de iPhone (03/12/2026)

- Vídeo de iPhone vem em HDR (Dolby Vision 8.4 / HLG, BT.2020, 10 bits). Lido como SDR, a cor sai lavada e amarelada (aconteceu nuns Stories de notícia gravados no iPhone).
- `amarelo.py`: o `iniciar` (e o `base`, para projetos antigos) detecta HDR (`color_transfer` HLG/PQ) e gera `_trabalho/fonte-sdr-<id>.mp4` com tone mapping `zscale`+`hable`, npl 160 (`TONEMAP_SDR`; medido contra a exportação SDR do próprio macOS pelo `avconvert`, diferença média de ~5 níveis). A base sai dessa cópia; o registro da base ganhou `cor`, então base antiga é refeita sozinha. Leva ~105 s para 2,7 min de vídeo 1080×1920 num M4. Precisa de ffmpeg com zimg (`zscale`); sem ele, só avisa.
- `motor/render.mjs` (desta pasta): quadros da base extraídos com BT.709→BT.601 explícito; vídeo final convertido de JPEG (BT.601, faixa cheia) para **BT.709 faixa normal** e marcado (`h264_metadata` na junção com o áudio). Antes saía `yuvj420p`/`bt470bg`, sem marcação.
- Motor do SSD (`.../05-estilos/motor`, usado antes da migração ao Mac): recebeu as mesmas mudanças de cor do `render.mjs` em 04/12/2026 (cópia anterior em `render.mjs.bak-20261204-antes-da-cor`); `diagnostico --teste` aprovado com ele. Backups daqui: `amarelo.py.bak-20261203-antes-do-hdr`, `motor/render.mjs.bak-20261203`.
- O app Pad Cut AI passou a tratar HDR em 03/12/2026 (mesma conversão, `padcutai/media.py`, `tone_filter`). O Editor Amarelo continua entregando a cópia SDR a ele, então nada muda aqui.
