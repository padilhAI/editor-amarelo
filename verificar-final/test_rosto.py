"""O rosto da abertura acha o rosto que domina o corte e reprova quando outro fica na tela por 1 s ou mais nos
primeiros 3 s. Estes testes exercitam o julgamento com assinaturas escritas à mão: não precisam de OpenCV, de modelo
nem de vídeo, só de numpy.

Rodar:  python3 -m unittest discover -s verificar-final -p "test_*.py" -v   (com numpy)
"""
import argparse
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rosto  # noqa: E402

try:
    import numpy
    SEM_NUMPY = None
except ImportError:
    SEM_NUMPY = 'sem numpy neste Python: o rosto da abertura não é julgado (rode com o python_base do Editor Amarelo)'

PRINCIPAL, OUTRA = 0, 1


def um(t, quem, nit=100.0):
    """Um rosto de `quem` no instante t. Cada quadro sai um pouco diferente, como no vídeo: a mesma pessoa dá
    semelhança de 0,92 entre dois quadros, e duas pessoas dão menos de 0,1."""
    e = numpy.zeros(8)
    e[quem] = 1.0
    e[2 + int(round(t * 4)) % 6] = 0.3
    return {'t': t, 'e': e / numpy.linalg.norm(e), 'nit': nit}


def varios(quem, de, ate, nit=100.0):
    """Um rosto por quadro, 4 quadros por segundo, de `de` (inclusive) até `ate` (exclusive), em segundos."""
    return [um(n / 4.0, quem, nit) for n in range(int(round(de * 4)), int(round(ate * 4)))]


@unittest.skipIf(SEM_NUMPY, SEM_NUMPY)
class Julgar(unittest.TestCase):
    def test_mesma_pessoa_do_comeco_ao_fim_passa(self):
        r = rosto.julgar(varios(PRINCIPAL, 0, 20))
        self.assertEqual((r['problemas'], r['avisos']), ([], []))
        self.assertEqual((r['medidas']['dominio'], r['medidas']['abertura_com_rosto'], r['medidas']['abertura_com_outro']), (1.0, 12, 0))

    def test_outra_pessoa_na_abertura_reprova(self):
        r = rosto.julgar(varios(OUTRA, 0, 2.75) + varios(PRINCIPAL, 2.75, 20))
        self.assertEqual(len(r['problemas']), 1)
        self.assertIn('abertura com outra pessoa: entre 0.00 e 2.75 s', r['problemas'][0])
        self.assertEqual(r['avisos'], [])

    def test_reprova_a_partir_de_um_segundo(self):
        quase = rosto.julgar(varios(OUTRA, 0, 0.75) + varios(PRINCIPAL, 0.75, 20))
        self.assertEqual((quase['problemas'], quase['avisos']), ([], []))
        um_segundo = rosto.julgar(varios(OUTRA, 0, 1.0) + varios(PRINCIPAL, 1.0, 20))
        self.assertEqual(len(um_segundo['problemas']), 1)

    def test_o_segundo_de_outro_rosto_nao_precisa_ser_seguido(self):
        r = rosto.julgar(varios(OUTRA, 0, 0.5) + varios(PRINCIPAL, 0.5, 2.0) + varios(OUTRA, 2.0, 2.5) + varios(PRINCIPAL, 2.5, 20))
        self.assertEqual(len(r['problemas']), 1)
        self.assertIn('entre 0.00 e 2.50 s', r['problemas'][0])

    def test_os_dois_na_tela_passa(self):
        r = rosto.julgar(varios(OUTRA, 0, 3) + varios(PRINCIPAL, 0, 20))
        self.assertEqual((r['problemas'], r['avisos']), ([], []))

    def test_outra_pessoa_depois_da_abertura_nao_entra(self):
        r = rosto.julgar(varios(PRINCIPAL, 0, 10) + varios(OUTRA, 10, 13) + varios(PRINCIPAL, 13, 20))
        self.assertEqual((r['problemas'], r['avisos']), ([], []))

    def test_trecho_de_broll_fica_fora(self):
        rostos = varios(OUTRA, 0, 2.75) + varios(PRINCIPAL, 2.75, 20)
        r = rosto.julgar(rostos, ignorar=((0.0, 2.6),))
        self.assertEqual((r['problemas'], r['avisos']), ([], []))
        self.assertEqual(r['medidas']['abertura_com_rosto'], 1)

    def test_corte_sem_rosto_dominante_so_avisa(self):
        r = rosto.julgar(varios(OUTRA, 0, 9) + varios(PRINCIPAL, 9, 20))
        self.assertEqual(r['problemas'], [])
        self.assertEqual(len(r['avisos']), 1)
        self.assertIn('nenhum rosto domina o corte (o mais frequente está em 55% dos quadros com rosto)', r['avisos'][0])

    def test_poucos_rostos_nao_da_veredito(self):
        r = rosto.julgar(varios(OUTRA, 0, 1.5) + varios(PRINCIPAL, 1.5, 2.75))
        self.assertEqual(r, {'problemas': [], 'avisos': [], 'medidas': {'rostos': 11}})
        self.assertEqual(rosto.julgar([]), {'problemas': [], 'avisos': [], 'medidas': {'rostos': 0}})

    def test_quadro_borrado_de_transicao_nao_conta(self):
        borrado = rosto.julgar(varios(OUTRA, 0, 1.25, nit=5.0) + varios(PRINCIPAL, 1.25, 20))
        self.assertEqual((borrado['problemas'], borrado['avisos']), ([], []))
        nitido = rosto.julgar(varios(OUTRA, 0, 1.25) + varios(PRINCIPAL, 1.25, 20))
        self.assertEqual(len(nitido['problemas']), 1)


class LinhaDeComando(unittest.TestCase):
    def test_intervalos(self):
        self.assertEqual(rosto.intervalos('1.0-2.5,9-10.5'), ((1.0, 2.5), (9.0, 10.5)))
        self.assertEqual(rosto.intervalos(''), ())
        with self.assertRaises(argparse.ArgumentTypeError):
            rosto.intervalos('um-dois')


if __name__ == '__main__':
    unittest.main()
