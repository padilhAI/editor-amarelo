"""Prova de que a checagem de B-roll reprova barra, fundo aparecendo e caixa menor, e aprova imagem que cobre a área.

Rodar:  <python_base> -m unittest discover -s verificar-final -p "test_broll_cobre.py" -v   (precisa de numpy)
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import numpy as np
    import broll_cobre as bc  # noqa: E402
except ImportError:
    bc = None


def imagem(seed=1):
    return np.random.default_rng(seed).integers(0, 256, (480, 270)).astype(np.uint8)


@unittest.skipIf(bc is None, 'sem numpy neste Python (rode com o python_base do Editor Amarelo)')
class Barras(unittest.TestCase):
    def test_imagem_que_cobre_passa(self):
        self.assertEqual(bc.barras(imagem()), [])

    def test_tarja_em_cima_e_embaixo(self):
        q = imagem(); q[:60] = 18; q[-60:] = 18
        self.assertEqual(bc.barras(q), ['topo', 'base'])

    def test_barra_dos_lados(self):
        q = imagem(); q[:, :40] = 30; q[:, -40:] = 30
        self.assertEqual(bc.barras(q), ['esquerda', 'direita'])

    def test_caixa_menor_com_fundo_em_volta(self):
        q = np.full((480, 270), 235, np.uint8); q[120:360, 40:230] = imagem()[120:360, 40:230]
        self.assertEqual(bc.barras(q), ['topo', 'base', 'esquerda', 'direita'])

    def test_fundo_liso_atras_da_cabeca_passa(self):
        q = np.full((480, 270), 12, np.uint8)
        yy, xx = np.mgrid[:480, :270]
        cabeca = (yy - 200) ** 2 / 120 ** 2 + (xx - 135) ** 2 / 70 ** 2 < 1   # rosto no meio, fundo escuro em volta
        corpo = yy > 300
        q[cabeca | corpo] = imagem()[cabeca | corpo] // 2 + 60
        self.assertEqual(bc.barras(q), [])

    def test_ceu_em_degrade_passa(self):
        q = imagem()
        q[:150] = np.linspace(210, 150, 150).astype(np.uint8)[:, None]
        self.assertEqual(bc.barras(q), [])


@unittest.skipIf(bc is None or not shutil.which('ffmpeg'), 'sem numpy ou ffmpeg')
class NoVideoFinal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.v = os.path.join(cls.tmp, 'final.mp4')
        # 0-2 s: imagem cobrindo; 2-4 s: imagem com tarja; 4-6 s: tela dividida com a metade de baixo numa caixa menor
        cheio = 'testsrc2=s=1080x1920:r=30:d=2'
        tarja = 'testsrc2=s=1080x1200:r=30:d=2,pad=1080:1920:0:360:color=0x101010'
        divid = ('testsrc2=s=1080x1920:r=30:d=2[a];testsrc2=s=700x700:r=30:d=2,pad=1080:960:190:130:color=0xe8e8e8[b];'
                 '[a]crop=1080:960:0:0[c];[c][b]vstack')
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', cheio, '-f', 'lavfi', '-i', tarja,
                        '-filter_complex', divid + '[d];[0:v][1:v][d]concat=n=3:v=1:a=0', '-pix_fmt', 'yuv420p', cls.v], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_aprova_o_que_cobre(self):
        self.assertEqual(bc.conferir(self.v, [(0.0, 2.0, 'cheia')]), [])

    def test_reprova_tarja_e_caixa_menor(self):
        p = bc.conferir(self.v, [(2.0, 4.0, 'cheia'), (4.0, 6.0, 'dividida')])
        self.assertEqual(len(p), 2, p)
        self.assertIn('topo, base', p[0])
        self.assertIn('metade de baixo', p[1])

    def test_linha_de_comando(self):
        r = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'broll_cobre.py'),
                            self.v, '--trechos', '0-2,2-4:cheia', '--json'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn('2.0–4.0', r.stdout)


if __name__ == '__main__':
    unittest.main()
