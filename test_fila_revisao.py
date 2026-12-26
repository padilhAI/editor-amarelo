"""Fila geral das notas do revisar: espelho por projeto, atendida × apagada, assunto repetido e o comando fila. Sem navegador."""
import argparse
import contextlib
import io
import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

import amarelo


class Assuntos(unittest.TestCase):
    def test_por_palavra_sem_acento(self):
        f = amarelo.assuntos_da_nota
        self.assertEqual(f('tira a pausa preta'), ['pausa e silêncio'])
        self.assertEqual(f('Começa antes e corta o SILÊNCIO'), ['começo do corte', 'pausa e silêncio'])
        self.assertEqual(f('ficou estranho'), [])

    def test_fala_citada_nao_conta(self):
        self.assertEqual(amarelo.assuntos_da_nota('começa em "o fim da pausa"'), ['começo do corte'])

    def test_palavra_inteira(self):
        self.assertEqual(amarelo.assuntos_da_nota('decoração sombria'), [])   # não é "cor" nem "som"


class PedidoComRepetido(unittest.TestCase):
    CORTES = [{'key': 's1', 'title': 'Um'}, {'key': 's2', 'title': 'Dois'}]

    def test_mesmo_assunto_em_dois_cortes_vem_no_topo(self):
        p = amarelo.pedido_revisao([{'key': 's2', 't': 1, 'texto': 'pausa preta sobrando'},
                                    {'key': 's1', 't': 2, 'texto': 'tira o silêncio'}], self.CORTES).split('\n')
        self.assertIn('causa é uma só', p[0])
        self.assertEqual(p[1:4], ['- pausa e silêncio: s1, s2', '', 'correções da revisão:'])

    def test_duas_notas_no_mesmo_corte_nao_sao_repeticao(self):
        p = amarelo.pedido_revisao([{'key': 's1', 't': 1, 'texto': 'tira a pausa'}, {'key': 's1', 't': 2, 'texto': 'outra pausa'}], self.CORTES)
        self.assertTrue(p.startswith('correções da revisão:'))

    def test_assunto_ja_corrigido_antes(self):
        antes = [{'projeto': '/a', 'corte': 'x1', 'texto': 'pausa'}, {'projeto': '/b', 'corte': 'x1', 'texto': 'pausa longa'}]
        p = amarelo.pedido_revisao([{'key': 's1', 't': 1, 'texto': 'tira a pausa'}], self.CORTES, antes)
        self.assertIn('- pausa e silêncio: s1; já corrigido antes em 2 cortes', p)


class Fila(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name).resolve()
        self.arq = self.t / 'casa' / 'fila.json'
        cfg = mock.patch.dict(amarelo.CFG, {'fila_revisao': str(self.arq)})
        cfg.start()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(cfg.stop)

    def projeto(self, nome, cortes=('s1', 's2')):
        P = self.t / nome
        P.mkdir()
        (P / 'final.mp4').write_bytes(b'x' * 100)
        srv = amarelo.servidor_revisao(P / '_trabalho' / 'revisao', [{'key': k, 'title': k.upper(), 'out': str(P / 'final.mp4')} for k in cortes], projeto=str(P))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return P, 'http://127.0.0.1:%d' % srv.server_address[1]

    def post(self, url, rota, d):
        with urllib.request.urlopen(urllib.request.Request(url + rota, data=json.dumps(d).encode()), timeout=5) as r:
            return r.status

    def fila(self):
        return json.loads(self.arq.read_text(encoding='utf-8'))

    def comando(self, **k):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            amarelo.cmd_fila(argparse.Namespace(**dict({'projeto': None, 'atendida': None}, **k)))
        return saida.getvalue()

    def test_dois_projetos_na_mesma_fila(self):
        (A, a), (B, b) = self.projeto('A'), self.projeto('B')
        self.post(a, '/nota', {'key': 's1', 't': 3, 'texto': 'tira a pausa'})
        self.post(b, '/nota', {'key': 's1', 't': 4, 'texto': 'pausa longa demais'})
        self.post(b, '/nota', {'key': 's2', 't': 5, 'texto': 'ficou estranho'})
        self.assertEqual([(i['projeto'], i['corte'], i['titulo']) for i in self.fila()], [(str(A), 's1', 'S1'), (str(B), 's1', 'S1'), (str(B), 's2', 'S2')])
        s = self.comando()
        self.assertIn('FILA: 3 notas abertas em 3 cortes', s)
        self.assertIn('pausa e silêncio: 2 cortes agora', s)
        self.assertIn('ficou estranho', s.split('SEM REPETIÇÃO')[1])
        s = self.comando(projeto=str(A))
        self.assertIn('FILA: 1 nota aberta em 1 corte\n', s)
        self.assertNotIn('longa demais', s)

    def test_apagar_some_e_atendida_fica_no_historico(self):
        P, u = self.projeto('A')
        for texto in ('tira a pausa', 'nota por engano'):
            self.post(u, '/nota', {'key': 's1', 't': 1, 'texto': texto})
        pausa, engano = [i['id'] for i in self.fila()]
        self.post(u, '/apagar', {'id': engano})
        self.post(u, '/atendida', {'id': pausa})
        [i] = self.fila()
        self.assertEqual(i['id'], pausa)
        self.assertTrue(i['atendida_em'])
        self.assertEqual((P / '_trabalho' / 'revisao' / 'PEDIDO.md').read_text(encoding='utf-8'), '')
        self.post(u, '/nota', {'key': 's2', 't': 1, 'texto': 'outra pausa'})
        self.assertIn('já corrigido antes em 1 corte', (P / '_trabalho' / 'revisao' / 'PEDIDO.md').read_text(encoding='utf-8'))

    def test_atendida_pelo_comando_tira_do_pedido(self):
        P, u = self.projeto('A')
        self.post(u, '/nota', {'key': 's1', 't': 1, 'texto': 'tira a pausa'})
        self.post(u, '/nota', {'key': 's2', 't': 2, 'texto': 'troca o destaque'})
        pedido = P / '_trabalho' / 'revisao' / 'PEDIDO.md'
        cod = amarelo.codigo_nota(self.fila()[0]['id'])
        self.assertIn('tira a pausa [%s]' % cod, pedido.read_text(encoding='utf-8'))
        self.assertIn('atendida: s1', self.comando(atendida=[cod]))
        self.assertNotIn('tira a pausa', pedido.read_text(encoding='utf-8'))
        self.assertIn('s2 ("S2"):', pedido.read_text(encoding='utf-8'))
        self.assertEqual([bool(i.get('atendida_em')) for i in self.fila()], [True, False])

    def test_atendida_com_o_projeto_fora_do_ar(self):
        amarelo.gravar_fila([{'id': 's1-000001-abc123', 'projeto': str(self.t / 'sumiu'), 'corte': 's1', 'titulo': 'Um', 't': 1, 'texto': 'pausa'}])
        self.assertIn('mudou só a fila', self.comando(atendida=['abc123']))
        self.assertTrue(self.fila()[0]['atendida_em'])
        self.assertIn('nenhuma nota aberta', self.comando())

    def test_codigo_desconhecido_para(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.comando(atendida=['nada'])

    def test_fila_estragada_nao_perde_a_nota_nem_e_sobrescrita(self):
        P, u = self.projeto('A')
        self.arq.parent.mkdir(parents=True)
        self.arq.write_text('{estragado', encoding='utf-8')
        with contextlib.redirect_stdout(io.StringIO()) as s:
            self.assertEqual(self.post(u, '/nota', {'key': 's1', 't': 1, 'texto': 'tira a pausa'}), 200)
        self.assertIn('AVISO', s.getvalue())
        self.assertIn('tira a pausa', (P / '_trabalho' / 'revisao' / 'PEDIDO.md').read_text(encoding='utf-8'))
        self.assertEqual(self.arq.read_text(encoding='utf-8'), '{estragado')


if __name__ == '__main__':
    unittest.main()
