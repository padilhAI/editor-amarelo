"""Testes de propriedade do corte: regras que valem para qualquer transcrição, conferidas com falas sorteadas pelo
hypothesis (palavras com tempo, pausas longas, gaguejo, trechos tirados com "sem"). Sem vídeo, sem rede, sem fala de
cliente: as palavras saem de um vocabulário inventado. Cada contraexemplo achado fica fixo num @example."""
import contextlib
import datetime
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from hypothesis import HealthCheck, example, given, settings, strategies as st

import amarelo
from amarelo import abertura, emendas_do_corte, fecha_frase, id_bruto, montar_picks, nrm, slug

settings.register_profile('editor', max_examples=int(os.environ.get('HYPOTHESIS_EXEMPLOS', 80)), deadline=None, suppress_health_check=[HealthCheck.too_slow])
settings.load_profile('editor')

VOCAB = ['a', 'e', 'o', 'que', 'de', 'gente', 'vai', 'fazer', 'isso', 'hoje', 'feira', 'banca', 'praça', 'cedo',
         'freguês', 'não', 'é', 'mas', 'então', 'agora']
EPS = 0.002   # arredondamento: spans com 3 casas, palavras com 4


# ---------------------------------------------------------------- geradores
@st.composite
def falas(draw, minimo=3, maximo=30):
    """Palavras no formato do Deepgram, em ordem e sem sobreposição: às vezes coladas (fim = começo da seguinte),
    às vezes com pausa longa, às vezes repetidas (gaguejo)."""
    n = draw(st.integers(minimo, maximo))
    t = round(draw(st.floats(0, 5)), 3)
    ws = []
    for k in range(n):
        base = ws[-1]['word'] if ws and draw(st.integers(0, 5)) == 0 else draw(st.sampled_from(VOCAB))
        pont = draw(st.sampled_from(['', '', '', ',', '.', '?']))
        cap = draw(st.integers(0, 4)) == 0
        dur = round(draw(st.floats(0.05, 0.9)), 3)
        gap = round(draw(st.one_of(st.just(0.0), st.floats(0.0, 0.3), st.floats(0.3, 3.0))), 3)
        ws.append({'word': base, 'punctuated_word': (base[:1].upper() + base[1:] if cap else base) + pont,
                   'start': t, 'end': round(t + dur, 3)})
        t = round(t + dur + gap, 3)
    return ws


@st.composite
def trecho(draw, W, com_ajuste=False):
    """Um trecho do cortes.json sobre W, com "a" e "b" no começo exato de "de" e de "ate" (o "cortar" escolhe a
    ocorrência mais perto deles), e às vezes um "sem" tirando 1 ou 2 palavras de dentro."""
    i = draw(st.integers(0, len(W) - 1))
    j = draw(st.integers(i, min(len(W) - 1, i + 25)))
    n = j - i + 1
    dl, al = draw(st.integers(1, min(3, n))), draw(st.integers(1, min(3, n)))
    s = {'a': W[i]['start'], 'b': W[j - al + 1]['start'],
         'de': ' '.join(w['punctuated_word'] for w in W[i:i + dl]),
         'ate': ' '.join(w['punctuated_word'] for w in W[j - al + 1:j + 1])}
    tirados = []
    if n >= 3 and draw(st.booleans()):
        q = draw(st.integers(1, min(2, n - 1)))
        p = draw(st.integers(i, j - q + 1))
        e0 = draw(st.integers(max(i, p - 1), p))
        e1 = draw(st.integers(p + q - 1, min(j, p + q)))
        toks = []
        for m in range(e0, e1 + 1):
            t = W[m]['punctuated_word']
            if m == p:
                t = '[' + t
            if m == p + q - 1:
                t += ']'
            toks.append(t)
        s['sem'] = [' '.join(toks)]
        tirados = [nrm(W[m]['word']) for m in range(p, p + q)]
    if com_ajuste:
        if draw(st.booleans()):
            s['ini'] = round(W[i]['start'] + draw(st.floats(-amarelo.AJUSTE_DE_EMENDA, amarelo.AJUSTE_DE_EMENDA)), 3)
        if draw(st.booleans()):
            s['fim'] = round(W[j]['end'] + draw(st.floats(-amarelo.AJUSTE_DE_EMENDA, amarelo.AJUSTE_DE_EMENDA)), 3)
    return s, i, j, tirados


SILENCIO = st.one_of(st.just(None), st.just(False), st.floats(0.2, 1.5).map(lambda x: round(x, 2)))


@st.composite
def cortes(draw, com_ajuste=False, max_trechos=3):
    W = draw(falas())
    trechos = [draw(trecho(W, com_ajuste)) for _ in range(draw(st.integers(1, max_trechos)))]
    return W, trechos, draw(SILENCIO)


# ---------------------------------------------------------------- execução do "cortar" sem vídeo
class ProjDeCorte:
    """Projeto mínimo para o montar_picks (como em test_emendas.py), com a fala sorteada."""
    def __init__(self, pasta, W, cortes_json):
        self.T = Path(pasta)
        self.perfil = {}
        self._picks = None
        self.W = W
        (self.T / 'cortes.json').write_text(json.dumps(cortes_json), encoding='utf-8')

    def fonte_id(self, fid=None):
        return 'f'

    def palavras(self, fid):
        return self.W


def rodar_cortar(W, cortes_json):
    """picks do montar_picks, ou a mensagem de erro com que o "cortar" para."""
    with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as saida:
        pr = ProjDeCorte(d, W, cortes_json)
        try:
            montar_picks(pr)
        except SystemExit:
            return None, saida.getvalue()
        return pr._picks, ''


def corte_json(key, spans, sil):
    c = {'key': key, 'title': key, 'spans': spans}
    if sil is not None:
        c['silencio'] = sil
    return c


def silencio_efetivo(sil):
    if sil is None:
        return amarelo.SILENCIO_PADRAO
    return max(0.4, float(sil)) if sil else None


def palavras_por_span(pk):
    """Índice do span de cada palavra do corte, pelo tempo do corte (o span em que a palavra começa)."""
    inicios, acc = [], 0.0
    for s in pk['spans']:
        inicios.append(acc)
        acc += s['end'] - s['start']
    return [max(k for k, a in enumerate(inicios) if a <= w['start'] + EPS) for w in pk['words']]


# ---------------------------------------------------------------- propriedades do corte
class TrechoSozinho(unittest.TestCase):
    """Um corte de um trecho só: o que o "cortar" garante sobre spans e palavras."""

    @given(cortes(max_trechos=1))
    @example(([{'word': 'a', 'punctuated_word': 'A', 'start': 0.0, 'end': 0.5},
               {'word': 'a', 'punctuated_word': 'A', 'start': 0.5, 'end': 1.0}],
              [({'a': 0.0, 'b': 0.0, 'de': 'A', 'ate': 'A'}, 0, 0, [])], None))   # palavra seguinte colada: span até 0,48 s
    def test_spans_e_palavras_do_trecho(self, caso):
        W, [(s, i, j, tirados)], sil = caso
        picks, erro = rodar_cortar(W, [corte_json('c', [s], sil)])
        self.assertIsNotNone(picks, erro)
        pk = picks[0]
        spans, ws = pk['spans'], pk['words']

        # spans com duração positiva, em ordem na fonte e sem sobreposição
        for a in spans:
            self.assertGreater(a['end'], a['start'], spans)
        for a, b in zip(spans, spans[1:]):
            self.assertLessEqual(a['end'], b['start'] + EPS, spans)

        # a duração do corte é a soma dos spans
        self.assertAlmostEqual(pk['duration'], sum(a['end'] - a['start'] for a in spans), delta=EPS * len(spans))

        # ficam as palavras de "de" a "ate", em ordem, menos as que estão entre colchetes no "sem"
        ids = [w['id'] for w in ws]
        self.assertEqual(ids, sorted(set(ids)))
        self.assertTrue(all(i <= m <= j for m in ids))
        fora = [m for m in range(i, j + 1) if m not in ids]
        self.assertEqual(sorted(nrm(W[m]['word']) for m in fora), sorted(tirados))

        # todo span tem fala; cada palavra mantida fica inteira dentro do seu span, e nenhum span leva pedaço de
        # palavra que saiu (vizinha de fora do trecho ou tirada pelo "sem")
        # Exceção do próprio código: o trecho termina 0,02 s antes da palavra seguinte da fonte; se ela vem colada
        # (menos de 0,02 s depois), essa folga vale mais que os últimos 0,02 s da palavra que fecha o trecho.
        colada = j + 1 < len(W) and W[j + 1]['start'] - W[j]['end'] < 0.02
        folga = 0.02 if colada and ids[-1] == j else 0.0
        dono = palavras_por_span(pk)
        self.assertEqual(sorted(set(dono)), list(range(len(spans))))
        for w, k in zip(ws, dono):
            a = spans[k]
            self.assertLessEqual(a['start'], W[w['id']]['start'] + EPS, (w, a))
            self.assertGreaterEqual(a['end'], W[w['id']]['end'] - (folga if w is ws[-1] else 0) - EPS, (w, a))
        for k, a in enumerate(spans):
            meus = {w['id'] for w, d in zip(ws, dono) if d == k}
            for m, x in enumerate(W):
                if m not in meus:
                    sobra = min(a['end'], x['end']) - max(a['start'], x['start'])
                    self.assertLessEqual(sobra, EPS, 'span %s leva pedaço de "%s" %s' % (a, x['word'], x))

        # legenda: tempos do corte, em ordem, sem sobreposição e dentro do vídeo
        for w in ws:
            self.assertGreaterEqual(w['start'], 0)
            self.assertGreater(w['end'], w['start'], w)
            self.assertLessEqual(w['end'], pk['duration'] + (folga if w is ws[-1] else 0) + EPS, (w, pk['duration']))
        for a, b in zip(ws, ws[1:]):
            self.assertLessEqual(a['end'], b['start'] + EPS, (a, b))

        # silêncio: pausa maior que o limite vira ~0,25 s; pausa menor fica como está (se nada saiu entre as palavras)
        lim = silencio_efetivo(sil)
        for a, b in zip(ws, ws[1:]):
            gap_fonte = W[b['id']]['start'] - W[a['id']]['end']
            gap_corte = b['start'] - a['end']
            if lim and gap_fonte > lim:
                self.assertLessEqual(gap_corte, 0.25 + EPS, (a, b))
            elif b['id'] == a['id'] + 1 and (not lim or gap_fonte <= lim):
                self.assertAlmostEqual(gap_corte, gap_fonte, delta=EPS)


class VariosTrechos(unittest.TestCase):
    @given(cortes(max_trechos=3))
    def test_corte_e_a_emenda_dos_trechos_na_ordem_da_lista(self, caso):
        """Um corte de vários trechos é cada trecho sozinho, um depois do outro, na ordem do cortes.json."""
        W, trechos, sil = caso
        cj = [corte_json('todos', [s for s, *_ in trechos], sil)]
        cj += [corte_json('t%d' % n, [s], sil) for n, (s, *_) in enumerate(trechos)]
        picks, erro = rodar_cortar(W, cj)
        self.assertIsNotNone(picks, erro)
        todos, sozinhos = picks[0], picks[1:]
        self.assertEqual(todos['spans'], [a for pk in sozinhos for a in pk['spans']])
        self.assertAlmostEqual(todos['duration'], sum(pk['duration'] for pk in sozinhos), delta=EPS * len(todos['spans']))
        self.assertEqual([w['id'] for w in todos['words']], [w['id'] for pk in sozinhos for w in pk['words']])
        desloc = 0.0
        n = 0
        for pk in sozinhos:
            for q, w in enumerate(pk['words']):
                junto = todos['words'][n]
                n += 1
                if q == 0:
                    continue   # a 1ª palavra de cada corte ganha maiúscula e pode começar no quadro 0
                self.assertEqual(junto['word'], w['word'])
                self.assertAlmostEqual(junto['start'], w['start'] + desloc, delta=EPS * len(todos['spans']))
                self.assertAlmostEqual(junto['end'], w['end'] + desloc, delta=EPS * len(todos['spans']))
            desloc += pk['duration']

    @given(cortes(max_trechos=3), st.lists(st.tuples(st.floats(0, 60), st.just(amarelo.PAUSA_PRETA)), max_size=1))
    def test_emendas_ficam_dentro_do_corte_e_em_ordem(self, caso, pausas):
        W, trechos, sil = caso
        picks, erro = rodar_cortar(W, [corte_json('c', [s for s, *_ in trechos], sil)])
        self.assertIsNotNone(picks, erro)
        pk = picks[0]
        e = emendas_do_corte(pk)
        self.assertEqual(len(e), len(pk['spans']) - 1)
        self.assertEqual(e, sorted(e))
        self.assertTrue(all(0 < x < pk['duration'] for x in e), (e, pk['duration']))
        ps = [{'at': round(a, 2), 'dur': d} for a, d in pausas]
        com = emendas_do_corte(pk, ps)
        for x, y in zip(e, com):   # a pausa preta só empurra as emendas que vêm depois dela
            self.assertAlmostEqual(y - x, sum(p['dur'] for p in ps if x >= p['at']), delta=EPS)


def falas_fixas(*tempos):
    return [{'word': 'a', 'punctuated_word': 'A', 'start': x, 'end': y} for x, y in tempos]


RECUSAS = 'fica antes do começo|passa de uma palavra inteira|ficou sem nenhuma palavra'


class AjusteFino(unittest.TestCase):
    """"ini"/"fim": o segundo exato da fonte em que o trecho começa ou termina, até 0,6 s da palavra de "de"/"ate"."""

    @given(cortes(com_ajuste=True, max_trechos=2))
    @example((falas_fixas((0.0, 0.5), (0.5, 1.0), (1.0, 1.5)), [({'a': 0.0, 'b': 0.0, 'de': 'A', 'ate': 'A', 'fim': 1.1}, 0, 0, [])], None))
    def test_ini_e_fim_valem_ate_0_6_s_exatos(self, caso):
        """O MANUAL diz "valem até 0,6 s de distância"; 1,1 − 0,5 dá 0,6000000000000001 em ponto flutuante."""
        W, trechos, sil = caso
        _, erro = rodar_cortar(W, [corte_json('c', [s for s, *_ in trechos], sil)])
        self.assertNotIn('está a mais de', erro)

    @given(cortes(com_ajuste=True, max_trechos=2))
    @example((falas_fixas((0.0, 0.25), (1.25, 1.75), (1.75, 2.25)), [({'a': 0.0, 'b': 1.25, 'de': 'A', 'ate': 'A', 'ini': 0.5}, 0, 1, [])], None))
    @example((falas_fixas((0.0, 0.5), (1.5, 2.0)), [({'a': 0.0, 'b': 0.0, 'de': 'A', 'ate': 'A', 'ini': 0.55}, 0, 0, [])], None))
    def test_ini_e_fim_nunca_geram_span_ao_contrario(self, caso):
        """Ou o "cortar" recusa com mensagem, ou todo span tem duração positiva. Contraexemplo: "ini" depois do fim da
        1ª palavra, seguida de silêncio longo: o silêncio fechava o pedaço em 0,39 s, antes do começo dele (0,5 s)."""
        W, trechos, sil = caso
        picks, erro = rodar_cortar(W, [corte_json('c', [s for s, *_ in trechos], sil)])
        if picks is None:
            self.assertRegex(erro, RECUSAS)
            return
        for a in picks[0]['spans']:
            self.assertGreater(a['end'], a['start'], picks[0]['spans'])

    def test_palavras_de_tempo_zero_entre_dois_sem_nao_param_o_cortar(self):
        """Sem "ini"/"fim": palavra de tempo zero colada entre duas tiradas pelo "sem" dava pedaço de 5,0 a 5,0 s. A
        recusa do pedaço ao contrário não pode pegar esse caso; o pedaço vazio só não vira span."""
        W = [{'word': t, 'punctuated_word': t, 'start': a, 'end': b} for t, a, b in
             [('gente', 4.0, 4.6), ('um', 5.0, 5.0), ('então', 5.0, 5.0), ('a', 5.0, 5.0), ('vai', 5.0, 5.5), ('fazer', 5.5, 6.0), ('isso', 6.0, 6.4)]]
        s = {'a': 4.0, 'b': 6.0, 'de': 'gente', 'ate': 'isso', 'sem': ['gente [um] então', 'então [a] vai']}
        picks, erro = rodar_cortar(W, [corte_json('c', [s], None)])
        self.assertIsNotNone(picks, erro)
        pk = picks[0]
        self.assertTrue(all(a['end'] > a['start'] for a in pk['spans']), pk['spans'])
        self.assertAlmostEqual(pk['duration'], sum(a['end'] - a['start'] for a in pk['spans']), places=3)
        self.assertEqual([nrm(w['word']) for w in pk['words']], [nrm(t) for t in ['gente', 'então', 'vai', 'fazer', 'isso']])

    @given(cortes(com_ajuste=True, max_trechos=2))
    @example((falas_fixas((0.0, 0.5), (1.5, 2.0), (2.0, 2.25)),
              [({'a': 1.5, 'b': 2.0, 'de': 'A', 'ate': 'A', 'fim': 1.75}, 1, 2, []), ({'a': 0.0, 'b': 0.0, 'de': 'A', 'ate': 'A'}, 0, 0, [])],
              None))
    def test_ini_e_fim_mantem_a_legenda_em_ordem(self, caso):
        """As palavras do corte ficam em ordem e dentro do pedaço de áudio delas (test_emendas.py confere isso para um
        "ini" depois do começo da palavra). Contraexemplo: "fim" antes do começo da última palavra (ainda a menos de
        0,6 s do fim dela) tirava a palavra do áudio, mas ela ficava na legenda, depois do fim do trecho; com outro
        trecho em seguida, a legenda saía fora de ordem ([0.0, 0.5, 0.25] no exemplo). Decisão do titular (12/12):
        a palavra que não se ouve sai da legenda."""
        W, trechos, sil = caso
        picks, erro = rodar_cortar(W, [corte_json('c', [s for s, *_ in trechos], sil)])
        if picks is None:
            self.assertRegex(erro, RECUSAS)
            return
        pk = picks[0]
        tempos = [w['start'] for w in pk['words']]
        self.assertEqual(tempos, sorted(tempos))
        self.assertTrue(all(w['end'] > w['start'] >= 0 for w in pk['words']))
        self.assertTrue(all(w['start'] < pk['duration'] for w in pk['words']), (pk['words'], pk['duration']))
        self.assertTrue(all(w['end'] <= pk['duration'] + EPS for w in pk['words']), (pk['words'], pk['duration']))

    def test_palavra_que_o_fim_tira_do_audio_sai_da_legenda(self):
        """Trecho 1,5–2,25 s com "fim": 1.75: a 2ª palavra (2,0–2,25 s) fica fora do áudio e não pode ficar na legenda;
        a 1ª, que o "fim" corta no meio, fica com o fim da legenda no fim do pedaço."""
        W = falas_fixas((0.0, 0.5), (1.5, 2.0), (2.0, 2.25))
        picks, erro = rodar_cortar(W, [corte_json('c', [{'a': 1.5, 'b': 2.0, 'de': 'A', 'ate': 'A', 'fim': 1.75}], None)])
        self.assertIsNotNone(picks, erro)
        self.assertEqual([w['id'] for w in picks[0]['words']], [1])
        self.assertLessEqual(picks[0]['words'][0]['end'], picks[0]['duration'] + EPS)


# ---------------------------------------------------------------- fim de frase e abertura
FIM = st.sampled_from(['.', '?', '!', '…'])


def palavras_do_corte(textos, passo=0.32):
    return [{'word': t, 'start': round(k * passo, 3), 'end': round(k * passo + 0.3, 3)} for k, t in enumerate(textos)]


class FimDeFrase(unittest.TestCase):
    @given(falas(minimo=2), st.data())
    def test_pontuacao_final_ou_fim_da_fonte_fecham(self, W, data):
        i = data.draw(st.integers(0, len(W) - 1))
        self.assertTrue(fecha_frase(W[i]['punctuated_word'] + data.draw(FIM), W, i))
        self.assertTrue(fecha_frase(W[-1]['punctuated_word'].rstrip('.,?!'), W, len(W) - 1))

    @given(falas(minimo=2), st.data())
    def test_sem_ponto_seguida_de_minuscula_nao_fecha(self, W, data):
        """Sem ponto, sem muleta e sem frase nova depois (minúscula): o corte termina no meio da frase."""
        i = data.draw(st.integers(0, len(W) - 2))
        for w in W[i + 1:i + 4]:
            w['punctuated_word'] = w['word']
        W[i + 1]['punctuated_word'] = W[i + 1]['word'] = data.draw(st.sampled_from(['gente', 'fazer', 'isso', 'banca', 'praça']))
        self.assertFalse(fecha_frase(W[i]['word'], W, i))


class Abertura(unittest.TestCase):
    @given(st.lists(st.sampled_from(VOCAB), min_size=1, max_size=30), st.data())
    def test_frase_fecha_ate_a_primeira_pontuacao_final(self, textos, data):
        """A primeira frase é um começo do corte, fecha no máximo na primeira palavra com ponto final, e o tempo dela
        fica dentro da última palavra da frase."""
        if data.draw(st.booleans()):
            k = data.draw(st.integers(0, len(textos) - 1))
            textos[k] += data.draw(FIM)
        ws = palavras_do_corte(textos)
        t, frase = abertura(ws)
        pont = [k for k, x in enumerate(textos) if amarelo.FIM_DE_FRASE.search(x)]
        if pont:
            n = len(frase.split())
            self.assertEqual(frase, ' '.join(textos[:n]))
            self.assertLessEqual(n, pont[0] + 1)
            self.assertIsNotNone(t)
            self.assertGreater(t, ws[n - 1]['start'])
            self.assertLessEqual(t, ws[n - 1]['end'])
        else:   # tudo minúsculo e sem ponto: nenhuma frase fechada
            self.assertIsNone(t)


# ---------------------------------------------------------------- ids
NOME = st.from_regex(r'[a-z0-9]{1,6}(-[a-z0-9]{1,3}){0,2}', fullmatch=True)
FID = st.builds(lambda b, n: b + '-2' * n, st.sampled_from(['c0842', 'c0843', 'video']), st.integers(0, 2))   # o "iniciar" põe -2 no nome repetido
KEY = st.from_regex(r'[a-c0-9][a-c0-9-]{0,6}', fullmatch=True)


def projeto_com_cortes(pasta, fontes, cortes_):
    """Projeto em disco com as fontes (fid → data de gravação) e os cortes ((key, fid), ...) já no picks.json."""
    T = Path(pasta) / '_trabalho'
    T.mkdir(parents=True)
    (T / 'projeto.json').write_text(json.dumps({'criado': '2026-12-09', 'perfil': 'padrao', 'fontes': {
        fid: {'source': str(Path(pasta) / (fid + '.mp4')), 'video': {'gravado': g}} for fid, g in fontes.items()}}), encoding='utf-8')
    (T / 'picks.json').write_text(json.dumps([{'key': k, 'fonte': f, 'words': [], 'spans': [], 'duration': 1}
                                              for k, f in cortes_]), encoding='utf-8')
    return amarelo.Proj(str(Path(pasta)))


class Ids(unittest.TestCase):
    @given(st.dates(datetime.date(1990, 1, 1), datetime.date(2099, 12, 31)), NOME)
    def test_id_do_bruto_e_aammdd_da_gravacao_e_o_nome(self, d, fid):
        self.assertEqual(id_bruto(d.isoformat(), fid), d.strftime('%y%m%d') + '-' + fid)
        self.assertEqual(id_bruto('', fid), 'semdata-' + fid)

    @unittest.expectedFailure
    @given(st.dates(datetime.date(2020, 1, 1), datetime.date(2030, 12, 31)), st.lists(st.tuples(KEY, FID), min_size=2, max_size=4,
                                                                                        unique_by=lambda c: c[0]))
    @example(datetime.date(2026, 12, 1), [('2-abertura', 'c0842'), ('abertura', 'c0842-2')])
    @settings(max_examples=30)
    def test_id_do_corte_e_unico_no_projeto(self, d, cortes_):
        """Chaves diferentes (o "cortar" recusa chave repetida) dão ids diferentes, mesmo com fontes gravadas no mesmo
        dia. Falha conhecida: o "iniciar" dá o nome "c0842-2" à segunda fonte com o mesmo nome de arquivo, e o hífen
        junta fonte e chave sem separador próprio: (c0842, "2-abertura") e (c0842-2, "abertura") viram o mesmo id e
        dividem a mesma linha do registro de cortes."""
        fontes = {f: d.isoformat() for _, f in cortes_}
        with tempfile.TemporaryDirectory() as pasta:
            pr = projeto_com_cortes(pasta, fontes, cortes_)
            ids = [pr.id_corte(k) for k, _ in cortes_]
            self.assertEqual(ids, [pr.id_corte(k) for k, _ in cortes_])   # determinístico
            self.assertEqual(len(set(ids)), len(ids), ids)

    @given(st.text(max_size=40))
    def test_slug_so_tem_minusculas_numeros_e_hifen(self, s):
        x = slug(s)
        self.assertRegex(x, r'^[a-z0-9]+(-[a-z0-9]+)*$')
        self.assertEqual(slug(x), x)


if __name__ == '__main__':
    unittest.main()
