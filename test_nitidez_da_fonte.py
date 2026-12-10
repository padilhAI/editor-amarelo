"""O "cortar" mede a nitidez da fonte nos trechos de cada corte (verificar-final/nitidez.py) e avisa o desfoque com o
tempo no corte e na fonte e como resolver. Estes testes trocam a chamada do medidor por uma resposta escrita à mão:
não precisam de numpy, de OpenCV nem de vídeo.

Rodar:  python3 -m unittest test_nitidez_da_fonte -v
"""
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import amarelo

PK = {'key': 's2', 'fonte': 'c0845', 'spans': [{'start': 25.525, 'end': 27.585}, {'start': 39.12, 'end': 39.75}]}


def resposta(saida, erro=''):
    return types.SimpleNamespace(stdout=saida, stderr=erro, returncode=0)


class NitidezDaFonte(unittest.TestCase):
    def conferir(self, saida, pk=PK):
        """(avisos, resumo, comando) com o medidor respondendo `saida`."""
        with tempfile.TemporaryDirectory() as d:
            pr = types.SimpleNamespace(T=Path(d), pj={'fontes': {'c0845': {'source': '/videos/C0845.MP4'}}})
            with mock.patch.object(amarelo, 'python_base', return_value='python'), \
                    mock.patch.object(amarelo, 'exe', return_value='ffmpeg'), \
                    mock.patch.object(amarelo, 'run', return_value=resposta(saida)) as run:
                avisos, resumo = amarelo.nitidez_da_fonte(pr, pk)
            cmd = run.call_args[0][0] if run.call_args else None
            if cmd:
                self.assertEqual(cmd[cmd.index('--cache') + 1], str(Path(d) / 'nitidez' / 'c0845.json'))
        return avisos, resumo, cmd

    def test_manda_os_trechos_na_ordem_do_corte(self):
        _, resumo, cmd = self.conferir(json.dumps({'regiao': 'rosto', 'amostras': 26, 'desfoques': []}))
        self.assertEqual(cmd[cmd.index('--trechos') + 1], '25.525-27.585,39.120-39.750')
        self.assertEqual(cmd[-1], '/videos/C0845.MP4')
        self.assertEqual(resumo, 'nitidez da fonte: sem desfoque (rosto, 26 amostras)')

    def test_desfoque_vira_aviso_com_tempos_e_conserto(self):
        d = {'corte': [2.06, 2.64], 'fonte': [[39.12, 39.7]], 'toda': [[38.3, 39.7]], 'razao': 0.12}
        avisos, resumo, _ = self.conferir('aviso do OpenCV\n' + json.dumps({'regiao': 'rosto', 'amostras': 26, 'desfoques': [d]}))
        self.assertEqual(len(avisos), 1)
        a = avisos[0]
        for trecho in ('DESFOQUE', '2.06–2.64 s do corte', 'fonte 39.12–39.70 s', '12%', '38.30–39.70 s', 'cortes.json', 'cartão'):
            self.assertIn(trecho, a)
        self.assertIn('1 desfoque', resumo)

    def test_sem_conseguir_medir_segue_com_aviso(self):
        avisos, resumo, _ = self.conferir(json.dumps({'nao_conferido': 'este Python não tem numpy'}))
        self.assertEqual((avisos, resumo), (['nitidez da fonte não conferida: este Python não tem numpy'], ''))
        avisos, _, _ = self.conferir('Traceback (most recent call last):\n  erro\n')
        self.assertIn('a conferência da nitidez da fonte não rodou', avisos[0])

    def test_corte_sem_fonte_conhecida_nao_chama_o_medidor(self):
        avisos, _, cmd = self.conferir('', dict(PK, fonte='outra'))
        self.assertIsNone(cmd)
        self.assertIn('não conferida', avisos[0])


if __name__ == '__main__':
    unittest.main()
