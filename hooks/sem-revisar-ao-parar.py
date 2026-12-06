#!/usr/bin/env python3
"""Hook de parada do Editor Amarelo (Stop no cabeçalho do agente, que vira SubagentStop), chamado por "amarelo parada".

Acha as pastas de projeto na transcrição do agente (a linha "PROJETO: <pasta>" que o amarelo imprime), roda
"amarelo estado -p P" em cada uma e, se algum corte estiver REVISAR (ou DESATUALIZADO com a base presente), devolve código 2: o agente
não termina e recebe a lista para corrigir. Bloqueia uma vez só (stop_hook_active); na segunda parada, deixa
terminar, e o agente tem de explicar no resumo por que o corte ficou assim. Erro do próprio hook nunca bloqueia.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
PROJETO = re.compile(r'PROJETO: (.+?)(?:  \(perfil|\r?\n|$)')
RUIM = re.compile(r'^- (\S+) "(.*)": (REVISAR|DESATUALIZADO[^—]*)')
# Depois do "amarelo limpar" a base some e o corte entregue aparece DESATUALIZADO ("base falta"): isso não é
# trabalho pendente. DESATUALIZADO só conta quando a base ainda existe.


def textos(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from textos(v)
    elif isinstance(x, list):
        for v in x:
            yield from textos(v)


def projetos(transcricao):
    achados = []
    with open(transcricao, encoding='utf-8', errors='replace') as f:
        for linha in f:
            try:
                reg = json.loads(linha)
            except ValueError:
                continue
            for t in textos(reg):
                if 'PROJETO: ' in t:
                    for m in PROJETO.finditer(t):
                        p = m.group(1).strip().strip('"<>')
                        if p not in achados and (Path(p) / '_trabalho').is_dir():
                            achados.append(p)
    return achados


def amarelo():
    # Roda dentro do "amarelo parada": o mesmo Python, com o mesmo isolamento (-E -s) da instalação.
    flags = (['-E'] if sys.flags.ignore_environment else []) + (['-s'] if sys.flags.no_user_site else [])
    return [sys.executable] + flags + [str(AQUI.parent / 'amarelo.py')]


def main():
    try:
        entrada = json.load(sys.stdin)
    except ValueError:
        return 0
    if entrada.get('stop_hook_active'):
        return 0
    transcricao = entrada.get('agent_transcript_path') or entrada.get('transcript_path')
    if not transcricao or not os.path.isfile(transcricao):
        return 0
    problemas = []
    for p in projetos(transcricao):
        try:
            saida = subprocess.run(amarelo() + ['estado', '-p', p], capture_output=True, text=True, timeout=120).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        for linha in saida.splitlines():
            m = RUIM.match(linha.strip())
            if m and (m.group(3) == 'REVISAR' or '| base ok' in linha):
                problemas.append('%s: corte %s "%s" está %s' % (p, m.group(1), m.group(2), m.group(3).strip()))
    if not problemas:
        return 0
    print('Ainda não terminou: o "amarelo estado" mostra cortes que não estão PRONTO.\n- ' + '\n- '.join(problemas)
          + '\nREVISAR: veja os PROBLEMAS do corte, corrija a edição e rode "amarelo finalizar" nele. '
          'DESATUALIZADO: rode "amarelo finalizar" de novo. Se não der para corrigir, explique no resumo '
          'por que esse corte ficou assim.', file=sys.stderr)
    return 2


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
