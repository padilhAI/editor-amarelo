#!/usr/bin/env python3
"""Desfoque da fonte nos trechos de um corte (sem custo, ffmpeg + numpy; OpenCV, se houver, para achar o rosto).

Mede a gravação original, não o vídeo pronto: as transições do estilo não entram na conta e o aviso sai no "cortar",
antes da base e do render. Pega a câmera que perde o foco no meio da fala (10/12/2026: de 38,3 a 39,7 s de uma
gravação, notado só na folha final).

Como mede: 10 quadros por segundo de cada trecho. Em cada quadro, a variância do Laplaciano (quanto detalhe fino a
imagem tem) no rosto mais nítido, ampliado para 160x160 px; sem rosto em pelo menos metade dos quadros (ou sem
OpenCV), no centro do quadro. Compara cada quadro com a mediana do próprio corte (não há limiar absoluto: cada câmera
e cada luz têm a sua nitidez) e, para não acusar um quadro solto (piscada, mão passando), usa a mediana de 3 quadros
vizinhos. Abaixo de LIMIAR da mediana por DURACAO_MIN seguidos, chegando abaixo de FUNDO em algum quadro, é desfoque.
Quando o desfoque encosta na borda de um trecho, mede até EXTENSAO s além dela para dizer onde ele começa e termina
na gravação.

Uso:
  nitidez.py VIDEO --trechos A-B,A-B,... [--cache ARQ.json] [--ffmpeg ffmpeg] [--detector YUNET.onnx] [--json]
--trechos: os trechos do corte, em segundos da fonte, na ordem em que entram no corte.
--cache: guarda a medida de cada quadro; rodar de novo só mede o que faltou.
Saída: código 0 = sem desfoque, 2 = há desfoque, 3 = não deu para conferir (Python sem numpy, ffmpeg falhou).
Limites: desfoque no corte inteiro não aparece (a comparação é com o próprio corte); borrão de movimento do rosto
por 0,3 s ou mais também conta como desfoque.
"""
import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# Medido em 10/12/2026 em duas gravações 4K de palestra (C0844, 58 s, e C0845, 69 s, 10 amostras por segundo): na
# perda de foco de 38,3 a 39,7 s o rosto caiu a 7–49% da mediana do corte; fora dela, a mediana de 3 quadros ficou em
# 53% ou mais nos trechos dos cortes. Na imagem inteira a troca do slide no telão dobrava a nitidez, e com o rosto
# maior a cabeça desfocada de alguém da plateia na frente da lente parecia desfoque: por isso a medida é no rosto mais
# nítido.
PASSO = 0.1          # s entre amostras
LIMIAR = 0.5         # nitidez abaixo desta fração da mediana do corte é desfoque (marca onde começa e termina)
FUNDO = 0.35         # ...e em algum quadro tem de cair abaixo desta: queda leve e longa não é perda de foco
DURACAO_MIN = 0.3    # s seguidos de desfoque a partir dos quais avisa
EXTENSAO = 2.0       # s medidos além da borda do trecho para achar onde o desfoque começa ou termina na gravação
ROSTO_MIN = 0.5      # fração das amostras com rosto para medir no rosto; abaixo disso mede o centro do quadro
LADO_MAX = 1920      # px: maior lado do quadro medido (4K é reduzido; menor que isso fica como está)
RECORTE = 160        # px: lado do recorte do rosto, para a nitidez não mudar com o tamanho do rosto
VERSAO_CACHE = 1
DETECTOR = Path(__file__).resolve().parent.parent / 'enquadramento' / 'modelos' / 'face_detection_yunet_2023mar.onnx'


def laplaciano(g):
    """Variância do Laplaciano (vizinhança de 4) de uma imagem cinza."""
    import numpy as np
    g = np.asarray(g, dtype=np.float32)
    if g.shape[0] < 3 or g.shape[1] < 3:
        return None
    lap = g[1:-1, :-2] + g[1:-1, 2:] + g[:-2, 1:-1] + g[2:, 1:-1] - 4 * g[1:-1, 1:-1]
    return float(lap.var())


def grade(a, b):
    """Índices k das amostras (k * PASSO s) dentro de [a, b]."""
    return range(int(math.ceil(a / PASSO - 1e-6)), int(math.floor(b / PASSO + 1e-6)) + 1)


def faixas(ks):
    """Índices soltos -> faixas contíguas [(k0, k1)]."""
    out = []
    for k in sorted(set(ks)):
        if out and k == out[-1][1] + 1:
            out[-1][1] = k
        else:
            out.append([k, k])
    return [tuple(x) for x in out]


# ---------------------------------------------------------------- julgamento (sem vídeo)
def julgar(trechos, amostras):
    """trechos: [(a, b)] em s da fonte, na ordem do corte. amostras: {k: [rosto, centro]} (None = sem medida).
    Devolve {"regiao", "amostras", "desfoques": [{"corte": [a, b], "fonte": [[a, b], ...], "toda": [[a, b], ...],
    "razao": menor nitidez / mediana}], "bordas": [k a medir além da borda do trecho]}."""
    seq = []   # (k, tempo do corte, índice do trecho), na ordem do corte
    acc = 0.0
    for i, (a, b) in enumerate(trechos):
        seq += [(k, acc + k * PASSO - a, i) for k in grade(a, b) if k in amostras]
        acc += b - a
    com_rosto = sum(1 for k, _, _ in seq if amostras[k][0] is not None)
    col = 0 if seq and com_rosto >= ROSTO_MIN * len(seq) else 1
    vals = sorted(amostras[k][col] for k, _, _ in seq if amostras[k][col] is not None)
    r = {'regiao': 'rosto' if col == 0 else 'centro', 'amostras': len(seq), 'desfoques': [], 'bordas': []}
    if len(vals) < 3:
        return r
    mediana = vals[len(vals) // 2] if len(vals) % 2 else (vals[len(vals) // 2 - 1] + vals[len(vals) // 2]) / 2
    if mediana <= 0:
        return r

    def razao(k):
        """Mediana de 3 vizinhos na gravação (os que foram medidos), em fração da mediana do corte."""
        v = sorted(amostras[j][col] for j in (k - 1, k, k + 1) if j in amostras and amostras[j][col] is not None)
        return v[len(v) // 2] / mediana if v else None

    ruim = [razao(k) is not None and razao(k) < LIMIAR for k, _, _ in seq]
    n = 0
    while n < len(seq):
        if not ruim[n]:
            n += 1
            continue
        m = n
        while m + 1 < len(seq) and ruim[m + 1]:
            m += 1
        run, n = seq[n:m + 1], m + 1
        if len(run) * PASSO < DURACAO_MIN - 1e-6 or min(razao(k) for k, _, _ in run) >= FUNDO:
            continue
        pedacos = []
        for k, tc, i in run:
            if pedacos and pedacos[-1]['i'] == i:
                pedacos[-1]['k1'], pedacos[-1]['t1'] = k, tc
            else:
                pedacos.append({'i': i, 'k0': k, 'k1': k, 't0': tc, 't1': tc})
        fonte, toda = [], []
        for p in pedacos:
            a, b = trechos[p['i']]
            ks = list(grade(a, b))
            ini = a if p['k0'] == ks[0] else p['k0'] * PASSO   # pega a borda do trecho: o quadro antes da 1ª amostra também
            fim = b if p['k1'] == ks[-1] else min(b, p['k1'] * PASSO + PASSO)
            fonte.append([round(ini, 2), round(fim, 2)])
            k0, k1 = p['k0'], p['k1']   # na gravação, até onde o desfoque vai (além do trecho, se foi medido)
            while k0 - 1 in amostras and (razao(k0 - 1) or 1) < LIMIAR:
                k0 -= 1
            while k1 + 1 in amostras and (razao(k1 + 1) or 1) < LIMIAR:
                k1 += 1
            toda.append([round(min(ini, k0 * PASSO), 2), round(max(fim, k1 * PASSO + PASSO), 2)])
            if p['k0'] == ks[0]:
                r['bordas'] += list(range(max(0, ks[0] - int(round(EXTENSAO / PASSO))), ks[0]))
            if p['k1'] == ks[-1]:
                r['bordas'] += list(range(ks[-1] + 1, ks[-1] + 1 + int(round(EXTENSAO / PASSO))))
        t0 = pedacos[0]['t0'] - (pedacos[0]['k0'] * PASSO - fonte[0][0])
        t1 = pedacos[-1]['t1'] + (fonte[-1][1] - pedacos[-1]['k1'] * PASSO)
        r['desfoques'].append({'corte': [round(max(0.0, t0), 2), round(t1, 2)], 'fonte': fonte, 'toda': toda,
                               'razao': round(min(razao(k) for k, _, _ in run), 2)})
    return r


# ---------------------------------------------------------------- medida (ffmpeg)
def detector_de_rosto(detector):
    """YuNet do OpenCV, ou None (sem OpenCV ou sem o modelo: mede o centro do quadro)."""
    os.environ.setdefault('OPENCV_LOG_LEVEL', 'ERROR')
    try:
        import cv2
        import numpy as np
        modelo = Path(detector or DETECTOR)
        # da memória: no Windows o OpenCV não abre .onnx em caminho com acento
        return cv2.FaceDetectorYN.create('onnx', np.frombuffer(modelo.read_bytes(), np.uint8), np.empty(0, np.uint8),
                                         (320, 320), 0.6, 0.3, 50)
    except Exception:
        return None


def ler_ppm(f):
    """Um quadro PPM (P6) do cano: array (h, w, 3) RGB, ou None no fim."""
    import numpy as np
    campos = []
    while len(campos) < 4:
        linha = f.readline()
        if not linha:
            return None
        campos += linha.split()
    w, h = int(campos[1]), int(campos[2])
    b = f.read(w * h * 3)
    return np.frombuffer(b, np.uint8).reshape(h, w, 3) if len(b) == w * h * 3 else None


def medir_quadro(img, det, ultimo):
    """[rosto, centro] de um quadro RGB e a caixa do rosto medido. Com mais de um rosto, vale o mais nítido: o
    desfoque da câmera borra todos, e assim a cabeça desfocada de alguém da plateia na frente da lente não conta como
    desfoque de quem fala. Sem rosto no quadro, mede onde estava o rosto no quadro anterior."""
    import numpy as np
    h, w = img.shape[:2]
    g = img.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
    centro = laplaciano(g[int(h * 0.05):int(h * 0.75), int(w * 0.25):int(w * 0.75)])
    caixas = []
    if det is not None:
        import cv2
        f = 0.5 if max(w, h) > 1280 else 1.0   # o detector acha o rosto no quadro reduzido; a medida é no grande
        peq = cv2.resize(img, (int(w * f), int(h * f)), interpolation=cv2.INTER_AREA) if f < 1 else img
        det.setInputSize((peq.shape[1], peq.shape[0]))
        _, achados = det.detect(np.ascontiguousarray(peq[:, :, ::-1]))
        for a in (achados if achados is not None else []):
            x, y, bw, bh = (a[:4] / f).tolist()
            caixas.append((x - 0.2 * bw, y - 0.2 * bh, x + 1.2 * bw, y + 1.2 * bh))
    if not caixas and ultimo is not None:
        caixas = [ultimo]
    rosto, caixa = None, ultimo
    for c in caixas:
        import cv2
        x0, y0, x1, y1 = max(0, int(c[0])), max(0, int(c[1])), min(w, int(c[2])), min(h, int(c[3]))
        if x1 - x0 >= 16 and y1 - y0 >= 16:
            v = laplaciano(cv2.resize(g[y0:y1, x0:x1], (RECORTE, RECORTE), interpolation=cv2.INTER_AREA))
            if rosto is None or v > rosto:
                rosto, caixa = v, c
    return [rosto, centro], caixa


def medir(video, ks, ffmpeg='ffmpeg', det=None, estrito=True):
    """{k: [rosto, centro]} das amostras ks (uma passada do ffmpeg por faixa contígua). estrito: RuntimeError se uma
    faixa não der nenhum quadro (fora dele, a faixa depois do fim do vídeo só fica sem medida)."""
    out = {}
    escala = "scale='trunc(min(1,%d/max(iw,ih))*iw/2)*2':-2" % LADO_MAX
    for k0, k1 in faixas(ks):
        erros = tempfile.TemporaryFile()   # em arquivo: um cano cheio de erros travaria a leitura dos quadros
        try:
            p = subprocess.Popen([ffmpeg, '-nostdin', '-v', 'error', '-ss', '%.3f' % (k0 * PASSO), '-t',
                                  '%.3f' % ((k1 - k0 + 1) * PASSO), '-i', video, '-an', '-vf',
                                  'fps=%g,%s' % (1 / PASSO, escala), '-c:v', 'ppm', '-f', 'image2pipe', '-'],
                                 stdout=subprocess.PIPE, stderr=erros)
        except OSError as e:
            raise RuntimeError('o ffmpeg não abriu: %s' % e)
        caixa, k = None, k0
        while True:
            img = ler_ppm(p.stdout)
            if img is None:
                break
            if k <= k1:
                out[k], caixa = medir_quadro(img, det, caixa)
            k += 1
        p.stdout.close()
        p.wait()
        if k == k0 and estrito:
            erros.seek(0)
            raise RuntimeError('o ffmpeg não leu nenhum quadro de %.1f s: %s'
                               % (k0 * PASSO, erros.read().decode('utf-8', 'replace').strip()[-200:]))
        erros.close()
    return out


def conferir(video, trechos, cache=None, ffmpeg='ffmpeg', detector=None):
    try:
        import numpy  # noqa: F401
    except ImportError:
        raise RuntimeError('este Python não tem numpy')
    if not Path(video).is_file():
        raise RuntimeError('vídeo não encontrado: %s' % video)
    st = Path(video).stat()
    ident = {'versao': VERSAO_CACHE, 'video': str(Path(video).resolve()), 'tamanho': st.st_size, 'mtime': int(st.st_mtime)}
    guardadas = {}
    if cache and Path(cache).is_file():
        try:
            c = json.loads(Path(cache).read_text(encoding='utf-8'))
            if all(c.get(x) == v for x, v in ident.items()):
                guardadas = {int(k): v for k, v in c['amostras'].items()}
        except (ValueError, KeyError, AttributeError):
            pass
    det = detector_de_rosto(detector)
    novas = {}

    def completar(ks, estrito=True):
        falta = [k for k in ks if k not in guardadas and k >= 0]
        if falta:
            m = medir(video, falta, ffmpeg, det, estrito)
            guardadas.update(m)
            novas.update(m)

    completar([k for a, b in trechos for k in grade(a, b)])
    r = julgar(trechos, guardadas)
    if r['bordas']:
        completar(r['bordas'], estrito=False)
        r = julgar(trechos, guardadas)
    if cache and novas:
        Path(cache).parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(str(cache) + '.tmp')
        tmp.write_text(json.dumps(dict(ident, amostras={str(k): v for k, v in sorted(guardadas.items())})), encoding='utf-8')
        os.replace(str(tmp), str(cache))
    r.pop('bordas')
    r['medidas_agora'] = len(novas)
    return r


def ler_trechos(txt):
    try:
        out = [tuple(float(x) for x in par.split('-')) for par in txt.split(',') if par.strip()]
    except ValueError:
        out = []
    if not out or any(len(t) != 2 or t[1] <= t[0] for t in out):
        raise argparse.ArgumentTypeError('use A-B,A-B em segundos da fonte, ex. 25.5-27.6,8.5-9.4')
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('video')
    ap.add_argument('--trechos', type=ler_trechos, required=True, metavar='A-B,...')
    ap.add_argument('--cache')
    ap.add_argument('--ffmpeg', default='ffmpeg')
    ap.add_argument('--detector', help='detector YuNet (padrão: enquadramento/modelos)')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    try:
        r = conferir(a.video, a.trechos, a.cache, a.ffmpeg, a.detector)
    except RuntimeError as e:
        print(json.dumps({'nao_conferido': str(e)}, ensure_ascii=False) if a.json else 'NÃO CONFERIDO: %s' % e)
        sys.exit(3)
    if a.json:
        print(json.dumps(r, ensure_ascii=False))
    else:
        print('%s — %s (%s, %d amostras)' % ('DESFOQUE' if r['desfoques'] else 'SEM DESFOQUE', a.video, r['regiao'], r['amostras']))
        for d in r['desfoques']:
            print('  corte %.2f–%.2f s | fonte %s | na gravação %s | nitidez %d%% da mediana' % (
                d['corte'][0], d['corte'][1], ', '.join('%.2f–%.2f' % tuple(x) for x in d['fonte']),
                ', '.join('%.2f–%.2f' % tuple(x) for x in d['toda']), round(100 * d['razao'])))
    sys.exit(2 if r['desfoques'] else 0)


if __name__ == '__main__':
    main()
