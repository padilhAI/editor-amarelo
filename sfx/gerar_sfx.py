#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Gera os efeitos sonoros do Editor Amarelo por síntese (ruído filtrado, senos e envelopes), sem usar gravação de
ninguém: os arquivos .wav desta pasta saem daqui e podem ser distribuídos junto com a ferramenta.

  python gerar_sfx.py [pasta de saída]     (precisa de numpy; o resultado é sempre o mesmo, as sementes são fixas)

Cada som cumpre um papel do estilo: bloco (entrada da palavra grande), cartao (entrada do cartão grafite), numero
(troca de palavra no cartão), check (sino de confirmação), digita (texto sendo digitado), pausa (queda grave na pausa
preta) e papel (chicote curto). O volume e o instante do ataque de cada um estão em sfx.json.
"""
import sys
import wave
from pathlib import Path

import numpy as np

SR = 48000


def passa_faixa(x, fc, q):
    """Filtro de estado variável (passa-faixa) com frequência central variando amostra a amostra."""
    y = np.zeros(len(x))
    baixo = faixa = 0.0
    f = 2 * np.sin(np.pi * np.minimum(fc, SR / 6.5) / SR)
    for i in range(len(x)):
        baixo += f[i] * faixa
        alto = x[i] - baixo - faixa / q
        faixa += f[i] * alto
        y[i] = faixa
    return y


def curva(t, pontos):
    """Interpolação geométrica (em frequência) entre pontos (tempo, valor)."""
    ts, vs = zip(*pontos)
    return np.exp(np.interp(t, ts, np.log(vs)))


def envelope(t, pico, subida, descida, forma=1.5):
    return np.where(t < pico, np.exp(-((pico - t) / subida) ** 2), np.exp(-((np.maximum(t - pico, 0)) / descida) ** forma))


def pontas(y, entrada=0.003, saida=0.02):
    n = len(y)
    a, b = int(entrada * SR), int(saida * SR)
    g = np.ones(n)
    if a:
        g[:a] = np.linspace(0, 1, a)
    if b:
        g[-b:] *= np.linspace(1, 0, b)
    return y * g


def nivel(estereo, pico_db):
    return estereo * (10 ** (pico_db / 20) / np.abs(estereo).max())


def sopro(dur, pico, freqs, q, subida, descida, ar, semente):
    """Sopro de ar (swoosh): ruído em passa-faixa que sobe e desce de frequência, mais uma camada de ar por cima."""
    rng = np.random.default_rng(semente)
    n = int(dur * SR)
    t = np.arange(n) / SR
    corpo = passa_faixa(rng.standard_normal(n), curva(t, freqs), q)
    env = envelope(t, pico, subida, descida)
    lados = []
    for k in (1, 2):   # o ar é diferente em cada lado: dá largura sem estragar o mono
        r = np.random.default_rng(semente * 10 + k).standard_normal(n)
        agudo = passa_faixa(r, curva(t, [(tt, f * 2.4) for tt, f in freqs]), 0.8)
        lados.append(corpo / np.abs(corpo).max() + ar * agudo / np.abs(agudo).max())
    return np.stack([pontas(l * env) for l in lados], axis=1)


def clique(semente=5):
    rng = np.random.default_rng(semente)
    n = int(0.30 * SR)
    t = np.arange(n) / SR
    y = (0.9 * np.sin(2 * np.pi * 1450 * t) * np.exp(-t / 0.045) + 0.5 * np.sin(2 * np.pi * 2300 * t + 0.5) * np.exp(-t / 0.020)
         + 0.25 * np.sin(2 * np.pi * 760 * t) * np.exp(-t / 0.060))
    estalo = passa_faixa(rng.standard_normal(n), np.full(n, 3200.0), 0.9) * np.exp(-t / 0.004)
    y = y + 0.5 * estalo / np.abs(estalo).max()
    y = pontas(y, 0.0006, 0.03)
    return np.stack([y, y], axis=1)


def sino(dur=1.7):
    n = int(dur * SR)
    t = np.arange(n) / SR
    y = np.zeros(n)
    for inicio, nota, forca in ((0.0, 1568.0, 0.8), (0.11, 2093.0, 1.0)):   # duas notas subindo
        tt = np.maximum(t - inicio, 0)
        liga = (t >= inicio) * np.minimum(tt / 0.004, 1)
        for parcial, amp, cauda in ((1.0, 1.0, 0.36), (2.0, 0.32, 0.22), (2.76, 0.24, 0.15), (4.07, 0.10, 0.09)):
            y += forca * amp * liga * np.sin(2 * np.pi * nota * parcial * tt) * np.exp(-tt / cauda)
    y = pontas(y, 0.001, 0.2)
    return np.stack([y, np.roll(y, 9)], axis=1)   # 0,2 ms de diferença entre os lados


def digitacao(dur=8.7, semente=11):
    rng = np.random.default_rng(semente)
    n = int(dur * SR)
    y = np.zeros((n, 2))
    m = int(0.012 * SR)
    tt = np.arange(m) / SR
    pos = 0.0
    while pos < dur - 0.02:
        centro = rng.uniform(7000, 12000)
        toque = passa_faixa(rng.standard_normal(m), np.full(m, centro), 1.1) * np.exp(-tt / 0.0014)
        toque = toque / np.abs(toque).max() + 0.22 * np.sin(2 * np.pi * rng.uniform(2200, 3000) * tt) * np.exp(-tt / 0.003)
        forca = rng.uniform(0.5, 1.0)
        lado = rng.uniform(0.35, 0.65)
        i = int(pos * SR)
        y[i:i + m, 0] += forca * (1 - lado) * 2 * toque[:n - i]
        y[i:i + m, 1] += forca * lado * 2 * toque[:n - i]
        pos += rng.uniform(0.038, 0.074)
    return y


def queda_grave(dur=3.0, semente=7):
    """Batida grave seca no começo e um sub que cresce por baixo (a pausa preta usa o primeiro 1,1 s)."""
    rng = np.random.default_rng(semente)
    n = int(dur * SR)
    t = np.arange(n) / SR
    # batida: seno que cai de 190 para 55 Hz em poucos centésimos, com um sopro grave junto
    fb = 55 + (190 - 55) * np.exp(-t / 0.045)
    batida = np.sin(2 * np.pi * np.cumsum(fb) / SR) * np.minimum(t / 0.035, 1) ** 2 * np.exp(-np.maximum(t - 0.05, 0) / 0.16)
    sopro_grave = passa_faixa(rng.standard_normal(n), np.full(n, 260.0), 0.7) * np.exp(-t / 0.07) * np.minimum(t / 0.02, 1)
    batida = batida + 0.35 * sopro_grave / np.abs(sopro_grave).max()
    # sub: 72 Hz descendo devagar para 46 Hz, crescendo até ~1,7 s; o 2º harmônico aparece em alto-falante de celular
    fs = 46 + (72 - 46) * np.exp(-t / 0.9)
    fase = 2 * np.pi * np.cumsum(fs) / SR
    cresce = np.interp(t, [0.0, 0.15, 1.7, 2.2, 2.7], [0.0, 0.22, 0.62, 0.45, 0.0])
    sub = (np.sin(fase) + 0.30 * np.sin(2 * fase) + 0.10 * np.sin(3 * fase)) * cresce
    y = pontas(np.tanh(1.15 * (batida + sub)), 0.002, 0.3)
    return np.stack([y, y], axis=1)


SONS = {
    # nome: (função que gera, pico do arquivo em dB)
    'bloco': (lambda: sopro(0.57, 0.18, [(0.0, 1900), (0.18, 4700), (0.57, 2500)], 1.3, 0.066, 0.109, 0.35, 1), -1.0),
    'cartao': (lambda: sopro(0.57, 0.20, [(0.0, 1700), (0.20, 6200), (0.57, 2900)], 1.1, 0.0725, 0.172, 0.5, 2), -6.5),
    'numero': (clique, -0.5),
    'check': (sino, -8.6),
    'digita': (digitacao, -5.0),
    'pausa': (queda_grave, -0.5),
    'papel': (lambda: sopro(1.02, 0.33, [(0.0, 1500), (0.33, 3300), (1.02, 2100)], 1.5, 0.125, 0.23, 0.25, 3), -1.3),
}


def gravar(arq, estereo):
    pcm = (np.clip(estereo, -1, 1) * 32767).astype('<i2')
    with wave.open(str(arq), 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


if __name__ == '__main__':
    saida = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent
    saida.mkdir(parents=True, exist_ok=True)
    for nome, (fazer, pico_db) in SONS.items():
        som = nivel(fazer(), pico_db)
        gravar(saida / (nome + '.wav'), som)
        print('%-7s %.2f s, ataque em %.3f s' % (nome, len(som) / SR, np.abs(som).max(axis=1).argmax() / SR))
