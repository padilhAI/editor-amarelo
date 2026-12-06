"""Plano do estilo laranja montado a partir do edicao.json. Roda sem vídeo, sem motor e sem rede."""
import tempfile
import unittest
from pathlib import Path

import amarelo

FALA = ('Fui mostrar pros sócios o produto. Precisa de pelo menos um milhão de reais. '
        'Teve que construir tudo aqui. É isso.').split()


class ProjFalso:
    def __init__(self, estilo, pasta):
        self.P = Path(pasta)
        self.T = self.P / '_trabalho'
        self.T.mkdir(parents=True, exist_ok=True)
        self.fonte = self.P / 'fonte.mp4'
        self.fonte.write_bytes(b'')
        self.pj = {'estilo': estilo, 'fontes': {'f': {'source': str(self.fonte), 'video': {'duration': 600.0}}}}
        self.perfil = {}

    def estilo(self):
        return self.pj['estilo']

    def fonte_id(self):
        return 'f'

    def lut(self):
        return None


def corte():
    ws = [{'word': w, 'start': round(i * 0.4, 2), 'end': round(i * 0.4 + 0.35, 2)} for i, w in enumerate(FALA)]
    return {'key': 'c1', 'title': 'Teste', 'fonte': 'f', 'duration': ws[-1]['end'] + 0.3, 'words': ws}


class EstiloLaranja(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def plano(self, ed, estilo='laranja'):
        return amarelo.montar_plano(ProjFalso(estilo, self.tmp.name), dict({'key': 'c1'}, **ed), corte())

    def test_bloco_largo_laranja_com_check_e_cartao_com_rotulos(self):
        ed = {'blocos': [{'t': 0, 'cima': 'Fui mostrar', 'grande': 'pros sócios', 'baixo': 'o produto.'},
                         {'t': 6.0, 'cima': 'Teve que', 'grande': 'construir', 'baixo': 'tudo aqui.', 'check': True}],
              'cartoes': [{'t': 2.4, 'antes': ['Precisa de', 'pelo menos'], 'grande': 'um milhão', 'depois': 'de reais.'}]}
        plano, erros, _, _ = self.plano(ed)
        self.assertEqual(erros, [])
        self.assertEqual(plano['style'], 'laranja')
        self.assertNotIn('color', plano['locks'][0])            # laranja, não branca
        self.assertTrue(plano['locks'][1]['check'])
        estados = plano['cards'][0]['states']
        self.assertEqual([[(l['text'], l['cls']) for l in e['lines']] for e in estados],
                         [[('Precisa de', 'label')], [('pelo menos', 'label')], [('um milhão', 'big')],
                          [('um milhão', 'big'), ('de reais.', 'label')]])
        self.assertIn({'t': 2.4, 'kind': 'ring'}, plano['fx'])  # onda antes do cartão

    def test_broll_da_propria_gravacao_e_clarao(self):
        ed = {'blocos': [{'t': 0, 'cima': 'Fui mostrar', 'grande': 'pros sócios'}],
              'brolls': [{'t': 1.0, 'ate': 2.6, 'de': 92.0, 'clarao': True}]}
        plano, erros, _, _ = self.plano(ed)
        self.assertEqual(erros, [])
        self.assertEqual(plano['pics'], [{'t0': 1.0, 't1': 2.6, 'kind': 'broll', 'id': 'b1'}])
        self.assertEqual(plano['brolls']['b1']['src'], 92.0)
        self.assertTrue(plano['brolls']['b1']['file'].endswith('fonte.mp4'))
        self.assertIn({'t': 1.0, 'kind': 'paper'}, plano['fx'])

    def test_broll_invalido_explica(self):
        casos = [({'t': 1.0, 'ate': 1.2, 'de': 5}, 'rápido demais'),
                 ({'t': 1.0, 'ate': 2.0, 'de': 599.5}, 'passa do fim'),
                 ({'t': 1.0, 'ate': 2.0, 'de': 5, 'arquivo': 'nao-existe.mp4'}, 'não encontrado'),
                 ({'t': 1.0}, 'use {')]
        for br, trecho in casos:
            _, erros, _, _ = self.plano({'blocos': [{'t': 0, 'cima': 'Fui mostrar', 'grande': 'pros sócios'}], 'brolls': [br]})
            self.assertTrue(any(trecho in e for e in erros), (br, erros))

    def test_o_que_e_do_amarelo_e_recusado_no_laranja(self):
        _, erros, _, _ = self.plano({'blocos': [{'t': 0, 'cima': 'Fui mostrar', 'grande': 'pros sócios', 'tipo': 'serifa'}],
                                     'pausas': [3.0], 'cartoes': [{'t': 2.4, 'digitado': ['Precisa de']}]})
        self.assertTrue(any('serifa é do amarelo' in e for e in erros))
        self.assertTrue(any('pausa preta é do estilo amarelo' in e for e in erros))
        self.assertTrue(any('"digitado" é do estilo amarelo' in e for e in erros))

    def test_amarelo_continua_igual(self):
        ed = {'blocos': [{'t': 0, 'cima': 'Fui mostrar', 'grande': 'pros sócios'},
                         {'t': 6.0, 'cima': 'Teve que', 'grande': 'construir', 'tipo': 'larga'}]}
        plano, erros, _, _ = self.plano(ed, estilo='amarelo')
        self.assertEqual(erros, [])
        self.assertEqual(plano['style'], 'amarelo')
        self.assertEqual(plano['locks'][0]['look'], 'serif')
        self.assertEqual(plano['locks'][1]['color'], 'white')
        self.assertEqual(plano['fx'], [])
        self.assertNotIn('brolls', plano)
        _, erros, _, _ = self.plano(dict(ed, brolls=[{'t': 1, 'ate': 2, 'de': 3}]), estilo='amarelo')
        self.assertTrue(any('B-roll é do estilo laranja' in e for e in erros))


if __name__ == '__main__':
    unittest.main()
