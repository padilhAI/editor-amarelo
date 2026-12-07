"""Emendas do corte e ajuste fino de começo e fim de trecho ("ini"/"fim" no cortes.json), usados quando a escuta do
vídeo final acusa resto de palavra vizinha. Roda sem vídeo nem rede."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from amarelo import AJUSTE_DE_EMENDA, emendas_do_corte, montar_picks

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


def cortar(spans):
    with tempfile.TemporaryDirectory() as d:
        pr = ProjDeCorte(d, [{'key': 'c1', 'title': 'Teste', 'spans': spans}])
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

    def test_fim_que_nao_e_numero_e_recusado(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
            cortar([{'a': 12.0, 'de': 'a gente chega', 'ate': 'a banca.', 'fim': 'logo'}])


if __name__ == '__main__':
    unittest.main()
