"""A base não sai do Pad Cut AI: a imagem dele escorrega nas emendas e a boca descola da voz (14/12/2026)."""
import importlib.util
import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path

spec = importlib.util.spec_from_file_location('amarelo', str(Path(__file__).resolve().parent / 'amarelo.py'))
am = importlib.util.module_from_spec(spec)
spec.loader.exec_module(am)


class BaseSemPadCut(unittest.TestCase):
    def test_config_padcut_e_recusado(self):
        antes = dict(am.CFG)
        am.CFG.update({'enquadramento': 'padcut', 'padcut': '/qualquer'})
        try:
            saida = io.StringIO()
            with redirect_stdout(saida), self.assertRaises(SystemExit):
                am.motor_da_base()
            self.assertIn('não é mais aceito', saida.getvalue())
        finally:
            am.CFG.clear()
            am.CFG.update(antes)


if __name__ == '__main__':
    unittest.main()
