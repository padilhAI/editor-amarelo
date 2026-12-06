"""Enquadramento automático plano a plano (OpenCV + YuNet), com rastreio suave e foco em quem fala.

1. Trocas de câmera: scdet do ffmpeg + salto do rosto principal.
2. Rostos a 5 quadros/s: posição, tamanho e movimento da boca (diferença da região da boca entre quadros).
3. Quem fala: as palavras trazem o falante (diarização da transcrição); cada falante é associado ao rosto
   (esquerda/direita) cuja boca mais se mexe enquanto ele fala.
4. Modo 'focus': planos com 2 pessoas fecham em quem fala (fala ≥ 1,5 s); diálogo rápido fica dividido.
   Planos com 1 pessoa: vertical no rosto. O recorte acompanha o rosto (suavizado, com zona parada).
Os tempos são do corte já montado.

Vem do reframe.py do Pad Cut AI (versão de 02/12/2026), sem a troca de plano exata, que o Editor Amarelo não usa.
"""
import re
import subprocess
from pathlib import Path

from .proc import popen, run, stop_process

MODEL = Path(__file__).resolve().parent / 'modelos' / 'face_detection_yunet_2023mar.onnx'
SAMPLE_W, FPS = 640, 5
MIN_TURN = 1.5      # s: fala mais curta que isso não troca o enquadramento (evita piscar)
DEAD_ZONE = .03     # fração da largura: movimento menor que isso não mexe o recorte
SMOOTH = .35        # suavização exponencial por amostra
# Close no rosto: o recorte é estreito (15% a 20% da largura), então o rastreio precisa ser mais justo: segue mais
# rápido, tolera menos desvio, salta junto com a troca de câmera e não funde planos curtos.
TIGHT = {'smooth': .6, 'dead': .012, 'jump': .10}
TIGHT_MIN_SHOT = .3  # s: no close, plano mais curto que isso herda o anterior (no padrão são 0,6 s)


def face_detector(width, height):
    """YuNet carregado da memória: no Windows o OpenCV não abre .onnx em caminho com acento
    (ex.: perfil do Windows com nome acentuado), o que derrubava os enquadramentos automáticos."""
    import cv2
    import numpy as np
    model = np.frombuffer(MODEL.read_bytes(), np.uint8)
    return cv2.FaceDetectorYN.create('onnx', model, np.empty(0, np.uint8), (width, height), 0.72, 0.3, 50)


def available():
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
    except ImportError:
        return False
    return MODEL.is_file()


def _inputs(clip, source):
    args = []
    for span in clip['spans']:
        args += ['-ss', f'{span["start"]:.4f}', '-t', f'{span["end"] - span["start"]:.4f}', '-i', source]
    joins = ''.join(f'[{i}:v:0]' for i in range(len(clip['spans'])))
    return args, f'{joins}concat=n={len(clip["spans"])}:v=1:a=0'


def scene_cuts(ffmpeg, clip, source):
    """Tempos (no corte montado) em que a câmera pode ter trocado. Limiar baixo de propósito: câmeras com luz
    parecida escapam de limiares altos; trocas falsas são desfeitas em plan() quando o enquadramento não muda."""
    args, concat = _inputs(clip, source)
    out = run([ffmpeg, '-nostdin', '-hide_banner'] + args + ['-filter_complex', f'{concat},scale=320:-2,scdet=threshold=3.5:sc_pass=1,metadata=print',
                                                              '-f', 'null', '-'])
    cuts = sorted({round(float(m), 3) for m in re.findall(r'lavfi\.scd\.time=([\d.]+)', out.stderr)})
    acc = 0.0
    for span in clip['spans'][:-1]:  # emendas entre trechos também são trocas de plano
        acc += span['end'] - span['start']
        cuts.append(round(acc, 3))
    return sorted(c for c in set(cuts) if .3 < c < clip['duration'] - .3)


def sample_faces(ffmpeg, clip, source, video):
    """[{t, faces: [{cx, cy, h, w, mouth}]}]; mouth = quanto a região da boca mudou desde a amostra anterior."""
    h = int(round(video['height'] * SAMPLE_W / video['width'] / 2) * 2)
    args, concat = _inputs(clip, source)
    proc = popen([ffmpeg, '-nostdin', '-v', 'error'] + args + ['-filter_complex', f'{concat},fps={FPS},scale={SAMPLE_W}:{h}',
                                                              '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], stdout=subprocess.PIPE)
    detector = face_detector(SAMPLE_W, h)
    frame_size, samples, n, prev_gray = SAMPLE_W * h * 3, [], 0, None
    try:
        return _read_faces(proc, detector, frame_size, h, samples, n, prev_gray)
    finally:
        if proc.poll() is None:
            stop_process(proc)  # erro: o ffmpeg de amostragem não fica em segundo plano
        proc.stdout.close()


def _read_faces(proc, detector, frame_size, h, samples, n, prev_gray):
    import cv2
    import numpy as np
    while True:
        data = proc.stdout.read(frame_size)
        if len(data) < frame_size:
            break
        frame = np.frombuffer(data, np.uint8).reshape(h, SAMPLE_W, 3)
        gray8 = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = gray8.astype(np.int16)
        sharp = float(cv2.Laplacian(gray8, cv2.CV_64F).var())
        _, found = detector.detect(frame)
        faces = []
        for f in (found if found is not None else []):
            x, y, w, fh = (float(v) for v in f[:4])
            if w * fh <= (SAMPLE_W * h) * .0012:  # ignora rostos minúsculos (fundo, quadros na parede)
                continue
            # Região da boca a partir dos cantos da boca (landmarks 10-13 do YuNet).
            mx0, mx1 = sorted((float(f[10]), float(f[12])))
            my = (float(f[11]) + float(f[13])) / 2
            x0, x1 = int(max(0, mx0 - .15 * w)), int(min(SAMPLE_W, mx1 + .15 * w))
            y0, y1 = int(max(0, my - .18 * fh)), int(min(h, my + .22 * fh))
            # Região dos olhos (landmarks 4-7): o tremor da câmera muda olhos e boca por igual; só a fala mexe mais a boca.
            ex0, ex1 = sorted((float(f[4]), float(f[6])))
            ey = (float(f[5]) + float(f[7])) / 2
            e0, e1 = int(max(0, ex0 - .15 * w)), int(min(SAMPLE_W, ex1 + .15 * w))
            f0, f1 = int(max(0, ey - .12 * fh)), int(min(h, ey + .12 * fh))
            mouth = 0.0
            if prev_gray is not None and x1 > x0 + 2 and y1 > y0 + 2 and e1 > e0 + 2 and f1 > f0 + 2:
                moved_mouth = float(np.abs(gray[y0:y1, x0:x1] - prev_gray[y0:y1, x0:x1]).mean())
                moved_eyes = float(np.abs(gray[f0:f1, e0:e1] - prev_gray[f0:f1, e0:e1]).mean())
                mouth = max(0.0, moved_mouth - moved_eyes)
            faces.append({'cx': (x + w / 2) / SAMPLE_W, 'cy': (y + fh / 2) / h, 'h': fh / h, 'w': w / SAMPLE_W,
                          'area': w * fh, 'mouth': mouth, 'score': float(f[14]) if len(f) > 14 else 1.0})
        samples.append({'t': n / FPS, 'faces': sorted(faces, key=lambda f: -f['area'])[:3], 'count': len(faces), 'sharp': sharp})
        prev_gray = gray
        n += 1
    proc.wait()
    return samples


def _mean(faces):
    return {k: sum(f[k] for f in faces) / len(faces) for k in ('cx', 'cy', 'h')}


def speaker_turns(words, duration):
    """[(início, fim, falante)] a partir das palavras; pausas curtas não quebram a vez de falar."""
    turns = []
    for w in words:
        who = w.get('speaker')
        if who is None:
            continue
        if turns and turns[-1][2] == who and w['start'] - turns[-1][1] < .8:
            turns[-1][1] = w['end']
        else:
            turns.append([w['start'], w['end'], who])
    return [(max(0.0, a), min(duration, b), who) for a, b, who in turns]


def who_speaks(turns, t):
    return next((who for a, b, who in turns if a - .15 <= t <= b + .15), None)


def speaker_sides(samples, segments, turns):
    """{falante: 0 (esquerda) | 1 (direita)} pelo movimento da boca enquanto cada um fala, só em planos com 2 pessoas."""
    score = {}
    for seg in segments:
        if seg['mode'] != 'split':
            continue
        for s in samples:
            if not seg['start'] <= s['t'] < seg['end'] or len(s['faces']) < 2:
                continue
            who = who_speaks(turns, s['t'])
            if who is None:
                continue
            left, right = sorted(s['faces'][:2], key=lambda f: f['cx'])
            acc = score.setdefault(who, [0.0, 0.0])
            acc[0] += left['mouth']
            acc[1] += right['mouth']
    sides = {}
    for who, (l, r) in score.items():
        if max(l, r) > 0 and abs(l - r) / max(l, r) > .12:  # só associa com diferença clara
            sides[who] = 0 if l > r else 1
    # Duas vozes caíram do mesmo lado: fica só a mais segura; a outra vai para o lado oposto.
    if len(sides) == 2 and len(set(sides.values())) == 1:
        a, b = sorted(score, key=lambda k: -abs(score[k][0] - score[k][1]))[:2]
        sides[b] = 1 - sides[a]
    return sides


def _track(samples, start, end, pick, smooth=SMOOTH, dead=DEAD_ZONE, jump=None, cuts=()):
    """Série suavizada [(t relativo ao plano, cx, cy)] do rosto escolhido por pick(faces) → face|None.
    jump (só no close): rosto que salta mais que isso entre duas amostras é troca de câmera dentro do plano; o
    recorte salta junto, no instante da troca detectada (cuts, em tempo do corte) ou logo antes da amostra."""
    raw = []
    for s in samples:
        if start <= s['t'] < end:
            f = pick(s['faces'])
            if f:
                raw.append((s['t'] - start, f['cx'], f['cy']))
    if not raw:
        return []
    out, (cx, cy), held, last_t = [], raw[0][1:], raw[0][1:], 0.0
    for t, x, y in raw:
        if jump and out and (abs(x - cx) > jump or abs(y - cy) > jump * 1.5):
            inside = [c - start for c in cuts if last_t < c - start <= t]
            when = inside[-1] if inside else max(last_t, t - .04)
            out.append((when, held[0], held[1]))   # segura a posição antiga até a troca…
            cx, cy, held = x, y, (x, y)
            out.append((when + .001, x, y))        # …e salta de uma vez
            if t > when + .001:
                out.append((t, x, y))
            last_t = t
            continue
        cx, cy = cx + smooth * (x - cx), cy + smooth * (y - cy)
        # Zona parada: pequenos movimentos de cabeça não mexem o recorte.
        if abs(cx - held[0]) > dead or abs(cy - held[1]) > dead * 1.5:
            held = (cx, cy)
        out.append((t, held[0], held[1]))
        last_t = t
    return _simplify(out)


def _simplify(points, tol=.006):
    """Ramer-Douglas-Peucker em cx: poucos pontos-chave, mesmo movimento."""
    if len(points) < 3:
        return points
    (t0, x0, _), (t1, x1, _) = points[0], points[-1]
    worst, idx = 0.0, 0
    for i, (t, x, _) in enumerate(points[1:-1], 1):
        expected = x0 + (x1 - x0) * (t - t0) / max(1e-6, t1 - t0)
        if abs(x - expected) > worst:
            worst, idx = abs(x - expected), i
    if worst <= tol:
        return [points[0], points[-1]]
    return _simplify(points[:idx + 1], tol)[:-1] + _simplify(points[idx:], tol)


def _split_by_turns(seg, turns, sides):
    """Divide um plano de 2 pessoas pelas vezes de falar; vez curta (< MIN_TURN) não troca nada."""
    pieces = []
    for a, b, who in turns:
        a, b = max(a, seg['start']), min(b, seg['end'])
        if b - a <= 0 or who not in sides:
            continue
        if pieces and pieces[-1][2] == sides[who]:
            pieces[-1][1] = b
        else:
            pieces.append([a, b, sides[who]])
    merged = []
    for p in pieces:
        if merged and (p[1] - p[0] < MIN_TURN or p[2] == merged[-1][2]):
            merged[-1][1] = p[1]
        else:
            merged.append(p)
    if not merged:
        return [dict(seg, speaker=None)]
    merged[0][0], merged[-1][1] = seg['start'], seg['end']
    for i in range(1, len(merged)):
        merged[i][0] = merged[i - 1][1]
    return [dict(seg, start=a, end=b, speaker=side) for a, b, side in merged]


def _bounds(cuts, samples, duration):
    """Limites dos planos: trocas do scdet, emendas e saltos do rosto principal."""
    cuts = list(cuts)
    main = [(s['t'], s['faces'][0] if s['faces'] else None) for s in samples]
    for i in range(1, len(main) - 1):  # salto do rosto principal também é troca de plano
        (t0, a), (t1, b), (_, c) = main[i - 1], main[i], main[i + 1]
        if a and b and c and (abs(b['cx'] - a['cx']) > .15 and abs(c['cx'] - b['cx']) < .08
                              or b['h'] / a['h'] > 1.6 and abs(c['h'] - b['h']) < .1):
            if not any(abs(x - (t0 + t1) / 2) < .5 for x in cuts):
                cuts.append((t0 + t1) / 2)
    cuts.sort()
    return [0.0] + cuts + [duration]


def plan(ffmpeg, source, video, clip, mode='focus', tight=False):
    """[{start, end, mode: 'split'|'single'|'center', faces, speaker, tracks}].
    mode 'focus': fecha em quem fala; outro valor mantém os planos de 2 pessoas divididos.
    tight: rastreio justo para o close no rosto (TIGHT)."""
    if not available():
        raise RuntimeError('OpenCV (cv2), numpy ou o modelo de rostos não estão disponíveis neste Python; '
                           'rode o instalador do Editor Amarelo de novo.')
    cuts = scene_cuts(ffmpeg, clip, source)
    samples = sample_faces(ffmpeg, clip, source, video)
    bounds = _bounds(cuts, samples, clip['duration'])
    segments = []
    for a, b in zip(bounds, bounds[1:]):
        inside = [s for s in samples if a <= s['t'] < b]
        if not inside and samples:
            inside = [min(samples, key=lambda s: abs(s['t'] - (a + b) / 2))]
        counts = sorted(len(s['faces']) for s in inside)
        people = counts[len(counts) // 2] if counts else 0
        pairs = [sorted(s['faces'][:2], key=lambda f: f['cx']) for s in inside if len(s['faces']) >= 2]
        singles = [s['faces'][0] for s in inside if s['faces']]
        if people >= 2 and pairs:
            left, right = _mean([p[0] for p in pairs]), _mean([p[1] for p in pairs])
            if right['cx'] - left['cx'] > .15:
                segments.append({'start': a, 'end': b, 'mode': 'split', 'faces': [left, right]})
                continue
        segments.append({'start': a, 'end': b, 'mode': 'single' if singles else 'center',
                         'faces': [_mean(singles)] if singles else []})

    def same(x, y):
        return x['mode'] == y['mode'] and all(abs(fa['cx'] - fb['cx']) < .08 for fa, fb in zip(x['faces'], y['faces']))

    merged = []
    for s in segments:  # troca falsa é desfeita; plano curtíssimo herda o anterior
        if merged and (s['end'] - s['start'] < (TIGHT_MIN_SHOT if tight else .6) or same(merged[-1], s)):
            merged[-1]['end'] = s['end']
        else:
            merged.append(s)

    turns = speaker_turns(clip.get('words') or [], clip['duration'])
    sides = speaker_sides(samples, merged, turns) if turns else {}
    final = []
    for seg in merged:
        if seg['mode'] != 'split':
            final.append(dict(seg, speaker=None))
            continue
        for piece in (_split_by_turns(seg, turns, sides) if sides else [dict(seg, speaker=None)]):
            if mode == 'focus' and piece['speaker'] is not None:
                piece = dict(piece, mode='single', faces=[piece['faces'][piece['speaker']]], focus=piece['speaker'])
            final.append(piece)

    # Rastreio: série de posições por plano (relativa ao início do plano).
    def side_pick(side):
        def pick(faces):
            two = sorted(faces[:2], key=lambda f: f['cx'])
            return two[side] if len(two) == 2 else None
        return pick

    how = dict(TIGHT, cuts=cuts) if tight else {}
    for seg in final:
        if seg['mode'] == 'split':
            seg['tracks'] = [_track(samples, seg['start'], seg['end'], side_pick(0), **how),
                             _track(samples, seg['start'], seg['end'], side_pick(1), **how)]
        elif seg['mode'] == 'single':
            pick = side_pick(seg['focus']) if 'focus' in seg else (lambda faces: faces[0] if faces else None)
            seg['tracks'] = [_track(samples, seg['start'], seg['end'], pick, **how)]
    return final
