"""Formato com título: faixa fixa no topo ("titulo"), legenda grossa ("legenda") e convite para comentar no fim
("convite") no edicao.json viram campos do plano do motor. Roda sem vídeo nem rede."""
import tempfile
import unittest

from amarelo import CONVITE_CAP_Y, FORMATO_TITULO, linhas_do_titulo, montar_plano
from test_abertura import corte
from test_estilo_laranja import ProjFalso

FALA = ('Hoje tem feira na praça. A gente chega cedo para montar a banca e arrumar as frutas. '
        'Depois vem o freguês e a conversa rende até o meio dia. No fim sobra pouco e todo mundo volta contente.')


class Linhas(unittest.TestCase):
    def test_texto_curto_fica_numa_linha(self):
        self.assertEqual(linhas_do_titulo('Feira na praça'), (['Feira na praça'], None))

    def test_texto_longo_divide_em_duas_linhas_parecidas(self):
        self.assertEqual(linhas_do_titulo('A banca abre antes do sol'), (['A banca abre', 'antes do sol'], None))

    def test_lista_vale_como_veio(self):
        self.assertEqual(linhas_do_titulo(['A banca abre', 'cedo']), (['A banca abre', 'cedo'], None))

    def test_mais_de_seis_palavras_e_erro(self):
        linhas, erro = linhas_do_titulo('A banca da feira abre antes do sol')
        self.assertEqual(linhas, [])
        self.assertIn('8 palavras', erro)

    def test_tres_linhas_e_erro(self):
        self.assertIn('3 linhas', linhas_do_titulo(['A banca', 'abre', 'cedo'])[1])

    def test_vazio_e_tipo_errado_sao_erro(self):
        self.assertEqual(linhas_do_titulo(['', ' '])[1], 'título vazio')
        self.assertIsNotNone(linhas_do_titulo(7)[1])


class Plano(unittest.TestCase):
    def montar(self, estilo='amarelo', perfil=None, **ed):
        ws = corte(FALA)
        pk = {'key': 'c1', 'title': 'Teste', 'fonte': 'f', 'duration': ws[-1]['end'] + 0.3, 'words': ws}
        ed = dict({'key': 'c1', 'pasta': 'REELS', 'blocos': [{'t': 0, 'cima': 'Hoje tem', 'grande': 'feira', 'tipo': 'larga'}]}, **ed)
        with tempfile.TemporaryDirectory() as d:
            pr = ProjFalso(estilo, d)
            pr.perfil = perfil or {}
            return montar_plano(pr, ed, pk)[:3] + (pk['duration'],)

    def test_sem_titulo_o_plano_nao_muda(self):
        plano, erros, avisos, _ = self.montar()
        self.assertEqual(erros, [])
        for campo in ('titulo', 'vidY', 'capY', 'textY', 'capGrossa', 'cta'):
            self.assertNotIn(campo, plano)

    def test_titulo_desce_o_video_e_engrossa_a_legenda(self):
        plano, erros, _, _ = self.montar(titulo=['A banca abre', 'antes do sol'])
        self.assertEqual(erros, [])
        self.assertEqual(plano['titulo'], [{'text': 'A banca abre'}, {'text': 'antes do sol', 'acc': True}])
        self.assertEqual({k: plano[k] for k in FORMATO_TITULO}, FORMATO_TITULO)
        self.assertTrue(plano['capGrossa'])

    def test_titulo_de_uma_linha_sai_sem_cor_de_destaque(self):
        self.assertEqual(self.montar(titulo='Feira na praça')[0]['titulo'], [{'text': 'Feira na praça'}])

    def test_texty_do_corte_vale_por_cima_do_formato(self):
        self.assertEqual(self.montar(titulo='Feira na praça', textY=1300)[0]['textY'], 1300)

    def test_legenda_fina_e_grossa_a_pedido(self):
        self.assertNotIn('capGrossa', self.montar(titulo='Feira na praça', legenda='fina')[0])
        self.assertTrue(self.montar(legenda='grossa')[0]['capGrossa'])
        self.assertTrue(self.montar(perfil={'legenda': 'grossa'})[0]['capGrossa'])
        self.assertTrue(any('"legenda"' in e for e in self.montar(legenda='enorme')[1]))

    def test_titulo_longo_demais_reprova(self):
        self.assertTrue(any('8 palavras' in e for e in self.montar(titulo='A banca da feira abre antes do sol')[1]))

    def test_linha_comprida_avisa(self):
        avisos = self.montar(titulo=['Paralelepípedos encharcados', 'na praça'])[2]
        self.assertTrue(any('letra menor' in a for a in avisos))

    def test_perfil_que_pede_titulo_avisa_quando_falta(self):
        self.assertTrue(any('TÍTULO' in a for a in self.montar(perfil={'titulo_fixo': True})[2]))
        self.assertFalse(any('TÍTULO' in a for a in self.montar(perfil={'titulo_fixo': True}, titulo='Feira na praça')[2]))
        self.assertFalse(any('TÍTULO' in a for a in self.montar(perfil={'titulo_fixo': True}, pasta='STORIES')[2]))

    def test_convite_entra_nos_ultimos_cinco_segundos(self):
        plano, erros, _, dur = self.montar(convite={'pergunta': 'E NA SUA FEIRA?'})
        self.assertEqual(erros, [])
        self.assertAlmostEqual(plano['cta']['t0'], round(dur - 5.0, 2), places=2)
        self.assertEqual(plano['cta']['capY'], CONVITE_CAP_Y)
        self.assertEqual(plano['cta']['lines'], [{'text': 'E NA SUA FEIRA?'}, {'text': 'Comenta aqui embaixo', 'cls': 'cs'}])

    def test_convite_com_tempo_e_linha_proprios(self):
        plano = self.montar(convite={'pergunta': 'E NA SUA FEIRA?', 't': 8.0, 'linha': 'Conta para mim'})[0]
        self.assertEqual(plano['cta']['t0'], 8.0)
        self.assertEqual(plano['cta']['lines'][1], {'text': 'Conta para mim', 'cls': 'cs'})

    def test_convite_nao_entra_em_cima_de_bloco(self):
        blocos = [{'t': 0, 'cima': 'Hoje tem', 'grande': 'feira', 'tipo': 'larga'},
                  {'t': 9.9, 'cima': 'volta', 'grande': 'contente.', 'tipo': 'larga'}]
        erros = self.montar(blocos=blocos, convite={'pergunta': 'E NA SUA FEIRA?', 't': 8.0})[1]
        self.assertTrue(any('depois do último destaque' in e for e in erros))

    def test_convite_sem_pergunta_ou_sem_tempo_de_tela_reprova(self):
        self.assertTrue(any('convite' in e for e in self.montar(convite={'t': 8.0})[1]))
        _, erros, _, dur = self.montar(convite={'pergunta': 'E NA SUA FEIRA?', 't': 600})
        self.assertTrue(any('na tela' in e for e in erros))


if __name__ == '__main__':
    unittest.main()
