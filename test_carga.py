"""base e finalizar não rodam sem --carga; leve = um por vez e prioridade baixa (pedido do dono em 14/12/2026)."""
import contextlib
import io
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import amarelo

AMARELO = str(Path(__file__).resolve().parent / 'amarelo.py')
CARREGAR = ('import sys, os, types, importlib.util as u; s=u.spec_from_file_location("am", %r); '
            'm=u.module_from_spec(s); s.loader.exec_module(m); ' % AMARELO)


def python(codigo):
    return subprocess.run([sys.executable, '-c', CARREGAR + codigo], capture_output=True, text=True, encoding='utf-8')


class Carga(unittest.TestCase):
    def test_sem_carga_recusa_e_manda_perguntar(self):
        for cmd in ('base', 'finalizar'):
            r = subprocess.run([sys.executable, AMARELO, cmd, '-p', '/caminho/que/nao/existe'],
                               capture_output=True, text=True, encoding='utf-8')
            self.assertNotEqual(r.returncode, 0, cmd)
            self.assertIn('--carga', r.stdout, cmd)
            self.assertIn('pergunte ao dono', r.stdout, cmd)

    def test_leve_roda_um_por_vez_em_prioridade_baixa(self):
        r = python('a=types.SimpleNamespace(carga="leve", paralelo=4); m.aplicar_carga(a, "paralelo"); print(a.paralelo, os.nice(0))')
        self.assertEqual(r.returncode, 0, r.stderr)
        paralelo, nice = r.stdout.strip().splitlines()[-1].split()
        self.assertEqual(paralelo, '1')
        self.assertGreaterEqual(int(nice), 15)

    def test_total_mantem_o_pedido(self):
        r = python('a=types.SimpleNamespace(carga="total", workers=5); m.aplicar_carga(a, "workers"); print(a.workers, os.nice(0))')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip().splitlines()[-1], '5 0')

    def test_o_autoteste_passa_carga_nos_passos_que_exigem(self):
        feito = mock.Mock(returncode=0, stderr='', stdout='reaproveitada picks.json ok base ok prévia ok PRONTO')
        with mock.patch.object(amarelo, 'run'), mock.patch.object(amarelo.subprocess, 'run', return_value=feito) as rodou, \
                contextlib.redirect_stdout(io.StringIO()):
            amarelo.teste_completo()
        passos = {c.args[0][2]: c.args[0][3:] for c in rodou.call_args_list}
        for cmd in ('base', 'finalizar'):
            self.assertIn('--carga', passos[cmd], cmd)

    def test_o_autoteste_nao_grava_no_registro_do_usuario(self):
        feito = mock.Mock(returncode=0, stderr='', stdout='reaproveitada picks.json ok base ok prévia ok PRONTO')
        with mock.patch.object(amarelo, 'run'), mock.patch.object(amarelo.subprocess, 'run', return_value=feito) as rodou, \
                contextlib.redirect_stdout(io.StringIO()):
            amarelo.teste_completo()
        for c in rodou.call_args_list:
            projeto = Path(c.args[0][c.args[0].index('-p') + 1])
            with mock.patch.dict(os.environ, c.kwargs['env'], clear=True), \
                    mock.patch.dict(amarelo.CFG, {'registro_cortes': '/registro/do/usuario.csv'}):
                self.assertEqual(amarelo.registro_cortes().parent, projeto.parent, c.args[0][2])


if __name__ == '__main__':
    unittest.main()
