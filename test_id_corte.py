"""Id do bruto e do corte e registro geral de cortes (bruto → corte → arquivo → post → métricas). Sem vídeo nem rede."""
import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import amarelo


class IdDoCorte(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.P = t / 'projeto'
        T = self.P / '_trabalho'
        T.mkdir(parents=True)
        (T / 'projeto.json').write_text(json.dumps({'criado': '2026-12-09', 'perfil': 'padrao', 'fontes': {
            'c0842': {'source': str(t / 'C0842.MP4'), 'video': {'gravado': '2026-12-01'}},   # gravado antes do projeto
            'c0843': {'source': str(t / 'sumiu.MP4')}}}), encoding='utf-8')                  # projeto antigo, sem data
        palavras = [{'word': w, 'start': i, 'end': i + 0.5} for i, w in enumerate('Mapeie os padrões de quem tem resultado hoje mesmo'.split())]
        (T / 'picks.json').write_text(json.dumps([
            {'key': 's1-padroes', 'title': 'Mapeie os padrões', 'fonte': 'c0842', 'words': palavras,
             'spans': [{'start': 9.9, 'end': 14.16}, {'start': 18.8, 'end': 25.68}], 'duration': 11.3},
            {'key': 's2-eco', 'title': 'O ecossistema', 'fonte': 'c0843', 'words': palavras[:2],
             'spans': [{'start': 1.1, 'end': 3.0}], 'duration': 1.9}]), encoding='utf-8')
        self.reg = t / 'registro-cortes.csv'
        self.cfg = mock.patch.dict(amarelo.CFG, {'registro_cortes': str(self.reg)})
        self.cfg.start()
        self.pr = amarelo.Proj(str(self.P))

    def tearDown(self):
        self.cfg.stop()
        self.tmp.cleanup()

    def ler(self):
        with open(self.reg, newline='', encoding='utf-8-sig') as f:
            return list(csv.DictReader(f))

    def test_id_usa_a_data_da_gravacao_e_o_nome_do_arquivo(self):
        self.assertEqual(self.pr.id_corte('s1-padroes'), '261201-c0842-s1-padroes')

    def test_projeto_antigo_sem_o_arquivo_usa_a_data_do_projeto_e_guarda(self):
        self.assertEqual(self.pr.id_bruto('c0843'), '261209-c0843')
        pj = json.loads((self.P / '_trabalho' / 'projeto.json').read_text(encoding='utf-8'))
        self.assertEqual(pj['fontes']['c0843']['id'], '261209-c0843')

    def test_projeto_antigo_com_o_arquivo_le_a_data_de_gravacao_dele(self):
        Path(self.pr.pj['fontes']['c0843']['source']).write_bytes(b'')
        with mock.patch.object(amarelo, 'probe', return_value=({'gravado': '2026-11-30'}, 2)):
            self.assertEqual(self.pr.id_bruto('c0843'), '261130-c0843')

    def test_registro_tem_tempos_no_bruto_e_como_abre(self):
        amarelo.registrar_corte(self.pr, 's1-padroes', '/x/01 - Mapeie.mp4', True, 11.3)
        [l] = self.ler()
        self.assertEqual((l['id'], l['bruto_id'], l['inicio_no_bruto'], l['fim_no_bruto'], l['ok']),
                         ('261201-c0842-s1-padroes', '261201-c0842', '9.90', '25.68', 'sim'))
        self.assertEqual(l['abre_com'], 'Mapeie os padrões de quem tem resultado hoje')

    def test_registrar_devolve_o_arquivo_do_registro(self):
        self.assertEqual(amarelo.registrar_corte(self.pr, 's1-padroes', '/x/a.mp4', True, 11.3), self.reg)

    def test_renderizar_de_novo_atualiza_sem_perder_o_que_foi_preenchido_a_mao(self):
        amarelo.registrar_corte(self.pr, 's1-padroes', '/x/a.mp4', False, 11.3)
        amarelo.registrar_corte(self.pr, 's2-eco', '/x/b.mp4', True, 1.9)
        linhas = self.ler()
        linhas[0].update(post_link='https://instagram.com/p/xyz', retencao_3s='71')
        with open(self.reg, 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.DictWriter(f, fieldnames=list(linhas[0]))
            w.writeheader()
            w.writerows(linhas)
        amarelo.registrar_corte(self.pr, 's1-padroes', '/x/a2.mp4', True, 11.3)
        linhas = self.ler()
        self.assertEqual([l['id'] for l in linhas], ['261201-c0842-s1-padroes', '261209-c0843-s2-eco'])
        self.assertEqual((linhas[0]['arquivo'], linhas[0]['ok'], linhas[0]['post_link'], linhas[0]['retencao_3s']),
                         ('/x/a2.mp4', 'sim', 'https://instagram.com/p/xyz', '71'))


class DataDaGravacao(unittest.TestCase):
    def test_formato(self):
        self.assertEqual(amarelo.id_bruto('2026-12-01', 'c0842'), '261201-c0842')
        self.assertEqual(amarelo.id_bruto('', 'video'), 'semdata-video')


if __name__ == '__main__':
    unittest.main()
