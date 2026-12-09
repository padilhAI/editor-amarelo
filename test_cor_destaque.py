"""Cor de destaque por perfil: com "destaque" no perfil, o plano leva a cor (o motor pinta cartões, linha da tela
dividida, título e convite); sem ela, o plano fica igual ao de antes. Blocos e legendas não mudam de cor.
Roda sem vídeo, sem motor e sem rede."""
import tempfile
import unittest
from pathlib import Path

import amarelo
from test_estilo_laranja import ProjFalso, corte

ED = {'key': 'c1',
      'blocos': [{'t': 0, 'cima': 'Fui mostrar', 'grande': 'pros sócios', 'tipo': 'serifa'}],
      'cartoes': [{'t': 2.4, 'palavras': ['UM', 'MILHÃO']}]}
MOTOR = Path(__file__).resolve().parent / 'motor' / 'engine.html'


class CorDeDestaque(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def plano(self, perfil, estilo='amarelo'):
        pr = ProjFalso(estilo, self.tmp.name)
        pr.perfil = perfil
        return amarelo.montar_plano(pr, dict(ED), corte())

    def test_perfil_com_destaque_leva_a_cor_ao_plano(self):
        plano, erros, avisos, _ = self.plano({'destaque': '#FF8C1A'})
        self.assertEqual(erros, [])
        self.assertEqual(plano['destaque'], '#ff8c1a')

    def test_perfil_padrao_nao_muda_nada(self):
        sem, _, _, _ = self.plano({})
        com, _, _, _ = self.plano({'destaque': '#ff8c1a'})
        self.assertNotIn('destaque', sem)
        com.pop('destaque')
        self.assertEqual(com, sem)               # a cor não mexe em bloco, legenda nem tempo

    def test_cor_invalida_avisa_e_segue_sem_ela(self):
        plano, erros, avisos, _ = self.plano({'destaque': 'laranja'})
        self.assertEqual(erros, [])
        self.assertNotIn('destaque', plano)
        self.assertTrue(any('destaque' in a for a in avisos), avisos)

    def test_motor_pinta_cartao_e_elementos_mas_nao_os_blocos(self):
        render = (MOTOR.parent / 'render.mjs').read_text(encoding='utf-8')
        self.assertIn('destaque: plan.destaque', render)   # a página só recebe os campos que o render passa
        html = MOTOR.read_text(encoding='utf-8')
        trecho = lambda ini, fim: html[html.index(ini):html.index(fim)]
        self.assertIn('destaqueLook()', trecho('function cardLineStyle', 'function buildCard'))
        setup = trecho('window.setup', 'window.renderFrame')
        for el in ('#splitline{', '#titulo .tbox', '#cta .cbox'):
            self.assertIn(el, setup)
        bloco = trecho('function buildLock', '// ---------- cards')   # blocos e legenda ficam na cor do estilo
        self.assertNotIn('destaqueLook', bloco)
        self.assertNotIn('plan.destaque', bloco)


if __name__ == '__main__':
    unittest.main()
