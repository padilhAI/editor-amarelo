"""Emendas do corte e ajuste fino de começo e fim de trecho ("ini"/"fim" no cortes.json), usados quando a escuta do
vídeo final acusa resto de palavra vizinha. Roda sem vídeo nem rede."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from amarelo import AJUSTE_DE_EMENDA, emendas_do_corte, montar_picks, montar_plano
from test_estilo_laranja import ProjFalso, corte as corte_pronto

FALA = 'Hoje tem feira na praça. Mas a gente chega cedo para montar a banca. Depois vem o freguês.'


class ProjDeCorte:
    """Projeto mínimo para o montar_picks: uma fonte, palavras de 0,3 s com 0,1 s de intervalo."""
    def __init__(self, pasta, cortes):
        self.T = Path(pasta)
        self.perfil = {}
        self._picks = None
        self.W = [{'word': p.strip('.,').lower(), 'punctuated_word': p, 'start': round(10 + n * 0.4, 2), 'end': round(10 + n * 0.4 + 0.3, 2)}
                  for n, p in enumerate(FALA.split())]
        (self.T / 'cortes.json').write_text(json.dumps(cortes), encoding='utf-8')

    def fonte_id(self, fid=None):
        return 'f'

    def palavras(self, fid):
        return self.W


def cortar(spans, pausas=(), correcoes=None, **corte):
    """`pausas`: (índice da palavra, segundos de silêncio a mais antes dela na fonte). `correcoes`: o correcoes.json.
    O resto vai para o corte do cortes.json ("silencio")."""
    with tempfile.TemporaryDirectory() as d:
        pr = ProjDeCorte(d, [dict({'key': 'c1', 'title': 'Teste', 'spans': spans}, **corte)])
        if correcoes is not None:
            (pr.T / 'correcoes.json').write_text(json.dumps(correcoes), encoding='utf-8')
        for n, s in pausas:
            for w in pr.W[n:]:
                w['start'], w['end'] = round(w['start'] + s, 2), round(w['end'] + s, 2)
        montar_picks(pr)
        return pr._picks[0]


class Emendas(unittest.TestCase):
    def test_um_trecho_continuo_nao_tem_emenda(self):
        pk = cortar([{'a': 10.0, 'de': 'Hoje tem feira', 'ate': 'o freguês.'}])
        self.assertEqual(emendas_do_corte(pk), [])

    def test_trecho_tirado_e_troca_de_trecho_viram_emenda(self):
        pk = cortar([{'a': 12.0, 'de': 'a gente chega', 'ate': 'a banca.'}, {'a': 10.0, 'de': 'Hoje tem feira', 'ate': 'na praça.'}])
        self.assertEqual(len(emendas_do_corte(pk)), 1)
        self.assertAlmostEqual(emendas_do_corte(pk)[0], pk['spans'][0]['end'] - pk['spans'][0]['start'], places=3)
        pk = cortar([{'a': 10.0, 'de': 'Hoje tem feira', 'ate': 'a banca.', 'sem': ['praça. [Mas] a']}])
        self.assertEqual(len(emendas_do_corte(pk)), 1)

    def test_pausa_preta_empurra_a_emenda_no_video_final(self):
        pk = cortar([{'a': 12.0, 'de': 'a gente chega', 'ate': 'a banca.'}, {'a': 10.0, 'de': 'Hoje tem feira', 'ate': 'na praça.'}])
        e = emendas_do_corte(pk)[0]
        self.assertAlmostEqual(emendas_do_corte(pk, [{'at': 1.0, 'dur': 0.75}])[0], e + 0.75, places=3)
        self.assertAlmostEqual(emendas_do_corte(pk, [{'at': e + 1, 'dur': 0.75}])[0], e, places=3)

    def test_pausa_preta_no_instante_da_emenda_tambem_empurra(self):
        pk = {'spans': [{'start': 10.0, 'end': 14.0}, {'start': 20.0, 'end': 22.0}]}
        self.assertEqual(emendas_do_corte(pk, [{'at': 4.0, 'dur': 0.75}]), [4.75])

    def test_pausa_preta_pedida_no_edicao_dura_0_75_s(self):
        ed = {'key': 'c1', 'blocos': [{'t': 0, 'cima': 'Fui mostrar', 'grande': 'pros sócios'}], 'pausas': [{'apos': 'o produto.'}]}
        with tempfile.TemporaryDirectory() as d:
            plano = montar_plano(ProjFalso('amarelo', d), ed, corte_pronto())[0]
        self.assertEqual(plano['pauses'], [{'at': 2.35, 'dur': 0.75}])


INTEIRO = [{'a': 10.0, 'de': 'Hoje tem feira', 'ate': 'o freguês.'}]


def recusa(spans, **k):
    """Mensagem com que o "cortar" para, ou None se o corte sai."""
    with contextlib.redirect_stdout(io.StringIO()) as saida:
        try:
            cortar(spans, **k)
        except SystemExit:
            return saida.getvalue()
    return None


class Trecho(unittest.TestCase):
    def test_chave_invalida_ou_repetida_para(self):
        trecho = {'a': 10.0, 'de': 'Hoje tem feira', 'ate': 'na praça.'}
        for chaves in (['Corte 1'], ['c1', 'c1']):
            with tempfile.TemporaryDirectory() as d, self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()) as saida:
                montar_picks(ProjDeCorte(d, [{'key': k, 'spans': [trecho]} for k in chaves]))
            self.assertIn('"key" inválida ou repetida', saida.getvalue())

    def test_trecho_tem_folga_de_0_10_s_antes_e_0_22_s_depois(self):
        self.assertEqual(cortar(INTEIRO)['spans'], [{'start': 9.9, 'end': 17.32}])
        depois_de_pausa = cortar([{'a': 13.0, 'de': 'a gente chega', 'ate': 'a banca.'}], pausas=[(6, 1.0)])
        self.assertEqual(depois_de_pausa['spans'][0]['start'], 13.3)

    def test_trecho_para_0_02_s_antes_da_palavra_seguinte(self):
        self.assertEqual(cortar([{'a': 12.0, 'de': 'a gente chega', 'ate': 'a banca.'}])['spans'][0]['end'], 15.58)
        self.assertEqual(cortar([{'a': 15.0, 'de': 'Depois vem', 'ate': 'vem o'}])['spans'][0]['end'], 16.78)   # falta só "freguês."

    def test_trecho_comeca_no_meio_do_intervalo_para_a_palavra_anterior(self):
        self.assertEqual(cortar([{'a': 10.0, 'de': 'tem feira', 'ate': 'na praça.'}])['spans'][0]['start'], 10.35)

    def test_primeira_palavra_vale_desde_o_quadro_0_com_ate_0_15_s_de_respiro(self):
        for ini, comeco in ((None, 0.0), (9.86, 0.0), (9.84, 0.16)):   # "Hoje" começa em 10,0 s
            self.assertEqual(cortar([dict(INTEIRO[0], ini=ini)])['words'][0]['start'], comeco, ini)

    def test_palavra_do_corte_guarda_o_tempo_na_fonte_e_o_falante(self):
        self.assertEqual(cortar(INTEIRO)['words'][1], {'id': 1, 'start': 0.5, 'end': 0.8, 'word': 'tem', 'speaker': '0:speaker_0',
                                                       'seg': 0, 'src_start': 10.4, 'src_end': 10.7})

    def test_corte_sai_com_titulo_duracao_e_enquadramento_no_centro(self):
        pk = cortar(INTEIRO)
        self.assertEqual((pk['key'], pk['title'], pk['fonte'], pk['duration'], pk['pos_x']), ('c1', 'Teste', 'f', 7.42, 0.5))
        self.assertNotIn('enquadramento', pk)

    def test_enquadramento_pedido_a_mao_fica_no_corte_que_pediu(self):
        trecho = {'a': 10.0, 'de': 'Hoje tem feira', 'ate': 'na praça.'}
        with tempfile.TemporaryDirectory() as d:
            pr = ProjDeCorte(d, [{'key': 'c1', 'spans': [trecho]}, {'key': 'c2', 'spans': [trecho], 'enquadramento': {'centrar': True}},
                                 {'key': 'c3', 'spans': [trecho]}])
            montar_picks(pr)
        self.assertEqual([pk.get('enquadramento') for pk in pr._picks], [None, {'centrar': True}, None])

    def test_trecho_nao_comeca_antes_do_zero_da_fonte(self):
        self.assertEqual(cortar([{'a': 0.0, 'de': 'Hoje tem feira', 'ate': 'na praça.'}], pausas=[(0, -9.95)])['spans'][0]['start'], 0.0)

    def test_de_e_procurado_de_3_s_antes_a_40_s_depois_do_a(self):
        for a, pausas, acha in ((12.9, (), True), (13.1, (), False), (20.5, [(0, 50.0)], True), (19.5, [(0, 50.0)], False)):
            erro = recusa([{'a': a, 'de': 'Hoje tem feira', 'ate': 'na praça.'}], pausas=pausas)
            self.assertEqual(erro is None, acha, (a, erro))
            self.assertIn('não achei "Hoje tem feira"', erro or 'não achei "Hoje tem feira"')

    def test_ate_e_procurado_de_30_s_antes_a_10_s_depois_do_b(self):
        for b, acha in ((6.9, True), (5.9, False), (46.0, True), (47.0, False)):   # "o freguês." começa em 16,4 s
            erro = recusa([{'a': 10.0, 'b': b, 'de': 'Hoje tem feira', 'ate': 'o freguês.'}])
            self.assertEqual(erro is None, acha, (b, erro))

    def test_sem_b_o_ate_e_procurado_ate_100_s_depois_do_a(self):
        self.assertIsNone(recusa(INTEIRO, pausas=[(16, 93.4)]))                          # "o" em 109,8 s
        self.assertIn('não achei "o freguês."', recusa(INTEIRO, pausas=[(16, 94.0)]))   # em 110,4 s

    def test_sem_tira_a_palavra_e_corta_no_meio_do_intervalo_ou_a_0_08_s_dela(self):
        tirado = [{'a': 10.0, 'de': 'Hoje tem feira', 'ate': 'a banca.', 'sem': ['praça. [Mas] a']}]
        self.assertEqual(cortar(tirado)['spans'], [{'start': 9.9, 'end': 11.95}, {'start': 12.35, 'end': 15.58}])
        com_pausa = cortar(tirado, pausas=[(5, 0.3), (6, 0.3)])['spans']   # 0,4 s de cada lado do "Mas"
        self.assertEqual((com_pausa[0]['end'], com_pausa[1]['start']), (11.98, 12.92))

    def test_sem_repetido_tira_a_palavra_as_duas_vezes(self):
        pk = cortar([{'a': 10.0, 'de': 'Hoje tem feira', 'ate': 'a banca.', 'sem': ['[a]', '[a]']}])
        self.assertEqual([w['id'] for w in pk['words']], [0, 1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 13])

    def test_sem_pode_tirar_a_palavra_antes_da_ultima(self):
        pk = cortar([{'a': 12.0, 'de': 'a gente chega', 'ate': 'a banca.', 'sem': ['montar [a] banca.']}])
        self.assertEqual(pk['spans'], [{'start': 12.35, 'end': 14.75}, {'start': 15.15, 'end': 15.58}])
        self.assertEqual([w['word'] for w in pk['words']][-2:], ['montar', 'banca.'])

    def test_sem_pode_tirar_a_ultima_palavra_do_trecho(self):
        pk = cortar([{'a': 10.0, 'de': 'Hoje tem feira', 'ate': 'na praça.', 'sem': ['[praça.]']}])
        self.assertEqual([w['word'] for w in pk['words']], ['Hoje', 'tem', 'feira', 'na'])

    def test_sem_b_o_trecho_acaba_na_primeira_vez_que_o_ate_aparece(self):
        pk = cortar([{'a': 10.0, 'de': 'Hoje tem', 'ate': 'a'}])
        self.assertEqual([w['word'] for w in pk['words']], ['Hoje', 'tem', 'feira', 'na', 'praça.', 'Mas', 'a'])

    def test_frase_que_nao_esta_na_fala_para_e_mostra_o_comeco_do_intervalo(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()) as saida:
            cortar([{'a': 12.0, 'de': 'a gente dorme', 'ate': 'a banca.'}])
        self.assertIn('não achei "a gente dorme"', saida.getvalue())
        self.assertIn('Começo desse intervalo: Hoje tem feira na praça.', saida.getvalue())

    def test_pausa_maior_que_0_8_s_e_encurtada_e_menor_fica(self):
        self.assertEqual(len(cortar(INTEIRO, pausas=[(5, 0.9)])['spans']), 2)   # 1,0 s de silêncio antes de "Mas"
        self.assertEqual(len(cortar(INTEIRO, pausas=[(5, 0.5)])['spans']), 1)   # 0,6 s

    def test_pausa_encurtada_fica_com_0_24_s(self):
        pk = cortar(INTEIRO, pausas=[(5, 0.9)])   # "praça." acaba em 11,9 s e "Mas" começa em 12,9 s
        self.assertEqual(pk['spans'], [{'start': 9.9, 'end': 12.04}, {'start': 12.8, 'end': 18.22}])
        self.assertAlmostEqual(pk['words'][5]['start'] - pk['words'][4]['end'], 0.24, places=3)

    def test_silencio_pedido_nao_aperta_abaixo_de_0_4_s(self):
        self.assertEqual(len(cortar(INTEIRO, pausas=[(5, 0.2)], silencio=0.2)['spans']), 1)   # 0,3 s de silêncio
        self.assertEqual(len(cortar(INTEIRO, pausas=[(5, 0.5)], silencio=0.5)['spans']), 2)   # 0,6 s


class AjusteDoTrecho(unittest.TestCase):
    def test_ini_e_fim_trocam_as_pontas_do_trecho(self):
        auto = cortar([{'a': 12.0, 'de': 'a gente chega', 'ate': 'a banca.'}])
        self.assertAlmostEqual(auto['spans'][0]['start'], 12.35, places=2)   # meio do intervalo depois de "Mas"
        fino = cortar([{'a': 12.0, 'de': 'a gente chega', 'ate': 'a banca.', 'ini': 12.42, 'fim': 15.05}])
        self.assertEqual((fino['spans'][0]['start'], fino['spans'][0]['end']), (12.42, 15.05))
        self.assertAlmostEqual(fino['duration'], 15.05 - 12.42, places=3)

    def test_ini_depois_do_comeco_marcado_nao_deixa_palavra_com_tempo_negativo(self):
        pk = cortar([{'a': 10.0, 'de': 'Hoje tem feira', 'ate': 'na praça.'}, {'a': 12.0, 'de': 'a gente chega', 'ate': 'a banca.', 'ini': 12.5}])
        tempos = [w['start'] for w in pk['words']]
        self.assertEqual(tempos, sorted(tempos))
        self.assertTrue(all(w['end'] > w['start'] for w in pk['words']))

    def test_ini_longe_do_trecho_e_recusado(self):
        longe = 12.4 - AJUSTE_DE_EMENDA - 0.5
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()) as saida:
            cortar([{'a': 12.0, 'de': 'a gente chega', 'ate': 'a banca.', 'ini': longe}])
        self.assertIn('só acerta a emenda', saida.getvalue())

    def test_ini_a_0_7_s_do_comeco_do_trecho_e_recusado(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()) as saida:
            cortar([{'a': 12.0, 'de': 'a gente chega', 'ate': 'a banca.', 'ini': 11.7}])   # "a" começa em 12,4 s
        self.assertIn('está a mais de 0.6 s do começo', saida.getvalue())

    def test_ini_e_fim_a_0_6_s_exatos_valem(self):
        self.assertIsNone(recusa([{'a': 12.0, 'de': 'a gente chega', 'ate': 'a banca.', 'ini': 11.8, 'fim': 16.1}]))

    def test_ini_e_fim_em_milesimos_ficam_como_vieram(self):
        pk = cortar([{'a': 12.0, 'de': 'a gente chega', 'ate': 'a banca.', 'ini': 12.345, 'fim': 15.556}])
        self.assertEqual((pk['spans'], pk['duration']), ([{'start': 12.345, 'end': 15.556}], 3.211))

    def test_ini_a_0_604_s_ja_passa_do_limite(self):
        self.assertIn('está a mais de 0.6 s', recusa([{'a': 12.0, 'de': 'a gente chega', 'ate': 'a banca.', 'ini': 11.796}]))

    def test_trecho_de_duracao_zero_e_recusado(self):
        erro = recusa([{'a': 12.8, 'de': 'gente', 'ate': 'gente', 'ini': 13.0, 'fim': 13.0}])
        self.assertIn('o fim (13.00 s) fica antes do começo (13.00 s)', erro)

    def test_palavra_que_acaba_onde_o_ini_comeca_sai_da_legenda(self):
        pk = cortar([{'a': 12.0, 'de': 'a gente chega', 'ate': 'a banca.', 'ini': 12.7}])   # o "a" vai de 12,4 a 12,7 s
        self.assertEqual([w['word'] for w in pk['words']][:2], ['Gente', 'chega'])

    def test_palavra_que_comeca_onde_o_fim_acaba_sai_da_legenda(self):
        pk = cortar([{'a': 12.0, 'de': 'a gente chega', 'ate': 'a banca.', 'fim': 15.2}])   # "banca." vai de 15,2 a 15,5 s
        self.assertEqual([w['word'] for w in pk['words']][-2:], ['montar', 'a'])

    def test_resto_de_palavra_que_o_ini_deixa_fica_0_05_s_na_legenda(self):
        pk = cortar([{'a': 12.0, 'de': 'a gente chega', 'ate': 'a banca.', 'ini': 12.67}])   # sobram 0,03 s do "a"
        self.assertEqual((pk['words'][0]['word'], pk['words'][0]['start'], pk['words'][0]['end']), ('A', 0.0, 0.05))

    def test_fim_que_nao_e_numero_e_recusado(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
            cortar([{'a': 12.0, 'de': 'a gente chega', 'ate': 'a banca.', 'fim': 'logo'}])


if __name__ == '__main__':
    unittest.main()
