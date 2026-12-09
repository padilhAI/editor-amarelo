#!/usr/bin/env python3
"""Sincronia de áudio e imagem do vídeo final, medida contra a base (sem custo, ffmpeg + numpy).

A base 9:16 tem imagem e voz juntas, no mesmo relógio. O render refaz a imagem (estilo, legendas)
e remonta a voz à parte; se os dois relógios escorregam, a boca descola da fala (09/12/2026: até
460 ms aos 90 s num corte de 2 min). Esta checagem pega isso antes da entrega.

Como mede: em vários pontos do final, uma janela de alguns segundos é procurada na base duas vezes,
pelo envelope do áudio e pela energia de movimento da imagem. Cada busca diz de que instante da base
aquele trecho veio; a diferença entre as duas é a defasagem. Pontos em que a imagem não se parece
com a base (B-roll, tela cheia de outra imagem) ou em que o áudio é fraco ficam de fora.

Uso:
  sincronia.py FINAL BASE [--pausas AT:DUR,...] [--json]
  --pausas: silêncios inseridos no render, no tempo da base (o plan.pauses do motor).
Saída: código 0 = aprovado, 2 = reprovado (defasagem acima do limite em algum ponto confiável).
"""
import argparse
import json
import subprocess
import sys

import numpy as np

PASSO = 0.01          # s por amostra das curvas
LIMITE = 0.045        # s de defasagem a partir da qual a boca descola (cerca de 1,5 quadro)
JANELA = 3.0          # s de cada janela medida
BUSCA = 1.0           # s procurados para cada lado na base
CORR_VIDEO = 0.85     # abaixo disso a imagem do final não é a da base (B-roll, cartela)
CORR_AUDIO = 0.80
MIN_PONTOS = 3
MIN_RUINS = 2        # um defeito de montagem afeta vários pontos; um só ponto fora é medida duvidosa
MARGEM = 0.02        # o melhor encaixe tem de ganhar do segundo por isso (senão o trecho é ambíguo)


def _ff(arq, args):
    r = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', arq] + args + ['-'], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode(errors='replace')[-300:])
    return r.stdout


def curva_audio(arq):
    sr = int(round(1 / PASSO)) * 80
    x = np.frombuffer(_ff(arq, ['-map', '0:a:0', '-ac', '1', '-ar', str(sr), '-f', 'f32le']), np.float32)
    n = len(x) // 80
    return np.abs(x[:n * 80]).reshape(n, 80).mean(1)


def curva_video(arq, w=48, h=64):
    b = _ff(arq, ['-map', '0:v:0', '-vf', 'fps=%d,scale=%d:%d,format=gray' % (round(1 / PASSO), w, h),
                  '-f', 'rawvideo'])
    q = np.frombuffer(b, np.uint8).reshape(-1, h, w).astype(np.float32)
    return np.concatenate([[0.0], np.abs(np.diff(q, axis=0)).mean((1, 2))])


def _z(x):
    s = x.std()
    return (x - x.mean()) / s if s > 1e-9 else x * 0


def procurar(trecho, alvo):
    """Deslocamento (em amostras) em que trecho melhor encaixa em alvo, e a correlação nele."""
    n = len(trecho)
    if n < 10 or len(alvo) <= n:
        return 0, 0.0, 0.0
    a = _z(trecho)
    janelas = np.lib.stride_tricks.sliding_window_view(alvo, n)
    m = janelas.mean(1, keepdims=True)
    s = janelas.std(1, keepdims=True)
    s[s < 1e-9] = np.inf
    corr = (((janelas - m) / s) * a).mean(1)
    k = int(corr.argmax())
    longe = np.abs(np.arange(len(corr)) - k) > 5      # outro encaixe a mais de 50 ms
    vice = float(corr[longe].max()) if longe.any() else -1.0
    return k, float(corr[k]), float(corr[k]) - vice


def base_de(t, pausas):
    """Instante da base mostrado no tempo t do final (as pausas inseridas empurram o resto)."""
    antes = 0.0
    for at, dur in sorted(pausas):   # at no tempo da base; no final ela começa em at + pausas anteriores
        if t < at + antes:
            break
        if t < at + antes + dur:
            return None   # dentro de uma pausa: sem par na base
        antes += dur
    return t - antes


def medir(final, base, pausas=(), pontos=None):
    fa, fv, ba, bv = curva_audio(final), curva_video(final), curva_audio(base), curva_video(base)
    dur = min(len(fa), len(fv)) * PASSO
    if pontos is None:
        pontos = [dur * f for f in (0.05, 0.15, 0.25, 0.35, 0.45, 0.55, 0.65, 0.75, 0.85)]
    nj, nb = int(JANELA / PASSO), int(BUSCA / PASSO)
    medidas = []
    for t in pontos:
        tb = base_de(t, pausas)
        if tb is None or base_de(t + JANELA, pausas) != tb + JANELA or t + JANELA > dur:
            continue
        i, j = int(t / PASSO), int(tb / PASSO)
        lo = max(0, j - nb)
        ka, ca, ma = procurar(fa[i:i + nj], ba[lo:j + nj + nb])
        kv, cv, mv = procurar(fv[i:i + nj], bv[lo:j + nj + nb])
        m = {'t': round(t, 2), 'audio_corr': round(ca, 2), 'video_corr': round(cv, 2),
             'margem': round(min(ma, mv), 3), 'defasagem_ms': int(round((ka - kv) * PASSO * 1000))}
        m['confiavel'] = bool(ca >= CORR_AUDIO and cv >= CORR_VIDEO and min(ma, mv) >= MARGEM
                              and fa[i:i + nj].mean() > 1e-3)
        medidas.append(m)
    return medidas


def julgar(medidas):
    boas = [m for m in medidas if m['confiavel']]
    problemas, avisos = [], []
    ruins = [m for m in boas if abs(m['defasagem_ms']) > LIMITE * 1000]
    if len(ruins) >= MIN_RUINS:
        pior = max(ruins, key=lambda m: abs(m['defasagem_ms']))
        lado = 'adiantado' if pior['defasagem_ms'] > 0 else 'atrasado'
        problemas.append('áudio fora de sincronia com a imagem: %s %d ms em %.1f s (%d de %d pontos acima de %d ms: %s). '
                         'A voz remontada não segue o tempo da imagem da base; corrija a montagem do áudio no motor, '
                         'não o corte.' % (lado, abs(pior['defasagem_ms']), pior['t'], len(ruins), len(boas),
                                          LIMITE * 1000, ', '.join('%.0fs %+dms' % (m['t'], m['defasagem_ms']) for m in ruins)))
    if len(boas) < MIN_PONTOS:
        avisos.append('sincronia medida só em %d ponto(s) (imagem muito diferente da base); confira a boca à mão' % len(boas))
    return problemas, avisos


def pausas_arg(texto):
    out = []
    for p in filter(None, texto.split(',')):
        at, dur = p.split(':')
        out.append((float(at), float(dur)))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('final')
    ap.add_argument('base')
    ap.add_argument('--pausas', type=pausas_arg, default=[])
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    medidas = medir(a.final, a.base, a.pausas)
    problemas, avisos = julgar(medidas)
    if a.json:
        print(json.dumps({'problemas': problemas, 'avisos': avisos, 'medidas': medidas}, ensure_ascii=False))
    else:
        for m in medidas:
            print('%6.1fs  %+5d ms  áudio %.2f  imagem %.2f%s' % (m['t'], m['defasagem_ms'], m['audio_corr'],
                                                               m['video_corr'], '' if m['confiavel'] else '  (fora)'))
        for p in problemas:
            print('PROBLEMA', p)
        for p in avisos:
            print('AVISO', p)
        if not problemas:
            print('sincronia ok')
    sys.exit(2 if problemas else 0)


if __name__ == '__main__':
    main()
