#!/usr/bin/env python3
"""Planta um bug por vez nas funções escolhidas de um arquivo e diz se os testes pegam.

  python3 plantar_bugs.py amarelo.py --alvo fecha_frase --alvo abertura --testes test_fim_de_frase.py test_abertura.py
  python3 plantar_bugs.py verificar-final/verificar_final.py --alvo LIMITES --alvo verificar --testes verificar-final
  python3 plantar_bugs.py amarelo.py --alvo montar_picks --listar          só mostra os bugs, sem rodar nada
  python3 plantar_bugs.py amarelo.py --alvo montar_picks --linha 928 --testes .   só os bugs dessa linha

Alvo: nome de função, `Classe.metodo` ou constante do módulo. Teste: arquivo `test_*.py` ou pasta (todos os dela).
Cada bug troca uma coisa só: `<` por `<=` (e `>` por `>=`, `==` por `!=`, nos dois sentidos), `and` por `or`, a condição
de um `if` pela negação dela, um número por ele ±1 (inteiro) ou vezes e dividido por 2 (decimal), e o valor de um
`return` por `None`, `True` ou `False`. O arquivo é gravado com o bug, os testes rodam e o arquivo volta ao que era.

Morto: algum teste falhou, ou os testes passaram do --tempo (um bug pode virar laço sem fim e comer memória até lá;
use um tempo perto do que os testes levam). Sobrevivente: os testes ficaram verdes com o bug no código.

O que não faz: não escolhe os alvos nem os testes; não diz se um sobrevivente é falta de teste ou troca que não muda
nada (isso é leitura de código); não mexe em texto de mensagem, em conta (`+`, `-`) nem em chamada de função; não
roda na CI nem barra nada: sobrevivente não muda o código de saída. Enquanto roda, o arquivo fica com bug no disco:
não use o mesmo checkout para outra coisa ao mesmo tempo.
"""
import argparse
import ast
import copy
import json
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

TROCAS = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Eq: ast.NotEq, ast.NotEq: ast.Eq}


def escopos(arvore, alvos):
    """[(alvo, nó)] das funções, métodos e constantes do módulo pedidos em `alvos`. Levanta ValueError no que não achar."""
    nomes = {}
    for no in arvore.body:
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
            nomes[no.name] = no
        elif isinstance(no, ast.ClassDef):
            for sub in no.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    nomes['%s.%s' % (no.name, sub.name)] = sub
        elif isinstance(no, (ast.Assign, ast.AnnAssign)) and no.value is not None:
            for alvo in (no.targets if isinstance(no, ast.Assign) else [no.target]):
                for n in ast.walk(alvo):
                    if isinstance(n, ast.Name):
                        nomes[n.id] = no.value
    faltam = [a for a in alvos if a not in nomes]
    if faltam:
        raise ValueError('alvo não encontrado: %s' % ', '.join(faltam))
    return [(a, nomes[a]) for a in alvos]


def _variantes(no):
    """[(nó a trocar, nó novo)] para um nó: cada par é um bug."""
    if isinstance(no, ast.Compare):
        for k, op in enumerate(no.ops):
            if type(op) in TROCAS:
                novo = copy.deepcopy(no)
                novo.ops[k] = TROCAS[type(op)]()
                yield no, novo
    elif isinstance(no, ast.BoolOp):
        novo = copy.deepcopy(no)
        novo.op = ast.Or() if isinstance(no.op, ast.And) else ast.And()
        yield no, novo
    elif isinstance(no, ast.Constant) and type(no.value) in (int, float):
        v = no.value
        for outro in ((v + 1, v - 1) if type(v) is int else (v * 2, v / 2) if v else (1.0,)):
            yield no, ast.Constant(outro)
    elif isinstance(no, ast.Return) and no.value is not None:
        v = no.value
        if isinstance(v, (ast.Compare, ast.BoolOp)) or (isinstance(v, ast.UnaryOp) and isinstance(v.op, ast.Not)) \
                or (isinstance(v, ast.Constant) and type(v.value) is bool):
            for fixo in (True, False):
                if not (isinstance(v, ast.Constant) and v.value is fixo):
                    yield v, ast.Constant(fixo)
        elif not (isinstance(v, ast.Constant) and v.value is None):
            yield v, ast.Constant(None)
    condicoes = [no.test] if isinstance(no, (ast.If, ast.While, ast.IfExp)) else no.ifs if isinstance(no, ast.comprehension) else []
    for c in condicoes:
        if not (isinstance(c, ast.Compare) and len(c.ops) == 1 and type(c.ops[0]) in (ast.Eq, ast.NotEq)):   # já sai da troca de == por !=
            yield c, ast.UnaryOp(ast.Not(), c)


def bugs(fonte, alvos):
    """[{'alvo', 'linha', 'coluna', 'troca', 'fonte'}]: um bug por item, com o texto inteiro do arquivo já trocado."""
    dados = fonte.encode('utf-8')
    inicio, pos = [], 0   # o ast conta a coluna em bytes de UTF-8
    for linha in dados.splitlines(keepends=True):
        inicio.append(pos)
        pos += len(linha)
    saida, vistos = [], set()
    for alvo, raiz in escopos(ast.parse(fonte), alvos):
        dentro_de_texto = {id(n) for f in ast.walk(raiz) if isinstance(f, ast.JoinedStr) for n in ast.walk(f)}
        for no in ast.walk(raiz):
            if id(no) in dentro_de_texto:
                continue
            for velho, novo in _variantes(no):
                a = inicio[velho.lineno - 1] + velho.col_offset
                b = inicio[velho.end_lineno - 1] + velho.end_col_offset
                texto = ast.unparse(novo)
                mudado = (dados[:a] + ('(%s)' % texto).encode('utf-8') + dados[b:]).decode('utf-8')
                if mudado in vistos:
                    continue
                vistos.add(mudado)
                try:
                    compile(mudado, '<bug>', 'exec')
                except SyntaxError:
                    continue
                antes = ' '.join(dados[a:b].decode('utf-8').split())
                saida.append({'alvo': alvo, 'linha': velho.lineno, 'coluna': velho.col_offset + 1, 'fonte': mudado,
                              'troca': ' → '.join(t if len(t) <= 70 else t[:69] + '…' for t in (antes, texto))})
    return sorted(saida, key=lambda m: (m['linha'], m['coluna']))


def comandos(testes):
    """[(comando, pasta)] para rodar os testes: um arquivo vira módulo na pasta dele; uma pasta, todos os test_*.py dela."""
    saida = []
    for t in map(Path, testes):
        if t.is_dir():
            saida.append(([sys.executable, '-m', 'unittest', 'discover', '-f', '-p', 'test_*.py'], t))
        elif t.is_file():
            saida.append(([sys.executable, '-m', 'unittest', '-f', t.stem], t.parent))
        else:
            raise ValueError('teste não encontrado: %s' % t)
    return saida


def rodar(cmds, tempo):
    """'vivo' se todos os testes passam; senão ('morto', primeiro teste que falhou) ou ('tempo', '')."""
    with tempfile.TemporaryDirectory(prefix='plantar-bugs-') as d:
        # sem .pyc (um bug do mesmo tamanho, gravado no mesmo segundo, seria confundido com o anterior) e com o banco
        # de exemplos do hypothesis vazio (um bug não herda o contraexemplo achado para outro)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONPYCACHEPREFIX=os.path.join(d, 'pyc'),
                   HYPOTHESIS_STORAGE_DIRECTORY=os.path.join(d, 'hypothesis'))
        for n, (cmd, pasta) in enumerate(cmds):
            log = Path(d) / ('saida-%d.txt' % n)
            with open(log, 'w', encoding='utf-8') as f:
                p = subprocess.Popen(cmd, cwd=str(pasta), env=env, stdout=f, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, start_new_session=True)
                try:
                    codigo = p.wait(timeout=tempo)
                except subprocess.TimeoutExpired:
                    if hasattr(os, 'killpg'):
                        os.killpg(p.pid, signal.SIGKILL)
                    else:
                        p.kill()
                    p.wait()
                    return 'tempo', ''
            if codigo != 0:
                falhas = [l.split(' ', 1)[1].strip() for l in log.read_text(encoding='utf-8', errors='replace').splitlines()
                          if l.startswith(('FAIL: ', 'ERROR: '))]
                return 'morto', falhas[0] if falhas else 'os testes pararam com o código %d' % codigo
    return 'vivo', ''


def medir(arquivo, alvos, testes, tempo=60, linhas=(), avisar=lambda m: None):
    """Planta cada bug de `alvos` em `arquivo`, roda `testes` e devolve os bugs com 'resultado' ('morto', 'tempo' ou
    'vivo') e 'por' (o teste que pegou). Levanta RuntimeError se os testes já falham sem bug nenhum."""
    arquivo = Path(arquivo)
    original = arquivo.read_bytes()
    lista = [m for m in bugs(original.decode('utf-8'), alvos) if not linhas or m['linha'] in linhas]
    cmds = comandos(testes)
    antes = signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))   # parar no meio também devolve o arquivo
    try:
        r, por = rodar(cmds, tempo)
        if r != 'vivo':
            raise RuntimeError('os testes já falham sem bug nenhum (%s): nada foi medido' % (por or 'passaram do tempo'))
        for m in lista:
            arquivo.write_bytes(m.pop('fonte').encode('utf-8'))
            try:
                m['resultado'], m['por'] = rodar(cmds, tempo)
            finally:
                arquivo.write_bytes(original)
            avisar(m)
    finally:
        arquivo.write_bytes(original)
        signal.signal(signal.SIGTERM, antes)
    return lista


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('arquivo')
    ap.add_argument('--alvo', action='append', required=True, help='função, Classe.metodo ou constante do módulo (pode repetir)')
    ap.add_argument('--testes', nargs='+', default=[], help='arquivos test_*.py ou pastas')
    ap.add_argument('--linha', type=int, action='append', default=[], help='só os bugs desta linha (pode repetir)')
    ap.add_argument('--tempo', type=float, default=60, help='segundos por rodada de testes; passou disso, conta como morto')
    ap.add_argument('--listar', action='store_true', help='mostra os bugs e não roda nada')
    ap.add_argument('--json', help='grava a lista de bugs com o resultado neste arquivo')
    a = ap.parse_args()

    def linha(m):
        return '%s:%d:%d [%s] %s' % (a.arquivo, m['linha'], m['coluna'], m['alvo'], m['troca'])

    try:
        if a.listar:
            lista = [m for m in bugs(Path(a.arquivo).read_text(encoding='utf-8'), a.alvo) if not a.linha or m['linha'] in a.linha]
            print('\n'.join(map(linha, lista)))
            print('%d bug(s)' % len(lista))
            return 0
        if not a.testes:
            ap.error('diga os testes (--testes) ou use --listar')
        nomes = {'morto': 'MORTO', 'tempo': 'MORTO (tempo)', 'vivo': 'SOBREVIVEU'}
        lista = medir(a.arquivo, a.alvo, a.testes, a.tempo, a.linha,
                      lambda m: print('%-13s %s%s' % (nomes[m['resultado']], linha(m), '   ← ' + m['por'] if m['por'] else ''), flush=True))
    except (ValueError, RuntimeError) as e:
        print('ERRO: %s' % e)
        return 1
    print()
    for alvo in a.alvo:
        meus = [m for m in lista if m['alvo'] == alvo]
        vivos = sum(m['resultado'] == 'vivo' for m in meus)
        print('%-28s %3d plantados, %3d mortos, %3d sobreviventes' % (alvo, len(meus), len(meus) - vivos, vivos))
    if a.json:
        Path(a.json).write_text(json.dumps(lista, ensure_ascii=False, indent=1), encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())
