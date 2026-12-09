"""B-roll de foto ou vídeo, de qualquer proporção, cobre a área dele por padrão: tela cheia (1080x1920) ou metade de
baixo da tela dividida (1080x960), sem barra, fundo aparecendo ou caixa menor. Roda com ffmpeg, sem motor nem rede.
A imagem extraída é medida com a checagem do finalizar (verificar-final/broll_cobre.py)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import amarelo
from test_estilo_laranja import ProjFalso, corte

sys.path.insert(0, str(Path(__file__).resolve().parent / 'verificar-final'))
try:
    import numpy as np
    import broll_cobre
except ImportError:
    broll_cobre = None


def ff(*args):
    r = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', *args], capture_output=True)
    if r.returncode != 0:
        raise AssertionError(r.stderr.decode(errors='replace')[-600:])
    return r.stdout


class BrollCobre(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        cls.retrato, cls.quadrada, cls.paisagem = d / 'retrato.png', d / 'quadrada.jpg', d / 'paisagem.mp4'
        ff('-f', 'lavfi', '-i', 'testsrc2=s=600x1200', '-frames:v', '1', str(cls.retrato))
        ff('-f', 'lavfi', '-i', 'testsrc2=s=800x800', '-frames:v', '1', str(cls.quadrada))
        ff('-f', 'lavfi', '-i', 'testsrc2=s=1920x1080:r=30:d=3', '-pix_fmt', 'yuv420p', str(cls.paisagem))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def plano(self, brolls):
        ed = {'key': 'c1', 'blocos': [{'t': 0, 'cima': 'Fui mostrar', 'grande': 'pros sócios'}], 'brolls': brolls}
        with tempfile.TemporaryDirectory() as p:
            return amarelo.montar_plano(ProjFalso('laranja', p), ed, corte())

    def extrair(self, b):
        """Primeiro quadro do B-roll como o motor tira (entrada e filtro do plano): (largura, altura, cinza)."""
        out = Path(self.tmp.name) / 'q.png'
        ff(*b['entrada'], '-vf', b['vf'], '-frames:v', '1', str(out))
        wh = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=width,height', '-of', 'csv=p=0', str(out)],
                            capture_output=True, text=True).stdout.strip()
        raw = ff('-i', str(out), '-vf', 'scale=270:-2', '-f', 'rawvideo', '-pix_fmt', 'gray', '-')
        return wh, raw

    def conferir(self, b, wh_esperado):
        wh, raw = self.extrair(b)
        self.assertEqual(wh, wh_esperado)
        if broll_cobre:
            q = np.frombuffer(raw, np.uint8).reshape(-1, 270)
            self.assertEqual(broll_cobre.barras(q), [])

    def test_foto_retrato_cobre_a_tela_cheia(self):
        plano, erros, _, _ = self.plano([{'t': 1.0, 'ate': 2.2, 'arquivo': str(self.retrato)}])
        self.assertEqual(erros, [])
        b = plano['brolls']['b1']
        self.assertIn('-loop', b['entrada'])            # foto: quadro parado pelo tempo do B-roll, sem "de"
        self.conferir(b, '1080,1920')

    def test_foto_quadrada_cobre_a_metade_de_baixo(self):
        plano, erros, _, _ = self.plano([{'t': 1.0, 'ate': 2.2, 'arquivo': str(self.quadrada), 'tela': 'dividida'}])
        self.assertEqual(erros, [])
        self.assertEqual(plano['pics'][0]['tela'], 'dividida')
        self.conferir(plano['brolls']['b1'], '1080,960')

    def test_video_paisagem_cobre_tela_cheia_e_metade(self):
        for tela, wh in (('cheia', '1080,1920'), ('dividida', '1080,960')):
            plano, erros, _, _ = self.plano([{'t': 1.0, 'ate': 2.2, 'de': 0.5, 'arquivo': str(self.paisagem), 'tela': tela}])
            self.assertEqual(erros, [])
            self.conferir(plano['brolls']['b1'], wh)

    def test_tela_invalida_explica(self):
        _, erros, _, _ = self.plano([{'t': 1.0, 'ate': 2.2, 'arquivo': str(self.retrato), 'tela': 'caixa'}])
        self.assertTrue(any('"tela"' in e for e in erros), erros)


if __name__ == '__main__':
    unittest.main()
