"""Base 9:16 limpa de um corte: trechos unidos, close no rosto de quem fala alternando com plano médio, sem
legenda, título ou marca. É o que o Editor Amarelo usa por baixo do estilo.

Vem do render.py do Pad Cut AI (versão de 02/12/2026): mesmas contas de recorte, close e ritmo, com as opções fixas
no que o Editor Amarelo usa (enquadramento 'foco', close 'ritmo', 9:16, nitidez ligada, sem legenda, sem zoom).
O som da base não é usado pelo Editor Amarelo (a voz é remontada do áudio da fonte), por isso fica sem tratamento.
"""
import json
import re
import shutil
import uuid
from pathlib import Path

from . import reframe
from .proc import replace_file, run, short_work

FFMPEG = 'ffmpeg'    # quem chama troca pelos caminhos completos
FFPROBE = 'ffprobe'
OUT_W, OUT_H = 1080, 1920


def even(n):
    return max(2, int(n) // 2 * 2)


def even_position(n, maximum):
    """Coordenada de crop pode ser zero; só dimensões precisam ter mínimo de dois pixels."""
    return max(0, min(int(maximum), int(n) // 2 * 2))


def crop_box(src_w, src_h, out_w, out_h, pos_x=.5, pos_y=.4):
    target = out_w / out_h
    if src_w / src_h > target:
        cw, ch = even(src_h * target), even(src_h)
    else:
        cw, ch = even(src_w), even(src_w / target)
    x = even_position((src_w - cw) * min(1, max(0, pos_x)), src_w - cw)
    y = even_position((src_h - ch) * min(1, max(0, pos_y)), src_h - ch)
    return cw, ch, x, y


def _person_box(face, W, H, aspect):
    """Recorte de uma pessoa (aspect = largura/altura do destino), rosto no terço de cima."""
    ch = min(H, max(H * .35, face['h'] * H * 3.4))
    cw = min(W, ch * aspect)
    ch = cw / aspect
    x = min(max(0, face['cx'] * W - cw / 2), W - cw)
    y = min(max(0, face['cy'] * H - ch * .40), H - ch)
    cw, ch = even(cw), even(ch)
    return cw, ch, even_position(x, W - cw), even_position(y, H - ch)


def _moving(keys, value, lo, hi):
    """Expressão do ffmpeg que interpola entre pontos-chave [(t, v)] ao longo do plano (recorte que acompanha o rosto)."""
    pts = [(t, min(hi, max(lo, value(v)))) for t, v in keys]
    if not pts:
        return None
    if len(pts) == 1 or all(abs(v - pts[0][1]) < 2 for _, v in pts):
        return str(even_position(pts[0][1], hi))
    expr = f'{pts[-1][1]:.1f}'
    for (t0, v0), (t1, v1) in reversed(list(zip(pts, pts[1:]))):
        expr = f'if(lt(t,{t1:.3f}),{v0:.1f}+({v1 - v0:.1f})*(t-{t0:.3f})/{max(.001, t1 - t0):.3f},{expr})'
    return f"'if(lt(t,{pts[0][0]:.3f}),{pts[0][1]:.1f},{expr})'"


def _branch(i, seg):
    """Cabeça do ramo do plano: o tempo é zerado logo depois do trim e a trilha vale a partir do primeiro quadro."""
    return f'[p{i}]trim=start={seg["start"]:.4f}:end={seg["end"]:.4f},setpts=PTS-STARTPTS'


def _crop(box, track, W, H, center_y=.40):
    """crop fixo ou que acompanha o rosto: box = (cw, ch, x, y) de referência."""
    cw, ch, x, y = box
    if not track:
        return f'crop={cw}:{ch}:{x}:{y}'
    ex = _moving([(t, cx) for t, cx, _ in track], lambda v: v * W - cw / 2, 0, W - cw) or x
    ey = _moving([(t, cy) for t, _, cy in track], lambda v: v * H - ch * center_y, 0, H - ch) or y
    return f'crop={cw}:{ch}:{ex}:{ey}'


# Close no rosto: nos cortes de negócios que viralizam, o rosto ocupa cerca de 30% da altura da tela e o plano troca
# a cada poucos segundos.
CLOSE_FACE = 3.3     # altura do recorte medida em rostos (rosto ≈ 30% da altura)
CLOSE_MIN = .45      # o recorte nunca fica menor que 45% da altura do original (ampliação máxima ≈ 2,2x)
CLOSE_CENTER = .40   # altura do centro do rosto no quadro (0 = topo)
# Ritmo medido em cortes que viralizaram (estudo de 11/11/2026): a primeira mudança de imagem vem entre 0,2 e 1,4 s,
# depois uma a cada 1,6 a 2,6 s, e a cabeça cresce de 1,2 a 1,4 vez em cada zoom seco.
CLOSE_MEDIUM = 1.3   # plano médio do modo ritmo: recorte 1,3x mais aberto que o close
CLOSE_FIRST = 1.0    # s: a primeira troca de plano pode vir a partir daqui
CLOSE_SHOT = 1.6     # s: duração mínima de cada plano no modo ritmo (troca em início de frase)
CLOSE_LONG = 2.6     # s: plano mais longo que isso também troca em vírgula ou pausa, sem esperar o fim da frase
SENTENCE_END = re.compile(r'[.!?…]["”’]*$')


def close_box(face, W, H, aspect, wide=1.0):
    """Recorte fechado no rosto (aspect = largura/altura do destino); wide > 1 abre o plano.
    None quando o close não ganha quase nada sobre o recorte padrão (rosto já grande no original)."""
    ch = min(H, max(H * CLOSE_MIN, face['h'] * H * CLOSE_FACE) * wide)
    cw = ch * aspect
    if cw > W:
        cw, ch = W, W / aspect
    if ch > H * .93:
        return None
    x = min(max(0, face['cx'] * W - cw / 2), W - cw)
    y = min(max(0, face['cy'] * H - ch * CLOSE_CENTER), H - ch)
    cw, ch = even(cw), even(ch)
    return cw, ch, even_position(x, W - cw), even_position(y, H - ch)


def shot_beats(words):
    """Inícios de frase (tempo do corte): os pontos em que o modo ritmo pode trocar de plano."""
    return [w['start'] for i, w in enumerate(words) if i and SENTENCE_END.search(words[i - 1]['word'])]


def soft_beats(words):
    """Pontos fracos de troca: palavra depois de vírgula (ou ponto e vírgula, dois-pontos) ou de pausa de 0,25 s.
    Só são usados quando o plano já passou de CLOSE_LONG sem um início de frase."""
    return [w['start'] for i, w in enumerate(words)
            if i and (re.search(r'[,;:]["”’]*$', words[i - 1]['word']) or w['start'] - words[i - 1]['end'] >= .25)]


def rhythm_cuts(start, end, beats, soft=(), opening=False):
    """Tempos de troca de plano dentro de [start, end]: início de frase a cada CLOSE_SHOT ou mais; sem início de
    frase por CLOSE_LONG, vale vírgula ou pausa. opening: no primeiro plano do corte a primeira troca pode vir a
    partir de CLOSE_FIRST, para a imagem mudar cedo."""
    marks = sorted({(t, True) for t in beats} | {(t, False) for t in soft if t not in set(beats)})
    cuts, last = [start], start
    for t, strong in marks:
        gap = t - last
        first = opening and len(cuts) == 1
        enough = gap >= (CLOSE_FIRST if first else CLOSE_SHOT) if strong else gap >= (CLOSE_SHOT if first else CLOSE_LONG)
        if enough and end - t >= CLOSE_SHOT:
            cuts.append(t)
            last = t
    return cuts + [end]


def _slice_track(track, a, b):
    """Trecho [a, b] de um rastreio [(t, cx, cy)] com tempos relativos ao plano, reescrito com tempos relativos a `a`."""
    if not track:
        return []

    def at(t):
        prev = track[0]
        for p in track:
            if p[0] >= t:
                if p[0] <= prev[0]:
                    return p[1], p[2]
                f = (t - prev[0]) / (p[0] - prev[0])
                return prev[1] + (p[1] - prev[1]) * f, prev[2] + (p[2] - prev[2]) * f
            prev = p
        return track[-1][1], track[-1][2]
    return [(0.0, *at(a))] + [(t - a, x, y) for t, x, y in track if a < t < b] + [(b - a, *at(b))]


def close_plan(plan, beats=(), soft=()):
    """Planos com rosto viram close; cada plano é dividido nos inícios de frase e alterna close e plano médio, sempre
    começando pelo close. No close não há tela dividida: o plano de duas pessoas fecha em quem fala ou, sem saber quem
    fala (diálogo rápido), no rosto maior. Planos sem rosto ficam como estão."""
    out = []
    for seg in plan:
        if seg['mode'] == 'split' and len(seg.get('faces') or []) >= 2:
            who = seg.get('speaker')
            if who not in (0, 1):
                who = 0 if seg['faces'][0]['h'] >= seg['faces'][1]['h'] else 1
            tracks = seg.get('tracks') or []
            seg = dict(seg, mode='single', faces=[seg['faces'][who]], tracks=[tracks[who] if len(tracks) > who else []])
        if seg['mode'] != 'single' or not seg.get('faces'):
            out.append(seg)
            continue
        cuts = rhythm_cuts(seg['start'], seg['end'], beats, soft, opening=seg['start'] < .05)
        track = (seg.get('tracks') or [[]])[0]
        for i, (a, b) in enumerate(zip(cuts, cuts[1:])):
            out.append(dict(seg, start=a, end=b, close_wide=CLOSE_MEDIUM if i % 2 else 1.0,
                            tracks=[_slice_track(track, a - seg['start'], b - seg['start'])]))
    return out


def layout_graph(plan, video, out_w, out_h, scale_flags, pos_x):
    """Um ramo por plano: tela dividida (quem fala em cima) ou vertical no rosto, acompanhando o movimento."""
    W, H = video['width'], video['height']
    n = len(plan)
    parts = [f'[cv]split={n}' + ''.join(f'[p{i}]' for i in range(n))]
    for i, seg in enumerate(plan):
        head = _branch(i, seg)
        tracks = list(seg.get('tracks') or [])
        if seg['mode'] == 'split' and out_h > out_w:
            half = out_h // 2
            order = [0, 1] if seg.get('speaker') in (None, 0) else [1, 0]  # quem fala fica em cima
            top, bottom = order
            a = _person_box(seg['faces'][top], W, H, out_w / half)
            b = _person_box(seg['faces'][bottom], W, H, out_w / half)
            ta = tracks[top] if len(tracks) > top else []
            tb = tracks[bottom] if len(tracks) > bottom else []
            parts.append(f'{head},split[s{i}a][s{i}b]')
            parts.append(f'[s{i}a]{_crop(a, ta, W, H)},scale={out_w}:{half}:flags={scale_flags},setsar=1[t{i}]')
            parts.append(f'[s{i}b]{_crop(b, tb, W, H)},scale={out_w}:{out_h - half}:flags={scale_flags},setsar=1[u{i}]')
            parts.append(f'[t{i}][u{i}]vstack,drawbox=x=0:y={half - 3}:w={out_w}:h=6:color=0x100E0C:t=fill[l{i}]')
        else:
            near = close_box(seg['faces'][0], W, H, out_w / out_h, seg['close_wide']) if seg.get('close_wide') and seg['faces'] else None
            if near:
                # Close: o recorte acompanha o rosto nos dois eixos, com o rosto na altura CLOSE_CENTER.
                track = tracks[0] if tracks and tracks[0] else []
                parts.append(f'{head},{_crop(near, track, W, H, CLOSE_CENTER)},scale={out_w}:{out_h}:flags={scale_flags},setsar=1[l{i}]')
                continue
            cx = seg['faces'][0]['cx'] if seg['faces'] else pos_x
            box = crop_box(W, H, out_w, out_h, cx)
            # Vertical: só a posição horizontal acompanha o rosto; a altura fica a do recorte padrão.
            fixed_cy = (box[3] + box[1] * .4) / H
            track = [(t, x, fixed_cy) for t, x, _ in tracks[0]] if tracks and tracks[0] else []
            parts.append(f'{head},{_crop(box, track, W, H)},scale={out_w}:{out_h}:flags={scale_flags},setsar=1[l{i}]')
    parts.append(''.join(f'[l{i}]' for i in range(n)) + f'concat=n={n}:v=1:a=0[framed]')
    return parts


def timeline_parts(clip, fps):
    """Filtros que montam a linha de tempo do corte no relógio da fala: o áudio de cada trecho com a duração exata e a
    imagem com o número de quadros contado sobre o tempo total da fala (round(fim·fps) − round(início·fps)), sem
    arredondar trecho a trecho. Assim o quadro n mostra a fala do instante n/fps com erro de até um quadro, em qualquer
    ponto do corte. Imagem e som são unidos em separado: num concat único cada trecho dura o mais longo dos dois e a
    imagem atrasava até um quadro por emenda (09/12/2026: +0,6 s no fim de um corte de 33 trechos)."""
    parts, vjoins, ajoins, falado = [], '', '', 0.0
    for i, span in enumerate(clip['spans']):
        d = span['end'] - span['start']
        n = max(1, round((falado + d) * fps) - round(falado * fps))
        falado += d
        parts.append(f'[{i}:v:0]setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop={n},trim=end_frame={n},setpts=PTS-STARTPTS[v{i}]')
        parts.append(f'[{i}:a:0]aresample=48000,apad=whole_dur={d:.4f},atrim=0:{d:.4f},asetpts=PTS-STARTPTS,'
                     f'afade=t=in:d=0.012,afade=t=out:st={max(0, d - .012):.4f}:d=0.012[a{i}]')
        vjoins += f'[v{i}]'
        ajoins += f'[a{i}]'
    parts.append(f'{vjoins}concat=n={len(clip["spans"])}:v=1:a=0[cv]')
    parts.append(f'{ajoins}concat=n={len(clip["spans"])}:v=0:a=1[ca]')
    return parts


def _encoder():
    """libx264 quando o ffmpeg tem (qualidade e arquivo iguais em qualquer máquina); senão o codificador do sistema."""
    listing = run([FFMPEG, '-hide_banner', '-encoders']).stdout
    if ' libx264 ' in listing:
        return ['-c:v', 'libx264', '-preset', 'faster', '-crf', '18', '-profile:v', 'high']
    if 'h264_videotoolbox' in listing:
        return ['-c:v', 'h264_videotoolbox', '-b:v', '12M']
    if 'h264_mf' in listing:
        return ['-c:v', 'h264_mf', '-b:v', '12M']
    raise ValueError('O ffmpeg instalado não tem codificador H.264.')


def _duration(path):
    out = run([FFPROBE, '-v', 'error', '-show_entries', 'format=duration', '-of', 'json', str(path)])
    if out.returncode != 0:
        raise ValueError('vídeo renderizado ilegível')
    return float(json.loads(out.stdout)['format']['duration'])


def render_base(source, video, clip, target, work):
    """Renderiza a base 9:16 do corte em `target` (.mp4). video = {'width', 'height', 'fps'} da fonte, já com a
    rotação aplicada; clip = {'spans': [{'start','end'}], 'duration', 'words', 'pos_x'}. Devolve `target`."""
    work, temporary = short_work(work)
    try:
        return _render_base(source, video, clip, Path(target), work)
    finally:
        if temporary:
            shutil.rmtree(work, ignore_errors=True)


def _render_base(source, video, clip, target, work):
    out_w, out_h = OUT_W, OUT_H
    cw, ch, x, y = crop_box(video['width'], video['height'], out_w, out_h, clip.get('pos_x', .5))
    args = [FFMPEG, '-nostdin', '-v', 'error', '-y']
    for span in clip['spans']:
        # Busca na entrada: rápido mesmo em vídeos de horas, e preciso porque o vídeo é recodificado.
        args += ['-ss', f'{span["start"]:.4f}', '-t', f'{span["end"] - span["start"]:.4f}', '-i', str(source)]
    plan = reframe.plan(FFMPEG, str(source), video, clip, 'focus', tight=True)
    if plan:
        plan = close_plan(plan, shot_beats(clip['words']), soft_beats(clip['words']))
    parts = timeline_parts(clip, video['fps'])
    fps_text = f'{min(60, video["fps"]):.5f}'.rstrip('0').rstrip('.')
    work.mkdir(parents=True, exist_ok=True)
    if plan:
        parts += layout_graph(plan, video, out_w, out_h, 'lanczos', clip.get('pos_x', .5))
        chain = ['hqdn3d=1.2:1.2:4:4', 'unsharp=5:5:0.55:5:5:0']
        source_label = '[framed]'
    else:
        # Upscale leve: tira ruído de compressão, amplia com lanczos e devolve nitidez sem halo.
        chain = [f'crop={cw}:{ch}:{x}:{y}', 'hqdn3d=1.2:1.2:4:4', f'scale={out_w}:{out_h}:flags=lanczos', 'unsharp=5:5:0.55:5:5:0']
        source_label = '[cv]'
    chain += ['setsar=1', f'fps={fps_text}']
    parts.append(source_label + ','.join(chain) + '[vout]')
    parts.append('[ca]aresample=48000[aout]')
    (work / 'filtro.txt').write_text(';\n'.join(parts), encoding='utf-8')

    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f'.{target.stem}.{uuid.uuid4().hex}.partial.mp4')
    # O filtro vai num arquivo (-/filter_complex, ffmpeg 7+): com muitos planos ele passa do limite da linha de
    # comando do Windows. O ffmpeg roda dentro da pasta de trabalho para o nome do arquivo não precisar de escape.
    cmd = args + ['-/filter_complex', 'filtro.txt', '-map', '[vout]', '-map', '[aout]'] + _encoder() + [
        '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-movflags', '+faststart', str(partial.resolve())]
    try:
        result = run(cmd, timeout=max(600, clip['duration'] * 30), cwd=str(work))
        if result.returncode != 0:
            raise ValueError('Falha ao renderizar a base: ' + '\n'.join((result.stderr.strip().splitlines() or ['erro desconhecido'])[-4:])[:600])
        if abs(_duration(partial) - clip['duration']) > max(1.0, clip['duration'] * .05):
            raise ValueError('a duração da base renderizada não confere com o corte')
        replace_file(partial, target)
    finally:
        partial.unlink(missing_ok=True)
        (work / 'filtro.txt').unlink(missing_ok=True)
    return target
