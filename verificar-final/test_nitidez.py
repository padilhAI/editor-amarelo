"""Prova de que a checagem de nitidez da fonte acusa a perda de foco nos trechos do corte, com o tempo no corte e na
gravação, e não acusa quadro solto, queda leve nem o trecho nítido.

Rodar:  python3 -m unittest discover -s verificar-final -p "test_nitidez.py" -v   (precisa de numpy; o vídeo, de ffmpeg)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import numpy  # noqa: F401
    import nitidez as nt  # noqa: E402
except ImportError:
    nt = None


def amostras(a, b, nitida=100.0, borrado=(), valor=10.0, rosto=True):
    """{k: [rosto, centro]} de a a b s da fonte; nos intervalos `borrado` a nitidez cai a `valor`."""
    out = {}
    for k in range(int(round(a * 10)), int(round(b * 10)) + 1):
        v = valor if any(x <= k / 10 < y for x, y in borrado) else nitida
        out[k] = [v if rosto else None, v * 3]
    return out


@unittest.skipIf(nt is None, 'sem numpy neste Python (rode com o python_base do Editor Amarelo)')
class Julgamento(unittest.TestCase):
    def test_trecho_nitido_passa(self):
        self.assertEqual(nt.julgar([(0, 10)], amostras(0, 10))['desfoques'], [])

    def test_desfoque_no_meio_do_trecho(self):
        r = nt.julgar([(0, 10)], amostras(0, 10, borrado=[(4.0, 5.0)]))
        self.assertEqual(len(r['desfoques']), 1)
        d = r['desfoques'][0]
        self.assertEqual((d['corte'], d['fonte'], d['toda']), ([4.0, 5.0], [[4.0, 5.0]], [[4.0, 5.0]]))
        self.assertEqual(d['razao'], 0.1)
        self.assertEqual(r['regiao'], 'rosto')

    def test_tempo_no_corte_segue_a_ordem_dos_trechos(self):
        # o corte abre com 20-22 s da fonte e depois vem 4-8 s; o desfoque está em 6-7 s da fonte
        r = nt.julgar([(20, 22), (4, 8)], {**amostras(20, 22), **amostras(4, 8, borrado=[(6.0, 7.0)])})
        self.assertEqual(r['desfoques'][0]['corte'], [4.0, 5.0])
        self.assertEqual(r['desfoques'][0]['fonte'], [[6.0, 7.0]])

    def test_quadro_solto_e_desfoque_curto_nao_contam(self):
        self.assertEqual(nt.julgar([(0, 10)], amostras(0, 10, borrado=[(3.0, 3.1)]))['desfoques'], [])   # 1 quadro
        self.assertEqual(nt.julgar([(0, 10)], amostras(0, 10, borrado=[(3.0, 3.2)]))['desfoques'], [])   # 0,2 s

    def test_queda_leve_nao_e_desfoque(self):
        self.assertEqual(nt.julgar([(0, 10)], amostras(0, 10, borrado=[(3.0, 6.0)], valor=40.0))['desfoques'], [])

    def test_desfoque_na_borda_pede_medida_alem_do_trecho_e_diz_ate_onde_vai(self):
        tr = [(0, 5), (8.12, 9.75)]
        r = nt.julgar(tr, {**amostras(0, 5), **amostras(8.2, 9.7, borrado=[(8.0, 9.4)])})
        d = r['desfoques'][0]
        self.assertEqual(d['fonte'], [[8.12, 9.4]])   # pega desde a borda do trecho
        self.assertEqual(d['corte'], [5.0, 6.28])
        self.assertIn(81, r['bordas'])
        self.assertIn(62, r['bordas'])
        r = nt.julgar(tr, {**amostras(0, 5), **amostras(6.2, 9.7, borrado=[(7.3, 9.4)])})
        self.assertEqual(r['desfoques'][0]['toda'], [[7.3, 9.4]])   # na gravação começa antes do trecho

    def test_sem_rosto_mede_o_centro(self):
        r = nt.julgar([(0, 10)], amostras(0, 10, borrado=[(4.0, 5.0)], rosto=False))
        self.assertEqual(r['regiao'], 'centro')
        self.assertEqual(r['desfoques'][0]['fonte'], [[4.0, 5.0]])


@unittest.skipIf(nt is None or not shutil.which('ffmpeg'), 'sem numpy ou ffmpeg')
class NoVideo(unittest.TestCase):
    """Vídeo sintético de 6 s com desfoque (boxblur) de 2 a 3 s."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.v = os.path.join(cls.tmp, 'fonte.mp4')
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=640x360:r=30:d=6',
                        '-vf', "boxblur=8:2:enable='between(t,2,3)'", '-pix_fmt', 'yuv420p', cls.v], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_acusa_o_desfoque(self):
        d = nt.conferir(self.v, [(0.0, 6.0)])['desfoques']
        self.assertEqual(len(d), 1, d)
        self.assertAlmostEqual(d[0]['fonte'][0][0], 2.0, delta=0.15)
        self.assertAlmostEqual(d[0]['fonte'][0][1], 3.0, delta=0.15)

    def test_trechos_nitidos_passam(self):
        self.assertEqual(nt.conferir(self.v, [(3.5, 6.0), (0.0, 1.5)])['desfoques'], [])

    def test_mede_alem_do_trecho_e_guarda_no_cache(self):
        cache = os.path.join(self.tmp, 'cache.json')
        r = nt.conferir(self.v, [(4.0, 5.5), (1.0, 2.5)], cache)
        d = r['desfoques'][0]
        self.assertAlmostEqual(d['corte'][0], 2.5, delta=0.15)   # 1,5 s do 1º trecho + 1 s do 2º
        self.assertEqual(d['fonte'][0][1], 2.5)
        self.assertAlmostEqual(d['toda'][0][1], 3.0, delta=0.15)
        self.assertGreater(r['medidas_agora'], 0)
        with open(cache, encoding='utf-8') as f:
            self.assertIn('amostras', json.load(f))
        self.assertEqual(nt.conferir(self.v, [(4.0, 5.5), (1.0, 2.5)], cache)['medidas_agora'], 0)

    def test_linha_de_comando(self):
        r = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'nitidez.py'),
                            self.v, '--trechos', '0-6', '--json'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(len(json.loads(r.stdout)['desfoques']), 1)


if __name__ == '__main__':
    unittest.main()
