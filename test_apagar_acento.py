"""O finalizar apaga o render reprovado mesmo com acento no nome, em disco exFAT.

14/12/2026: no SSD exFAT, o arquivo gravado com nome em NFD é achado pelo nome em NFC (o do entregas.json), mas
apagar pelo NFC dava FileNotFoundError e o finalizar parava. O teste monta um disco exFAT pequeno (só no macOS)."""
import os
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path

import amarelo


@unittest.skipUnless(sys.platform == 'darwin', 'o defeito é do exFAT no macOS')
class ApagarComAcento(unittest.TestCase):
    def test_apaga_pelo_nome_nfc(self):
        with tempfile.TemporaryDirectory() as t:
            img = Path(t) / 'disco.dmg'
            subprocess.run(['hdiutil', 'create', '-quiet', '-size', '4m', '-fs', 'ExFAT', '-volname', 'TESTEACENTO', str(img)], check=True)
            r = subprocess.run(['hdiutil', 'attach', '-nobrowse', '-mountrandom', t, str(img)], check=True, capture_output=True, text=True)
            pasta = Path(r.stdout.strip().splitlines()[-1].split('\t')[-1].strip())
            try:
                (pasta / unicodedata.normalize('NFD', '01 - técnica.mp4')).write_bytes(b'x')
                nfc = pasta / unicodedata.normalize('NFC', '01 - técnica.mp4')
                self.assertTrue(nfc.is_file())
                amarelo.apagar(nfc)
                self.assertFalse([n for n in os.listdir(pasta) if 'cnica' in n])
            finally:
                subprocess.run(['hdiutil', 'detach', '-quiet', str(pasta)], check=False)

    def test_arquivo_que_nao_existe_ainda_falha(self):
        with tempfile.TemporaryDirectory() as t, self.assertRaises(FileNotFoundError):
            amarelo.apagar(Path(t) / 'nao-existe.mp4')


if __name__ == '__main__':
    unittest.main()
