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


if __name__ == '__main__':
    unittest.main()
