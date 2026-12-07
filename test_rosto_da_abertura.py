"""O finalizar só confere o rosto da abertura quando o config tem "sface", e o corte que abre com outra pessoa de
propósito ("abre_com_outra_pessoa" no edicao.json) fica fora. Estes testes trocam a chamada do conferidor por uma
resposta escrita à mão: não precisam de OpenCV, de modelo nem de vídeo.

Rodar:  python3 -m unittest test_rosto_da_abertura -v
"""
import types
import unittest
from unittest import mock

import amarelo


def resposta(saida, erro=''):
    return types.SimpleNamespace(stdout=saida, stderr=erro, returncode=0)


class RostoDaAbertura(unittest.TestCase):
    def conferir(self, config, saida='', **k):
        """(resultado, chamadas ao conferidor) com o config dado e o conferidor respondendo `saida`."""
        with mock.patch.dict(amarelo.CFG, config, clear=True), \
                mock.patch.object(amarelo, 'python_base', return_value='python'), \
                mock.patch.object(amarelo, 'exe', return_value='ffmpeg'), \
                mock.patch.object(amarelo, 'run', return_value=resposta(saida)) as run:
            return amarelo.rosto_da_abertura('final.mp4', **k), run.call_args_list

    def test_sem_a_chave_no_config_nao_roda_e_nao_diz_nada(self):
        r, chamadas = self.conferir({})
        self.assertEqual((r, chamadas), (([], []), []))

    def test_corte_que_abre_com_outra_pessoa_de_proposito_nao_e_conferido(self):
        r, chamadas = self.conferir({'sface': 'modelo.onnx'}, aceita=True)
        self.assertEqual((r, chamadas), (([], []), []))

    def test_problema_do_conferidor_reprova_o_corte(self):
        r, chamadas = self.conferir({'sface': 'modelo.onnx'}, 'aviso do OpenCV\n{"problemas": ["abertura com outra pessoa: …"], "avisos": []}\n',
                                    sem_rosto=[(1.0, 2.5)])
        self.assertEqual(r, (['abertura com outra pessoa: …'], []))
        cmd = chamadas[0][0][0]
        self.assertEqual(cmd[cmd.index('--ignorar') + 1], '1.00-2.50')
        self.assertEqual((cmd[cmd.index('--modelo') + 1], cmd[-1]), ('modelo.onnx', 'final.mp4'))

    def test_sem_conseguir_conferir_segue_com_aviso(self):
        r, _ = self.conferir({'sface': 'modelo.onnx'}, '{"nao_conferido": "modelo de reconhecimento não encontrado: modelo.onnx"}\n')
        self.assertEqual(r, ([], ['rosto da abertura não conferido: modelo de reconhecimento não encontrado: modelo.onnx']))
        r, _ = self.conferir({'sface': 'modelo.onnx'}, 'Traceback (most recent call last):\n  erro\n')
        self.assertEqual(r[0], [])
        self.assertIn('a conferência do rosto da abertura não rodou', r[1][0])


if __name__ == '__main__':
    unittest.main()
