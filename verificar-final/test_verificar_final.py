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
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import verificar_final as vf  # noqa: E402

try:
    import numpy  # noqa: F401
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


if __name__ == '__main__':
    unittest.main()
