#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Instalador do Editor Amarelo (macOS e Windows). Só usa a biblioteca padrão do Python.

Quem roda este arquivo é o Python que o instalar.command (macOS) ou o instalar.bat (Windows) baixou para a pasta do
usuário. Não rode com outro Python: comece sempre por um daqueles dois.

O que ele faz, tudo dentro de ~/.editor-amarelo (nada é instalado no sistema e nada pede senha de administrador):
  1. instala numpy, OpenCV e certifi nesse Python;
  2. baixa ffmpeg, ffprobe, Node.js e o Chrome de render dos distribuidores oficiais e confere a assinatura de cada um;
  3. copia a ferramenta (pasta app/), grava config.json e o comando "amarelo";
  4. copia as instruções do agente para a pasta de agentes do Claude Code;
  5. edita um vídeo de teste de 7 s de ponta a ponta para provar que tudo funciona neste computador.

Rodar de novo atualiza a ferramenta e conserta o que faltar; a chave da transcrição, os perfis e os aprendizados ficam.

  instalar.py [--deepgram CHAVE] [--sem-teste] [--sem-perguntas] [--modelo NOME] [--claude PASTA ...] [--cache PASTA]
"""
import argparse
import datetime
import hashlib
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path

VERSAO = '1.0.0'
AQUI = Path(__file__).resolve().parent
CASA = Path(os.environ.get('EDITOR_AMARELO_CASA') or (Path.home() / '.editor-amarelo'))
WINDOWS = os.name == 'nt'
PY_VERSAO = (3, 12, 14)
ESPACO_MINIMO_GB = 2.0

# Pacotes Python, com a assinatura (sha256) de cada arquivo que o pip pode escolher em macOS e Windows.
# Conferidas em pypi.org em 02/12/2026.
REQUISITOS = r"""
numpy==2.5.3 \
    --hash=sha256:cb189f09db39283b26bfd061ec16189e14f71c6755207f72a0f7540867afe5b9 \
    --hash=sha256:f59a878c33d6b88122d80d239bb3b845d58708750b0cb06a09aebb9b18ec696c \
    --hash=sha256:a72f874bc9e10e4b8f80426fb49716d5141f64442a0c8418065093ec8017fbb0 \
    --hash=sha256:fc36dc566135b5eceec4cf89758fcb719266a019ef07dae1754ae7c9f617ef3e \
    --hash=sha256:0a59a421a32580a009e8a1751345bf829631b990dc1794b80514ab722b435def
opencv-python-headless==5.0.0.93 \
    --hash=sha256:030ca5e0837a2963ab36ef896baa9767eb8d2b83353fb28af5a521e40dd8756f \
    --hash=sha256:1e55af3abfb462eeeabe5c775f12bdb36216d8a93a3583d69e6bd6e1d6ba7d00 \
    --hash=sha256:829717b6a95554f273e49e357cee3b3a2a26b6f4842fbc1bed2b45bdd8f87e0e
certifi==2026.11.20 \
    --hash=sha256:7422df25243767b9877031a2248cb14d09ddac9beee846f4cef3d5c9191d488f
"""

# Ferramentas baixadas na instalação: versões fixas, direto de quem distribui, com tamanho e sha256 do arquivo
# (conferidos em 02/12/2026; os do Node e do Python batem com as listas oficiais SHASUMS256.txt e SHA256SUMS).
# "tirar": o que sai do arquivo e para onde vai dentro de ferramentas/<nome>/ ('*' = uma pasta qualquer; None = tudo).
_FF_MAC = 'https://ffmpeg.martin-riedl.de/download/macos/'
_NODE = 'https://nodejs.org/dist/v24.14.1/node-v24.14.1-'
_CHROME = 'https://storage.googleapis.com/chrome-for-testing-public/158.0.8127.88/'
COMPONENTES = {
    'mac-arm64': [
        {'nome': 'ffmpeg', 'versao': '8.1.2', 'url': _FF_MAC + 'arm64/1783011502_8.1.2/ffmpeg.zip', 'bytes': 28196358,
         'sha256': 'ef1aa60006c7b77ce170c1608c08d8e4ba1c30c5746f2ac986ded932d0ac2c3c', 'tirar': {'ffmpeg': 'ffmpeg'}},
        {'nome': 'ffprobe', 'pasta': 'ffmpeg', 'versao': '8.1.2', 'url': _FF_MAC + 'arm64/1783011502_8.1.2/ffprobe.zip', 'bytes': 28118222,
         'sha256': 'c39787f4af7a3932502d2d48db6f6feaaa836b48a73ef78c32cc3285df61dfaf', 'tirar': {'ffprobe': 'ffprobe'}},
        {'nome': 'node', 'versao': '24.14.1', 'url': _NODE + 'darwin-arm64.tar.gz', 'bytes': 51193489,
         'sha256': '25495ff85bd89e2d8a24d88566d7e2f827c6b0d3d872b2cebf75371f93fcb1fe', 'tirar': {'*/bin/node': 'node', '*/LICENSE': 'LICENSE'}},
        {'nome': 'chrome', 'versao': '158.0.8127.88', 'url': _CHROME + 'mac-arm64/chrome-headless-shell-mac-arm64.zip', 'bytes': 105060087,
         'sha256': '69320f6869c4defbbdac8b8fa83aef65dc63975e83bbd06899b75dbea5c464b3', 'tirar': None},
    ],
    'mac-x64': [
        {'nome': 'ffmpeg', 'versao': '8.1.2', 'url': _FF_MAC + 'amd64/1783018342_8.1.2/ffmpeg.zip', 'bytes': 33586778,
         'sha256': 'a52ef43883f44c219766d4b3bdde4e635b35465d0b704c01c3a0566b59775df9', 'tirar': {'ffmpeg': 'ffmpeg'}},
        {'nome': 'ffprobe', 'pasta': 'ffmpeg', 'versao': '8.1.2', 'url': _FF_MAC + 'amd64/1783018342_8.1.2/ffprobe.zip', 'bytes': 33477267,
         'sha256': '5408ca588c8c72b0dde3afe676d0a7acf25ef97e55ae6eba5c7bede1cda42695', 'tirar': {'ffprobe': 'ffprobe'}},
        {'nome': 'node', 'versao': '24.14.1', 'url': _NODE + 'darwin-x64.tar.gz', 'bytes': 52370789,
         'sha256': '2526230ad7d922be82d4fdb1e7ee1e84303e133e3b4b0ec4c2897ab31de0253d', 'tirar': {'*/bin/node': 'node', '*/LICENSE': 'LICENSE'}},
        {'nome': 'chrome', 'versao': '158.0.8127.88', 'url': _CHROME + 'mac-x64/chrome-headless-shell-mac-x64.zip', 'bytes': 112314759,
         'sha256': 'dc1ac31965cb2ec7794aed8c66127aceea304ae15353cd56fc4b8bde44091548', 'tirar': None},
    ],
    'win-x64': [
        {'nome': 'ffmpeg', 'versao': '8.1.2', 'bytes': 109728040,
         'url': 'https://github.com/GyanD/codexffmpeg/releases/download/8.1.2/ffmpeg-8.1.2-essentials_build.zip',
         'sha256': 'db580001caa24ac104c8cb856cd113a87b0a443f7bdf47d8c12b1d740584a2ec',
         'tirar': {'*/bin/ffmpeg.exe': 'ffmpeg.exe', '*/bin/ffprobe.exe': 'ffprobe.exe', '*/LICENSE': 'LICENSE'}},
        {'nome': 'node', 'versao': '24.14.1', 'url': _NODE + 'win-x64.zip', 'bytes': 36358527,
         'sha256': '6e50ce5498c0cebc20fd39ab3ff5df836ed2f8a31aa093cecad8497cff126d70', 'tirar': {'*/node.exe': 'node.exe', '*/LICENSE': 'LICENSE'}},
        {'nome': 'chrome', 'versao': '158.0.8127.88', 'url': _CHROME + 'win64/chrome-headless-shell-win64.zip', 'bytes': 127879225,
         'sha256': 'e935ea2d4633495b5e9ab7bc66bcd982806329c0ee9ecbafc1ac9596a3b34cdb', 'tirar': None},
    ],
}
# Onde cada programa fica dentro da pasta do usuário (vai para o config.json, relativo a ela).
PROGRAMAS = {
    'mac-arm64': {'ffmpeg': 'ferramentas/ffmpeg/ffmpeg', 'ffprobe': 'ferramentas/ffmpeg/ffprobe', 'node': 'ferramentas/node/node',
                  'chrome': 'ferramentas/chrome/chrome-headless-shell-mac-arm64/chrome-headless-shell'},
    'mac-x64': {'ffmpeg': 'ferramentas/ffmpeg/ffmpeg', 'ffprobe': 'ferramentas/ffmpeg/ffprobe', 'node': 'ferramentas/node/node',
                'chrome': 'ferramentas/chrome/chrome-headless-shell-mac-x64/chrome-headless-shell'},
    'win-x64': {'ffmpeg': 'ferramentas/ffmpeg/ffmpeg.exe', 'ffprobe': 'ferramentas/ffmpeg/ffprobe.exe', 'node': 'ferramentas/node/node.exe',
                'chrome': 'ferramentas/chrome/chrome-headless-shell-win64/chrome-headless-shell.exe'},
}

LANCADOR_SH = '''#!/bin/sh
# Editor Amarelo: chama a ferramenta com o Python instalado junto (macOS, e Git Bash no Windows).
D="$(cd "$(dirname "$0")" && pwd)"
if [ -f "$D/python/python.exe" ]; then PY="$D/python/python.exe"; else PY="$D/python/bin/python3"; fi
EDITOR_AMARELO_CASA="$D" exec "$PY" -E -s "$D/app/amarelo.py" "$@"
'''
LANCADOR_CMD = '''@echo off
rem Editor Amarelo: chama a ferramenta com o Python instalado junto (Windows).
chcp 65001 >nul 2>&1
set "EDITOR_AMARELO_CASA=%~dp0."
"%~dp0python\\python.exe" -E -s "%~dp0app\\amarelo.py" %*
'''
APRENDIZADOS = '''# Aprendizados do Editor Amarelo

Preferências gerais que o dono do trabalho passou ao corrigir cortes. O agente lê este arquivo antes de cada trabalho e trata cada linha como regra. Só entra aqui o que vale para os próximos vídeos; correção pontual de um corte não vira regra.

Formato: `- AAAA-MM-DD — regra. Motivo: por quê. (de onde veio: projeto/corte)`

## Regras

(nenhuma ainda — as regras de partida já estão nas instruções do agente)
'''


def diga(msg=''):
    print(msg, flush=True)


def die(msg):
    diga('\nERRO: ' + msg)
    sys.exit(1)


def plataforma():
    maquina = platform.machine().lower()
    if WINDOWS:
        if sys.maxsize < 2 ** 32:
            die('o Editor Amarelo precisa de Windows de 64 bits.')
        return 'win-x64'   # em Windows ARM o Python x64 baixado roda pela emulação
    if sys.platform != 'darwin':
        die('este instalador é para macOS e Windows. Sistema encontrado: %s.' % platform.system())
    arm = maquina == 'arm64'
    versao = tuple(int(x) for x in (platform.mac_ver()[0] or '0').split('.')[:2] if x.isdigit()) or (0,)
    minimo = 13 if arm else 14
    if versao[0] < minimo:
        die('o Editor Amarelo precisa do macOS %d ou mais novo neste Mac (%s); aqui é o %s.'
            % (minimo, 'Apple Silicon' if arm else 'Intel', platform.mac_ver()[0] or '?'))
    return 'mac-arm64' if arm else 'mac-x64'


def python_da_casa():
    return CASA / 'python' / ('python.exe' if WINDOWS else 'bin/python3')


def sha256(arq):
    h = hashlib.sha256()
    with open(arq, 'rb') as f:
        for bloco in iter(lambda: f.read(1 << 20), b''):
            h.update(bloco)
    return h.hexdigest()


def apagar(pasta, tentativas=30):
    """Apaga uma pasta inteira; no Windows insiste um pouco (antivírus e indexador seguram arquivo aberto)."""
    pasta = Path(pasta)

    def solta(funcao, caminho, _erro):   # arquivo só de leitura: libera e tenta de novo
        os.chmod(caminho, stat.S_IWRITE | stat.S_IREAD)
        funcao(caminho)

    for n in range(tentativas):
        if not pasta.exists():
            return
        try:
            shutil.rmtree(str(pasta), onerror=solta)
            return
        except OSError:
            if n == tentativas - 1:
                raise
            time.sleep(0.3)


def trocar(de, para, tentativas=30):
    for n in range(tentativas):
        try:
            os.replace(str(de), str(para))
            return
        except OSError:
            if n == tentativas - 1:
                raise
            time.sleep(0.3)


# ---------------------------------------------------------------- downloads
def _curl(url, destino):
    curl = shutil.which('curl.exe' if WINDOWS else 'curl')
    if not curl:
        return False
    cmd = [curl, '--fail', '--location', '--retry', '3', '--retry-delay', '2', '--connect-timeout', '30',
           '--output', str(destino), url]
    cmd[1:1] = ['--progress-bar'] if sys.stdout.isatty() else ['--silent', '--show-error']
    try:
        return subprocess.run(cmd).returncode == 0
    except OSError:
        return False


def _urllib(url, destino):
    import ssl
    import urllib.request
    try:
        try:
            import certifi
            ctx = ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            ctx = ssl.create_default_context()
        req = urllib.request.Request(url, headers={'User-Agent': 'editor-amarelo-instalador'})
        with urllib.request.urlopen(req, timeout=120, context=ctx) as r, open(destino, 'wb') as f:
            shutil.copyfileobj(r, f, 1 << 20)
        return True
    except Exception as e:   # noqa: BLE001 - qualquer falha de rede vira "não baixou"
        diga('   (segunda tentativa de download falhou: %s)' % e)
        return False


def baixar(comp, pasta, cache):
    """Devolve o caminho do arquivo do componente, baixado e com a assinatura conferida."""
    nome = '%s-%s' % (comp['nome'], comp['url'].rsplit('/', 1)[-1])
    for d in ([cache] if cache else []) + [pasta]:
        arq = Path(d) / nome
        if arq.is_file() and arq.stat().st_size == comp['bytes'] and sha256(arq) == comp['sha256']:
            return arq
    pasta.mkdir(parents=True, exist_ok=True)
    arq, parcial = pasta / nome, pasta / (nome + '.parcial')
    diga('   baixando %s %s (%.0f MB)…' % (comp['nome'], comp['versao'], comp['bytes'] / 1e6))
    for metodo in (_curl, _urllib):
        if parcial.exists():
            parcial.unlink()
        if not metodo(comp['url'], parcial):
            continue
        assinatura = sha256(parcial)
        if assinatura == comp['sha256']:
            trocar(parcial, arq)
            return arq
        diga('   assinatura diferente da esperada (veio %s); tentando de outro jeito…' % assinatura[:16])
    die('não consegui baixar %s de %s com a assinatura certa.\n'
        'Confira a internet (rede de empresa pode bloquear) e rode o instalador de novo: ele continua de onde parou.'
        % (comp['nome'], comp['url']))


def _destino(nome, regras):
    """Para onde vai o item "nome" do arquivo compactado (caminho relativo), ou None se não entra."""
    partes = nome.replace('\\', '/').split('/')
    if nome.startswith('/') or '..' in partes or (partes and ':' in partes[0]):
        return None
    if regras is None:
        return '/'.join(partes)
    for padrao, saida in regras.items():
        p = padrao.split('/')
        if len(p) == len(partes) and all(a == '*' or a == b for a, b in zip(p, partes)):
            return saida
    return None


def extrair(arq, destino, regras):
    """Tira do .zip ou .tar.gz o que as regras pedem, mantendo no macOS a permissão de executar."""
    destino.mkdir(parents=True, exist_ok=True)
    saiu = set()
    if str(arq).endswith('.zip'):
        with zipfile.ZipFile(arq) as z:
            for item in z.infolist():
                rel = _destino(item.filename, regras)
                if not rel or item.is_dir():
                    continue
                alvo = destino / rel
                alvo.parent.mkdir(parents=True, exist_ok=True)
                modo = item.external_attr >> 16
                if stat.S_ISLNK(modo) and not WINDOWS:
                    if alvo.is_symlink() or alvo.exists():
                        alvo.unlink()
                    os.symlink(z.read(item).decode('utf-8'), str(alvo))
                else:
                    with z.open(item) as fonte, open(alvo, 'wb') as saida:
                        shutil.copyfileobj(fonte, saida, 1 << 20)
                    if not WINDOWS:   # zip feito no Windows não traz permissão: programa sem extensão é executável
                        executavel = bool(modo & 0o111) or (not modo and '.' not in Path(rel).name)
                        os.chmod(str(alvo), 0o755 if executavel else 0o644)
                saiu.add(rel)
    else:
        with tarfile.open(arq) as t:
            for item in t:
                rel = _destino(item.name, regras)
                if not rel or not item.isfile():
                    continue
                alvo = destino / rel
                alvo.parent.mkdir(parents=True, exist_ok=True)
                with t.extractfile(item) as fonte, open(alvo, 'wb') as saida:
                    shutil.copyfileobj(fonte, saida, 1 << 20)
                if not WINDOWS:
                    os.chmod(str(alvo), 0o755 if item.mode & 0o111 else 0o644)
                saiu.add(rel)
    faltou = (set(regras.values()) - {'LICENSE'} - saiu) if regras else set()
    if not saiu or faltou:
        die('o arquivo %s não tem dentro o que era esperado%s.' % (arq.name, (' (faltou: %s)' % ', '.join(sorted(faltou))) if faltou else ''))


def instalar_ferramentas(plat, cache):
    baixados = CASA / 'baixados'
    for comp in COMPONENTES[plat]:
        pasta = CASA / 'ferramentas' / comp.get('pasta', comp['nome'])
        marca = pasta / ('.%s.instalado' % comp['nome'])
        programa = CASA / PROGRAMAS[plat][comp['nome']]
        if marca.is_file() and marca.read_text(encoding='utf-8').strip() == comp['sha256'] and programa.is_file():
            diga('   %s %s: já instalado' % (comp['nome'], comp['versao']))
            continue
        arq = baixar(comp, baixados, cache)
        if comp['tirar'] is None:   # pasta inteira: monta ao lado e troca, para não misturar versões
            nova = pasta.with_name(pasta.name + '.novo')
            apagar(nova)
            extrair(arq, nova, None)
            apagar(pasta)
            trocar(nova, pasta)
        else:
            extrair(arq, pasta, comp['tirar'])
        if not programa.is_file():
            die('%s foi extraído mas %s não apareceu.' % (comp['nome'], programa))
        marca.write_text(comp['sha256'], encoding='utf-8')
        diga('   %s %s: instalado' % (comp['nome'], comp['versao']))
    apagar(baixados)   # os arquivos compactados não servem mais (ficam só as ferramentas prontas)


# ---------------------------------------------------------------- passos
def instalar_pacotes_python():
    py = str(python_da_casa())
    pronto = subprocess.run([py, '-E', '-s', '-c', 'import sys, numpy, cv2, certifi; '
                             'sys.exit(0 if numpy.__version__ == "2.5.3" and cv2.__version__.startswith("5.0.0") else 1)'],
                            capture_output=True).returncode == 0
    if pronto:
        diga('   numpy, OpenCV e certifi: já instalados')
        return
    req = CASA / 'requisitos.txt'
    req.write_text(REQUISITOS.strip() + '\n', encoding='utf-8')
    cmd = [py, '-E', '-s', '-m', 'pip', '--isolated', '--disable-pip-version-check', 'install', '--no-warn-script-location',
           '--only-binary', ':all:', '--require-hashes', '-r', str(req)]
    diga('   instalando numpy, OpenCV e certifi (uns 70 MB)…')
    r = subprocess.run(cmd + ([] if sys.stdout.isatty() else ['--quiet', '--progress-bar', 'off']))
    if r.returncode != 0:
        die('o pip não conseguiu instalar os pacotes Python (internet? rede de empresa com bloqueio?). '
            'Rode o instalador de novo; se repetir, mande a mensagem acima para quem te passou o Editor Amarelo.')
    req.unlink()


def copiar_app():
    origem = AQUI / 'app'
    if not (origem / 'amarelo.py').is_file():
        die('a pasta app/ não está ao lado deste instalador (%s). Descompacte o pacote inteiro antes de instalar.' % AQUI)
    nova = CASA / 'app.novo'
    apagar(nova)
    shutil.copytree(str(origem), str(nova), ignore=shutil.ignore_patterns('__pycache__', '.DS_Store', '._*', '*.pyc'))
    apagar(CASA / 'app')
    trocar(nova, CASA / 'app')
    diga('   ferramenta copiada para %s' % (CASA / 'app'))


def gravar_config(plat, chave):
    f = CASA / 'config.json'
    cfg = {}
    if f.is_file():
        try:
            cfg = json.loads(f.read_text(encoding='utf-8'))
        except ValueError:
            trocar(f, CASA / 'config.json.com-erro')
            diga('   AVISO: o config.json antigo estava ilegível e foi guardado como config.json.com-erro')
    cfg.update(PROGRAMAS[plat])
    cfg['versao'] = VERSAO
    cfg['instalado_em'] = datetime.datetime.now().isoformat(timespec='seconds')
    if chave:
        cfg['deepgram_api_key'] = chave.strip()
    f.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding='utf-8')
    if not WINDOWS:
        os.chmod(str(f), 0o600)   # a chave fica legível só para o dono do computador
    return bool(cfg.get('deepgram_api_key'))


def gravar_lancadores():
    sh = CASA / 'amarelo'
    with open(sh, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(LANCADOR_SH)
    if not WINDOWS:
        os.chmod(str(sh), 0o755)
    if WINDOWS:
        with open(CASA / 'amarelo.cmd', 'w', encoding='ascii', newline='\r\n') as fh:
            fh.write(LANCADOR_CMD)
    (CASA / 'perfis').mkdir(exist_ok=True)
    (CASA / 'luts').mkdir(exist_ok=True)
    ap = CASA / 'aprendizados.md'
    if not ap.is_file():
        ap.write_text(APRENDIZADOS, encoding='utf-8')


def instalar_agente(pastas_extra, modelo):
    texto = (CASA / 'app' / 'agente' / 'editor-amarelo.md').read_text(encoding='utf-8')
    if modelo:
        linhas = texto.split('\n')
        fim = linhas.index('---', 1)
        for i in range(1, fim):
            if linhas[i].startswith('model:'):
                linhas[i] = 'model: ' + modelo
        texto = '\n'.join(linhas)
    if WINDOWS or CASA.resolve() != (Path.home() / '.editor-amarelo').resolve():
        # O texto traz "$HOME/.editor-amarelo/…". No Windows o $HOME do Git Bash pode não ser a pasta do usuário
        # (pasta pessoal em rede, HOME definido por outro programa); então vai o caminho real desta instalação.
        for generico, real in (('"$HOME/.editor-amarelo/amarelo"', '"%s"' % (CASA / 'amarelo').as_posix()),
                               ('"$HOME\\.editor-amarelo\\amarelo.cmd"', '"%s"' % (CASA / 'amarelo.cmd'))):
            if generico not in texto:
                die('o texto do agente não tem o comando %s (pacote alterado?).' % generico)
            texto = texto.replace(generico, real)
    pastas = [Path.home() / '.claude']
    if os.environ.get('CLAUDE_CONFIG_DIR'):
        pastas.append(Path(os.environ['CLAUDE_CONFIG_DIR']).expanduser())
    pastas += [Path(p).expanduser() for p in pastas_extra or []]
    vistos, tinha_claude = [], False
    for p in pastas:
        p = p.resolve() if p.exists() else p
        if p in vistos:
            continue
        vistos.append(p)
        tinha_claude = tinha_claude or p.is_dir()
        (p / 'agents').mkdir(parents=True, exist_ok=True)
        alvo = p / 'agents' / 'editor-amarelo.md'
        if alvo.is_file() and alvo.read_text(encoding='utf-8', errors='replace') != texto:
            shutil.copyfile(str(alvo), str(p / 'agents' / 'editor-amarelo.md.anterior'))
        with open(alvo, 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(texto)
        diga('   agente instalado em %s' % alvo)
    if not tinha_claude:
        diga('   AVISO: não achei o Claude Code neste computador (a pasta %s não existia). O agente já está no lugar;\n'
             '   instale o Claude Code (https://claude.com/claude-code) para usar.' % (Path.home() / '.claude'))


def pedir_chave():
    diga('''
A transcrição dos vídeos usa o Deepgram (serviço pago por uso; a conta e a chave são suas).
Crie a chave em https://console.deepgram.com (API Keys > Create a New API Key) e cole aqui.
Dá para deixar para depois com Enter e guardar mais tarde com: amarelo configurar --deepgram SUA_CHAVE''')
    try:
        return input('Chave do Deepgram: ').strip()
    except (EOFError, KeyboardInterrupt):
        diga('')
        return ''


def main():
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog='instalar', description='Instala o Editor Amarelo neste computador.')
    ap.add_argument('--deepgram', help='chave da API do Deepgram (transcrição)')
    ap.add_argument('--sem-teste', action='store_true', help='não edita o vídeo de teste no fim')
    ap.add_argument('--sem-perguntas', action='store_true', help='não pergunta nada (para rodar por outro programa)')
    ap.add_argument('--modelo', help='modelo do agente no Claude Code: inherit (padrão: o da conversa), opus, sonnet…')
    ap.add_argument('--claude', action='append', help='outra pasta de configuração do Claude Code que também recebe o agente')
    ap.add_argument('--cache', default=os.environ.get('EDITOR_AMARELO_CACHE'), help='pasta com os arquivos já baixados')
    a = ap.parse_args()

    plat = plataforma()
    py = python_da_casa()
    if not py.is_file():
        die('o Python do Editor Amarelo ainda não está em %s.\nComece pelo %s, que baixa esse Python e depois chama este instalador.'
            % (py, 'instalar.bat' if WINDOWS else 'instalar.command'))
    if sys.version_info[:3] != PY_VERSAO or Path(sys.executable).resolve() != py.resolve():
        if os.environ.get('EDITOR_AMARELO_REEXEC'):
            die('o Python em %s não é o %s esperado. Apague a pasta %s e comece de novo pelo %s.'
                % (py, '.'.join(map(str, PY_VERSAO)), CASA / 'python', 'instalar.bat' if WINDOWS else 'instalar.command'))
        r = subprocess.run([str(py), '-E', '-s', str(Path(__file__).resolve())] + sys.argv[1:],   # roda com o Python certo
                           env=dict(os.environ, EDITOR_AMARELO_REEXEC='1'))
        sys.exit(r.returncode)

    t0 = time.time()
    diga('Editor Amarelo %s — instalação em %s (%s)' % (VERSAO, CASA, plat))
    livre = shutil.disk_usage(str(CASA)).free / 1e9
    if livre < ESPACO_MINIMO_GB:
        die('há só %.1f GB livres no disco de %s; a instalação precisa de uns %.0f GB (ocupa perto de 1 GB no fim).'
            % (livre, CASA, ESPACO_MINIMO_GB))
    diga('\n1/5 pacotes Python')
    instalar_pacotes_python()
    diga('\n2/5 ffmpeg, Node.js e Chrome de render')
    instalar_ferramentas(plat, Path(a.cache).expanduser() if a.cache else None)
    diga('\n3/5 ferramenta e configuração')
    copiar_app()
    tinha = gravar_config(plat, a.deepgram)
    gravar_lancadores()
    diga('\n4/5 agente do Claude Code')
    instalar_agente(a.claude, a.modelo)
    if not tinha and not a.sem_perguntas and sys.stdin and sys.stdin.isatty():
        chave = pedir_chave()
        if chave:
            tinha = gravar_config(plat, chave)
            diga('chave guardada em %s' % (CASA / 'config.json'))
    amarelo = [str(py), '-E', '-s', str(CASA / 'app' / 'amarelo.py')]
    ambiente = dict(os.environ, EDITOR_AMARELO_CASA=str(CASA))
    diga('\n5/5 conferência%s' % ('' if a.sem_teste else ' (edita um vídeo de teste de 7 s; leva de 1 a 3 min)'))
    r = subprocess.run(amarelo + ['diagnostico'] + ([] if a.sem_teste else ['--teste']), env=ambiente)
    if r.returncode != 0:
        die('a instalação terminou, mas a conferência acusou problema (acima). Rode o instalador de novo; se repetir,\n'
            'mande o texto acima para quem te passou o Editor Amarelo.')
    if WINDOWS:   # no PowerShell (terminal padrão do Windows 11) o comando entre aspas precisa do & na frente
        comando = '& "%s"' % (CASA / 'amarelo.cmd')
        nota = '\n(no Prompt de Comando antigo, o mesmo sem o "& " do começo)'
    else:
        comando, nota = '"%s"' % (CASA / 'amarelo'), ''
    diga('''
PRONTO em %.0f s. O Editor Amarelo está instalado (%.2f GB em %s).
%s
Como usar: abra o Claude Code (feche e abra de novo se já estava aberto) e peça, por exemplo:
   edita esse vídeo no estilo amarelo: %s
O comando da ferramenta, se precisar:
   %s diagnostico%s''' % (
        time.time() - t0, sum(f.stat().st_size for f in CASA.rglob('*') if f.is_file()) / 1e9, CASA,
        '' if tinha else '\nFALTA SÓ a chave do Deepgram (transcrição): crie em https://console.deepgram.com e guarde com\n   %s configurar --deepgram SUA_CHAVE\n' % comando,
        r'C:\Users\voce\Videos\aula.mp4' if WINDOWS else '/Users/voce/Movies/aula.mp4', comando, nota))


if __name__ == '__main__':
    main()
