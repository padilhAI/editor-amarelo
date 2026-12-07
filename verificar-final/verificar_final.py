#!/usr/bin/env python3
"""Verificador do vídeo final (sem custo, só ffmpeg/ffprobe; o tremor usa numpy se houver).

Transforma em checagem as preferências de vídeo que antes eram só texto:
sem barras pretas, sem tremor, sem imagem congelada, sem pausa longa, sem áudio estourado,
e a abertura com imagem desde o primeiro quadro.

Uso:
  verificar_final.py VIDEO [--json] [--sem-tremor] [--pausa-max 1.0] [--congelado-max 2.0] [--topo-livre 250]
Saída: lista de PROBLEMA/AVISO; código 0 = aprovado, 2 = reprovado.
Com --json imprime {"problemas": [...], "avisos": [...], "medidas": {...}}.

Ideia de origem: Lauren Tan (pstack /correct) — regra que só existe em texto o agente esquece;
vira checagem que falha, com mensagem que diz como corrigir.
"""
import argparse
import json
import re
import subprocess
import sys

LIMITES = {
    'barra_min': 0.02,        # faixa preta de 2% ou mais de um lado
    'barra_amostras': 0.6,    # em 60% ou mais das amostras
    'congelado_max': 2.0,     # s de imagem parada
    'pausa_max': 1.0,         # s de silêncio no meio do vídeo
    'pausa_ruido': -45,       # dB abaixo do qual conta como silêncio
    'pico_max': -0.1,         # dBTP: acima disso, estourado
    'pico_aviso': -1.0,       # dBTP: aviso
    'abertura_preta_max': 0.2,  # s de preto no começo
    'tremor_max': 1.2,        # px (em 270 de largura) de tremor de alta frequência
}


def rodar(cmd):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
                          encoding='utf-8', errors='replace')


def info(arq):
    j = json.loads(rodar(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', arq]).stdout)
    v = next(s for s in j['streams'] if s['codec_type'] == 'video')
    a = next((s for s in j['streams'] if s['codec_type'] == 'audio'), None)
    return int(v['width']), int(v['height']), float(j['format']['duration']), a is not None


def barras(arq, w, h, dur, topo_livre=0):
    """Faixas pretas fixas nas bordas (letterbox/pillarbox), por cropdetect em ~2 quadros/s. `topo_livre` (px num
    quadro de 1920 de altura) é a tarja do formato com título: até essa altura o preto no topo é do formato."""
    fps = min(2.0, 60.0 / max(dur, 1))
    r = rodar(['ffmpeg', '-nostdin', '-hide_banner', '-i', arq, '-vf',
               'fps=%.4f,cropdetect=limit=0.07:round=2:reset=1' % fps, '-an', '-f', 'null', '-'])
    lados = {'esquerda': 0, 'direita': 0, 'topo': 0, 'base': 0}
    n = 0
    for cw, ch, cx, cy in re.findall(r'crop=(\d+):(\d+):(\d+):(\d+)', r.stderr):
        cw, ch, cx, cy = int(cw), int(ch), int(cx), int(cy)
        n += 1
        if cx / w >= LIMITES['barra_min']:
            lados['esquerda'] += 1
        if (w - cx - cw) / w >= LIMITES['barra_min']:
            lados['direita'] += 1
        if cy / h - topo_livre / 1920.0 >= LIMITES['barra_min']:
            lados['topo'] += 1
        if (h - cy - ch) / h >= LIMITES['barra_min']:
            lados['base'] += 1
    if not n:
        return [], {'barras_amostras': 0}
    achados = [l for l, c in lados.items() if c / n >= LIMITES['barra_amostras']]
    return achados, {'barras_amostras': n, 'barras_por_lado': {l: round(c / n, 2) for l, c in lados.items()}}


def congelados(arq, maxs):
    r = rodar(['ffmpeg', '-nostdin', '-hide_banner', '-i', arq, '-vf', 'freezedetect=n=-60dB:d=%.2f' % maxs,
               '-an', '-f', 'null', '-'])
    ini = [float(x) for x in re.findall(r'freeze_start: ([\d.]+)', r.stderr)]
    dur = [float(x) for x in re.findall(r'freeze_duration: ([\d.]+)', r.stderr)]
    return list(zip(ini, dur + [None] * (len(ini) - len(dur))))


def audio(arq, dur, pausa_max):
    r = rodar(['ffmpeg', '-nostdin', '-hide_banner', '-i', arq, '-map', '0:a:0', '-af',
               'silencedetect=n=%ddB:d=%.2f,ebur128=peak=true' % (LIMITES['pausa_ruido'], pausa_max), '-f', 'null', '-'])
    ini = [float(x) for x in re.findall(r'silence_start: (-?[\d.]+)', r.stderr)]
    fim = [float(x) for x in re.findall(r'silence_end: ([\d.]+)', r.stderr)]
    pausas = []
    for i, s in enumerate(ini):
        e = fim[i] if i < len(fim) else dur
        if s > 0.3 and e < dur - 0.3:   # silêncio no começo/fim não é pausa de fala
            pausas.append((round(s, 2), round(e - s, 2)))
    picos = re.findall(r'Peak:\s*(-?inf|-?[\d.]+) dBFS', r.stderr)
    pico = None
    if picos:
        pico = -120.0 if 'inf' in picos[-1] else float(picos[-1])
    return pausas, pico


def abertura_preta(arq):
    r = rodar(['ffmpeg', '-nostdin', '-hide_banner', '-t', '3', '-i', arq, '-vf',
               'blackdetect=d=0.04:pic_th=0.98:pix_th=0.08', '-an', '-f', 'null', '-'])
    m = re.search(r'black_start:([\d.]+) black_end:([\d.]+)', r.stderr)
    if m and float(m.group(1)) <= 0.05:
        return float(m.group(2))
    return 0.0


def tremor(arq, dur, ignorar=()):
    """Tremor de alta frequência do enquadramento: deslocamento global quadro a quadro (correlação de fase,
    em 270x480 cinza), menos a média móvel de ~0,4 s (movimento intencional lento, como rampas de zoom,
    fica de fora). Trocas de plano (correlação fraca ou salto grande) são ignoradas, assim como os
    intervalos (início, fim) em segundos de `ignorar`, com 0,1 s de folga: B-roll e outros planos que
    não são o enquadramento do rosto."""
    try:
        import numpy as np
    except ImportError:
        return None, 'numpy ausente: tremor não medido'
    W, H = 270, 480
    t = min(dur, 90.0)
    p = subprocess.Popen(['ffmpeg', '-nostdin', '-v', 'error', '-t', '%.2f' % t, '-i', arq, '-vf',
                          'scale=%d:%d,format=gray' % (W, H), '-f', 'rawvideo', '-'], stdout=subprocess.PIPE)
    jan = np.outer(np.hanning(H), np.hanning(W))
    ant = None
    dx, dy, ok = [], [], []
    while True:
        b = p.stdout.read(W * H)
        if len(b) < W * H:
            break
        f = np.frombuffer(b, np.uint8).astype(np.float32)
        f = (f.reshape(H, W) - f.mean()) * jan
        F = np.fft.fft2(f)
        if ant is not None:
            R = F * np.conj(ant)
            R /= np.abs(R) + 1e-9
            c = np.real(np.fft.ifft2(R))
            iy, ix = np.unravel_index(np.argmax(c), c.shape)
            pico = c[iy, ix]
            sy = iy - H if iy > H // 2 else iy
            sx = ix - W if ix > W // 2 else ix
            dx.append(sx)
            dy.append(sy)
            ok.append(pico > 0.08 and abs(sx) < 20 and abs(sy) < 20)
        ant = F
    p.stdout.close()
    p.wait()
    if len(dx) < 10:
        return None, 'vídeo curto demais para medir tremor'
    dx, dy, ok = np.array(dx, float), np.array(dy, float), np.array(ok)
    if ignorar:
        tq = (np.arange(len(dx)) + 1) * t / (len(dx) + 1)
        for a, b in ignorar:
            ok &= ~((tq >= a - 0.1) & (tq <= b + 0.1))
    k = 11
    res = []
    for serie in (dx, dy):
        s = np.where(ok, serie, 0.0)
        media = np.convolve(s, np.ones(k) / k, mode='same')
        res.append(s - media)
    r = np.sqrt(res[0] ** 2 + res[1] ** 2)[ok]
    if not len(r):
        return None, 'sem trechos estáveis para medir tremor'
    return float(np.sqrt(np.mean(r ** 2))), None


def verificar(arq, sem_tremor=False, pausa_max=None, congelado_max=None, ignorar_tremor=(), topo_livre=0):
    pausa_max = pausa_max or LIMITES['pausa_max']
    congelado_max = congelado_max or LIMITES['congelado_max']
    w, h, dur, tem_audio = info(arq)
    problemas, avisos, medidas = [], [], {'largura': w, 'altura': h, 'duracao': round(dur, 2)}

    lados, mb = barras(arq, w, h, dur, topo_livre)
    medidas.update(mb)
    if lados:
        problemas.append('barras pretas (%s): o vídeo não preenche o quadro. Refaça o enquadramento cortando '
                         'as laterais em vez de encaixar com faixas.' % ', '.join(lados))

    cg = congelados(arq, congelado_max)
    medidas['congelados'] = cg
    for s, d in cg:
        problemas.append('imagem congelada a partir de %.1f s (%s s): quadro parado sem querer; confira o corte '
                         'ou a fonte nesse ponto.' % (s, '%.1f' % d if d else 'até o fim'))

    preto = abertura_preta(arq)
    medidas['abertura_preta_s'] = round(preto, 2)
    if preto > LIMITES['abertura_preta_max']:
        problemas.append('abertura preta de %.2f s: o primeiro quadro tem de mostrar o rosto e o gancho.' % preto)

    if tem_audio:
        pausas, pico = audio(arq, dur, pausa_max)
        medidas['pausas'] = pausas
        medidas['pico_dbtp'] = pico
        for s, d in pausas:
            problemas.append('pausa de %.1f s em %.1f s: silêncio longo no meio da fala; tire a pausa no corte.' % (d, s))
        if pico is not None and pico > LIMITES['pico_max']:
            problemas.append('áudio estourado: pico %.1f dBTP (máximo %.1f); baixe o ganho ou use limitador.' % (pico, LIMITES['pico_max']))
        elif pico is not None and pico > LIMITES['pico_aviso']:
            avisos.append('pico de áudio alto: %.1f dBTP (ideal até %.1f).' % (pico, LIMITES['pico_aviso']))
    else:
        problemas.append('vídeo sem áudio.')

    if not sem_tremor:
        tr, motivo = tremor(arq, dur, ignorar_tremor)
        medidas['tremor_px'] = None if tr is None else round(tr, 3)
        if tr is None:
            avisos.append(motivo)
        elif tr > LIMITES['tremor_max']:
            problemas.append('enquadramento tremido (%.2f px de tremor, máximo %.2f): suavize o acompanhamento do '
                             'rosto ou use enquadramento fixo.' % (tr, LIMITES['tremor_max']))
    return {'arquivo': arq, 'problemas': problemas, 'avisos': avisos, 'medidas': medidas}


def intervalos(texto):
    try:
        return tuple(tuple(float(x) for x in par.split('-')) for par in texto.split(',') if par.strip())
    except ValueError:
        raise argparse.ArgumentTypeError('use T0-T1,T0-T1 em segundos, ex. 3.2-5.0,9-10.5')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('video')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--sem-tremor', action='store_true')
    ap.add_argument('--pausa-max', type=float)
    ap.add_argument('--congelado-max', type=float)
    ap.add_argument('--ignorar-tremor', type=intervalos, default=(), metavar='T0-T1,...',
                    help='trechos em segundos fora da medida de tremor (B-roll), ex. 3.2-5.0,9-10.5')
    ap.add_argument('--topo-livre', type=float, default=0, metavar='PX',
                    help='altura (px em 1920) da tarja preta do formato com título, que não conta como barra')
    a = ap.parse_args()
    r = verificar(a.video, a.sem_tremor, a.pausa_max, a.congelado_max, a.ignorar_tremor, a.topo_livre)
    if a.json:
        print(json.dumps(r, ensure_ascii=False))
    else:
        print('%s — %s' % ('APROVADO' if not r['problemas'] else 'REPROVADO', a.video))
        for p in r['problemas']:
            print('  PROBLEMA: ' + p)
        for x in r['avisos']:
            print('  AVISO: ' + x)
        print('  medidas: ' + json.dumps(r['medidas'], ensure_ascii=False))
    sys.exit(2 if r['problemas'] else 0)


if __name__ == '__main__':
    main()
