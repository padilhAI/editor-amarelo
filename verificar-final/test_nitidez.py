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

    def test_desfoque_comeca_onde_a_nitidez_cai_abaixo_da_metade(self):
        am = amostras(0, 10, borrado=[(4.0, 5.0)])
        for k in range(30, 40):   # de 3 a 4 s a nitidez já está em 40% da mediana
            am[k] = [40.0, 120.0]
        self.assertEqual(nt.julgar([(0, 10)], am)['desfoques'][0]['fonte'], [[3.0, 5.0]])

    def test_queda_a_30_por_cento_da_mediana_ja_e_desfoque(self):
        self.assertEqual(len(nt.julgar([(0, 10)], amostras(0, 10, borrado=[(3.0, 6.0)], valor=30.0))['desfoques']), 1)

    def test_desfoque_de_0_3_s_ja_conta(self):
        self.assertEqual(nt.julgar([(0, 10)], amostras(0, 10, borrado=[(3.0, 3.3)]))['desfoques'][0]['fonte'], [[3.0, 3.3]])

    def test_borda_pede_2_s_alem_do_trecho(self):
        r = nt.julgar([(0, 5), (8.12, 9.75)], {**amostras(0, 5), **amostras(8.2, 9.7, borrado=[(8.0, 9.4)])})
        self.assertEqual(sorted(r['bordas']), list(range(62, 82)))
        r = nt.julgar([(0, 5)], amostras(0, 5, borrado=[(4.0, 5.1)]))
        self.assertEqual(sorted(r['bordas']), list(range(51, 71)))

    def test_mede_no_rosto_com_metade_das_amostras_com_rosto_ou_mais(self):
        for sem_rosto, regiao in ((5, 'rosto'), (6, 'centro')):
            am = amostras(0, 0.9)
            for k in range(sem_rosto):
                am[k][0] = None
            self.assertEqual(nt.julgar([(0, 0.9)], am)['regiao'], regiao, sem_rosto)

    def test_poucas_amostras_ou_imagem_sem_detalhe_nao_dao_veredito(self):
        self.assertEqual(nt.julgar([(0, 0.1)], amostras(0, 0.1)), {'regiao': 'rosto', 'amostras': 2, 'desfoques': [], 'bordas': []})
        self.assertEqual(nt.julgar([(0, 10)], amostras(0, 10, nitida=0.0, valor=0.0))['desfoques'], [])

    def test_a_medida_e_relativa_a_mediana_do_corte(self):
        r = nt.julgar([(0, 10)], amostras(0, 10, nitida=0.8, borrado=[(4.0, 5.0)], valor=0.08))
        self.assertEqual(r['desfoques'][0]['fonte'], [[4.0, 5.0]])

    def test_nitidez_de_cada_quadro_e_a_mediana_dele_com_os_dois_vizinhos(self):
        am = amostras(0, 10)
        for k in (30, 31, 33):   # o quadro nítido solto em 3,2 s não interrompe o desfoque
            am[k] = [10.0, 30.0]
        self.assertEqual(nt.julgar([(0, 10)], am)['desfoques'][0]['fonte'], [[3.0, 3.3]])
        self.assertEqual(nt.julgar([(0, 10)], amostras(0, 10, borrado=[(0.1, 0.4)]))['desfoques'][0]['fonte'], [[0.1, 0.4]])

    def test_mediana_do_corte_com_numero_par_e_impar_de_amostras(self):
        for n, razao in ((20, 0.26), (21, 0.25)):
            am = {k: [50.0 if k in (6, 7, 8) else 100.0 + 10 * k, 300.0] for k in range(n)}
            self.assertEqual(nt.julgar([(0, (n - 1) / 10)], am)['desfoques'][0]['razao'], razao, n)

    def test_desfoque_na_ponta_do_corte_nao_passa_do_que_foi_medido(self):
        r = nt.julgar([(1, 6)], amostras(1, 6, borrado=[(1.0, 2.0)]))
        d = r['desfoques'][0]
        self.assertEqual((d['corte'], d['fonte'], d['toda']), ([0.0, 1.0], [[1, 2.0]], [[1, 2.0]]))
        self.assertEqual(r['bordas'], list(range(0, 10)))   # a medida além da borda não vai antes do zero da gravação
        d = nt.julgar([(1, 6)], amostras(1, 6, borrado=[(5.0, 6.1)]))['desfoques'][0]
        self.assertEqual((d['corte'], d['fonte'], d['toda']), ([4.0, 5.0], [[5.0, 6]], [[5.0, 6.1]]))
        d = nt.julgar([(1, 6)], amostras(1, 8, borrado=[(5.0, 6.6)]))['desfoques'][0]   # medido além do trecho: vai até 6,6 s
        self.assertEqual((d['fonte'], d['toda']), ([[5.0, 6]], [[5.0, 6.6]]))

    def test_desfoque_que_acaba_antes_do_fim_do_trecho_para_no_quadro_seguinte(self):
        d = nt.julgar([(0, 4.56)], amostras(0, 4.5, borrado=[(4.0, 4.45)]))['desfoques'][0]
        self.assertEqual(d['fonte'], [[4.0, 4.5]])

    def test_amostras_do_trecho_e_faixas_seguidas_a_medir(self):
        self.assertEqual(list(nt.grade(0.3, 0.7)), [3, 4, 5, 6, 7])
        self.assertEqual(list(nt.grade(8.12, 8.5)), [82, 83, 84, 85])
        self.assertEqual(nt.faixas([10, 3, 4, 9, 11, 4]), [(3, 4), (9, 11)])

    def test_desfoque_que_atravessa_a_emenda_e_um_aviso_so_com_os_dois_pedacos(self):
        tr = [(0, 4.56), (8.12, 10)]
        [d] = nt.julgar(tr, {**amostras(0, 4.5, borrado=[(4.0, 4.6)]), **amostras(8.2, 10, borrado=[(8.0, 8.5)])})['desfoques']
        self.assertEqual((d['corte'], d['fonte'], d['toda']), ([4.0, 4.94], [[4.0, 4.56], [8.12, 8.5]], [[4.0, 4.6], [8.12, 8.5]]))
        [d] = nt.julgar(tr, {**amostras(0, 4.5), **amostras(8.2, 10, borrado=[(8.0, 8.5)])})['desfoques']
        self.assertEqual((d['corte'], d['fonte'], d['toda']), ([4.56, 4.94], [[8.12, 8.5]], [[8.12, 8.5]]))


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
