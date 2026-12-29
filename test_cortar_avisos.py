"""O que o "cortar" escreve de cada corte: as falas linha a linha, as emendas, de onde veio na fonte e os avisos (fim no
meio da frase, abertura, silêncio encurtado, correção, desfoque). Roda sem vídeo nem rede: a transcrição é escrita à
mão e a medida de nitidez da fonte é trocada por uma resposta fixa."""
import contextlib
import io
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import amarelo

FALA = 'Hoje tem feira na praça. Mas a gente chega cedo para montar a banca. Depois vem o freguês.'
INTEIRO = [{'a': 10.0, 'de': 'Hoje tem feira', 'ate': 'o freguês.'}]
SEM_FIM = 'termina no meio da frase'


def cortar(spans, fala=FALA, pausas=(), correcoes=None, nitidez=([], '')):
    """(saída do `amarelo cortar`, corte do picks.json) para um corte só, de palavras de 0,3 s com 0,1 s de intervalo a
    partir de 10 s da fonte. `pausas`: (índice da palavra, segundos de silêncio a mais antes dela)."""
    W = [{'word': p.strip('.,').lower(), 'punctuated_word': p, 'start': round(10 + n * 0.4, 2), 'end': round(10 + n * 0.4 + 0.3, 2)}
         for n, p in enumerate(fala.split())]
    for n, s in pausas:
        for w in W[n:]:
            w['start'], w['end'] = round(w['start'] + s, 2), round(w['end'] + s, 2)
    with tempfile.TemporaryDirectory() as d:
        T = Path(d) / '_trabalho'
        T.mkdir()
        arquivos = {'projeto.json': {'criado': '2026-12-09', 'perfil': 'padrao', 'fontes': {'f': {'source': str(Path(d) / 'f.mp4')}}},
                    'transcricao-f.json': {'results': {'channels': [{'alternatives': [{'words': W}]}]}},
                    'cortes.json': [{'key': 'c1', 'title': 'Teste', 'spans': spans}]}
        if correcoes is not None:
            arquivos['correcoes.json'] = correcoes
        for nome, dados in arquivos.items():
            (T / nome).write_text(json.dumps(dados), encoding='utf-8')
        with mock.patch.object(amarelo, 'CASA', Path(d) / 'casa'), \
                mock.patch.object(amarelo, 'nitidez_da_fonte', return_value=nitidez), \
                contextlib.redirect_stdout(io.StringIO()) as saida:
            amarelo.cmd_cortar(types.SimpleNamespace(projeto=d))
        return saida.getvalue(), json.loads((T / 'picks.json').read_text(encoding='utf-8'))[0]


def falas(saida):
    return [l for l in saida.split('\n') if ' | ' in l]


class Avisos(unittest.TestCase):
    def test_corte_que_acaba_no_ponto_nao_avisa(self):
        self.assertNotIn(SEM_FIM, cortar(INTEIRO)[0])
        self.assertNotIn(SEM_FIM, cortar([{'a': 10.0, 'de': 'Hoje tem feira', 'ate': 'a banca.'}])[0])

    def test_corte_que_acaba_no_meio_da_frase_avisa_com_as_ultimas_palavras(self):
        saida, _ = cortar([{'a': 10.0, 'de': 'Hoje tem feira', 'ate': 'chega cedo'}])
        self.assertIn('AVISO: o corte %s ("… a gente chega cedo")' % SEM_FIM, saida)

    def test_abertura_sai_com_o_tempo_e_reprova_quando_passa_do_limite(self):
        self.assertIn('\n   abertura: a primeira frase fecha em 2.0 s ("Hoje tem feira na praça.")\n', cortar(INTEIRO)[0])
        longa = 'um dois três quatro cinco seis sete oito nove dez onze doze treze. Fim.'
        saida, _ = cortar([{'a': 10.0, 'de': 'um dois', 'ate': 'Fim.'}], fala=longa)
        self.assertIn('NÃO PASSA (vale para cortes fora da pasta STORIES): ABERTURA LONGA', saida)

    def test_silencio_encurtado_e_contado(self):
        self.assertIn('(1 silêncio(s) longo(s) encurtado(s))', cortar(INTEIRO, pausas=[(5, 0.9)])[0])
        self.assertNotIn('longo(s) encurtado(s)', cortar(INTEIRO)[0])

    def test_correcao_feita_e_mostrada_e_palavra_trocada_nao_vira_emenda(self):
        saida, _ = cortar(INTEIRO, correcoes=[['gente chega', ['chegamos']], ['banca', ['barraca', 'nova']]])
        self.assertIn('   correção: gente chega → chegamos (2.9 s)\n   correção: banca. → barraca nova. (5.3 s)', saida)
        self.assertEqual(falas(saida)[1].split(' | ')[1], 'Mas a chegamos cedo para montar a barraca nova.')

    def test_corte_que_acaba_em_palavra_corrigida_olha_a_fala_depois_dela(self):
        saida, _ = cortar([{'a': 10.0, 'de': 'Hoje tem feira', 'ate': 'a gente'}], correcoes=[['a gente', ['nós']]])
        self.assertIn('("… na praça. Mas nós")', saida)
        saida, _ = cortar([{'a': 10.0, 'de': 'Hoje tem feira', 'ate': 'a banca.'}], correcoes=[['a banca', ['o balcão']]])
        self.assertNotIn(SEM_FIM, saida)

    def test_desfoque_da_fonte_e_resumo_da_nitidez_aparecem(self):
        saida, _ = cortar(INTEIRO, nitidez=(['DESFOQUE na fonte: 1.00–2.00 s do corte'], 'nitidez da fonte: 1 desfoque(s) (rosto, 60 amostras)'))
        self.assertIn('\n   AVISO: DESFOQUE na fonte: 1.00–2.00 s do corte\n   nitidez da fonte: 1 desfoque(s) (rosto, 60 amostras)\n', saida)
        self.assertNotIn('\n   \n', cortar(INTEIRO)[0])


class Falas(unittest.TestCase):
    def test_uma_linha_por_frase_com_o_tempo_do_corte(self):
        saida, _ = cortar(INTEIRO)
        self.assertEqual(falas(saida), ['   0.00 | Hoje tem feira na praça.', '   2.10 | Mas a gente chega cedo para montar a banca.',
                                        '   5.70 | Depois vem o freguês.'])
        self.assertIn('\n== c1 — "Teste" — 7.4 s, 1 trecho(s), fonte f 00:09–00:17\n', saida)

    def test_linha_quebra_em_9_palavras(self):
        saida, _ = cortar([{'a': 10.0, 'de': 'um dois', 'ate': 'onze.'}], fala='um dois três quatro cinco seis sete oito nove dez onze.')
        self.assertEqual([l.split(' | ')[1] for l in falas(saida)], ['Um dois três quatro cinco seis sete oito nove', 'dez onze.'])

    def test_linha_quebra_em_pausa_maior_que_0_45_s(self):
        saida, _ = cortar(INTEIRO, pausas=[(2, 0.5)])   # 0,6 s antes de "feira": o silêncio padrão não encurta
        self.assertEqual([l.split(' | ')[1] for l in falas(saida)][:2], ['Hoje tem', 'feira na praça.'])
        saida, _ = cortar(INTEIRO, pausas=[(2, 0.2)])   # 0,3 s
        self.assertEqual(falas(saida)[0].split(' | ')[1], 'Hoje tem feira na praça.')

    def test_emenda_abre_linha_com_tesoura(self):
        saida, _ = cortar([{'a': 12.0, 'de': 'a gente chega', 'ate': 'para montar'}, {'a': 10.0, 'de': 'tem feira', 'ate': 'na praça.'}])
        self.assertEqual([l.split(' | ')[1] for l in falas(saida)], ['A gente chega cedo para montar', '✂ tem feira na praça.'])
        self.assertEqual(sum('✂' in l for l in falas(cortar(INTEIRO)[0])), 0)

    def test_falas_palavra_por_palavra(self):
        _, pk = cortar([{'a': 10.0, 'de': 'um dois', 'ate': 'onze.'}], fala='um dois três quatro cinco seis sete oito nove dez onze.')
        with contextlib.redirect_stdout(io.StringIO()) as saida:
            amarelo.imprimir_falas(pk, por_palavra=True)
        linhas = saida.getvalue().split('\n')[2:]
        self.assertEqual(linhas, ['   0.00:Um  0.50:dois  0.90:três  1.30:quatro  1.70:cinco  2.10:seis  2.50:sete  2.90:oito  3.30:nove',
                                  '   3.70:dez  4.10:onze.', ''])


class FaixasDaFonte(unittest.TestCase):
    def faixas(self, *spans):
        return amarelo.faixas_fonte({'spans': [{'start': a, 'end': b} for a, b in spans]})

    def test_emenda_a_menos_de_5_s_junta_e_mais_longe_separa(self):
        self.assertEqual(self.faixas((10, 20), (24.5, 30), (35.5, 70)), '00:10–00:30 e 00:35–01:10')

    def test_trecho_seguinte_junta_com_a_faixa_mais_recente(self):
        self.assertEqual(self.faixas((10, 20), (40, 50), (52, 60)), '00:10–00:20 e 00:40–01:00')

    def test_um_trecho_so(self):
        self.assertEqual(self.faixas((65, 130.9)), '01:05–02:10')


if __name__ == '__main__':
    unittest.main()
