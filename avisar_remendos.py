#!/usr/bin/env python3
"""Avisa quando uma linha nova traz comentário com cara de remendo ("por enquanto", "o certo seria", TODO).

  python3 avisar_remendos.py              o que está no stage (o pre-commit chama assim)
  python3 avisar_remendos.py --base REF   o que este ramo mudou desde REF (a CI chama assim)
  python3 avisar_remendos.py --tudo       todos os arquivos versionados, como estão no disco (rode na raiz)

Só avisa: a saída é sempre 0. Um comentário com link passa, porque aponta para um problema de fora.
"""
import argparse
import io
import os
import re
import subprocess
import sys
import tokenize

REMENDO = re.compile(
    r'\bpor (enquanto|ora)\b'
    r'|\bo (certo|ideal|correto) (aqui )?seria\b'
    r'|\bgambiarra|\bquebra-galho|\bpaliativ|\bremendo'
    r'|\b(solução|correção|ajuste|conserto|contorno) (temporári|provisóri)'
    r'|^\W*(temporári|provisóri)[oa]\b'
    r'|\bcontorna(r|ndo)? (o|um|esse|este) (bug|erro|problema)'
    r'|\b(mudança|refatoração|reescrita) maior\b'
    r'|\bworkaround|\bquick fix|\bfor now\b|\btemporary (fix|hack|solution)|\bproper fix\b', re.I)
# Só em maiúsculas: "todo" é palavra comum em português.
MARCA = re.compile(r'\b(TODO|FIXME|HACK)\b')
LINK = re.compile(r'https?://\S+')
BARRAS = re.compile(r'(?:^|(?<=[\s;{}(),]))//(.*)|/\*(.*?)(?:\*/|$)|^\s*\*(?!/)\s(.*)|<!--(.*?)(?:-->|$)')
CERQUILHA = re.compile(r'(?:^|(?<=\s))#(?!!)(.*)')
EXTENSOES = {'.py': 'py', '.sh': 'sh', '.command': 'sh', '.yml': 'sh', '.mjs': 'js', '.js': 'js', '.ts': 'js',
             '.tsx': 'js', '.swift': 'js', '.html': 'js'}


def comentarios(texto, tipo):
    """{linha: texto do comentário}"""
    if tipo == 'py':
        try:
            return {t.start[0]: t.string.lstrip('#') for t in tokenize.generate_tokens(io.StringIO(texto).readline)
                    if t.type == tokenize.COMMENT}
        except (tokenize.TokenError, SyntaxError):
            tipo = 'sh'
    padrao = BARRAS if tipo == 'js' else CERQUILHA
    achados = {}
    for n, linha in enumerate(texto.split('\n'), 1):
        partes = [g for m in padrao.finditer(linha) for g in m.groups() if g]
        if partes:
            achados[n] = ' '.join(partes)
    return achados


def remendos(texto, tipo, novas=None):
    """[(linha, comentário)] com cara de remendo; `novas` limita às linhas mudadas. Link em qualquer linha do bloco libera."""
    todos = comentarios(texto, tipo)
    saida = []
    for n, c in sorted(todos.items()):
        if (novas is not None and n not in novas) or not (REMENDO.search(c) or MARCA.search(c)):
            continue
        ini = fim = n
        while ini - 1 in todos:
            ini -= 1
        while fim + 1 in todos:
            fim += 1
        if not any(LINK.search(todos[i]) for i in range(ini, fim + 1)):
            saida.append((n, c.strip()))
    return saida


def git(*args):
    return subprocess.run(['git', *args], check=True, capture_output=True, encoding='utf-8', errors='replace').stdout


def linhas_novas(*args):
    """{arquivo: {linhas acrescentadas}} de um git diff"""
    novas, arquivo = {}, None
    for linha in git('-c', 'core.quotePath=false', 'diff', '--unified=0', '--no-color', '--no-ext-diff',
                     '--diff-filter=d', '--src-prefix=a/', '--dst-prefix=b/', *args).split('\n'):
        if linha.startswith('+++ b/'):
            arquivo = linha[6:].rstrip('\t')
        m = re.match(r'@@ -\S+ \+(\d+)(?:,(\d+))? @@', linha)
        if m and arquivo:
            ini, total = int(m[1]), int(m[2] or 1)
            novas.setdefault(arquivo, set()).update(range(ini, ini + total))
    return novas


def procurar(base=None, tudo=False):
    if tudo:
        alvos, ref = dict.fromkeys(git('ls-files', '-z').split('\0')), None
    elif base:
        alvos, ref = linhas_novas(f'{base}...HEAD'), 'HEAD'
    else:
        alvos, ref = linhas_novas('--cached'), ''
    for arquivo, novas in sorted(alvos.items()):
        tipo = EXTENSOES.get(os.path.splitext(arquivo)[1])
        if not tipo:
            continue
        if ref is None:
            with open(arquivo, encoding='utf-8', errors='replace') as f:
                texto = f.read()
        else:
            texto = git('show', f'{ref}:{arquivo}')
        for n, c in remendos(texto, tipo, novas):
            yield arquivo, n, c


def main():
    p = argparse.ArgumentParser(description='Avisa sobre comentários com cara de remendo.')
    p.add_argument('--base')
    p.add_argument('--tudo', action='store_true')
    a = p.parse_args()
    achados = list(procurar(a.base, a.tudo))
    for arquivo, n, c in achados:
        if os.environ.get('GITHUB_ACTIONS'):
            print(f'::warning file={arquivo},line={n}::Comentário com cara de remendo: {c.replace("%", "%25")}')
        else:
            print(f'AVISO {arquivo}:{n}: {c}', file=sys.stderr)
    if achados:
        print(f'{len(achados)} comentário(s) com cara de remendo. Resolva a causa ou, se o problema for de fora, '
              'ponha o link no comentário.', file=sys.stderr)


if __name__ == '__main__':
    main()
