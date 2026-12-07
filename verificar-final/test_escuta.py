"""A escuta compara o que o transcritor ouviu no vídeo final com a legenda e só acusa o que cai numa emenda, no começo
ou colado no fim. Estes testes exercitam a comparação com palavras escritas à mão: não precisam de Whisper nem de áudio.

Rodar:  python3 -m unittest discover -s verificar-final -p "test_*.py" -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import escuta  # noqa: E402


def falas(texto, por_palavra=0.3, inicio=0.0):
    out, t = [], inicio
    for p in texto.split():
        out.append({'word': p, 'start': round(t, 3), 'end': round(t + por_palavra, 3)})
        t += por_palavra
    return out


LEGENDA = falas('A feira abre cedo. Depois a praça enche de gente.')   # emenda em 1,2 s, entre "cedo." e "Depois"


class Comparar(unittest.TestCase):
    def test_igual_passa(self):
        r = escuta.comparar(LEGENDA, falas('a feira abre cedo depois a praça enche de gente'), emendas=(1.2,))
        self.assertEqual((r['problemas'], r['avisos']), ([], []))
        self.assertEqual(r['igualdade'], 1.0)

    def test_sobra_em_cima_da_emenda_reprova(self):
        r = escuta.comparar(LEGENDA, falas('a feira abre cedo mas depois a praça enche de gente'), emendas=(1.2,))
        self.assertEqual(len(r['problemas']), 1)
        self.assertIn('emenda em 1.2 s', r['problemas'][0])
        self.assertIn('ouvi "mas" entre "cedo." e "Depois"', r['problemas'][0])

    def test_mesma_sobra_longe_de_emenda_e_divergencia_de_transcritor(self):
        r = escuta.comparar(LEGENDA, falas('a feira abre cedo depois a praça toda enche de gente'), emendas=(1.2,))
        self.assertEqual((r['problemas'], r['avisos']), ([], []))

    def test_sobra_no_comeco_reprova_mesmo_sem_emenda(self):
        r = escuta.comparar(LEGENDA, falas('que a feira abre cedo depois a praça enche de gente'))
        self.assertEqual(len(r['problemas']), 1)
        self.assertIn('começo do vídeo', r['problemas'][0])

    def test_sobra_colada_no_fim_reprova_e_longe_do_fim_so_avisa(self):
        colada = falas('a feira abre cedo depois a praça enche de gente e')
        r = escuta.comparar(LEGENDA, colada)
        self.assertIn('fim do vídeo', r['problemas'][0])
        longe = colada[:-1] + [{'word': 'Obrigado.', 'start': 5.0, 'end': 5.4}]
        r = escuta.comparar(LEGENDA, longe)
        self.assertEqual(r['problemas'], [])
        self.assertIn('invenção', r['avisos'][0])

    def test_sobra_aceita_de_ouvido_passa(self):
        ouvido = falas('a feira abre cedo mas depois a praça enche de gente')
        self.assertEqual(escuta.comparar(LEGENDA, ouvido, emendas=(1.2,), aceitas=['Mas'])['problemas'], [])

    def test_palavra_comida_na_emenda_avisa(self):
        r = escuta.comparar(LEGENDA, falas('a feira abre depois a praça enche de gente'), emendas=(1.2,))
        self.assertEqual(r['problemas'], [])
        self.assertIn('não ouvi "cedo."', r['avisos'][0])

    def test_troca_com_palavra_a_mais_na_emenda_avisa(self):
        r = escuta.comparar(LEGENDA, falas('a feira abre sedo e depois a praça enche de gente'), emendas=(1.2,))
        self.assertEqual(r['problemas'], [])
        self.assertIn('a legenda diz "cedo."', r['avisos'][0])

    def test_escritas_diferentes_da_mesma_fala_nao_contam(self):
        legenda = falas('Isso é pra você. Tá bom assim.')
        r = escuta.comparar(legenda, falas('isso é para cê está bom assim'), emendas=(1.2,))
        self.assertEqual((r['problemas'], r['avisos'], r['igualdade']), ([], [], 1.0))

    def test_audio_que_o_transcritor_nao_entendeu_nao_acusa_nada(self):
        for ouvido in ('', 'obrigado por assistir', 'o mercado fecha tarde mas depois ninguém aparece mais por lá'):
            r = escuta.comparar(LEGENDA, falas(ouvido), emendas=(1.2,))
            self.assertEqual(r['problemas'], [], ouvido)
            self.assertEqual(len(r['avisos']), 1, ouvido)
            self.assertIn('não entendeu o áudio', r['avisos'][0])

    def test_emendas_da_linha_de_comando(self):
        self.assertEqual(escuta.numeros('3.2,7.85'), (3.2, 7.85))


if __name__ == '__main__':
    unittest.main()
