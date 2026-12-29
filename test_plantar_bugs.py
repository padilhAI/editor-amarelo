"""O plantador de bugs troca uma coisa por vez, só dentro do alvo, diz quem morreu e devolve o arquivo como estava.
Roda sem vídeo nem rede: o arquivo com bug e o teste dele ficam numa pasta temporária."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import plantar_bugs

FONTE = '''LIMITE = 3


def passa(x):
    """Até o limite, passa."""
    return x <= LIMITE


def sem_teste(x):
    if x > 0 and x != 7:
        return 'é isso'
    return None
'''
TESTE = '''import unittest

from alvo import passa


class Passa(unittest.TestCase):
    def test_limite(self):
        self.assertTrue(passa(3))
        self.assertFalse(passa(4))
'''


def trocas(alvos, fonte=FONTE):
    return sorted(m['troca'] for m in plantar_bugs.bugs(fonte, alvos))


class Bugs(unittest.TestCase):
    def test_comparacao_e_retorno_do_alvo(self):
        self.assertEqual(trocas(['passa']), ['x <= LIMITE → False', 'x <= LIMITE → True', 'x <= LIMITE → x < LIMITE'])

    def test_condicao_numero_e_valor_devolvido(self):
        self.assertEqual(trocas(['sem_teste', 'LIMITE']), sorted([
            'x > 0 and x != 7 → x > 0 or x != 7', 'x > 0 and x != 7 → not (x > 0 and x != 7)', 'x > 0 → x >= 0',
            'x != 7 → x == 7', '0 → 1', '0 → -1', '7 → 8', '7 → 6', "'é isso' → None", '3 → 4', '3 → 2']))

    def test_numero_decimal_dobra_e_cai_pela_metade(self):
        self.assertEqual(trocas(['PAUSA'], 'PAUSA = 0.3\n'), ['0.3 → 0.15', '0.3 → 0.6'])

    def test_cada_bug_muda_uma_linha_so_e_fora_do_alvo_nada(self):
        original = FONTE.split('\n')
        for m in plantar_bugs.bugs(FONTE, ['passa', 'sem_teste']):
            mudadas = [n for n, (a, b) in enumerate(zip(original, m['fonte'].split('\n')), 1) if a != b]
            self.assertEqual(mudadas, [m['linha']], m['troca'])
            self.assertIn(m['linha'], {'passa': (6,), 'sem_teste': (10, 11)}[m['alvo']])

    def test_acento_antes_da_troca_na_mesma_linha(self):
        fonte = "def rotulo(x):\n    return 'ação' if x > 9 else 'não'\n"
        linhas = [m['fonte'].split('\n')[1] for m in plantar_bugs.bugs(fonte, ['rotulo'])]
        self.assertIn("    return 'ação' if (x >= 9) else 'não'", linhas)
        self.assertIn("    return 'ação' if x > (10) else 'não'", linhas)

    def test_metodo_de_classe_e_alvo_que_nao_existe(self):
        fonte = 'class Corte:\n    def curto(self, d):\n        return d < 5\n'
        self.assertIn('d < 5 → d <= 5', trocas(['Corte.curto'], fonte))
        with self.assertRaisesRegex(ValueError, 'alvo não encontrado: curto'):
            plantar_bugs.bugs(fonte, ['curto'])


class Medida(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.arq = Path(self.tmp.name) / 'alvo.py'
        self.teste = Path(self.tmp.name) / 'test_alvo.py'
        self.arq.write_text(FONTE, encoding='utf-8')
        self.teste.write_text(TESTE, encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def test_bug_com_teste_morre_e_bug_sem_teste_sobrevive(self):
        lista = plantar_bugs.medir(self.arq, ['passa', 'sem_teste'], [self.teste], linhas=(6, 11))
        self.assertEqual([(m['alvo'], m['resultado']) for m in lista], [('passa', 'morto')] * 3 + [('sem_teste', 'vivo')])
        self.assertIn('test_limite', lista[0]['por'])
        self.assertEqual(self.arq.read_text(encoding='utf-8'), FONTE)

    def test_teste_vermelho_sem_bug_nao_mede_nada(self):
        self.teste.write_text(TESTE.replace('passa(4)', 'passa(2)'), encoding='utf-8')
        with self.assertRaisesRegex(RuntimeError, 'já falham sem bug nenhum'):
            plantar_bugs.medir(self.arq, ['passa'], [self.teste])
        self.assertEqual(self.arq.read_text(encoding='utf-8'), FONTE)

    def test_parar_no_meio_devolve_o_arquivo(self):
        def interrompe(cmds, tempo):
            if self.arq.read_text(encoding='utf-8') != FONTE:
                raise KeyboardInterrupt
            return 'vivo', ''
        with mock.patch.object(plantar_bugs, 'rodar', interrompe), self.assertRaises(KeyboardInterrupt):
            plantar_bugs.medir(self.arq, ['passa'], [self.teste])
        self.assertEqual(self.arq.read_text(encoding='utf-8'), FONTE)


if __name__ == '__main__':
    unittest.main()
