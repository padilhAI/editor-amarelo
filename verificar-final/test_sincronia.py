"""Prova de que a checagem de sincronia reprova áudio deslocado da imagem e aprova o vídeo em dia.

Rodar:  <python_base> -m unittest discover -s verificar-final -p "test_sincronia.py" -v   (precisa de numpy)
Os vídeos são sintéticos (base e finais de 20 s), criados numa pasta temporária e apagados no fim.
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
    import sincronia as sc  # noqa: E402
except ImportError:
    sc = None

DUR = 20
# imagem com velocidade irregular (a energia de movimento muda ao longo do tempo) e voz com envelope irregular
IMAGEM = ("testsrc2=s=1280x1920:r=30000/1001:d=%d,"
          "crop=1080:1920:'100+90*sin(1.7*t)*sin(0.53*t)':0" % DUR)
VOZ = "aevalsrc='0.4*sin(2*PI*300*t)*abs(sin(2*PI*1.7*t)*sin(2*PI*0.53*t))':s=48000:d=%d" % DUR


def ff(*args):
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y'] + list(args), check=True)


@unittest.skipIf(sc is None, 'sem numpy neste Python (rode com o python_base do Editor Amarelo)')
class TestSincronia(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix='sincronia-')
        cls.base = os.path.join(cls.d, 'base.mp4')
        ff('-f', 'lavfi', '-i', IMAGEM, '-f', 'lavfi', '-i', VOZ, '-c:v', 'libx264', '-preset', 'ultrafast',
           '-c:a', 'aac', '-shortest', cls.base)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def final(self, nome, filtro_audio):
        arq = os.path.join(self.d, nome)
        ff('-i', self.base, '-af', filtro_audio, '-c:v', 'copy', '-c:a', 'aac', '-t', str(DUR - 1), arq)
        return arq

    def test_em_dia_aprova(self):
        problemas, _ = sc.julgar(sc.medir(self.final('ok.mp4', 'anull'), self.base))
        self.assertEqual(problemas, [])

    def test_audio_adiantado_reprova(self):
        arq = self.final('adiantado.mp4', 'atrim=start=0.15,asetpts=PTS-STARTPTS')
        problemas, _ = sc.julgar(sc.medir(arq, self.base))
        self.assertTrue(problemas and 'adiantado' in problemas[0], problemas)

    def test_audio_atrasado_reprova(self):
        arq = self.final('atrasado.mp4', 'adelay=150:all=1')
        problemas, _ = sc.julgar(sc.medir(arq, self.base))
        self.assertTrue(problemas and 'atrasado' in problemas[0], problemas)

    def test_escorregamento_reprova(self):
        # o defeito de 09/12/2026: o áudio corre 0,5% mais rápido que a imagem (+100 ms aos 20 s)
        arq = self.final('escorrega.mp4', 'atempo=1.005')
        medidas = sc.medir(arq, self.base)
        problemas, _ = sc.julgar(medidas)
        self.assertTrue(problemas, medidas)
        confiaveis = [m for m in medidas if m['confiavel']]
        self.assertLess(confiaveis[0]['defasagem_ms'], confiaveis[-1]['defasagem_ms'])

    def test_pausa_inserida_mapeada(self):
        # o render insere 0,5 s de silêncio aos 8 s da base: com --pausas, os pontos depois dela continuam em dia
        arq = os.path.join(self.d, 'pausa.mp4')
        ff('-i', self.base, '-filter_complex',
           '[0:v]trim=0:8,setpts=PTS-STARTPTS[v1];[0:v]trim=8,setpts=PTS-STARTPTS[v2];'
           'color=black:s=1080x1920:r=30000/1001:d=0.5,format=yuv420p[vp];[v1][vp][v2]concat=n=3:v=1:a=0[v];'
           '[0:a]atrim=0:8,asetpts=PTS-STARTPTS[a1];[0:a]atrim=8,asetpts=PTS-STARTPTS[a2];'
           'anullsrc=r=48000:cl=stereo,atrim=0:0.5[ap];[a1][ap][a2]concat=n=3:v=0:a=1[a]',
           '-map', '[v]', '-map', '[a]', '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', arq)
        problemas, _ = sc.julgar(sc.medir(arq, self.base, pausas=[(8.0, 0.5)]))
        self.assertEqual(problemas, [])


def ponto(t, ms, confiavel=True):
    return {'t': t, 'defasagem_ms': ms, 'confiavel': confiavel, 'audio_corr': 0.95, 'video_corr': 0.95, 'margem': 0.1}


@unittest.skipIf(sc is None, 'sem numpy neste Python (rode com o python_base do Editor Amarelo)')
class Julgamento(unittest.TestCase):
    """O que a checagem decide com as medidas, escritas à mão: não precisa de vídeo."""
    EM_DIA = [ponto(1, 10), ponto(3, -10), ponto(5, 0)]

    def test_dois_pontos_acima_de_45_ms_reprovam_e_um_so_nao(self):
        problemas, avisos = sc.julgar(self.EM_DIA + [ponto(7, 50), ponto(9, 60)])
        self.assertIn('adiantado 60 ms em 9.0 s (2 de 5 pontos acima de 45 ms: 7s +50ms, 9s +60ms)', problemas[0])
        self.assertEqual(avisos, [])
        self.assertEqual(sc.julgar(self.EM_DIA + [ponto(7, 50)]), ([], []))

    def test_ate_40_ms_passa(self):
        self.assertEqual(sc.julgar([ponto(1, 40), ponto(3, -40), ponto(5, 40)]), ([], []))

    def test_diz_o_pior_ponto_e_se_o_audio_esta_atrasado(self):
        problemas, _ = sc.julgar([ponto(1, -50), ponto(3, -120), ponto(5, 10)])
        self.assertIn('atrasado 120 ms em 3.0 s', problemas[0])

    def test_ponto_nao_confiavel_nao_reprova(self):
        self.assertEqual(sc.julgar(self.EM_DIA + [ponto(7, 200, False), ponto(9, 200, False)]), ([], []))

    def test_menos_de_tres_pontos_confiaveis_avisa(self):
        _, avisos = sc.julgar([ponto(1, 10), ponto(3, 10), ponto(5, 10, False)])
        self.assertIn('só em 2 ponto(s)', avisos[0])

    def test_pausa_inserida_empurra_o_que_vem_depois(self):
        pausas = [(12.0, 1.0), (8.0, 0.5)]   # no final: de 8 a 8,5 s e de 12,5 a 13,5 s
        self.assertEqual([sc.base_de(t, pausas) for t in (5.0, 8.0, 8.25, 8.5, 10.0, 12.5, 13.0, 13.5, 14.0)],
                         [5.0, None, None, 8.0, 9.5, None, None, 12.0, 12.5])
        self.assertEqual(sc.base_de(5.0, ()), 5.0)


@unittest.skipIf(sc is None, 'sem numpy neste Python (rode com o python_base do Editor Amarelo)')
class Medida(unittest.TestCase):
    """O encaixe das curvas e o que torna um ponto confiável, com curvas escritas à mão: não precisa de vídeo."""

    def setUp(self):
        t = sc.np.arange(600) * sc.PASSO
        self.curva = sc.np.abs(sc.np.sin(2 * sc.np.pi * 1.7 * t) * sc.np.sin(2 * sc.np.pi * 0.53 * t)) + 0.3 * sc.np.sin(2 * sc.np.pi * 0.21 * t)

    def medir(self, encaixes, pontos=(5.0,), pausas=(), som=0.5):
        """`encaixes`: o que o procurar devolve, na ordem das chamadas (áudio e imagem de cada ponto)."""
        audio, imagem = sc.np.full(2000, som), sc.np.full(2000, 0.5)   # 20 s
        with mock.patch.object(sc, 'curva_audio', return_value=audio), mock.patch.object(sc, 'curva_video', return_value=imagem), \
                mock.patch.object(sc, 'procurar', side_effect=list(encaixes)) as procurar:
            return sc.medir('final.mp4', 'base.mp4', pausas, pontos and list(pontos)), procurar

    def test_procurar_acha_o_deslocamento_e_a_folga_para_o_segundo_encaixe(self):
        k, corr, margem = sc.procurar(self.curva[120:420], self.curva)
        self.assertEqual(k, 120)
        self.assertAlmostEqual(corr, 1.0, places=6)
        self.assertAlmostEqual(margem, 0.1044, places=4)   # o segundo encaixe só conta a mais de 50 ms do primeiro

    def test_segundo_encaixe_so_conta_a_mais_de_50_ms_do_primeiro(self):
        t = sc.np.arange(600) * sc.PASSO
        lenta = sc.np.sin(2 * sc.np.pi * 0.31 * t) + 0.6 * sc.np.sin(2 * sc.np.pi * 0.47 * t + 1) + 0.4 * sc.np.sin(2 * sc.np.pi * 0.83 * t + 2)
        self.assertAlmostEqual(sc.procurar(lenta[120:420], lenta)[2], 0.018, places=3)   # a 60 ms a curva lenta ainda encaixa em 98%

    def test_procurar_ignora_trecho_parado_na_base(self):
        self.assertEqual(sc.procurar(self.curva[120:420], sc.np.concatenate([sc.np.zeros(200), self.curva]))[0], 320)

    def test_procurar_pede_10_amostras_e_base_maior_que_o_trecho(self):
        self.assertEqual(sc.procurar(self.curva[120:129], self.curva), (0, 0.0, 0.0))
        self.assertEqual(sc.procurar(self.curva[120:130], self.curva)[0], 120)
        self.assertEqual(sc.procurar(self.curva[:300], self.curva[:300]), (0, 0.0, 0.0))

    def test_procurar_sem_segundo_encaixe_da_a_folga_inteira(self):
        k, corr, margem = sc.procurar(self.curva[3:303], self.curva[:306])
        self.assertEqual(k, 3)
        self.assertAlmostEqual(margem, corr + 1.0, places=6)

    def test_defasagem_e_a_diferenca_entre_o_encaixe_do_audio_e_o_da_imagem(self):
        medidas, procurar = self.medir([(106, 0.9, 0.5), (100, 0.9, 0.5)])
        self.assertEqual(medidas, [{'t': 5.0, 'audio_corr': 0.9, 'video_corr': 0.9, 'margem': 0.5, 'defasagem_ms': 60, 'confiavel': True}])
        self.assertEqual([(len(c.args[0]), len(c.args[1])) for c in procurar.call_args_list], [(300, 500), (300, 500)])   # 3 s em 5 s
        medidas, procurar = self.medir([(94, 0.9, 0.5), (100, 0.9, 0.5)], pontos=(0.5,))
        self.assertEqual(medidas[0]['defasagem_ms'], -60)
        self.assertEqual(len(procurar.call_args[0][1]), 450)   # a busca não sai do começo da base

    def test_ponto_so_e_confiavel_com_encaixe_firme_no_audio_e_na_imagem(self):
        for audio, imagem, confiavel in (((100, 0.80, 0.02), (100, 0.85, 0.02), True), ((100, 0.79, 0.5), (100, 0.9, 0.5), False),
                                         ((100, 0.9, 0.5), (100, 0.84, 0.5), False), ((100, 0.9, 0.019), (100, 0.9, 0.5), False),
                                         ((100, 0.9, 0.5), (100, 0.9, 0.019), False)):
            self.assertEqual(self.medir([audio, imagem])[0][0]['confiavel'], confiavel, (audio, imagem))

    def test_ponto_em_silencio_nao_e_confiavel(self):
        for som, confiavel in ((0.0, False), (0.0007, False), (0.0015, True)):
            self.assertEqual(self.medir([(100, 0.9, 0.5), (100, 0.9, 0.5)], som=som)[0][0]['confiavel'], confiavel, som)

    def test_sem_pontos_pedidos_mede_nove_ao_longo_do_video(self):
        medidas, _ = self.medir([(100, 0.9, 0.5)] * 18, pontos=None)
        self.assertEqual([m['t'] for m in medidas], [1.0, 3.0, 5.0, 7.0, 9.0, 11.0, 13.0, 15.0, 17.0])

    def test_janela_que_cruza_pausa_ou_passa_do_fim_nao_e_medida(self):
        medidas, _ = self.medir([(100, 0.9, 0.5)] * 6, pontos=(5.0, 8.2, 12.0, 17.0, 17.01), pausas=[(9.0, 1.0)])
        self.assertEqual([m['t'] for m in medidas], [5.0, 12.0, 17.0])


if __name__ == '__main__':
    unittest.main()
