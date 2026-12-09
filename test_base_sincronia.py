"""A base 9:16 fica no relógio da fala: com muitos trechos curtos, a imagem não escorrega em relação à voz.

O motor remonta a voz da fonte com a duração exata de cada trecho; a imagem vem da base. Se a base dá a cada trecho
o número de quadros que a entrada render (e o concat espera o mais longo entre imagem e som), cada emenda soma até um
quadro e a boca descola da voz (09/12/2026: +0,6 s no fim de um corte de 33 trechos). Roda só com ffmpeg."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from enquadramento import render

FPS = 30000 / 1001
MOD = 200   # a fonte grava o número do quadro no cinza (0..199)
# 12 trechos curtos, cada um começando no meio de um quadro da fonte e com duração fracionária em quadros
SPANS = [((40 * i + 3 + .5) / FPS, (40 * i + 3 + .5 + 14 + f) / FPS)
         for i, f in enumerate([.45, .3, .7, .45, .2, .6, .45, .35, .55, .4, .65, .45])]


def ffmpeg(*args):
    r = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', *args], capture_output=True)
    if r.returncode != 0:
        raise AssertionError(r.stderr.decode(errors='replace')[-800:])
    return r.stdout


class BaseNoRelogioDaFala(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        src, out = d / 'fonte.mkv', d / 'base.mkv'
        ffmpeg('-f', 'lavfi', '-i', f"color=c=black:s=32x32:r=30000/1001:d=20,format=gray,geq=lum='mod(N\\,{MOD})'",
               '-f', 'lavfi', '-i', 'sine=f=440:d=20:sample_rate=48000', '-c:v', 'ffv1', '-c:a', 'pcm_s16le', str(src))
        clip = {'spans': [{'start': a, 'end': b} for a, b in SPANS]}
        ins = []
        for a, b in SPANS:   # a mesma busca de entrada do _render_base
            ins += ['-ss', f'{a:.4f}', '-t', f'{b - a:.4f}', '-i', str(src)]
        grafo = ';'.join(render.timeline_parts(clip, FPS) + ['[cv]fps=30000/1001[vout]', '[ca]aresample=48000[aout]'])
        ffmpeg(*ins, '-filter_complex', grafo, '-map', '[vout]', '-map', '[aout]', '-c:v', 'ffv1', '-c:a', 'pcm_s16le', str(out))
        raw = ffmpeg('-i', str(out), '-fps_mode', 'passthrough', '-f', 'rawvideo', '-pix_fmt', 'gray', '-')
        cls.quadros = [sum(raw[k:k + 1024]) / 1024 for k in range(0, len(raw), 1024)]
        pcm = ffmpeg('-i', str(out), '-map', '0:a', '-ac', '1', '-ar', '48000', '-f', 's16le', '-')
        cls.dur_audio = len(pcm) / 2 / 48000
        cls.fala = sum(b - a for a, b in SPANS)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def erros_por_trecho(self):
        """Para o 3º quadro de cada trecho: quadro da fonte mostrado menos o que a fala daquele instante pede (em quadros)."""
        erros, c = [], 0.0
        for a, b in SPANS:
            m = round(c * FPS) + 2
            pedido = (a + m / FPS - c) * FPS
            mostrado = round(self.quadros[m])
            mostrado += round((pedido - mostrado) / MOD) * MOD
            erros.append(mostrado - pedido)
            c += b - a
        return erros

    def test_imagem_nao_escorrega_nas_emendas(self):
        erros = self.erros_por_trecho()
        self.assertLessEqual(max(abs(e) for e in erros), 1.0, 'quadros de atraso por trecho: ' + ' '.join('%+.2f' % e for e in erros))

    def test_quadros_e_voz_com_a_duracao_da_fala(self):
        self.assertEqual(len(self.quadros), round(self.fala * FPS))
        self.assertAlmostEqual(self.dur_audio, self.fala, delta=0.005)


if __name__ == '__main__':
    unittest.main()
