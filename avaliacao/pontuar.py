#!/usr/bin/env python3
"""Nota determinística de um projeto do Editor Amarelo (0 a 10 por corte), sem custo.

É o "teste unitário" do agente (ideia de Lauren Tan: eval = unit test para agente). Mede o que dá para medir
sem opinião; o que é gosto (força do gancho, tom) fica para o juiz de outro modelo (ver PLAYBOOK.md).

Uso:  pontuar.py PROJETO [PROJETO ...] [--json] [--sem-verificador]
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent))
from amarelo import FIM_DE_FRASE, fecha_frase  # noqa: E402  (a mesma regra do aviso do "cortar")

VERIFICADOR = AQUI.parent.parent / 'verificar-final' / 'verificar_final.py'
PY_BASE = '/Users/voce/Documents/IA/projetos/pad-cut-ai/.venv/bin/python'   # tem numpy (tremor)

DUR_MIN, DUR_MAX = 15.0, 90.0

# critério: (peso, descrição). Soma 10.
CRITERIOS = {
    'entregue_pronto': (3.0, 'final existe e o finalizar deu PRONTO (faltando/atrasadas/fora da área = 0)'),
    'verificador_ok': (2.0, 'verificador do vídeo final sem PROBLEMA (barras, tremor, congelado, pausa, pico, abertura)'),
    'gancho_no_quadro_0': (1.5, 'primeiro bloco de texto em t=0 (frase-gancho na tela desde o primeiro quadro)'),
    'termina_em_fim_de_frase': (1.5, 'a última palavra fecha frase (. ! ? …), ou depois dela só vem muleta ou frase nova'),
    'comeca_em_inicio_de_frase': (1.0, 'a primeira palavra abre frase (maiúscula, ou a palavra anterior na fala fecha frase)'),
    'duracao_ok': (1.0, 'duração entre %d e %d s' % (DUR_MIN, DUR_MAX)),
}


def jload(p):
    with open(p, encoding='utf-8') as fh:
        return json.load(fh)


def palavras_da_fonte(T, fid):
    """Palavras da transcrição Deepgram da fonte (para ver o que vem antes e depois do corte)."""
    tj = T / ('transcricao-%s.json' % fid)
    if not tj.is_file():
        return None
    d = jload(tj)
    try:
        alt = d['results']['channels'][0]['alternatives'][0]
        return alt['words']
    except (KeyError, IndexError):
        return None


def verificar(arq):
    if not VERIFICADOR.is_file():
        return None, ['verificador ausente']
    py = PY_BASE if os.path.exists(PY_BASE) else sys.executable
    r = subprocess.run([py, '-I', str(VERIFICADOR), '--json', arq], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       universal_newlines=True)
    try:
        j = json.loads(r.stdout.strip().split('\n')[-1])
        return not j['problemas'], j['problemas']
    except (ValueError, IndexError, KeyError):
        return None, ['verificador não rodou: ' + r.stderr[-200:]]


def pontuar(P, usar_verificador=True):
    P = Path(P)
    T = P / '_trabalho'
    picks = jload(T / 'picks.json')
    eds = {e['key']: e for e in jload(T / 'edicao.json')} if (T / 'edicao.json').is_file() else {}
    entregas = jload(T / 'entregas.json') if (T / 'entregas.json').is_file() else {}
    fontes_cache = {}
    cortes = []
    for pk in picks:
        key = pk['key']
        c = {'key': key, 'titulo': pk.get('title'), 'duracao': round(pk['duration'], 1), 'criterios': {}, 'notas': []}
        ent = entregas.get(key)
        if isinstance(ent, str):
            ent = {'out': ent, 'ok': True}
        final = ent and ent.get('out') and Path(ent['out']).is_file()
        c['criterios']['entregue_pronto'] = bool(final and ent.get('ok'))
        if ent and ent.get('problemas'):
            c['notas'] += ent['problemas']
        if usar_verificador and final:
            ok, probs = verificar(ent['out'])
            c['criterios']['verificador_ok'] = bool(ok)
            c['notas'] += probs
        else:
            c['criterios']['verificador_ok'] = False if not final else None
        blocos = (eds.get(key) or {}).get('blocos') or []
        c['criterios']['gancho_no_quadro_0'] = bool(blocos) and float(blocos[0].get('t', 99)) <= 0.05
        ws = [w['word'] for w in pk.get('words', [])]
        fid = pk.get('fonte')
        if fid not in fontes_cache:
            fontes_cache[fid] = palavras_da_fonte(T, fid)
        fonte = fontes_cache[fid]
        ult = pk['words'][-1] if ws else {}
        i_ult = ult.get('id_fim', ult.get('id'))
        if fonte and isinstance(i_ult, int):
            fecha = fecha_frase(ws[-1], fonte, i_ult)
        else:   # sem a transcrição da fonte, só a pontuação da última palavra
            fecha = bool(ws) and bool(FIM_DE_FRASE.search(ws[-1]))
        c['criterios']['termina_em_fim_de_frase'] = fecha
        if ws and not c['criterios']['termina_em_fim_de_frase']:
            c['notas'].append('termina em "%s"' % ' '.join(ws[-4:]))
        comeca = bool(ws) and ws[0][:1].isupper()
        if ws and not comeca:
            wid = pk['words'][0].get('id')
            if fonte and isinstance(wid, int) and 0 < wid <= len(fonte):
                ant = fonte[wid - 1]
                comeca = bool(FIM_DE_FRASE.search(ant.get('punctuated_word') or ant.get('word') or ''))
        c['criterios']['comeca_em_inicio_de_frase'] = comeca
        if ws and not comeca:
            c['notas'].append('começa em "%s"' % ' '.join(ws[:4]))
        c['criterios']['duracao_ok'] = DUR_MIN <= pk['duration'] <= DUR_MAX
        nota = 0.0
        for k, (peso, _) in CRITERIOS.items():
            v = c['criterios'].get(k)
            if v is None:   # não medido: não conta nem a favor nem contra
                nota += peso * 0.5
            elif v:
                nota += peso
        c['nota'] = round(nota, 1)
        cortes.append(c)
    media = round(sum(c['nota'] for c in cortes) / len(cortes), 2) if cortes else 0.0
    return {'projeto': str(P), 'cortes': cortes, 'media': media}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('projetos', nargs='+')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--sem-verificador', action='store_true')
    a = ap.parse_args()
    res = [pontuar(p, not a.sem_verificador) for p in a.projetos]
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return
    for r in res:
        print('\n%s — média %.2f/10' % (r['projeto'], r['media']))
        for c in r['cortes']:
            falhas = [k for k, v in c['criterios'].items() if v is False]
            print('  %4.1f  %-24s %5.1f s  %s' % (c['nota'], c['key'], c['duracao'], ('falhou: ' + ', '.join(falhas)) if falhas else 'tudo ok'))
            for n in c['notas'][:6]:
                print('        - ' + n)


if __name__ == '__main__':
    main()
