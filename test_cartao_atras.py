"""Cartão atrás da cabeça: o "atras" do edicao.json vira campo do plano do motor. Roda sem vídeo, sem motor e sem Vision."""
import tempfile
import unittest
from unittest import mock

import amarelo
from test_estilo_laranja import ProjFalso, corte

FORMULA = {'t': 1.0, 'ate': 8.0, 'passos': [{'linhas': ['Preço médio']}, {'t': 3.0, 'fracao': ['Receita', 'Vendas'], 'resultado': '42'}]}


class CartaoAtras(unittest.TestCase):
    def plano(self, **ed):
        with tempfile.TemporaryDirectory() as d:
            return amarelo.montar_plano(ProjFalso('amarelo', d), dict({'key': 'c1'}, **ed), corte())

    def erro(self, **mudancas):
        return ' '.join(self.plano(atras=[dict(FORMULA, **mudancas)])[1])

    def test_vai_para_o_plano_com_a_legenda_mais_baixa(self):
        plano, erros, _, tempos = self.plano(atras=[FORMULA])
        self.assertEqual(erros, [])   # texto que não está na fala é aceito, e o cartão basta como edição
        self.assertEqual(plano['atras'], [{'t0': 1.0, 't1': 8.0, 'passos': [
            {'t': 1.0, 'linhas': ['Preço médio']}, {'t': 3.0, 'fracao': ['Receita', 'Vendas'], 'resultado': '42'}]}])
        self.assertEqual(plano['capY'], amarelo.FORMATO_TITULO['capY'])
        self.assertTrue({1.7, 3.7} <= set(tempos))   # a folha de prévia mostra cada passo

    def test_sem_o_campo_o_plano_nao_muda(self):
        plano = self.plano(blocos=[{'t': 0, 'cima': 'Fui mostrar', 'grande': 'pros sócios'}])[0]
        self.assertEqual([plano.get(k) for k in ('atras', 'capY', 'textY')], [None] * 3)

    def test_so_entra_quando_ha_conta_e_um_por_corte(self):
        self.assertIn('não há conta', self.erro(passos=[{'linhas': ['Preço médio']}]))
        self.assertIn('no máximo um', ' '.join(self.plano(atras=[FORMULA, dict(FORMULA, t=8.5, ate=11.0, passos=[{'fracao': ['a', 'b']}])])[1]))

    def test_fica_sozinho_na_tela(self):
        bloco = {'t': 0, 'cima': 'Fui mostrar', 'grande': 'pros sócios'}
        self.assertIn('sozinho na tela', ' '.join(self.plano(atras=[dict(FORMULA, t=0.2)], blocos=[bloco])[1]))
        self.assertEqual(self.plano(atras=[dict(FORMULA, t=3.0, passos=FORMULA['passos'][1:])], blocos=[bloco])[1], [])

    def test_avisa_quando_a_legenda_some_por_muito_tempo(self):
        self.assertNotIn('sem legenda', ' '.join(self.plano(atras=[FORMULA])[2]))
        with mock.patch.object(amarelo, 'ATRAS_MAX', 5):
            self.assertIn('sem legenda', ' '.join(self.plano(atras=[FORMULA])[2]))

    def test_nao_combina_com_o_formato_com_titulo(self):
        self.assertIn('mesmo lugar', ' '.join(self.plano(atras=[FORMULA], titulo='Preço médio')[1]))

    def test_erros_de_preenchimento(self):
        self.assertIn('ao menos um passo', self.erro(passos=[]))
        self.assertIn('1,5 s', self.erro(ate=2.0))
        self.assertIn('em ordem', self.erro(passos=[{'t': 3.0, 'linhas': ['b']}, {'t': 1.0, 'linhas': ['a']}]))
        self.assertIn('exatamente 2', self.erro(passos=[{'fracao': ['só um']}]))
        self.assertIn('exatamente 2', self.erro(passos=[{'linhas': ['a'], 'fracao': ['b', 'c']}]))
        self.assertIn('acompanham', self.erro(passos=[{'linhas': ['a'], 'resultado': '42'}, {'fracao': ['b', 'c'], 't': 2.0}]))
        self.assertIn('use {"t"', self.erro(ate=None))

    def test_video_desce_ate_a_cabeca_sair_de_tras_do_texto(self):
        self.assertEqual(amarelo.descida(200), {'vidY': 300, 'faixa': 160})
        self.assertEqual(amarelo.descida(560)['vidY'], 0)       # já há espaço acima da cabeça
        self.assertIsNone(amarelo.descida(30))                  # cabeça colada na borda: não há parede para estender

    def test_fora_do_mac_avisa_em_vez_de_quebrar(self):
        with mock.patch.object(amarelo.sys, 'platform', 'linux'), self.assertRaises(SystemExit):
            amarelo.exe_pessoa()
