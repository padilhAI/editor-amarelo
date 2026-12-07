#!/usr/bin/env python3
"""Escuta do vídeo final: transcreve o áudio pronto com um Whisper local (faster-whisper) e compara com as palavras da
legenda. Serve para pegar o que a conferência de legenda não vê: resto de palavra vizinha numa emenda (o corte entrou
um pouco antes ou saiu um pouco depois do que devia) e palavra da legenda comida pelo corte.

Uso:
  escuta.py VIDEO --palavras palavras.json --modelo PASTA_OU_NOME [--emendas 3.2,7.85] [--aceitas mas,que] [--json]

palavras.json: lista de {"word", "start", "end"} no tempo do vídeo final. --emendas: instantes do vídeo final em que
dois pedaços da fonte se juntam. --aceitas: palavras ouvidas numa emenda que alguém já conferiu de ouvido.
Saída: PROBLEMA para sobra ouvida em cima de emenda, no começo ou colada no fim; AVISO para o resto das diferenças
junto de emenda. Diferença longe de emenda é divergência entre transcritores e não entra. Quando o que foi ouvido
quase não bate com a legenda (áudio sem fala, música alta), não acusa nada e avisa que não conferiu. Código 0 = limpo,
2 = há problema, 3 = não deu para ouvir (sem faster-whisper ou sem modelo).
A palavra que o transcritor escreve para a sobra pode não ser a que foi dita (um resto de 0,1 s vira qualquer coisa);
o que vale é o lugar. Se, ouvindo o trecho, a sobra não existir, quem conferiu passa a palavra em --aceitas.
Sem custo: roda neste computador. Não altera o vídeo.
"""
import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata

JANELA = 0.35        # s em volta da emenda em que uma diferença conta como "na emenda"
COLADO_NO_FIM = 0.6  # s depois da última palavra: até aí uma sobra é resto de fala; depois, invenção do transcritor
ENTENDEU = 0.6       # igualdade mínima com a legenda para a escuta valer (nos cortes medidos: de 0,91 a 0,97)
IGUAIS = {'pra': 'para', 'pro': 'para', 'ta': 'esta', 'to': 'estou', 'ce': 'voce'}   # a mesma fala escrita de dois jeitos


def normal(txt):
    """Palavras comparáveis: minúsculas, sem acento nem pontuação, com as contrações da fala desfeitas."""
    s = unicodedata.normalize('NFD', str(txt).lower())
    s = re.sub(r'[^a-z0-9 ]', ' ', ''.join(c for c in s if unicodedata.category(c) != 'Mn'))
    out = []
    for t in s.split():
        out += IGUAIS.get(t, t).split()
    return out


def fichas(palavras):
    """[(ficha, índice da palavra)]: uma palavra pode render mais de uma ficha ("guarda-chuva" -> "guarda", "chuva")."""
    return [(f, n) for n, w in enumerate(palavras) for f in normal(w['word'])]


def comparar(legenda, ouvidas, emendas=(), aceitas=()):
    """Compara as palavras da legenda com as ouvidas (as duas listas de {"word", "start", "end"}, no tempo do vídeo final).
    Devolve {"problemas": [...], "avisos": [...], "igualdade": 0..1}."""
    A, B = fichas(legenda), fichas(ouvidas)
    a, b = [f for f, _ in A], [f for f, _ in B]
    aceitas = set(f for x in aceitas for f in normal(x))
    problemas, avisos = [], []
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    if sm.ratio() < ENTENDEU:   # música alta, ruído, outro idioma, vídeo sem fala: o que ele ouviu não serve de prova
        return {'problemas': [], 'igualdade': round(sm.ratio(), 3),
                'avisos': ['o transcritor não entendeu o áudio (igualdade %.2f com a legenda): emendas não conferidas.' % sm.ratio()]}
    fim_da_fala = legenda[-1]['end'] if legenda else 0.0

    def lado(i1, i2):
        """Janela de tempo da legenda em volta do trecho [i1, i2): (fim da palavra anterior, começo da seguinte)."""
        antes = legenda[A[i1 - 1][1]] if i1 > 0 else None
        depois = legenda[A[i2][1]] if i2 < len(A) else None
        return antes, depois

    def lugar(antes, depois):
        """Onde o trecho cai: começo ou fim do vídeo, uma emenda, ou None (meio de um pedaço contínuo)."""
        if not antes:
            return 'começo do vídeo'
        if not depois:
            return 'fim do vídeo'
        for e in emendas:
            if antes['end'] - JANELA <= e <= depois['start'] + JANELA:
                return 'emenda em %.1f s' % e
        return None

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            continue
        antes, depois = lado(i1, i2)
        ouvido = ' '.join(b[j1:j2])
        escrito = ' '.join(legenda[n]['word'] for n in sorted(set(A[k][1] for k in range(i1, i2))))
        t_ouvido = ouvidas[B[j1][1]]['start'] if j1 < len(B) and j2 > j1 else None
        onde = 'entre "%s" e "%s"' % (antes['word'], depois['word']) if antes and depois else \
               ('antes de "%s"' % depois['word'] if depois else 'depois de "%s"' % antes['word'])
        e = lugar(antes, depois)
        if tag == 'insert':
            sobra = [f for f in b[j1:j2] if f not in aceitas]
            if not sobra:
                continue
            if not antes:
                problemas.append('começo do vídeo: ouvi "%s" antes de "%s", e a legenda não tem. É resto da palavra anterior '
                                 'na fonte: comece o trecho um pouco depois.' % (ouvido, depois['word'] if depois else ''))
            elif not depois:
                if t_ouvido is not None and t_ouvido - fim_da_fala > COLADO_NO_FIM:
                    avisos.append('fim do vídeo: o transcritor ouviu "%s" %.1f s depois da última palavra (costuma ser invenção '
                                  'dele em cima de silêncio ou efeito).' % (ouvido, t_ouvido - fim_da_fala))
                else:
                    problemas.append('fim do vídeo: ouvi "%s" depois de "%s", e a legenda não tem. É o começo da palavra '
                                     'seguinte na fonte: termine o trecho um pouco antes.' % (ouvido, antes['word']))
            elif e is not None:
                problemas.append('%s: ouvi "%s" %s, e a legenda não tem. É resto de palavra vizinha na fonte: '
                                 'acerte o começo ou o fim do trecho nessa emenda.' % (e, ouvido, onde))
        elif e is not None:
            if tag == 'delete':
                avisos.append('%s: não ouvi "%s" (%s). Confira se o corte não comeu a palavra.' % (e, escrito, onde))
            elif j2 - j1 > i2 - i1 and not all(f in aceitas for f in b[j1:j2]):
                avisos.append('%s: a legenda diz "%s" e ouvi "%s". Confira se não sobrou palavra vizinha.' % (e, escrito, ouvido))
    return {'problemas': problemas, 'avisos': avisos, 'igualdade': round(sm.ratio(), 3)}


def ouvir(video, modelo, ffmpeg='ffmpeg'):
    """Palavras ouvidas no áudio do vídeo: [{"word", "start", "end"}]. Levanta RuntimeError se não der para ouvir."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise RuntimeError('este Python não tem o faster-whisper')
    local = os.path.isdir(modelo)
    with tempfile.TemporaryDirectory() as d:
        wav = os.path.join(d, 'final.wav')
        r = subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-y', '-i', video, '-vn', '-ac', '1', '-ar', '16000', wav],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, encoding='utf-8', errors='replace')
        if r.returncode != 0 or not os.path.isfile(wav):
            raise RuntimeError('o ffmpeg não leu o áudio: %s' % r.stderr.strip()[-200:])
        try:
            m = WhisperModel(modelo, device='cpu', compute_type='int8', local_files_only=local)
        except Exception as e:
            raise RuntimeError('o modelo "%s" não abriu: %s' % (modelo, str(e)[:160]))
        segs, _ = m.transcribe(wav, language='pt', beam_size=5, vad_filter=False, word_timestamps=True)
        return [{'word': w.word.strip(), 'start': float(w.start), 'end': float(w.end)} for s in segs for w in (s.words or []) if w.word.strip()]


def numeros(texto):
    try:
        return tuple(float(x) for x in texto.split(',') if x.strip())
    except ValueError:
        raise argparse.ArgumentTypeError('use segundos separados por vírgula, ex. 3.2,7.85')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('video')
    ap.add_argument('--palavras', required=True, help='JSON com as palavras da legenda no tempo do vídeo final')
    ap.add_argument('--modelo', required=True, help='pasta de um modelo faster-whisper ou o nome de um (ex. small)')
    ap.add_argument('--emendas', type=numeros, default=(), metavar='T,T,...')
    ap.add_argument('--aceitas', default='', help='palavras ouvidas numa emenda e já conferidas de ouvido, separadas por vírgula')
    ap.add_argument('--ffmpeg', default='ffmpeg')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    with open(a.palavras, encoding='utf-8') as f:
        legenda = json.load(f)
    try:
        ouvidas = ouvir(a.video, a.modelo, a.ffmpeg)
    except RuntimeError as e:
        print(json.dumps({'nao_ouvido': str(e)}, ensure_ascii=False) if a.json else 'NÃO OUVIDO: %s' % e)
        sys.exit(3)
    r = comparar(legenda, ouvidas, a.emendas, [x for x in a.aceitas.split(',') if x.strip()])
    r['ouvido'] = ' '.join(w['word'] for w in ouvidas)
    if a.json:
        print(json.dumps(r, ensure_ascii=False))
    else:
        print('%s — %s (igualdade %.2f)' % ('LIMPO' if not r['problemas'] else 'COM SOBRA', a.video, r['igualdade']))
        for p in r['problemas']:
            print('  PROBLEMA: ' + p)
        for x in r['avisos']:
            print('  AVISO: ' + x)
        print('  ouvido: ' + r['ouvido'])
    sys.exit(2 if r['problemas'] else 0)


if __name__ == '__main__':
    main()
