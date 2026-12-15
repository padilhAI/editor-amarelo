"""Com o LUT, o cache de quadros da base tem um quadro por quadro da base.

14/12/2026: a base sai do motor com a base de tempo 1/2997003. Com o LUT (filter_complex) e sem `-fps_mode passthrough`,
o ffmpeg repetia o 1º quadro duas vezes: a imagem do corte ficava 2 quadros atrás da voz. Roda só com ffmpeg."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import amarelo

CUBO = 'LUT_3D_SIZE 2\n0 0 0\n1 0 0\n0 1 0\n1 1 0\n0 0 1\n1 0 1\n0 1 1\n1 1 1\n'


def ffmpeg(*args):
    r = subprocess.run([amarelo.exe('ffmpeg'), '-nostdin', '-v', 'error', '-y', *args], capture_output=True)
    if r.returncode != 0:
        raise AssertionError(r.stderr.decode(errors='replace')[-800:])


class QuadrosComLut(unittest.TestCase):
    def test_um_quadro_por_quadro_da_base(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / 'base').mkdir()
            ffmpeg('-f', 'lavfi', '-i', "color=c=black:s=64x64:r=2997003/100000:d=2,format=gray,geq=lum='mod(N*4\\,256)'",
                   '-f', 'lavfi', '-i', 'sine=d=2', '-c:v', 'libx264', '-bf', '2', '-pix_fmt', 'yuv420p', '-c:a', 'aac',
                   '-video_track_timescale', '2997003', str(d / 'base' / 'c1.mp4'))
            (d / 'lut.cube').write_text(CUBO, encoding='utf-8')
            pr = SimpleNamespace(T=d, lut=lambda: {'file': str(d / 'lut.cube'), 'opacidade': 0.8})
            n = amarelo.extrair_quadros(pr, 'c1')
            self.assertEqual(n, amarelo.quadros_do_video(d / 'base' / 'c1.mp4'))
            q = sorted((d / 'quadros' / 'c1' / 'base').glob('[0-9]*.jpg'))
            self.assertNotEqual(q[0].read_bytes(), q[1].read_bytes(), 'o 1º quadro saiu repetido')


if __name__ == '__main__':
    unittest.main()
