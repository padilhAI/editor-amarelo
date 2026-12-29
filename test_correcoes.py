"""Correções de palavra do projeto (_trabalho/correcoes.json): o "cortar" troca na legenda o que a transcrição errou, sem
mexer no áudio. Roda sem vídeo nem rede."""
import unittest

from test_emendas import cortar

TRECHO = [{'a': 12.0, 'de': 'a gente chega', 'ate': 'a banca.'}]   # A gente chega cedo para montar a banca.


def palavras(pk):
    return [w['word'] for w in pk['words']]


class Correcoes(unittest.TestCase):
    def setUp(self):
        self.sem = cortar(TRECHO)['words']

    def test_sem_correcao_a_legenda_e_a_transcricao(self):
        self.assertEqual(palavras(cortar(TRECHO, correcoes=[])), ['A', 'gente', 'chega', 'cedo', 'para', 'montar', 'a', 'banca.'])

    def test_troca_a_palavra_e_mantem_a_pontuacao_e_o_tempo(self):
        pk = cortar(TRECHO, correcoes=[['banca', ['barraca']]])
        self.assertEqual(palavras(pk), ['A', 'gente', 'chega', 'cedo', 'para', 'montar', 'a', 'barraca.'])
        self.assertEqual([(w['start'], w['end'], w['id']) for w in pk['words']], [(w['start'], w['end'], w['id']) for w in self.sem])

    def test_palavra_sozinha_so_troca_escrita_igual_a_transcricao(self):
        pk = cortar(TRECHO, correcoes=[['Banca', ['barraca']], ['cêdo', ['tarde']]])
        self.assertEqual(palavras(pk), [w['word'] for w in self.sem])

    def test_mais_de_uma_palavra_troca_sem_olhar_maiuscula_nem_acento(self):
        pk = cortar(TRECHO, correcoes=[['GENTE CHÉGA', ['nós', 'chegamos']]])
        self.assertEqual(palavras(pk)[:4], ['A', 'nós', 'chegamos', 'cedo'])

    def test_primeira_palavra_do_corte_tambem_e_corrigida(self):
        self.assertEqual(palavras(cortar(TRECHO, correcoes=[['a gente', ['Nós']]]))[:2], ['Nós', 'chega'])

    def test_duas_palavras_viram_uma_com_o_tempo_das_duas(self):
        w = cortar(TRECHO, correcoes=[['gente chega', ['chegamos']]])['words'][1]
        self.assertEqual((w['word'], w['id'], w['id_fim']), ('chegamos', 7, 8))
        self.assertEqual((w['start'], w['end']), (self.sem[1]['start'], self.sem[2]['end']))

    def test_uma_palavra_vira_tres_que_dividem_o_tempo_dela(self):
        pk = cortar(TRECHO, correcoes=[['cedo', ['bem', 'mais', 'tarde']]])
        novas, antes = pk['words'][3:6], self.sem[3]
        self.assertEqual([w['word'] for w in novas], ['bem', 'mais', 'tarde'])
        self.assertEqual([(w['id'], w['id_fim']) for w in novas], [(9, 9)] * 3)
        terco = (antes['end'] - antes['start']) / 3
        for k, w in enumerate(novas):
            self.assertAlmostEqual(w['start'], antes['start'] + k * terco, places=3)
            self.assertAlmostEqual(w['end'], antes['start'] + (k + 1) * terco, places=3)
        self.assertEqual(palavras(pk)[6:], ['para', 'montar', 'a', 'banca.'])

    def test_pontuacao_da_transcricao_vai_para_a_ultima_palavra_nova(self):
        self.assertEqual(palavras(cortar(TRECHO, correcoes=[['banca', ['barraca,', 'nova']]]))[-2:], ['barraca,', 'nova.'])

    def test_correcao_que_traz_pontuacao_fica_com_a_dela(self):
        pk = cortar(TRECHO, correcoes=[['banca', ['banca!']], ['cedo', ['cedo,']]])
        self.assertEqual(palavras(pk), ['A', 'gente', 'chega', 'cedo,', 'para', 'montar', 'a', 'banca!'])


if __name__ == '__main__':
    unittest.main()
