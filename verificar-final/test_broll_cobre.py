"""Prova de que a checagem de B-roll reprova barra, fundo aparecendo e caixa menor, e aprova imagem que cobre a área.

Rodar:  <python_base> -m unittest discover -s verificar-final -p "test_broll_cobre.py" -v   (precisa de numpy)
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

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

    def test_faixa_conta_a_partir_de_2_por_cento_da_altura_ou_da_largura(self):
        for lado, linhas, n in (('topo', lambda q: q, 10), ('base', lambda q: q[::-1], 10),
                                ('esquerda', lambda q: q.T, 6), ('direita', lambda q: q.T[::-1], 6)):
            q = imagem(); linhas(q)[:n] = 18
            self.assertEqual(bc.barras(q), [lado])
            q = imagem(); linhas(q)[:n - 1] = 18
            self.assertEqual(bc.barras(q), [], lado)

    def test_faixa_com_um_pouco_de_ruido_ainda_e_lisa(self):
        q = imagem(); q[:20, ::2] = 15; q[:20, 1::2] = 21   # desvio-padrão 3 em cada linha
        self.assertEqual(bc.barras(q), ['topo'])

    def test_faixa_pode_mudar_de_tom_ate_4_niveis(self):
        q = imagem(); q[:10] = 18; q[10:20] = 21
        self.assertEqual(bc.barras(q), ['topo'])
        q = imagem(); q[:10] = 18; q[10:20] = 24   # depois de 10 linhas o tom muda 6 níveis, sem degrau: não é barra
        self.assertEqual(bc.barras(q), [])

    def test_degrau_precisa_passar_de_12_niveis(self):
        q = np.full((480, 270), 118, np.uint8); q[:12] = 100
        self.assertEqual(bc.barras(q), ['topo'])
        q = np.full((480, 270), 109, np.uint8); q[:12] = 100
        self.assertEqual(bc.barras(q), [])

    def test_degrau_precisa_mudar_40_por_cento_da_linha(self):
        q = np.full((480, 270), 100, np.uint8); q[20:, :81] = 150   # depois da faixa, 30% de cada linha muda
        self.assertEqual(bc.barras(q), [])
        q = np.full((480, 270), 100, np.uint8); q[20:, :135] = 150   # 50%
        self.assertEqual(bc.barras(q), ['topo'])

    def test_faixa_lisa_com_mais_de_30_por_cento_da_altura_nao_e_barra(self):
        q = imagem(); q[:170] = 18
        self.assertEqual(bc.barras(q), [])


@unittest.skipIf(bc is None, 'sem numpy neste Python (rode com o python_base do Editor Amarelo)')
class Conferir(unittest.TestCase):
    """Quais quadros a checagem olha e quantos precisam ter a faixa, com os quadros escritos à mão: não precisa de vídeo."""

    def conferir(self, quadros, trecho=(0.0, 2.0, 'cheia')):
        with mock.patch.object(bc, 'quadro', side_effect=quadros) as self.quadro:
            return bc.conferir('v.mp4', [trecho])

    def test_olha_tres_quadros_a_30_50_e_70_por_cento_do_trecho(self):
        self.assertEqual(self.conferir([imagem()] * 3, (10.0, 20.0, 'cheia')), [])
        self.assertEqual([c[0] for c in self.quadro.call_args_list], [('v.mp4', 13.0), ('v.mp4', 15.0), ('v.mp4', 17.0)])

    def test_faixa_em_dois_dos_tres_quadros_reprova_e_em_um_so_nao(self):
        tarja = imagem(); tarja[:60] = 18
        self.assertIn('faixa lisa em topo (', self.conferir([tarja, imagem(), tarja])[0])
        self.assertEqual(self.conferir([imagem(), tarja, imagem()]), [])

    def test_tela_dividida_olha_so_a_metade_de_baixo(self):
        q = imagem(); q[242:] = 235; q[300:420, 40:230] = imagem(2)[300:420, 40:230]   # caixa menor na metade de baixo
        p = self.conferir([q] * 3, (0.0, 2.0, 'dividida'))
        self.assertIn('não cobre a metade de baixo: faixa lisa em topo, base, esquerda, direita (', p[0])
        self.assertEqual(self.conferir([q] * 3), ['B-roll 0.0–2.0 s não cobre a tela: faixa lisa em base (barra ou fundo aparecendo). '
                                                  'Use foto ou vídeo sem borda; o motor recorta para preencher'])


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
