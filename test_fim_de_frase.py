"""Regra de fim de frase usada pelo aviso do "cortar" e pelo pontuador da avaliação. Roda sem vídeo nem rede."""
import unittest

from amarelo import fecha_frase


def fala(texto, pausa_depois=None, pausa=0.65):
    """Palavras no formato do Deepgram; `pausa_depois` = índice da palavra seguida de pausa longa."""
    ws, t = [], 0.0
    for n, p in enumerate(texto.split()):
        ws.append({'word': p.strip('.,?!').lower(), 'punctuated_word': p, 'start': t, 'end': t + 0.3})
        t += 0.3 + (pausa if n == pausa_depois else 0.02)
    return ws


class FechaFrase(unittest.TestCase):
    def test_pontuacao_final(self):
        W = fala('Isso é um processo. Depois vem')
        self.assertTrue(fecha_frase('processo.', W, 3))

    def test_virgula_no_meio_da_ideia(self):
        W = fala('audita de novo, bateu, passou, você está. O resto')
        self.assertFalse(fecha_frase('passou,', W, 4))

    def test_muleta_tirada_de_proposito(self):
        for texto, i in (('em minutos está pronto, não é? Então vamos', 3),
                         ('bem feito, bem construído, está? Então', 3),
                         ('mudando completamente, entendeu? Porque', 1)):
            W = fala(texto)
            self.assertTrue(fecha_frase(W[i]['punctuated_word'], W, i), texto)

    def test_muleta_seguida_de_mais_fala_nao_vale(self):
        W = fala('mensagem no direct não é, manda mensagem aqui')
        self.assertFalse(fecha_frase('direct', W, 2))

    def test_maiuscula_depois_de_pausa_e_frase_nova(self):
        W = fala('precisava ser feito, Por isso que é importante', pausa_depois=2)
        self.assertTrue(fecha_frase('feito,', W, 2))

    def test_maiuscula_sem_pausa_ou_sigla_nao_vale(self):
        self.assertFalse(fecha_frase('feito,', fala('precisava ser feito, Por isso'), 2))
        self.assertFalse(fecha_frase('com', fala('trabalho com IA de verdade', pausa_depois=1), 1))

    def test_pausa_de_0_4_s_ja_marca_frase_nova_e_de_0_2_s_nao(self):
        self.assertTrue(fecha_frase('feito,', fala('precisava ser feito, Por isso', pausa_depois=2, pausa=0.4), 2))
        self.assertFalse(fecha_frase('feito,', fala('precisava ser feito, Por isso', pausa_depois=2, pausa=0.2), 2))

    def test_maiuscula_de_uma_letra_so_tambem_abre_frase(self):
        self.assertTrue(fecha_frase('feito,', fala('precisava ser feito, A gente sabe', pausa_depois=2), 2))

    def test_fim_da_fonte(self):
        W = fala('e acabou a gravação')
        self.assertTrue(fecha_frase('gravação', W, 3))
        self.assertFalse(fecha_frase('a', W, 2))


if __name__ == '__main__':
    unittest.main()
