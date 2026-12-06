# Licenças

## O que vai neste pacote

| Peça | Onde | Licença |
|---|---|---|
| Editor Amarelo: ferramenta, enquadramento, motor do estilo, instalador e efeitos sonoros | `app/amarelo.py`, `app/enquadramento/`, `app/motor/render.mjs`, `app/motor/engine.html`, `app/sfx/`, `instalar.*` | do autor do pacote, que o distribui diretamente a quem ele escolhe |
| Efeitos sonoros | `app/sfx/*.wav` | gerados por síntese pelo `app/sfx/gerar_sfx.py` (ruído filtrado e senos); não usam gravação de terceiros |
| Detector de rostos YuNet (modelo) | `app/enquadramento/modelos/face_detection_yunet_2023mar.onnx` | MIT — `licencas/MIT-YuNet.txt` (OpenCV Zoo) |
| Fonte Montserrat | `app/_fontes/` | SIL Open Font License 1.1 — `licencas/OFL-Montserrat.txt` |
| Fonte Playfair Display | `app/_fontes/` | SIL Open Font License 1.1 — `licencas/OFL-PlayfairDisplay.txt` |
| Fonte Cormorant Garamond | `app/_fontes/` | SIL Open Font License 1.1 — `licencas/OFL-CormorantGaramond.txt` |
| puppeteer-core e dependências (85 pacotes JavaScript) | `app/motor/node_modules/` | Apache-2.0, MIT, ISC, BSD e 0BSD — lista em `licencas/node_modules.txt`; o texto de cada licença está na pasta de cada pacote |

## O que o instalador baixa (não vai no pacote)

Baixado na instalação, direto de quem distribui, para a pasta `.editor-amarelo` do usuário:

| Peça | Versão | De onde | Licença |
|---|---|---|---|
| Python (python-build-standalone) | 3.12.14 | github.com/astral-sh/python-build-standalone | PSF License (e as das bibliotecas embutidas) |
| numpy | 2.5.3 | pypi.org | BSD-3-Clause |
| opencv-python-headless | 5.0.0.93 | pypi.org | Apache-2.0 (inclui bibliotecas de terceiros com licenças próprias, entre elas FFmpeg sob LGPL) |
| certifi | 2026.11.20 | pypi.org | MPL-2.0 |
| FFmpeg (ffmpeg e ffprobe) | 8.1.2 | macOS: ffmpeg.martin-riedl.de · Windows: github.com/GyanD/codexffmpeg | GPL (compilações com x264) |
| Node.js | 24.14.1 | nodejs.org | MIT (e as das bibliotecas embutidas) |
| Chrome for Testing (chrome-headless-shell) | 158.0.8127.88 | storage.googleapis.com/chrome-for-testing-public | BSD e outras do projeto Chromium (arquivo `LICENSE.headless_shell` na pasta dele) |

## Serviço usado

A transcrição é feita pelo Deepgram (https://deepgram.com), com a conta e a chave de quem usa, sob os termos do próprio serviço.
