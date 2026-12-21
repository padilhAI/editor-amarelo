"""Barra asserções negativas com texto curto demais.

`assertNotIn('c1', erro)` falhou na main (execução #66) porque a mensagem trazia
o caminho de uma pasta temporária de nome sorteado, /tmp/tmp1c1b6ssu. Um texto
de até 4 caracteres aparece por acaso nesses nomes; procure algo que só a
mensagem errada teria, como 'corte c1'.
"""
import ast
import pathlib
import unittest

AQUI = pathlib.Path(__file__).resolve().parent
MINIMO = 5


def frageis(arquivo):
    arvore = ast.parse(arquivo.read_text(encoding='utf-8'), filename=str(arquivo))
    for no in ast.walk(arvore):
        if (isinstance(no, ast.Call) and isinstance(no.func, ast.Attribute)
                and no.func.attr == 'assertNotIn' and no.args
                and isinstance(no.args[0], ast.Constant) and isinstance(no.args[0].value, str)
                and len(no.args[0].value) < MINIMO):
            yield f'{arquivo.relative_to(AQUI)}:{no.lineno}: assertNotIn({no.args[0].value!r}, …)'


class AssertsFrageis(unittest.TestCase):
    def test_assert_not_in_sem_texto_curto(self):
        achados = [a for f in sorted(AQUI.rglob('test_*.py')) for a in frageis(f)]
        self.assertEqual(achados, [], 'texto curto demais num assertNotIn (pode aparecer por acaso num caminho '
                                      'temporário); procure algo mais específico:\n' + '\n'.join(achados))


if __name__ == '__main__':
    unittest.main()
