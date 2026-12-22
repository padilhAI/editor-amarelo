#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Monta o pacote do Editor Amarelo para mandar a outras pessoas: editor-amarelo-<versão>.zip.

  python3 pacote/empacotar.py [--saida PASTA]        (padrão: pasta dist/ ao lado desta)

Só entra o que está na lista abaixo (nada é copiado "por padrão"): a ferramenta, o enquadramento, o motor com as
dependências, as fontes, os efeitos sonoros gerados, o perfil padrão, as instruções do agente e o instalador.
Ficam de fora, sempre: local.json (configuração desta máquina), perfis de pessoas, LUTs, cópias de segurança e caches.
Depois de montar, varre todos os arquivos atrás de caminhos, nomes e chaves desta máquina; se achar, não gera o zip.
"""
import argparse
import json
import os
import re
import sys
import zipfile
from pathlib import Path

PACOTE = Path(__file__).resolve().parent
TK = PACOTE.parent

# origem (relativa à pasta da ferramenta) -> destino dentro do pacote
ARQUIVOS = {
    'pacote/LEIA-ME.md': 'LEIA-ME.md',
    'pacote/CLAUDE.md': 'CLAUDE.md',
    'pacote/LICENCAS.md': 'LICENCAS.md',
    'pacote/instalar.py': 'instalar.py',
    'pacote/instalar.command': 'instalar.command',
    'pacote/instalar.bat': 'instalar.bat',
    'amarelo.py': 'app/amarelo.py',
    'verificar-final/verificar_final.py': 'app/verificar-final/verificar_final.py',
    'verificar-final/escuta.py': 'app/verificar-final/escuta.py',
    'verificar-final/rosto.py': 'app/verificar-final/rosto.py',
    'verificar-final/nitidez.py': 'app/verificar-final/nitidez.py',
    'verificar-final/sincronia.py': 'app/verificar-final/sincronia.py',
    'verificar-final/broll_cobre.py': 'app/verificar-final/broll_cobre.py',
    'MANUAL.md': 'app/MANUAL.md',
    'agente/editor-amarelo.md': 'app/agente/editor-amarelo.md',
    'hooks/sem-revisar-ao-parar.py': 'app/hooks/sem-revisar-ao-parar.py',
    'perfis/padrao.json': 'app/perfis/padrao.json',
    'enquadramento/__init__.py': 'app/enquadramento/__init__.py',
    'enquadramento/proc.py': 'app/enquadramento/proc.py',
    'enquadramento/reframe.py': 'app/enquadramento/reframe.py',
    'enquadramento/render.py': 'app/enquadramento/render.py',
    'enquadramento/modelos/face_detection_yunet_2023mar.onnx': 'app/enquadramento/modelos/face_detection_yunet_2023mar.onnx',
    'motor/render.mjs': 'app/motor/render.mjs',
    'motor/engine.html': 'app/motor/engine.html',
    'motor/pessoa.swift': 'app/motor/pessoa.swift',
    'motor/package.json': 'app/motor/package.json',
    'motor/package-lock.json': 'app/motor/package-lock.json',
    '_fontes/Montserrat[wght].ttf': 'app/_fontes/Montserrat[wght].ttf',
    '_fontes/PlayfairDisplay-Italic[wght].ttf': 'app/_fontes/PlayfairDisplay-Italic[wght].ttf',
    '_fontes/CormorantGaramond[wght].ttf': 'app/_fontes/CormorantGaramond[wght].ttf',
    'sfx/sfx.json': 'app/sfx/sfx.json',
    'sfx/gerar_sfx.py': 'app/sfx/gerar_sfx.py',
}
PASTAS = {   # pasta inteira: origem -> (destino, o que não entra)
    'pacote/licencas': ('licencas', ()),
    'motor/node_modules': ('app/motor/node_modules', ('.map', '.d.ts', '.d.mts', '.d.cts', '.tsbuildinfo')),   # mapas e tipos: só servem a quem programa
}
SONS = ('bloco', 'cartao', 'numero', 'check', 'digita', 'pausa', 'papel')
EXECUTAVEIS = {'instalar.command'}
LIXO = ('__pycache__', '.DS_Store')

# O que não pode aparecer em nenhum arquivo do pacote (sem diferenciar maiúsculas): o usuário desta máquina, discos
# externos e os nomes do local.json ("termos_privados" valem em tudo; "termos_proprios", só fora de node_modules, onde
# trechos curtos coincidem com código compactado de terceiros). Os nomes de clientes ficam lá, fora do git.
try:
    LOCAL = json.loads((TK / 'local.json').read_text(encoding='utf-8'))
except (OSError, ValueError):
    LOCAL = {}
PROIBIDOS = (Path.home().name.lower(), '/volumes/') + tuple(t.lower() for t in LOCAL.get('termos_privados', ()))
PROPRIOS = tuple(t.lower() for t in LOCAL.get('termos_proprios', ()))
ARQUIVO_DE_CHAVES = Path(LOCAL['env_file']).expanduser() if LOCAL.get('env_file') else None


def versao():
    m = re.search(r"^VERSAO = '([^']+)'", (TK / 'amarelo.py').read_text(encoding='utf-8'), re.M)
    v2 = re.search(r"^VERSAO = '([^']+)'", (PACOTE / 'instalar.py').read_text(encoding='utf-8'), re.M)
    if not m or not v2 or m.group(1) != v2.group(1):
        sys.exit('ERRO: VERSAO de amarelo.py e de pacote/instalar.py têm de ser iguais.')
    return m.group(1)


def listar():
    """[(arquivo de origem, caminho dentro do pacote)]"""
    itens = []
    for origem, destino in ARQUIVOS.items():
        f = TK / origem
        if not f.is_file():
            sys.exit('ERRO: falta %s' % f)
        itens.append((f, destino))
    for som in SONS:
        f = TK / 'sfx' / (som + '.wav')
        if not f.is_file():
            sys.exit('ERRO: falta o efeito sonoro %s (gere com sfx/gerar_sfx.py)' % f)
        itens.append((f, 'app/sfx/%s.wav' % som))
    for origem, (destino, fora) in PASTAS.items():
        raiz = TK / origem
        if not raiz.is_dir():
            sys.exit('ERRO: falta a pasta %s' % raiz)
        for f in sorted(raiz.rglob('*')):
            rel = f.relative_to(raiz).as_posix()
            if f.is_symlink():
                if f.is_dir() or '.bin/' in '/' + rel:   # atalhos de linha de comando do npm: não são usados
                    continue
                sys.exit('ERRO: atalho (symlink) inesperado no pacote: %s' % f)
            if not f.is_file() or any(p in LIXO or p.startswith('._') for p in f.parts) or '/.bin/' in '/' + rel:
                continue
            if f.name.endswith(fora):
                continue
            itens.append((f, '%s/%s' % (destino, rel)))
    return itens


def conteudo(f, destino):
    dados = f.read_bytes()
    if destino == 'instalar.bat':   # o cmd do Windows precisa de fim de linha CRLF e só ASCII
        texto = dados.decode('ascii')
        dados = texto.replace('\r\n', '\n').replace('\n', '\r\n').encode('ascii')
    elif '/node_modules/' not in '/' + destino and destino.endswith(('.command', '.py', '.md', '.mjs')) and b'\r' in dados:
        sys.exit('ERRO: %s tem fim de linha do Windows; converta para LF.' % f)
    return dados


def segredos():
    """Valores das chaves desta máquina (para garantir que nenhuma foi parar no pacote). Nunca são mostrados."""
    vals = []
    if ARQUIVO_DE_CHAVES and ARQUIVO_DE_CHAVES.is_file():
        for ln in ARQUIVO_DE_CHAVES.read_text(encoding='utf-8', errors='replace').splitlines():
            if '=' in ln and not ln.lstrip().startswith('#'):
                v = ln.split('=', 1)[1].strip().strip('"').strip("'")
                if len(v) >= 12:
                    vals.append(v.encode('utf-8'))
    for nome in ('DEEPGRAM_API_KEY',):
        if len(os.environ.get(nome, '')) >= 12:
            vals.append(os.environ[nome].encode('utf-8'))
    return vals


def varrer(itens):
    chaves = segredos()
    achados = []
    for f, destino in itens:
        dados = conteudo(f, destino)
        baixo = dados.lower()
        terceiro = '/node_modules/' in '/' + destino
        for termo in PROIBIDOS + (() if terceiro else PROPRIOS):
            i = baixo.find(termo.encode('utf-8'))
            if i >= 0:
                trecho = dados[max(0, i - 40):i + 60].decode('utf-8', 'replace').replace('\n', ' ')
                achados.append('%s: "%s" em …%s…' % (destino, termo, trecho))
        if any(c in dados for c in chaves):
            achados.append('%s: contém o valor de uma chave de API desta máquina' % destino)
        if not destino.isascii():
            achados.append('%s: nome de arquivo com acento (dá problema ao descompactar no Windows)' % destino)
    return achados, len(chaves)


def main():
    ap = argparse.ArgumentParser(description='Monta o zip do Editor Amarelo.')
    ap.add_argument('--saida', default=str(TK / 'dist'))
    a = ap.parse_args()
    v = versao()
    itens = listar()
    destinos = [d for _, d in itens]
    if len(destinos) != len(set(destinos)) or len({d.lower() for d in destinos}) != len(destinos):
        sys.exit('ERRO: dois arquivos com o mesmo nome dentro do pacote (o Windows não diferencia maiúsculas).')
    achados, nchaves = varrer(itens)
    if achados:
        print('ERRO: o pacote NÃO foi gerado. Dados desta máquina encontrados:')
        for x in achados[:40]:
            print('  - ' + x)
        sys.exit(1)
    raiz = 'editor-amarelo-%s' % v
    saida = Path(a.saida).expanduser()
    saida.mkdir(parents=True, exist_ok=True)
    arq = saida / (raiz + '.zip')
    maior = max(len('%s/%s' % (raiz, d)) for d in destinos)
    with zipfile.ZipFile(arq, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f, destino in sorted(itens, key=lambda x: x[1]):
            info = zipfile.ZipInfo('%s/%s' % (raiz, destino), date_time=(2026, 12, 2, 12, 0, 0))
            info.create_system = 3   # Unix: o macOS respeita a permissão de executar guardada no zip
            info.external_attr = (0o100755 if destino in EXECUTAVEIS else 0o100644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, conteudo(f, destino), compresslevel=9)
    bruto = sum(len(conteudo(f, d)) for f, d in itens)
    print('pacote: %s' % arq)
    print('  %d arquivos, %.1f MB compactado (%.1f MB descompactado); caminho mais longo: %d caracteres' % (
        len(itens), arq.stat().st_size / 1e6, bruto / 1e6, maior))
    print('  varredura: nenhum caminho, nome ou chave desta máquina (%d chaves conferidas)' % nchaves)


if __name__ == '__main__':
    main()
