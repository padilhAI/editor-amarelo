#!/bin/bash
# Editor Amarelo — instalador para macOS.
# Baixa um Python próprio para ~/.editor-amarelo/python (não mexe no Python do sistema, não pede senha) e chama o
# instalar.py, que faz o resto. Pode rodar de novo quantas vezes quiser: ele continua de onde parou.
#
# Dois cliques neste arquivo, ou no Terminal:  bash instalar.command
# Opções (repassadas ao instalar.py):  --deepgram CHAVE   --sem-teste   --sem-perguntas

AQUI="$(cd "$(dirname "$0")" && pwd)"
CASA="${EDITOR_AMARELO_CASA:-$HOME/.editor-amarelo}"
PY="$CASA/python/bin/python3"
VERSAO="3.12.14"
BASE="https://github.com/astral-sh/python-build-standalone/releases/download/20260901"

if [ "$(uname -s)" != "Darwin" ]; then
  echo "ERRO: este arquivo é para macOS. No Windows, use o instalar.bat."
  exit 1
fi
# Apple Silicon mesmo quando o Terminal está rodando traduzido (Rosetta)
if [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" = "1" ]; then
  ARQ="cpython-3.12.14%2B20260901-aarch64-apple-darwin-install_only.tar.gz"
  SHA="3ee3ee547cedfeb7c2b16b2b7156039f7b470bb8f857e226fd3d2eb11db83c76"
else
  ARQ="cpython-3.12.14%2B20260901-x86_64-apple-darwin-install_only.tar.gz"
  SHA="2e31b23f3f1319f707d0e620b48847a0046577541d357276821f9f1b5492e0ba"
fi

if [ ! -f "$AQUI/instalar.py" ] || [ ! -f "$AQUI/app/amarelo.py" ]; then
  echo "ERRO: o pacote não está inteiro nesta pasta ($AQUI). Descompacte o .zip todo e rode de novo."
  exit 1
fi

mkdir -p "$CASA/baixados" || { echo "ERRO: não consegui criar a pasta $CASA"; exit 1; }

if ! "$PY" -E -s -c "import sys; sys.exit(0 if sys.version_info[:3] == tuple(map(int, '$VERSAO'.split('.'))) else 1)" 2>/dev/null; then
  echo "Baixando o Python $VERSAO do Editor Amarelo (25 MB)…"
  TGZ="$CASA/baixados/python.tar.gz"
  if ! curl --fail --location --retry 3 --retry-delay 2 --connect-timeout 30 --progress-bar --output "$TGZ" "$BASE/$ARQ"; then
    echo "ERRO: não consegui baixar o Python. Confira a internet e rode de novo."
    exit 1
  fi
  if [ "$(shasum -a 256 "$TGZ" | cut -d' ' -f1)" != "$SHA" ]; then
    echo "ERRO: o Python baixado não tem a assinatura esperada (download incompleto ou alterado). Rode de novo."
    rm -f "$TGZ"
    exit 1
  fi
  if [ -d "$CASA/python" ]; then
    rm -rf "$CASA/python.anterior"
    mv "$CASA/python" "$CASA/python.anterior"
  fi
  if ! tar -xzf "$TGZ" -C "$CASA"; then
    echo "ERRO: não consegui descompactar o Python em $CASA."
    exit 1
  fi
  rm -rf "$CASA/python.anterior"
  if ! "$PY" -E -s -c "import ssl, sqlite3" 2>/dev/null; then
    echo "ERRO: o Python baixado não roda neste Mac ($PY)."
    exit 1
  fi
fi

exec "$PY" -E -s "$AQUI/instalar.py" "$@"
