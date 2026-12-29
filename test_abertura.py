"""Regra de abertura de Reels, TikTok e Shorts: a primeira frase do corte fecha em até 3 s (alvo) e no máximo em 4 s
(limite). Usada pelo "cortar", pela prévia e pelo "finalizar". Roda sem vídeo nem rede."""
import tempfile
import unittest

from amarelo import ABERTURA_ALVO, ABERTURA_LIMITE, abertura, julgar_abertura, montar_plano
from test_estilo_laranja import ProjFalso


def corte(texto, por_palavra=0.3, pausa_depois=None, emenda_depois=None):
    """Palavras no formato do picks.json; `pausa_depois` = índice da palavra seguida de 0,6 s de pausa na fonte;
    `emenda_depois` = índice da palavra depois da qual o corte pula para outro ponto da fonte."""
    ws, t, fonte, ident = [], 0.0, 100.0, 10
    for n, p in enumerate(texto.split()):
        ws.append({'id': ident, 'word': p, 'start': round(t, 3), 'end': round(t + por_palavra, 3),
                   'src_start': fonte, 'src_end': fonte + por_palavra})
        t += por_palavra
        fonte += por_palavra + (0.6 if n == pausa_depois else 0.0)
        ident += 1
        if n == emenda_depois:
            fonte += 300
            ident += 900
    return ws


class Abertura(unittest.TestCase):
    def test_frase_curta_fecha_no_ponto(self):
        t, frase = abertura(corte('O café esfria rápido aqui na serra. Por isso a gente toma logo'))
        self.assertAlmostEqual(t, 2.1, places=2)
        self.assertEqual(frase, 'O café esfria rápido aqui na serra.')

    def test_pergunta_e_exclamacao_fecham(self):
        self.assertAlmostEqual(abertura(corte('Você já viu neve? Então escuta'))[0], 1.2, places=2)
        self.assertAlmostEqual(abertura(corte('Para tudo! Olha isso aqui'))[0], 0.6, places=2)

    def test_virgula_nao_fecha(self):
        t, _ = abertura(corte('Então, quando a gente fala de vendas, de processo, de time, de meta, a coisa muda. Depois'))
        self.assertAlmostEqual(t, 4.8, places=2)   # 16 palavras de 0,3 s: só o ponto fecha

    def test_emenda_seguida_de_maiuscula_fecha(self):
        t, frase = abertura(corte('A horta ainda não deu tomate, Não existe pressa que faça crescer', emenda_depois=5))
        self.assertAlmostEqual(t, 1.8, places=2)
        self.assertEqual(frase, 'A horta ainda não deu tomate,')

    def test_emenda_no_meio_da_frase_nao_fecha(self):
        t, _ = abertura(corte('O trem nem passa mais aqui. Depois', emenda_depois=1))
        self.assertAlmostEqual(t, 1.8, places=2)

    def test_maiuscula_depois_de_pausa_fecha_mas_sigla_e_nome_colado_nao(self):
        self.assertAlmostEqual(abertura(corte('Isso é rotina, Por isso eu anoto. Fim', pausa_depois=2))[0], 0.9, places=2)
        self.assertAlmostEqual(abertura(corte('Eu trabalho com IA de verdade. Fim', pausa_depois=2))[0], 1.8, places=2)
        self.assertAlmostEqual(abertura(corte('Eu falei com o Marcos ontem. Fim'))[0], 1.8, places=2)

    def test_pausa_de_0_4_s_na_fonte_ja_fecha_e_de_0_2_s_nao(self):
        for pausa, fecha_em in ((0.4, 0.9), (0.2, 2.1)):
            ws = corte('Isso é rotina, Por isso eu anoto. Fim')
            for w in ws[3:]:
                w['src_start'] += pausa
                w['src_end'] += pausa
            self.assertAlmostEqual(abertura(ws)[0], fecha_em, places=2, msg=pausa)

    def test_maiuscula_de_uma_letra_so_tambem_abre_frase(self):
        self.assertAlmostEqual(abertura(corte('Isso é rotina, A gente anota tudo. Fim', pausa_depois=2))[0], 0.9, places=2)

    def test_palavra_desdobrada_pela_correcao_nao_e_emenda(self):
        ws = corte('Moro em São, Paulo desde pequeno. Fim')   # "São," e "Paulo" saíram da mesma palavra da fonte
        for w in ws[3:]:
            w['id'] -= 1
        ws[3].update(src_start=ws[2]['src_start'], src_end=ws[2]['src_end'], id_fim=ws[2]['id'])
        ws[2]['id_fim'] = ws[2]['id']
        self.assertAlmostEqual(abertura(ws)[0], 1.8, places=2)

    def test_palavra_seguinte_com_o_mesmo_comeco_nao_zera_o_fim_da_frase(self):
        ws = corte('Chega. Agora vai')
        ws[1]['start'] = ws[0]['start']
        self.assertAlmostEqual(abertura(ws)[0], 0.3, places=2)

    def test_fim_esticado_da_palavra_nao_passa_do_comeco_da_seguinte(self):
        ws = corte('Um grão já pesa. Porque')
        ws[3]['end'] = 1.5   # a transcrição estica o fim; a palavra seguinte começa em 1,2 s
        self.assertAlmostEqual(abertura(ws)[0], 1.2, places=2)

    def test_palavras_sem_id_como_as_de_um_video_transcrito(self):
        ws = [{'word': p, 'start': n * 0.4, 'end': n * 0.4 + 0.4} for n, p in enumerate('Chuva é sorte. Primeiro eu planto'.split())]
        self.assertAlmostEqual(abertura(ws)[0], 1.2, places=2)

    def test_corte_sem_frase_fechada(self):
        self.assertIsNone(abertura(corte('e aí a gente foi vendo que o processo'))[0])


class Julgamento(unittest.TestCase):
    def test_limites_decididos_pelo_dono(self):
        self.assertEqual((ABERTURA_ALVO, ABERTURA_LIMITE), (3.0, 4.0))

    def test_ate_o_alvo_passa(self):
        self.assertEqual(julgar_abertura(corte('Um dois três quatro cinco seis sete oito nove dez. Fim'))[0], 'ok')   # 3,0 s

    def test_entre_alvo_e_limite_avisa(self):
        nivel, msg = julgar_abertura(corte('Um dois três quatro cinco seis sete oito nove dez onze doze. Fim'))   # 3,6 s
        self.assertEqual(nivel, 'aviso')
        self.assertIn('3.6 s', msg)

    def test_acima_do_limite_reprova(self):
        nivel, msg = julgar_abertura(corte('Um dois três quatro cinco seis sete oito nove dez onze doze treze catorze. Fim'))   # 4,2 s
        self.assertEqual(nivel, 'erro')
        self.assertIn('ABERTURA LONGA', msg)

    def test_sem_frase_fechada_reprova(self):
        self.assertEqual(julgar_abertura(corte('e aí a gente foi vendo que'))[0], 'erro')

    def test_folga_de_um_quadro_e_meio(self):
        ws = corte('Um grão que não brota já ensina muito. Porque')
        ws[7]['end'] = ws[8]['start'] = 3.02
        self.assertEqual(julgar_abertura(ws)[0], 'ok')
        ws[7]['end'] = ws[8]['start'] = 3.10
        self.assertEqual(julgar_abertura(ws)[0], 'aviso')

    def test_folga_cobre_3_04_s(self):
        ws = corte('Um grão que não brota já ensina muito. Porque')
        ws[7]['end'] = ws[8]['start'] = 3.04
        self.assertEqual(julgar_abertura(ws)[0], 'ok')


class Bloqueio(unittest.TestCase):
    """A prévia e o finalizar passam pelo montar_plano: erro ali impede o render."""
    LONGA = 'Então quando a gente fala de vendas de processo de time de meta a coisa muda. É isso.'

    def erros(self, pasta):
        ws = corte(self.LONGA)   # a primeira frase fecha em 4,8 s
        pk = {'key': 'c1', 'title': 'Teste', 'fonte': 'f', 'duration': ws[-1]['end'] + 0.3, 'words': ws}
        ed = {'key': 'c1', 'pasta': pasta, 'blocos': [{'t': 0, 'cima': 'Então quando a gente', 'grande': 'fala de vendas'}]}
        with tempfile.TemporaryDirectory() as d:
            return montar_plano(ProjFalso('amarelo', d), ed, pk)[1]

    def test_reels_com_abertura_longa_nao_renderiza(self):
        self.assertTrue(any('ABERTURA LONGA' in e for e in self.erros('REELS')))

    def test_stories_fica_fora_da_regra(self):
        self.assertEqual(self.erros('STORIES'), [])


if __name__ == '__main__':
    unittest.main()
