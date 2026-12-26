import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

from avisar_remendos import remendos

AQUI = pathlib.Path(__file__).resolve().parent


class Remendos(unittest.TestCase):
    def acha(self, texto, tipo='py'):
        return [n for n, _ in remendos(texto, tipo)]

    def test_pega_remendo(self):
        for c in ('Solução temporária: espera o áudio', 'por enquanto fica assim', 'O certo seria checar o arquivo',
                  'TODO: tirar', 'workaround for the race', 'exigiria uma mudança maior', 'contorna o bug do corte'):
            with self.subTest(c):
                self.assertEqual(self.acha(f'x = 1  # {c}\n'), [1])
                self.assertEqual(self.acha(f'x = 1; // {c}\n', 'js'), [1])

    def test_nao_pega_portugues_comum(self):
        for c in ('todo span tem fala', 'apaga a pasta temporária', 'contorno do texto em preto', 'o vídeo abre nítido'):
            with self.subTest(c):
                self.assertEqual(self.acha(f'x = 1  # {c}\n'), [])

    def test_ignora_texto_que_nao_e_comentario(self):
        self.assertEqual(self.acha('x = "# por enquanto"\n'), [])
        self.assertEqual(self.acha('const u = "https://a.b/TODO"\n', 'js'), [])

    def test_link_em_qualquer_linha_do_bloco_libera(self):
        self.assertEqual(self.acha('# workaround do FFmpeg com 5.1\n# https://trac.ffmpeg.org/ticket/1\nx = 1\n'), [])
        self.assertEqual(self.acha('# https://a.b/1\nx = 1\n# por enquanto\n'), [3])

    def test_commit_avisa_so_da_linha_nova_e_nao_barra(self):
        with tempfile.TemporaryDirectory() as d:
            env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_') and k != 'GITHUB_ACTIONS'}

            def git(*a):
                return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', *a], cwd=d, env=env,
                                      check=True, capture_output=True, encoding='utf-8')
            git('init', '-q')
            arq = pathlib.Path(d, 'ação.py')
            arq.write_text('a = 1  # por enquanto\n', encoding='utf-8')
            git('add', '.')
            git('commit', '-qm', 'um')
            arq.write_text('a = 1  # por enquanto\nb = 2\nc = 3  # o certo seria medir\n', encoding='utf-8')
            git('add', '.')
            r = subprocess.run([sys.executable, str(AQUI / 'avisar_remendos.py')], cwd=d, env=env,
                               capture_output=True, encoding='utf-8')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('ação.py:3: o certo seria medir', r.stderr)
            self.assertNotIn('ação.py:1:', r.stderr)


if __name__ == '__main__':
    unittest.main()
