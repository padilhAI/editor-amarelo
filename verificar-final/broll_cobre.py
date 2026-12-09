#!/usr/bin/env python3
"""B-roll cobrindo a área dele no vídeo final (sem custo, ffmpeg + numpy).

Foto ou vídeo de apoio entra preenchendo a tela cheia ou a metade de baixo da tela dividida: sem barra, sem fundo
liso aparecendo em volta e sem caixa menor (09/12/2026: fotos em tela dividida saíram numa caixa menor, com fundo
em volta). O motor já recorta para cobrir; esta checagem pega o que vem pronto da fonte (vídeo com tarja,
imagem com borda) e o que escapar do motor.

Como mede: em 3 quadros de cada trecho de B-roll, olha a área dele a partir de cada borda. Uma faixa de linhas (ou
colunas) lisas e da mesma cor, com pelo menos 2% da área, seguida de imagem com detalhe, é barra ou fundo aparecendo.
Céu ou fundo liso atrás da cabeça não reprovam: a faixa precisa ser uniforme de ponta a ponta e terminar num degrau
que muda a maior parte da linha seguinte.

Uso:
  broll_cobre.py FINAL --trechos A-B[:cheia|dividida],... [--json]
Saída: código 0 = aprovado, 2 = reprovado.
"""
import argparse
import json
import subprocess
import sys

import numpy as np

W, H = 270, 480          # quadro reduzido (1080x1920 / 4)
LISO = 4.0               # desvio-padrão máximo de uma linha lisa (0-255)
MESMA_COR = 4.0          # diferença máxima de média entre as linhas da faixa
DEGRAU = 12.0            # diferença para a cor da faixa que conta como imagem
DEGRAU_FRACAO = 0.4      # fração da linha seguinte que precisa mudar: a faixa termina num degrau largo
FAIXA_MIN = 0.02         # fração mínima da área ocupada pela faixa
METADE = H // 2 + 2      # a metade de baixo começa depois da linha da tela dividida


def barras(img):
    """Lados ('topo', 'base', 'esquerda', 'direita') em que a imagem (2D, cinza) tem faixa lisa seguida de detalhe."""
    img = np.asarray(img, dtype=np.float32)
    lados = []
    for nome, linhas in (('topo', img), ('base', img[::-1]), ('esquerda', img.T), ('direita', img.T[::-1])):
        n = len(linhas)
        m0, k = linhas[0].mean(), 0
        while k < n * 0.3 and linhas[k].std() < LISO and abs(linhas[k].mean() - m0) < MESMA_COR:
            k += 1
        if k >= max(3, n * FAIXA_MIN) and k + 4 < n and (np.abs(linhas[k:k + 4] - m0) > DEGRAU).mean() >= DEGRAU_FRACAO:
            lados.append(nome)
    return lados


def quadro(video, t):
    raw = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-ss', '%.3f' % t, '-i', video, '-frames:v', '1',
                          '-vf', 'scale=%d:%d' % (W, H), '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(H, W) if len(raw) == W * H else None


def conferir(video, trechos):
    problemas = []
    for a, b, tela in trechos:
        achados = []
        for f in (0.3, 0.5, 0.7):
            q = quadro(video, a + (b - a) * f)
            if q is None:
                continue
            achados.append(barras(q[METADE:] if tela == 'dividida' else q))
        lados = [x for x in ('topo', 'base', 'esquerda', 'direita') if sum(x in o for o in achados) >= 2]
        if lados:
            problemas.append('B-roll %.1f–%.1f s não cobre a %s: faixa lisa em %s (barra ou fundo aparecendo). '
                             'Use foto ou vídeo sem borda; o motor recorta para preencher'
                             % (a, b, 'metade de baixo' if tela == 'dividida' else 'tela', ', '.join(lados)))
    return problemas


def ler_trechos(txt):
    out = []
    for item in filter(None, txt.split(',')):
        faixa, _, tela = item.partition(':')
        a, b = faixa.split('-')
        out.append((float(a), float(b), tela or 'cheia'))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('video')
    ap.add_argument('--trechos', required=True)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    problemas = conferir(a.video, ler_trechos(a.trechos))
    if a.json:
        print(json.dumps({'problemas': problemas, 'avisos': []}, ensure_ascii=False))
    else:
        print('\n'.join(problemas) or 'B-roll cobre a área')
    return 2 if problemas else 0


if __name__ == '__main__':
    sys.exit(main())
