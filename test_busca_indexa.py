"""Transcrição nova entra no índice da busca por assunto sem ninguém lembrar de rodar "busca.py indexar"."""
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import amarelo


class IndexaAoTranscrever(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.busca = t / 'busca-transcricoes'
        py = self.busca / '.venv' / ('Scripts/python.exe' if amarelo.WINDOWS else 'bin/python')
        py.parent.mkdir(parents=True)
        # "python" falso: grava os argumentos que recebeu, como a busca de verdade receberia
        py.write_text('#!%s\nimport sys, pathlib\npathlib.Path(sys.argv[0]).with_name("chamada.txt").write_text("\\n".join(sys.argv[1:]))\n'
                      % sys.executable, encoding='utf-8')
        py.chmod(0o755)
        (self.busca / 'busca.py').write_text('', encoding='utf-8')
        self.chamada = py.with_name('chamada.txt')
        self.T = t / 'projeto' / '_trabalho'
        self.T.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_sem_busca_instalada_nao_faz_nada(self):
        with mock.patch.dict(amarelo.CFG, {}, clear=True):
            self.assertIsNone(amarelo.indexar_na_busca(self.T))
        self.assertFalse((self.T / 'qa').exists())

    @unittest.skipIf(amarelo.WINDOWS, 'o python falso é um script com #!')
    def test_chama_indexar_na_pasta_de_trabalho(self):
        with mock.patch.dict(amarelo.CFG, {'busca_transcricoes': str(self.busca)}):
            log = amarelo.indexar_na_busca(self.T)
        self.assertEqual(log, self.T / 'qa' / 'busca-indexar.log')
        for _ in range(50):   # roda solto: espera o processo terminar
            if self.chamada.is_file():
                break
            time.sleep(0.1)
        self.assertEqual(self.chamada.read_text(encoding='utf-8').split('\n'),
                         [str(self.busca / 'busca.py'), 'indexar', str(self.T)])


if __name__ == '__main__':
    unittest.main()
