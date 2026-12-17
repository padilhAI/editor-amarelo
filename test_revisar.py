"""Revisão no navegador: faixa de bytes (pular no vídeo), pedido gerado das notas e o servidor local. Sem navegador."""
import base64
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import amarelo


class FaixaBytes(unittest.TestCase):
    def test_faixas(self):
        f = amarelo.faixa_bytes
        self.assertEqual(f('bytes=0-99', 1000), (0, 99))
        self.assertEqual(f('bytes=500-', 1000), (500, 999))
        self.assertEqual(f('bytes=-300', 1000), (700, 999))
        self.assertEqual(f('bytes=900-5000', 1000), (900, 999))   # fim além do arquivo: corta no fim
        self.assertEqual(f('bytes=-5000', 1000), (0, 999))

    def test_sem_faixa_valida(self):
        f = amarelo.faixa_bytes
        for cab in (None, '', 'bytes=-', 'bytes=1000-', 'bytes=50-10', 'bytes=-0', 'itens=0-1', 'bytes=0-1,5-9'):
            self.assertIsNone(f(cab, 1000), cab)
        self.assertIsNone(f('bytes=0-1', 0))


class Pedido(unittest.TestCase):
    CORTES = [{'key': 's1-gancho', 'title': 'O gancho'}, {'key': 's2-preco', 'title': 'Preço'}]

    def test_ordem_dos_cortes_e_do_tempo(self):
        notas = [{'key': 's2-preco', 't': 3.0, 'texto': 'tira a pausa preta'},
                 {'key': 's1-gancho', 't': 72.46, 'texto': '  começa  antes,\n em "olha só" ', 'quadro': 'quadros/a.jpg'},
                 {'key': 's1-gancho', 't': 1.2, 'texto': 'destaque errado'}]
        p = amarelo.pedido_revisao(notas, self.CORTES).split('\n')
        self.assertEqual(p[0], 'correções da revisão:')
        self.assertEqual(p[1], 's1-gancho ("O gancho"):')
        self.assertEqual(p[2], '- aos 0:01.2: destaque errado')
        self.assertEqual(p[3], '- aos 1:12.5: começa antes, em "olha só" (quadro: quadros/a.jpg)')
        self.assertEqual(p[4], 's2-preco ("Preço"):')
        self.assertEqual(p[-1], 'me mostra o quadro antes e depois de cada mudança.')

    def test_sem_notas_nao_gera_pedido(self):
        self.assertEqual(amarelo.pedido_revisao([], self.CORTES), '')
        self.assertEqual(amarelo.pedido_revisao([{'key': 's1-gancho', 't': 1, 'texto': '  '}], self.CORTES), '')


class Servidor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.video = t / 'final.mp4'
        self.video.write_bytes(bytes(range(256)) * 40)   # 10.240 bytes; o conteúdo não precisa ser vídeo
        self.pasta = t / '_trabalho' / 'revisao'
        self.srv = amarelo.servidor_revisao(self.pasta, [{'key': 's1', 'title': 'Um', 'out': str(self.video)}])
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = 'http://127.0.0.1:%d' % self.srv.server_address[1]

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def pedir(self, caminho, dados=None, cab=None):
        req = urllib.request.Request(self.url + caminho, data=None if dados is None else json.dumps(dados).encode(), headers=cab or {})
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, dict(r.headers), r.read()

    def test_pagina_e_lista(self):
        st, _, corpo = self.pedir('/')
        self.assertEqual(st, 200)
        self.assertIn(b'Copiar o pedido', corpo)
        self.assertEqual(json.loads(self.pedir('/cortes')[2]), [{'key': 's1', 'title': 'Um'}])

    def test_video_com_faixa(self):
        st, cab, corpo = self.pedir('/video/s1', cab={'Range': 'bytes=100-199'})
        self.assertEqual(st, 206)
        self.assertEqual(cab['Content-Range'], 'bytes 100-199/10240')
        self.assertEqual(corpo, self.video.read_bytes()[100:200])
        st, cab, corpo = self.pedir('/video/s1')
        self.assertEqual((st, len(corpo), cab['Accept-Ranges']), (200, 10240, 'bytes'))
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.pedir('/video/s1', cab={'Range': 'bytes=99999-'})
        self.assertEqual(e.exception.code, 416)

    def test_nota_vira_pedido_e_apagar_tira(self):
        jpg = 'data:image/jpeg;base64,' + base64.b64encode(b'\xff\xd8quadro\xff\xd9').decode()
        self.pedir('/nota', {'key': 's1', 't': 12.34, 'texto': 'começa antes', 'imagem': jpg})
        notas = json.loads(self.pedir('/notas')[2])
        self.assertEqual(len(notas), 1)
        self.assertEqual((self.pasta / notas[0]['quadro']).read_bytes(), b'\xff\xd8quadro\xff\xd9')
        st, _, img = self.pedir('/quadro/' + notas[0]['quadro'].replace('/', '%2F'))
        self.assertEqual(img, b'\xff\xd8quadro\xff\xd9')
        pedido = (self.pasta / 'PEDIDO.md').read_text(encoding='utf-8')
        self.assertIn('- aos 0:12.3: começa antes (quadro: quadros/', pedido)
        self.assertEqual(self.pedir('/pedido')[2].decode('utf-8').strip(), pedido.strip())
        self.pedir('/apagar', {'id': notas[0]['id']})
        self.assertEqual(json.loads(self.pedir('/notas')[2]), [])
        self.assertEqual((self.pasta / 'PEDIDO.md').read_text(encoding='utf-8'), '')

    def test_recusa_corte_desconhecido_e_nota_vazia(self):
        for d in ({'key': 'outro', 't': 1, 'texto': 'x'}, {'key': 's1', 't': 1, 'texto': '   '}):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.pedir('/nota', d)
            self.assertEqual(e.exception.code, 400)
        with self.assertRaises(urllib.error.HTTPError):
            self.pedir('/quadro/..%2F..%2Ffinal.mp4')   # não sai da pasta de quadros


if __name__ == '__main__':
    unittest.main()
