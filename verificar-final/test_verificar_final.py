"""Prova de que cada checagem do verificador falha no defeito que ela promete pegar (e passa no vídeo limpo).

Rodar:  python3 -m unittest discover -s verificar-final -p "test_*.py" -v   (com numpy, para o tremor)
(a partir desta pasta; o Python precisa de numpy para o teste de tremor). Os vídeos são sintéticos, de poucos
segundos, criados numa pasta temporária e apagados no fim.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import verificar_final as vf  # noqa: E402

try:
    import numpy
    SEM_NUMPY = None
except ImportError:
    SEM_NUMPY = 'sem numpy neste Python: tremor não é medido (rode com o python_base do Editor Amarelo)'

W, H, DUR = 540, 960, 6
# quadro fixo com textura (para a correlação de fase) e uma panorâmica lenta, como um enquadramento normal
FONTE = 'testsrc2=s=%dx%d:r=30:d=0.04,loop=loop=-1:size=1,trim=duration=%d,setpts=N/30/TB' % (W * 2, H * 2, DUR)
LIMPO = 'crop=%d:%d:%d+t*4:%d,scale=1080:1920' % (W * 2 - 60, H * 2 - 100, 20, 40)
FALA = "aevalsrc='0.3*sin(2*PI*220*t)*(0.6+0.4*sin(2*PI*3*t))':s=48000:d=%d" % DUR


def ff(*args):
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y'] + list(args), check=True)


class TestVerificador(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix='verificar-final-')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def gerar(self, nome, vf_extra='', af=None, video_src=FONTE):
        out = os.path.join(self.d, nome + '.mp4')
        filtro = LIMPO + (',' + vf_extra if vf_extra else '')
        ff('-f', 'lavfi', '-i', video_src, '-f', 'lavfi', '-i', af or FALA, '-vf', filtro,
           '-af', 'alimiter=limit=0.7', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '23',
           '-c:a', 'aac', '-b:a', '160k', '-ac', '2', '-shortest', out)
        return out

    def problemas(self, arq):
        return ' | '.join(vf.verificar(arq)['problemas'])

    def test_limpo_passa(self):
        r = vf.verificar(self.gerar('limpo'))
        self.assertEqual(r['problemas'], [], r)

    def test_barras_pretas(self):
        arq = self.gerar('barras', 'scale=1080:1500,pad=1080:1920:0:210:black')
        self.assertIn('barras pretas', self.problemas(arq))

    def test_tarja_do_formato_com_titulo(self):
        arq = self.gerar('tarja', 'scale=1080:1670,pad=1080:1920:0:250:black')
        self.assertIn('barras pretas (topo)', self.problemas(arq))
        self.assertEqual(vf.verificar(arq, topo_livre=250)['problemas'], [])
        maior = self.gerar('tarja-maior', 'scale=1080:1520,pad=1080:1920:0:400:black')
        self.assertIn('barras pretas (topo)', ' | '.join(vf.verificar(maior, topo_livre=250)['problemas']))

    @unittest.skipIf(SEM_NUMPY, SEM_NUMPY)
    def test_tremor(self):
        arq = self.gerar('tremido', 'crop=1040:1850:20+8*sin(n*2.3)+6*sin(n*5.1):35+8*cos(n*1.7)+6*sin(n*4.3),scale=1080:1920')
        self.assertIn('tremido', self.problemas(arq))

    @unittest.skipIf(SEM_NUMPY, SEM_NUMPY)
    def test_tremor_so_no_trecho_ignorado_passa(self):
        tr = r'*between(t\,2\,4)'
        arq = self.gerar('broll-tremido', 'crop=1040:1850:20+(8*sin(n*2.3)+6*sin(n*5.1))%s:35+(8*cos(n*1.7)+6*sin(n*4.3))%s,'
                         'scale=1080:1920' % (tr, tr))
        self.assertIn('tremido', self.problemas(arq))
        r = vf.verificar(arq, ignorar_tremor=((2.0, 4.0),))
        self.assertEqual(r['problemas'], [], r)

    def test_intervalos_da_linha_de_comando(self):
        self.assertEqual(vf.intervalos('3.2-5,9-10.5'), ((3.2, 5.0), (9.0, 10.5)))

    def test_imagem_congelada(self):
        arq = self.gerar('congelado', "select='lt(t,1)+gte(t,4)',setpts=N/30/TB,tpad=stop_mode=clone:stop_duration=0,"
                                      "loop=loop=90:size=1:start=30")
        self.assertIn('imagem congelada', self.problemas(arq))

    def test_pausa_longa(self):
        af = "aevalsrc='0.3*sin(2*PI*220*t)*(lt(t,2)+gte(t,4))':s=48000:d=%d" % DUR
        self.assertIn('pausa de', self.problemas(self.gerar('pausa', af=af)))

    def test_audio_estourado(self):
        out = os.path.join(self.d, 'estourado.mp4')
        ff('-i', self.gerar('base-estouro'), '-c:v', 'copy', '-af', 'volume=15dB', '-c:a', 'aac', '-b:a', '160k', out)
        self.assertIn('estourado', self.problemas(out))

    def test_abertura_preta(self):
        arq = self.gerar('abertura', 'tpad=start_duration=0.6:color=black,trim=0:%d' % DUR)
        self.assertIn('abertura preta', self.problemas(arq))


def saida(texto):
    """O que o ffmpeg escreveria: as funções de medida leem só o stderr."""
    return mock.patch.object(vf, 'rodar', return_value=types.SimpleNamespace(stderr=texto, stdout=''))


def cortes(*crops):
    return saida('\n'.join('[Parsed_cropdetect_1 @ 0x0] x1:0 crop=%d:%d:%d:%d' % c for c in crops))


class TestMedidas(unittest.TestCase):
    """Os limites de cada medida, com a saída do ffmpeg escrita à mão: não precisa de vídeo."""

    def test_barra_de_cada_lado(self):
        for lado, crop in (('esquerda', (1040, 1920, 40, 0)), ('direita', (1040, 1920, 0, 0)),
                           ('topo', (1080, 1880, 0, 40)), ('base', (1080, 1880, 0, 0))):
            with cortes(crop):
                self.assertEqual(vf.barras('v.mp4', 1080, 1920, 10)[0], [lado])

    def test_barra_conta_a_partir_de_2_por_cento(self):
        for crop in ((980, 1000, 20, 0), (980, 1000, 0, 0), (1000, 980, 0, 20), (1000, 980, 0, 0)):   # 2% exatos
            with cortes(crop):
                self.assertEqual(len(vf.barras('v.mp4', 1000, 1000, 10)[0]), 1, crop)
        with cortes((1048, 1920, 32, 0)):   # 3%
            self.assertEqual(vf.barras('v.mp4', 1080, 1920, 10)[0], ['esquerda'])
        for crop in ((1064, 1920, 16, 0), (1064, 1920, 0, 0), (1080, 1882, 0, 38), (1080, 1882, 0, 0)):   # 1,5% e 1,98%
            with cortes(crop):
                self.assertEqual(vf.barras('v.mp4', 1080, 1920, 10)[0], [], crop)

    def test_barra_conta_em_60_por_cento_das_amostras_ou_mais(self):
        com, sem = [(1000, 1840, 40, 40)], [(1080, 1920, 0, 0)]   # barra dos quatro lados
        with cortes(*(com * 3 + sem * 2)):
            self.assertEqual(vf.barras('v.mp4', 1080, 1920, 10)[0], ['esquerda', 'direita', 'topo', 'base'])
        with cortes(*(com * 2 + sem * 3)):
            self.assertEqual(vf.barras('v.mp4', 1080, 1920, 10)[0], [])
        with cortes(*(com + sem * 2)):
            self.assertEqual(vf.barras('v.mp4', 1080, 1920, 10)[1],
                             {'barras_amostras': 3, 'barras_por_lado': dict.fromkeys(('esquerda', 'direita', 'topo', 'base'), 0.33)})

    def test_sem_amostra_nao_ha_barra(self):
        with saida(''):
            self.assertEqual(vf.barras('v.mp4', 1080, 1920, 10), ([], {'barras_amostras': 0}))

    def test_barras_amostra_2_quadros_por_segundo_e_no_maximo_60_no_video_longo(self):
        for dur, fps in ((10, 'fps=2.0000,'), (120, 'fps=0.5000,')):
            with saida('') as rodar:
                vf.barras('v.mp4', 1080, 1920, dur)
            self.assertIn(fps, ' '.join(rodar.call_args[0][0]))

    def test_silencio_so_e_pausa_no_meio_do_video(self):
        texto = ('silence_start: 0.2\nsilence_end: 1.5 | silence_duration: 1.3\n'      # começa a menos de 0,3 s do começo
                 'silence_start: 0.556\nsilence_end: 1.789 | silence_duration: 1.233\n'
                 'silence_start: 4\nsilence_end: 9.5 | silence_duration: 5.5\n'
                 'silence_start: 4\nsilence_end: 9.8 | silence_duration: 5.8\n'        # acaba a menos de 0,3 s do fim
                 'silence_start: 8.5\n')                                               # vai até o fim do arquivo
        with saida(texto) as rodar:
            pausas, pico = vf.audio('v.mp4', 10.0, 1.0)
        self.assertEqual((pausas, pico), ([(0.56, 1.23), (4.0, 5.5)], None))
        self.assertIn('silencedetect=n=-45dB:d=1.00,', ' '.join(rodar.call_args[0][0]))

    def test_pico_e_o_ultimo_que_o_ffmpeg_diz_e_silencio_total_vira_menos_120(self):
        with saida('    Peak:       -inf dBFS\n    Peak:       -3.2 dBFS\n    Peak:       -0.7 dBFS\n'):
            self.assertEqual(vf.audio('v.mp4', 10.0, 1.0), ([], -0.7))
        with saida('    Peak:       -inf dBFS\n'):
            self.assertEqual(vf.audio('v.mp4', 10.0, 1.0), ([], -120.0))

    def test_preto_so_conta_colado_no_comeco(self):
        for texto, preto in (('black_start:0 black_end:0.6 black_duration:0.6', 0.6), ('black_start:0.05 black_end:0.4', 0.4),
                             ('black_start:0.06 black_end:0.4', 0.0), ('black_start:1.5 black_end:2.5', 0.0), ('', 0.0)):
            with saida(texto):
                self.assertEqual(vf.abertura_preta('v.mp4'), preto, texto)

    def test_congelado_sem_fim_vai_ate_o_fim_do_video(self):
        with saida('freeze_start: 1.5\nfreeze_duration: 2.5\nfreeze_end: 4\nfreeze_start: 7.25\n') as rodar:
            self.assertEqual(vf.congelados('v.mp4', 2.0), [(1.5, 2.5), (7.25, None)])
        self.assertIn('freezedetect=n=-60dB:d=2.00', rodar.call_args[0][0])

    def test_tremor_mede_no_maximo_90_s_e_diz_quando_nao_da_para_medir(self):
        ffmpeg = mock.Mock(stdout=mock.Mock(read=mock.Mock(return_value=b'')))
        with mock.patch.object(vf.subprocess, 'Popen', return_value=ffmpeg) as popen:
            self.assertEqual(vf.tremor('v.mp4', 200.0), (None, 'vídeo curto demais para medir tremor'))
        self.assertEqual(popen.call_args[0][0][4:8], ['-t', '90.00', '-i', 'v.mp4'])
        with mock.patch.dict(sys.modules, {'numpy': None}):
            self.assertEqual(vf.tremor('v.mp4', 200.0), (None, 'numpy ausente: tremor não medido'))


def quadros(posicoes, semente=1):
    """Um quadro cinza de 270x480 por posição (x, y), como o ffmpeg entrega ao tremor: a mesma textura, deslocada."""
    textura = numpy.random.default_rng(semente).integers(0, 256, (480, 270)).astype(numpy.uint8)
    return [numpy.roll(textura, (y, x), axis=(0, 1)).tobytes() for x, y in posicoes]


@unittest.skipIf(SEM_NUMPY, SEM_NUMPY)
class TestTremor(unittest.TestCase):
    """O que conta como tremor, com 30 quadros escritos à mão (3 s): não precisa de vídeo."""
    VAI_E_VEM_NO_MEIO = [(3 * (n % 2) if 10 <= n <= 20 else 0, 0) for n in range(30)]   # treme de 1,1 a 2,0 s

    def tremor(self, qs, dur=3.0, ignorar=()):
        ffmpeg = mock.Mock(stdout=mock.Mock(read=mock.Mock(side_effect=qs + [b''])))
        with mock.patch.object(vf.subprocess, 'Popen', return_value=ffmpeg):
            return vf.tremor('v.mp4', dur, ignorar)

    def test_parado_nao_treme_e_panoramica_lenta_quase_nada(self):
        self.assertEqual(self.tremor(quadros([(0, 0)] * 30)), (0.0, None))
        for px, py in ((1, 0), (0, 1), (2, -1)):
            self.assertLess(self.tremor(quadros([(px * n, py * n) for n in range(30)]))[0], 0.5, (px, py))

    def test_vai_e_vem_de_3_px_treme_nos_dois_eixos(self):
        for px, py, esperado in ((3, 0, 3.218), (0, 3, 3.218), (-3, -2, 3.868), (1, 0, 1.073)):
            tr, motivo = self.tremor(quadros([(px * (n % 2), py * (n % 2)) for n in range(30)]))
            self.assertAlmostEqual(tr, esperado, places=2, msg=(px, py))
            self.assertIsNone(motivo)

    def test_troca_de_plano_e_salto_de_20_px_ficam_de_fora(self):
        self.assertEqual(self.tremor(quadros([(0, 0)] * 15) + quadros([(0, 0)] * 15, semente=2)), (0.0, None))
        for salto in ((20, 0), (0, 20), (-20, 0), (0, -20)):
            self.assertEqual(self.tremor(quadros([(0, 0)] * 15 + [salto] * 15)), (0.0, None), salto)
        for salto in ((19, 0), (0, 19)):
            self.assertGreater(self.tremor(quadros([(0, 0)] * 15 + [salto] * 15))[0], 3.0, salto)

    def test_quadro_que_mal_parece_o_anterior_fica_de_fora(self):
        a, b = (numpy.random.default_rng(semente).integers(0, 256, (480, 270)) for semente in (1, 2))
        for parte, conta in ((0.14, True), (0.065, False)):   # quanto do quadro 15 é a imagem anterior, deslocada 3 px
            qs = quadros([(0, 0)] * 30)
            qs[15] = (parte * numpy.roll(a, 3, axis=1) + (1 - parte) * b).astype(numpy.uint8).tobytes()
            self.assertEqual(self.tremor(qs)[0] > 0, conta, parte)

    def test_trecho_ignorado_fica_de_fora_com_0_1_s_de_folga(self):
        qs = quadros(self.VAI_E_VEM_NO_MEIO)
        self.assertAlmostEqual(self.tremor(qs)[0], 1.83, places=2)
        self.assertEqual(self.tremor(qs, ignorar=((1.17, 1.93),)), (0.0, None))
        for sobra in ((1.25, 1.93), (1.17, 1.85)):   # 0,15 s de um lado já deixa tremor fora do trecho ignorado
            self.assertGreater(self.tremor(qs, ignorar=(sobra,))[0], 0.5, sobra)

    def test_tempo_dos_quadros_vai_ate_90_s_no_video_longo(self):
        self.assertEqual(self.tremor(quadros(self.VAI_E_VEM_NO_MEIO), dur=200.0, ignorar=((32.0, 61.0),)), (0.0, None))

    def test_sem_quadro_estavel_ou_com_menos_de_11_quadros_nao_mede(self):
        self.assertEqual(self.tremor(quadros(self.VAI_E_VEM_NO_MEIO), ignorar=((0.0, 3.0),)), (None, 'sem trechos estáveis para medir tremor'))
        self.assertEqual(self.tremor(quadros([(140 * (n % 2), 0) for n in range(30)])), (None, 'sem trechos estáveis para medir tremor'))
        self.assertEqual(self.tremor(quadros([(0, 0)] * 10)), (None, 'vídeo curto demais para medir tremor'))
        self.assertEqual(self.tremor(quadros([(0, 0)] * 12)), (0.0, None))


class TestDecisao(unittest.TestCase):
    """O que o verificador decide com cada medida, com as medidas trocadas por valores escolhidos."""

    def verificar(self, pico=-3.0, tremor=(0.5, None), preto=0.0, congelados=(), **k):
        with mock.patch.object(vf, 'info', return_value=(1080, 1920, 10.0, True)), \
                mock.patch.object(vf, 'barras', return_value=([], {})), \
                mock.patch.object(vf, 'congelados', return_value=list(congelados)) as self.congelados, \
                mock.patch.object(vf, 'abertura_preta', return_value=preto), \
                mock.patch.object(vf, 'audio', return_value=([], pico)) as self.audio, \
                mock.patch.object(vf, 'tremor', return_value=tremor):
            return vf.verificar('v.mp4', **k)

    def test_medidas_dentro_do_limite_passam(self):
        r = self.verificar()
        self.assertEqual((r['problemas'], r['avisos']), ([], []))

    def test_pico_acima_de_menos_0_1_estoura_e_acima_de_menos_1_avisa(self):
        for pico, problema, aviso in ((-0.08, True, False), (-0.1, False, True), (-0.15, False, True), (-0.7, False, True),
                                      (-1.0, False, False), (-1.5, False, False)):   # o ffmpeg dá o pico com uma casa
            r = self.verificar(pico=pico)
            self.assertEqual((['estourado' in p for p in r['problemas']], ['pico de áudio alto' in a for a in r['avisos']]),
                             ([True] * problema, [True] * aviso), pico)

    def test_tremor_acima_de_1_2_px_reprova(self):
        r = self.verificar(tremor=(1.5, None))
        self.assertIn('enquadramento tremido (1.50 px de tremor, máximo 1.20)', r['problemas'][0])
        self.assertEqual(r['medidas']['tremor_px'], 1.5)
        self.assertEqual(self.verificar(tremor=(1.0, None))['problemas'], [])

    def test_tremor_que_nao_deu_para_medir_vira_aviso(self):
        r = self.verificar(tremor=(None, 'vídeo curto demais para medir tremor'))
        self.assertEqual((r['problemas'], r['avisos']), ([], ['vídeo curto demais para medir tremor']))
        self.assertIsNone(r['medidas']['tremor_px'])

    def test_abertura_preta_acima_de_0_2_s_reprova(self):
        self.assertIn('abertura preta de 0.30 s', self.verificar(preto=0.3)['problemas'][0])
        for preto in (0.15, 0.2):   # 6 quadros a 30 por segundo dão 0,2 s exatos
            self.assertEqual(self.verificar(preto=preto)['problemas'], [], preto)

    def test_imagem_congelada_diz_quanto_dura_ou_que_vai_ate_o_fim(self):
        problemas = self.verificar(congelados=[(3.0, 2.5), (8.0, None)])['problemas']
        self.assertIn('imagem congelada a partir de 3.0 s (2.5 s)', problemas[0])
        self.assertIn('imagem congelada a partir de 8.0 s (até o fim', problemas[1])

    def test_pausa_de_1_s_e_congelado_de_2_s_quando_ninguem_diz_outro_limite(self):
        self.verificar()
        self.audio.assert_called_once_with('v.mp4', 10.0, 1.0)
        self.congelados.assert_called_once_with('v.mp4', 2.0)
        self.verificar(pausa_max=0.5, congelado_max=3.0)
        self.audio.assert_called_once_with('v.mp4', 10.0, 0.5)
        self.congelados.assert_called_once_with('v.mp4', 3.0)


if __name__ == '__main__':
    unittest.main()
