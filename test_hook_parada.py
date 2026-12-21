"""Hook de parada (hooks/sem-revisar-ao-parar.py, chamado por "amarelo parada"): bloqueia só quando um corte do trabalho ficou por fazer."""
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

AQUI = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('sem_revisar', str(AQUI / 'hooks' / 'sem-revisar-ao-parar.py'))
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)


class Parada(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.projeto = t / 'projeto'
        (self.projeto / '_trabalho').mkdir(parents=True)
        self.transcricao = t / 'agente.jsonl'
        self.transcricao.write_text(json.dumps({'message': {'content': [
            {'type': 'tool_result', 'content': 'PROJETO: %s  (perfil padrao, criado em hoje)\n' % self.projeto}]}}) + '\n',
            encoding='utf-8')
        self.estado = t / 'estado_falso.py'

    def tearDown(self):
        self.tmp.cleanup()

    def rodar(self, linhas_do_estado, entrada=None):
        """Roda o hook com um "amarelo estado" falso que imprime as linhas dadas; devolve (código, stderr)."""
        self.estado.write_text('print(%r)\n' % '\n'.join(linhas_do_estado), encoding='utf-8')
        entrada = entrada if entrada is not None else {'agent_transcript_path': str(self.transcricao)}
        erro = io.StringIO()
        with mock.patch.object(hook, 'amarelo', lambda: [sys.executable, str(self.estado)]), \
                mock.patch('sys.stdin', io.StringIO(json.dumps(entrada))), mock.patch('sys.stderr', erro):
            return hook.main(), erro.getvalue()

    def test_revisar_bloqueia_com_a_lista(self):
        codigo, erro = self.rodar(['- c1 "Abertura": PRONTO — 30.0 s | base ok | edição ok | final ok',
                                   '- c2 "Meio": REVISAR — 41.2 s | base ok | edição ok | final ok'])
        self.assertEqual(codigo, 2)
        self.assertIn('corte c2 "Meio" está REVISAR', erro)
        self.assertNotIn('corte c1', erro)

    def test_desatualizado_conta_so_com_a_base_presente(self):
        self.assertEqual(self.rodar(['- c1 "A": DESATUALIZADO (edição mudou) — 30.0 s | base ok | final ok'])[0], 2)
        self.assertEqual(self.rodar(['- c1 "A": DESATUALIZADO (base falta) — 30.0 s | base falta | final ok'])[0], 0)

    def test_tudo_pronto_deixa_terminar(self):
        self.assertEqual(self.rodar(['- c1 "A": PRONTO — 30.0 s | base ok | final ok'])[0], 0)

    def test_segunda_parada_deixa_terminar(self):
        entrada = {'agent_transcript_path': str(self.transcricao), 'stop_hook_active': True}
        self.assertEqual(self.rodar(['- c2 "Meio": REVISAR — 41.2 s | base ok'], entrada)[0], 0)

    def test_pasta_sem_trabalho_e_ignorada(self):
        (self.projeto / '_trabalho').rmdir()
        self.assertEqual(self.rodar(['- c2 "Meio": REVISAR — 41.2 s | base ok'])[0], 0)

    def test_comando_parada_nao_bloqueia_com_entrada_ruim(self):
        for entrada in ('lixo', '{}', json.dumps({'transcript_path': '/nao/existe.jsonl'})):
            r = subprocess.run([sys.executable, str(AQUI / 'amarelo.py'), 'parada'], input=entrada,
                               capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, (entrada, r.stderr))


if __name__ == '__main__':
    unittest.main()
