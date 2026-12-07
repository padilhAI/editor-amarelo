#!/usr/bin/env python3
"""Rosto da abertura: nos primeiros 3 s do vídeo final, quem está na tela é quem aparece no resto do corte?

Pega o corte que abre com outra pessoa na tela: a fala de alguém que não é a pessoa principal do corte (a pergunta
de quem entrevista, um comentário) ou o enquadramento preso no rosto errado (quem ouve, alguém da plateia). Não usa
foto de referência nem nome: acha o rosto que domina o corte e confere se é ele que aparece na abertura. Não sabe
quem está falando: só compara rostos.

Uso:
  rosto.py VIDEO --modelo face_recognition_sface_2021dec.onnx [--detector YUNET.onnx] [--ignorar 1.0-2.5,...] [--json]

--modelo: o modelo de reconhecimento SFace, do OpenCV Zoo (38,7 MB, Apache 2.0):
  https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface
--detector: o detector YuNet; sem a opção, o que vem em enquadramento/modelos.
--ignorar: trechos em segundos em que a tela não é o enquadramento do rosto (B-roll).
Saída: PROBLEMA quando outro rosto fica na tela por 1 s ou mais dentro dos primeiros 3 s; AVISO quando isso
acontece mas o corte não tem um rosto dominante com que comparar. Código 0 = sem problema, 2 = há problema,
3 = não deu para conferir (Python sem OpenCV, modelo ausente).
Limites: compara com quem mais aparece no corte, então não acusa o corte que mostra a pessoa errada do começo ao
fim; rosto pequeno (plateia), borrado (transição) ou de costas não entra na conta.
Precisa de OpenCV com FaceRecognizerSF (4.5.4 ou mais novo) e numpy. Sem custo: roda neste computador. Não altera
o vídeo.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# Limites medidos em 26 cortes reais (3.660 quadros com rosto, dez/2026): contra o rosto dominante, 96% dos quadros
# deram semelhança de 0,52 ou mais e 3,6% deram menos de 0,30; só 5 quadros ficaram entre 0,30 e 0,45. O rosto dominante
# apareceu em 88% a 100% dos quadros com rosto, e em 45% e 54% em palestra filmada com a pessoa de costas para a câmera.
ABERTURA = 3.0       # s do começo do vídeo que contam como abertura
AMOSTRAS = 4         # quadros conferidos por segundo
OUTRA_MIN = 1.0      # s de outro rosto na abertura a partir dos quais reprova (somados, não precisam ser seguidos)
MESMA = 0.363        # semelhança (cosseno) a partir da qual dois rostos são da mesma pessoa: o limite publicado do SFace
DOMINIO_MIN = 0.7    # fração dos quadros com rosto em que o dominante tem de aparecer para servir de referência
ROSTOS_MIN = 12      # rostos aproveitáveis no vídeo inteiro (3 s deles) para haver o que comparar
LARGURA_MIN = 0.14   # largura do rosto, em fração da largura do quadro: abaixo disso é plateia ou fundo
NOTA_MIN = 0.8       # nota do detector: abaixo disso costuma ser orelha, nuca ou borrão
NITIDEZ_MIN = 0.15   # nitidez do rosto em relação à mediana do vídeo: abaixo disso é quadro borrado de transição
W, H = 540, 960      # px: caixa em que os quadros são lidos (o vídeo cabe nela inteiro, sem deformar)
DURACAO_MAX = 300    # s: o que passa disso não é lido
DETECTOR = Path(__file__).resolve().parent.parent / 'enquadramento' / 'modelos' / 'face_detection_yunet_2023mar.onnx'


def dominante(E):
    """Assinatura média do rosto que mais se repete (E: uma assinatura unitária por linha). Parte do rosto com mais
    vizinhos parecidos, em vez de encadear parecidos de dois em dois, para duas pessoas não virarem uma."""
    import numpy as np
    with np.errstate(all='ignore'):   # o numpy 2.0 no Mac avisa de estouro que não existe nestes produtos (o resultado sai certo)
        S = E @ E.T
        c = E[S[int((S >= 0.5).sum(1).argmax())] >= 0.5].mean(0)
        c = c / np.linalg.norm(c)
        for _ in range(2):
            perto = (E @ c) >= 0.45
            if perto.sum() < 2:
                break
            c = E[perto].mean(0)
            c = c / np.linalg.norm(c)
    return c


def julgar(rostos, ignorar=()):
    """rostos: [{"t": s no vídeo, "e": assinatura unitária, "nit": nitidez}], um por rosto aproveitável.
    Devolve {"problemas": [...], "avisos": [...], "medidas": {...}}."""
    import numpy as np
    R = [r for r in rostos if not any(a - 0.1 <= r['t'] <= b + 0.1 for a, b in ignorar)]
    if R:
        corte = NITIDEZ_MIN * float(np.median([r['nit'] for r in R]))
        R = [r for r in R if r['nit'] >= corte]
    medidas = {'rostos': len(R)}
    if len(R) < ROSTOS_MIN:
        return {'problemas': [], 'avisos': [], 'medidas': medidas}
    E = np.array([r['e'] for r in R], dtype=np.float64)
    with np.errstate(all='ignore'):
        s = E @ dominante(E)
    melhor = {}   # por quadro, o rosto mais parecido com o dominante: basta ele estar na tela
    for r, x in zip(R, s):
        melhor[r['t']] = max(melhor.get(r['t'], -1.0), float(x))
    dominio = sum(1 for x in melhor.values() if x >= MESMA) / float(len(melhor))
    abertura = sorted((t, x) for t, x in melhor.items() if t < ABERTURA)
    outro = [(t, x) for t, x in abertura if x < MESMA]
    medidas.update({'quadros_com_rosto': len(melhor), 'dominio': round(dominio, 2), 'abertura_com_rosto': len(abertura),
                    'abertura_com_outro': len(outro),
                    'abertura_semelhanca_min': round(min(x for _, x in abertura), 2) if abertura else None})
    problemas, avisos = [], []
    if len(outro) >= OUTRA_MIN * AMOSTRAS:
        de, ate = outro[0][0], min(outro[-1][0] + 1.0 / AMOSTRAS, ABERTURA)
        if dominio >= DOMINIO_MIN:
            problemas.append('abertura com outra pessoa: entre %.2f e %.2f s o rosto na tela não é o de quem mais aparece '
                             'no corte (semelhança de %.2f a %.2f; o mesmo rosto dá %.2f ou mais). Se quem abre é outra '
                             'pessoa falando, comece o corte pela pessoa principal; se a fala é da pessoa principal e a '
                             'imagem é de outra, refaça o enquadramento apontando o rosto certo.'
                             % (de, ate, min(x for _, x in outro), max(x for _, x in outro), MESMA))
        else:
            avisos.append('abertura: entre %.2f e %.2f s há um rosto diferente do que mais aparece, mas nenhum rosto domina '
                          'o corte (o mais frequente está em %d%% dos quadros com rosto) para dizer quem deveria abrir. '
                          'Confira a folha.' % (de, ate, round(100 * dominio)))
    return {'problemas': problemas, 'avisos': avisos, 'medidas': medidas}


def amostrar(video, modelo, detector=None, ffmpeg='ffmpeg'):
    """Rostos aproveitáveis do vídeo, AMOSTRAS quadros por segundo: [{"t", "e", "nit"}]. Rosto pequeno ou com nota
    baixa do detector fica fora aqui. Levanta RuntimeError se não der para conferir."""
    os.environ.setdefault('OPENCV_LOG_LEVEL', 'ERROR')   # o OpenCV 5 avisa a cada modelo aberto; não é erro
    try:
        import cv2
        import numpy as np
        cv2.FaceRecognizerSF, cv2.FaceDetectorYN
    except (ImportError, AttributeError):
        raise RuntimeError('este Python não tem OpenCV com FaceRecognizerSF (4.5.4 ou mais novo) e numpy')
    detector = Path(detector or DETECTOR)
    for nome, arq in (('detector de rostos', detector), ('modelo de reconhecimento', Path(modelo))):
        if not arq.is_file():
            raise RuntimeError('%s não encontrado: %s' % (nome, arq))
    vazio = np.empty(0, np.uint8)   # modelos lidos da memória: no Windows o OpenCV não abre .onnx em caminho com acento
    try:
        det = cv2.FaceDetectorYN.create('onnx', np.frombuffer(detector.read_bytes(), np.uint8), vazio, (W, H), 0.6, 0.3, 50)
        rec = cv2.FaceRecognizerSF.create('onnx', np.frombuffer(Path(modelo).read_bytes(), np.uint8), vazio)
    except Exception:
        try:   # OpenCV anterior à leitura da memória
            det = cv2.FaceDetectorYN.create(str(detector), '', (W, H), 0.6, 0.3, 50)
            rec = cv2.FaceRecognizerSF.create(str(modelo), '')
        except Exception as e:
            raise RuntimeError('os modelos de rosto não abriram: %s' % str(e)[:160])
    erros = tempfile.TemporaryFile()   # em arquivo: um cano cheio de erros travaria a leitura dos quadros
    try:
        p = subprocess.Popen([ffmpeg, '-nostdin', '-v', 'error', '-t', str(DURACAO_MAX), '-i', video, '-vf',
                              'fps=%d,scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:(ow-iw)/2:(oh-ih)/2'
                              % (AMOSTRAS, W, H, W, H), '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'],
                             stdout=subprocess.PIPE, stderr=erros)
    except OSError as e:
        raise RuntimeError('o ffmpeg não abriu: %s' % e)
    out, n = [], 0
    while True:
        b = p.stdout.read(W * H * 3)
        if len(b) < W * H * 3:
            break
        img = np.frombuffer(b, np.uint8).reshape(H, W, 3)
        t, n = n / float(AMOSTRAS), n + 1
        _, achados = det.detect(img)
        for f in (achados if achados is not None else []):
            if f[2] / float(W) < LARGURA_MIN or f[14] < NOTA_MIN:
                continue
            recorte = rec.alignCrop(img, f)
            e = rec.feature(recorte).flatten().astype(np.float64)
            out.append({'t': t, 'e': e / (np.linalg.norm(e) + 1e-9),
                        'nit': float(cv2.Laplacian(cv2.cvtColor(recorte, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())})
    p.wait()
    erros.seek(0)
    erro = erros.read().decode('utf-8', 'replace').strip()
    erros.close()
    if n == 0:
        raise RuntimeError('o ffmpeg não leu nenhum quadro do vídeo: %s' % erro[-200:])
    return out


def intervalos(texto):
    try:
        return tuple(tuple(float(x) for x in par.split('-')) for par in texto.split(',') if par.strip())
    except ValueError:
        raise argparse.ArgumentTypeError('use T0-T1,T0-T1 em segundos, ex. 1.0-2.5,9-10.5')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('video')
    ap.add_argument('--modelo', required=True, help='face_recognition_sface_2021dec.onnx (OpenCV Zoo)')
    ap.add_argument('--detector', help='detector YuNet (padrão: enquadramento/modelos)')
    ap.add_argument('--ignorar', type=intervalos, default=(), metavar='T0-T1,...', help='trechos de B-roll, em segundos')
    ap.add_argument('--ffmpeg', default='ffmpeg')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    try:
        r = julgar(amostrar(a.video, a.modelo, a.detector, a.ffmpeg), a.ignorar)
    except RuntimeError as e:
        print(json.dumps({'nao_conferido': str(e)}, ensure_ascii=False) if a.json else 'NÃO CONFERIDO: %s' % e)
        sys.exit(3)
    if a.json:
        print(json.dumps(r, ensure_ascii=False))
    else:
        print('%s — %s' % ('REPROVADO' if r['problemas'] else 'SEM PROBLEMA', a.video))
        for x in r['problemas']:
            print('  PROBLEMA: ' + x)
        for x in r['avisos']:
            print('  AVISO: ' + x)
        print('  medidas: ' + json.dumps(r['medidas'], ensure_ascii=False))
    sys.exit(2 if r['problemas'] else 0)


if __name__ == '__main__':
    main()
