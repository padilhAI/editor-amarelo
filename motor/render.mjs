// Motor do estilo amarelo (Editor Amarelo): desenha cada quadro num Chrome sem janela e monta o vídeo com o ffmpeg.
// uso: node render.mjs <plano>.json [--preview t1,t2,...] [--workers N] [--com-qa]
// Quem chama é o amarelo.py, que passa pelo ambiente: CHROME, FF, FFPROBE (caminhos completos) e SCRATCH (cache de quadros).
import fs from 'node:fs';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(path.join(HERE, 'package.json'));
const puppeteer = require('puppeteer-core');   // instalado em motor/node_modules
const CHROME = process.env.CHROME;
if (!CHROME) throw new Error('faltou a variável CHROME (caminho do chrome-headless-shell); rode pelo amarelo.py');
const FF = process.env.FF || 'ffmpeg';
const FFPROBE = process.env.FFPROBE || 'ffprobe';
// cache de quadros (imagens; o vídeo intermediário sem áudio é apagado no fim)
const SCRATCH = process.env.SCRATCH || path.join(HERE, '..', '_trabalho', 'quadros');

const args = process.argv.slice(2);
const planPath = path.resolve(args[0]);
const opt = k => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : null; };
const plan = JSON.parse(fs.readFileSync(planPath, 'utf8'));
const run = (cmd, a) => { const r = spawnSync(cmd, a, { encoding: 'utf8', maxBuffer: 1 << 28 }); if (r.status !== 0) throw new Error(cmd + ' ' + a.join(' ').slice(0, 600) + '\n' + (r.stderr || String(r.error || '')).slice(-2000)); return r; };
// Apagar com novas tentativas e sem derrubar o render: no Windows, antivírus, indexador e nuvem seguram arquivo recém-criado.
const limpar = p => { try { fs.rmSync(p, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 }); } catch {} };
// O grafo de filtros do áudio vai por arquivo (-/filter_complex, ffmpeg 7+): com muitos trechos ele passa do limite da
// linha de comando do Windows (32.767 caracteres).
const grafo = fc => { const arq = path.join(work, 'audio-filtro.txt'); fs.writeFileSync(arq, fc); return ['-/filter_complex', arq]; };

// ---------- dados ----------
const picks = JSON.parse(fs.readFileSync(plan.picks, 'utf8'));
const clip = picks.find(p => p.key === plan.key);
const probe = JSON.parse(run(FFPROBE, ['-v', 'error', '-show_entries', 'stream=r_frame_rate,codec_type:format=duration', '-of', 'json', plan.base]).stdout);
const [fn, fd] = probe.streams.find(s => s.codec_type === 'video').r_frame_rate.split('/').map(Number);
const fps = fn / fd;
const baseDur = Number(probe.format.duration);
const pauses = (plan.pauses || []).slice().sort((a, b) => a.at - b.at);
const shift = bt => { let t = bt; for (const p of pauses) if (bt >= p.at) t += p.dur; return t; };
const totalDur = shift(plan.end ?? baseDur) ;

// ---------- quadros ----------
const work = path.join(SCRATCH, plan.key);
fs.mkdirSync(path.join(work, 'base'), { recursive: true });
const nbaseFiles = () => fs.readdirSync(path.join(work, 'base')).filter(f => f.endsWith('.jpg')).length;
if (nbaseFiles() === 0) {
  console.log('extraindo quadros da base…');
  // 02/12/2026: "lut": { "file": "<arquivo .cube>", "opacidade": 0.8 } no plano aplica o LUT já na extração dos quadros,
  // sem recodificar a base (mesmo filtro do aplicar_lut.sh). Trocar o LUT pede apagar o cache de quadros da base.
  let lutArgs = [], lutCwd;
  if (plan.lut?.file) {
    const nome = path.basename(plan.lut.file);
    if (!/^[\w.-]+$/.test(nome)) throw new Error('nome do arquivo de LUT com espaço ou caractere especial: ' + nome);
    lutCwd = path.dirname(path.resolve(plan.lut.file));
    lutArgs = ['-filter_complex', `[0:v]format=gbrp,split[a][b];[b]lut3d=file=${nome}[l];[a][l]blend=all_mode=normal:all_opacity=${Number(plan.lut.opacidade ?? 1)},format=yuv420p[v]`, '-map', '[v]'];
  }
  if (!lutArgs.length) lutArgs = ['-vf', 'scale=in_color_matrix=bt709:out_color_matrix=bt601:in_range=tv:out_range=pc'];   // 03/12/2026: base BT.709 -> JPEG BT.601 sem desvio de cor
  // 14/12/2026: um quadro por quadro da base (com o LUT, sem passthrough, o 1º quadro saía repetido 2 vezes)
  const rx = spawnSync(FF, ['-v', 'error', '-i', path.resolve(plan.base), ...lutArgs, '-fps_mode', 'passthrough', '-q:v', '2', path.resolve(work, 'base', '%05d.jpg')], { encoding: 'utf8', cwd: lutCwd, maxBuffer: 1 << 28 });
  if (rx.status !== 0) throw new Error('extração dos quadros da base falhou\n' + (rx.stderr || '').slice(-2000));
}
const nbase = nbaseFiles();
const brolls = {};
for (const [id, b] of Object.entries(plan.brolls || {})) {
  const dir = path.join(work, 'broll-' + id); fs.mkdirSync(dir, { recursive: true });
  if (fs.readdirSync(dir).length === 0) {
    // 09/12/2026: entrada e recorte vêm do plano (broll_extracao no amarelo.py): foto ou vídeo de qualquer proporção
    // cobre a área dele (tela cheia ou metade de baixo da tela dividida), sem barra nem caixa menor
    const quadro = `${b.vf},fps=${fn}/${fd}`;
    // 06/12/2026: o B-roll da mesma gravação leva o mesmo LUT da base, senão a cor muda no corte
    const lutNome = plan.lut?.file ? path.basename(plan.lut.file) : null;
    const filtro = lutNome
      ? ['-filter_complex', `[0:v]${quadro},format=gbrp,split[a][b];[b]lut3d=file=${lutNome}[l];[a][l]blend=all_mode=normal:all_opacity=${Number(plan.lut.opacidade ?? 1)},format=yuv420p[v]`, '-map', '[v]']
      : ['-vf', quadro];
    const entrada = b.entrada.map((x, i) => b.entrada[i - 1] === '-i' ? path.resolve(x) : x);
    const rb = spawnSync(FF, ['-v', 'error', ...entrada, ...filtro,
      '-q:v', '2', path.resolve(dir, '%05d.jpg')], { encoding: 'utf8', cwd: lutNome ? path.dirname(path.resolve(plan.lut.file)) : undefined, maxBuffer: 1 << 28 });
    if (rb.status !== 0) throw new Error(`extração do B-roll ${id} falhou\n` + (rb.stderr || '').slice(-2000));
  }
  brolls[id] = { pat: pathToFileURL(dir).href + '/%05d.jpg', n: fs.readdirSync(dir).filter(f => f.endsWith('.jpg')).length };
}

// ---------- sincronia com a fala ----------
// Regra: toda palavra falada aparece na tela no instante em que é dita — no bloco de destaque, no cartão
// ou na legenda corrida. Os textos dos blocos/cartões devem ser as palavras exatas da fala; os tempos saem
// das palavras (os do plano só dizem perto de onde procurar).
const norm = x => String(x).toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^a-z0-9$]/g, '');
const SYN = { pra: 'para', pro: 'para' };
const tok = txt => String(txt || '').split(/\s+/).map(norm).filter(Boolean).map(t => SYN[t] || t);
const WORDS = clip.words.map((w, idx) => ({ ...w, idx, text: (plan.fix?.[w.word] ?? w.word).replace(/[.,:;!]+$/g, ''), n: SYN[norm(w.word)] || norm(w.word), rep: false }));
const avisos = [];
function align(tokens, aroundT) {
  let best = -1, bd = 1e9;
  for (let i = 0; i + tokens.length <= WORDS.length; i++)
    if (tokens.every((t, k) => !WORDS[i + k].rep && WORDS[i + k].n === t)) { const d = Math.abs(WORDS[i].start - aroundT); if (d < bd) { bd = d; best = i; } }
  return bd < 4 ? best : -1;
}
const nextUnrep = j => WORDS.slice(j + 1).find(w => !w.rep);
const REVEAL_WIDE = txt => Math.max(0, norm(txt).length - 1) * 0.032 + 0.1;
const CARDS = (plan.cards || []).map(C0 => {
  const C = { ...C0, states: C0.states.map(st => ({ ...st, lines: st.lines.map(l => ({ ...l })) })), old: { t0: C0.t0, t1: C0.t1 } };
  let prev = [], lastIdx = -1;
  for (const st of C.states) {
    const novas = st.lines.filter(l => !prev.some(p => p.text === l.text)); prev = st.lines;
    const toks = tok(novas.map(l => l.text).join(' ')); if (!toks.length) continue;
    const i = align(toks, lastIdx >= 0 ? WORDS[lastIdx].end : st.t);
    if (i < 0) { avisos.push(`cartão ${C0.t0}s: "${novas.map(l => l.text).join(' ')}" não bate com a fala`); continue; }
    for (let k = 0; k < toks.length; k++) WORDS[i + k].rep = true;
    st.t = WORDS[i].start - 0.05; lastIdx = i + toks.length - 1;
    let off = 0;
    for (const l of novas) {
      const ws = l.text.split(/(\s+)/); const charT = []; let pos = 0;
      for (const part of ws) {
        if (/^\s+$/.test(part) || !norm(part)) { for (const _ of part) charT.push(charT.length ? charT[charT.length - 1] : 0); continue; }
        const w = WORDS[i + off]; off++;
        const base = Math.max(0, w.start - st.t - 0.08);
        const stg = Math.min(0.015, 0.1 / part.length); [...part].forEach((_, j) => charT.push(+(base + j * stg).toFixed(3)));
      }
      if (l.typed) l.charT = charT;
    }
  }
  for (let q = 1; q < C.states.length; q++) for (const l of C.states[q].lines) { const p = C.states[q - 1].lines.find(x => x.text === l.text && x.cls === l.cls); if (p && p.charT && !l.charT) l.charT = p.charT; }
  C.t0 = C.states[0].t;
  if (lastIdx >= 0) { const le = WORDS[lastIdx].end, nx = nextUnrep(lastIdx); C.t1 = nx ? Math.max(Math.min(le + 0.05, nx.start - 0.12), Math.min(nx.start - 0.12, le + 1.0)) : le + 0.6; }
  return C;
});
const LOCKS = (plan.locks || []).map(L0 => {
  const L = { ...L0 }; const parts = [['top', L.top], ['big', L.big], ['bot', L.bot]].filter(x => x[1]);
  const toks = tok(parts.map(x => x[1]).join(' '));
  const i = align(toks, L0.t0);
  if (i < 0) { avisos.push(`bloco ${L0.t0}s: "${parts.map(x => x[1]).join(' / ')}" não bate com a fala`); return L; }
  const j = i + toks.length - 1; for (let k = i; k <= j; k++) WORDS[k].rep = true;
  const at = {}; let k = i; for (const [nm, txt] of parts) { at[nm] = WORDS[k].start; k += tok(txt).length; }
  L.tb = at.big - (L.look === 'wide' ? REVEAL_WIDE(L.big) - 0.1 : 0.05);
  const lead = txt => Math.max(0.1, (norm(String(txt).split(/\s+/)[0]).length - 1) * 0.02 + 0.12);
  L.t0 = Math.min(L.top ? at.top - (L.look === 'wide' ? lead(L.top) : 0.1) : at.big - 0.1, L.tb);
  if (L.bot) L.tbot = at.bot - lead(L.bot);
  // não entra por cima da palavra anterior que ainda não apareceu
  const pv = WORDS.slice(0, i).reverse().find(w => !w.rep);
  if (pv && L.t0 < pv.start + 0.22) { L.t0 = Math.min(at.top ?? at.big, pv.start + 0.22); L.tb = Math.max(L.tb, L.t0); }
  const le = WORDS[j].end, nx = nextUnrep(j);
  L.t1 = nx ? Math.max(Math.min(le + 0.05, nx.start - 0.12), Math.min(nx.start - 0.12, le + 1.0)) : le + 0.6;
  if (L.check) L.tcheck = Math.min(Math.max(le - 0.1, L.tb + 0.3), L.t1 - 0.25);
  return L;
});
// nada se sobrepõe: cada bloco/cartão sai antes do próximo entrar
const OVER = [...LOCKS.map(o => ({ o, k: 'L' })), ...CARDS.map(o => ({ o, k: 'C' }))].sort((x, y) => x.o.t0 - y.o.t0);
for (let q = 0; q + 1 < OVER.length; q++) { const a = OVER[q].o, b = OVER[q + 1].o; if (a.t1 > b.t0 - 0.02) a.t1 = Math.max(a.t0 + 0.2, b.t0 - 0.02); if (a.tcheck != null) a.tcheck = Math.min(a.tcheck, a.t1 - 0.25); }
if (avisos.length) console.log('AVISO sincronia:\n  ' + avisos.join('\n  '));

// ---------- cortes da base (desfoque de entrada) ----------
const sc = run(FF, ['-i', plan.base, '-vf', "scale=270:-1,select='gt(scene,0.28)',showinfo", '-f', 'null', '-']).stderr;
const baseCuts = [...sc.matchAll(/pts_time:([0-9.]+)/g)].map(m => Number(m[1]));
const picsBase = [...(plan.pics || []).filter(p => p.kind !== 'card'), ...CARDS.map(C => ({ t0: C.t0, t1: C.t1, kind: 'card' }))];
const pics = picsBase.map(p => ({ ...p, t0: shift(p.t0), t1: shift(p.t1) }));
// 25/11/2026: o vídeo abre NÍTIDO. A entrada desfocada continua em todos os cortes internos; no quadro 0 ela custava
// o primeiro segundo do Short (no YouTube só 17–28% ficavam para assistir). Para voltar: "aberturaDesfocada": true no plano.
let cuts = [...(plan.aberturaDesfocada ? [0] : []), ...baseCuts.map(shift)];
for (const p of pics) { if (p.kind === 'broll') cuts.push(p.t0); cuts.push(p.t1); }
for (const p of pauses) cuts.push(shift(p.at));   // volta da pausa preta
const zooms = (plan.zooms || []).map(z => ({ ...z, t0: shift(z.t0), t1: shift(z.t1) }));
for (const z of zooms) { cuts.push(z.t0); cuts.push(z.t1); }
cuts = [...new Set(cuts.map(c => +c.toFixed(3)))].sort((a, b) => a - b);
// efeitos presos à entrada/saída de um cartão acompanham o cartão
const FX = (plan.fx || []).map(f => { const f2 = { ...f };
  for (const C of CARDS) { if (Math.abs(f.t - C.old.t0) < 0.12) f2.t = C.t0; else if (Math.abs(f.t - C.old.t1) < 0.12) f2.t = C.t1; } return f2; });

// O cartão atrás da cabeça fica sozinho na tela: palavra dita enquanto ele aparece não vai para a legenda.
const ATRAS = plan.atras || [];
for (const w of WORDS) w.atras = ATRAS.some(c => w.end > c.t0 && w.start < c.t1);
// ---------- legenda corrida: só as palavras que nenhum bloco/cartão mostra ----------
function buildCaps() {
  if (plan.noCaps) return [];
  const ws = WORDS.filter(w => !w.rep && !w.atras);
  const chunks = []; let cur = null;
  for (let i = 0; i < ws.length; i++) {
    const w = ws[i], prev = ws[i - 1];
    const brk = !cur || cur.words.length >= 2 || (cur.text + ' ' + w.text).length > 16 || (w.start - prev.end) > 0.3 || /[.,?!:]$/.test(prev.word) || w.idx - prev.idx > 1;
    if (brk) { cur = { words: [w], text: w.text, t0: w.start, end: w.end }; chunks.push(cur); }
    else { cur.words.push(w); cur.text += ' ' + w.text; cur.end = w.end; }
  }
  // entra 2 quadros antes da palavra e fica até a próxima (ou 0,35 s depois de falada)
  const antes = t => Math.max(0, ...ATRAS.filter(c => c.t1 <= t).map(c => c.t1)), depois = t => Math.min(1e9, ...ATRAS.filter(c => c.t0 >= t).map(c => c.t0));
  return chunks.map((c, i) => ({ text: c.text, t0: shift(Math.max(antes(c.t0), c.t0 - 0.1)), t1: shift(Math.min((chunks[i + 1]?.t0 ?? 1e9) - 0.1, c.end + 0.35, depois(c.end))) }));
}
const shiftLock = L => ({ ...L, t0: shift(L.t0), t1: shift(L.t1), tb: L.tb != null ? shift(L.tb) : undefined, tbot: L.tbot != null ? shift(L.tbot) : undefined, tcheck: L.tcheck != null ? shift(L.tcheck) : undefined });
const shiftCard = C => ({ ...C, t0: shift(C.t0), t1: shift(C.t1), states: C.states.map(s => ({ ...s, t: shift(s.t), lines: s.lines.map(l => ({ ...l })) })) });

// Cartão atrás da cabeça: as máscaras e a descida do vídeo vêm do cache (garantir_recorte, no amarelo.py).
let atras = null;
if (plan.atras?.length) {
  const m = JSON.parse(fs.readFileSync(path.join(work, 'pessoa', 'medida.json'), 'utf8'));
  atras = { vidY: m.vidY, faixa: m.faixa, trechos: m.trechos, pat: pathToFileURL(path.join(work, 'pessoa')).href + '/%05d.png',
    cartoes: plan.atras.map(c => ({ t0: shift(c.t0), t1: shift(c.t1), passos: c.passos.map(p => ({ ...p, t: shift(p.t) })) })) };
}
const page_plan = {
  atras,
  style: plan.style, destaque: plan.destaque, fps, nbase, basePat: pathToFileURL(path.join(work, 'base')).href + '/%05d.jpg',
  brolls, pics, cuts, zooms,
  pauses: pauses.map(p => ({ at: shift(p.at) - p.dur, dur: p.dur })),
  caps: buildCaps(), locks: LOCKS.map(shiftLock), cards: CARDS.map(shiftCard),
  fx: FX.map(f => ({ ...f, t: shift(f.t) })), fadeout: plan.fadeout != null ? shift(plan.fadeout) : null,
  // formato com título: faixa fixa no topo, vídeo deslocado, legenda e blocos mais abaixo, legenda grossa, convite no fim
  titulo: plan.titulo || null, tituloY: plan.tituloY || null, vidY: atras?.vidY ?? (plan.vidY || 0), capY: plan.capY || null, textY: plan.textY || null,
  capGrossa: !!plan.capGrossa,
  cta: plan.cta ? { ...plan.cta, t0: shift(plan.cta.t0) } : null,
};
// ---------- efeitos sonoros ----------
// plan.sfxDir = pasta dos arquivos; plan.sfxLib = tabela { evento: { f: arquivo, pico: segundo do ataque dentro do
// arquivo (o ataque cai em cima do evento), db: volume } }. Eventos: bloco, cartao, numero, check, digita, pausa, papel.
const SFXDIR = plan.sfxDir;
const SFXLIB = plan.sfxLib || {};
let SFXEV = [];
if (SFXDIR) {
  for (const L of LOCKS) if (L.tb != null) SFXEV.push({ k: 'bloco', t: shift(L.tb) + 0.06 });
  for (const L of LOCKS) if (L.check && L.tcheck != null) SFXEV.push({ k: 'check', t: shift(L.tcheck) });
  for (const C of CARDS) {
    SFXEV.push({ k: 'cartao', t: shift(C.t0) });
    let prevTxt = new Set();
    for (const st of C.states) {
      for (const l of st.lines) if (!prevTxt.has(l.cls + l.text)) {
        if (l.typed && l.charT) SFXEV.push({ k: 'digita', t: shift(st.t) + l.charT[0], dur: Math.max(0.15, l.charT[l.charT.length - 1] - l.charT[0] + 0.12) });
        else if (l.cls === 'big' && st !== C.states[0]) SFXEV.push({ k: 'numero', t: shift(st.t) });
      }
      prevTxt = new Set(st.lines.map(l => l.cls + l.text));
    }
  }
  for (const p of pauses) SFXEV.push({ k: 'pausa', t: shift(p.at) - p.dur, dur: p.dur + 0.35 });
  for (const f of FX) if (f.kind === 'paper') SFXEV.push({ k: 'papel', t: shift(f.t) });
  SFXEV = SFXEV.filter(e => SFXLIB[e.k]);   // evento sem som na tabela fica em silêncio
}
// shift(at) já soma a própria pausa: o início dela no tempo de saída é shift(at) - dur.
fs.writeFileSync(path.join(work, 'page_plan.json'), JSON.stringify(page_plan, null, 1));

// ---------- navegador ----------
// 02/12/2026: --workers N (ou WORKERS=N) divide os quadros em N faixas, cada uma num Chrome próprio, e junta no fim
// (mesma imagem, 3-4x mais rápido). Padrão 1 = um Chrome só, como antes. Cada Chrome usa um perfil próprio
// (chrome-prof-<pid>-<k>), apagado no fim, para dois renders poderem rodar ao mesmo tempo no mesmo SCRATCH.
const NW = Math.max(1, Math.min(8, Number(opt('--workers') || process.env.WORKERS || 1) || 1));
const PROFS = [];
process.on('exit', () => { for (const p of PROFS) limpar(p); });
async function abrir(k = 0) {
  const prof = path.join(SCRATCH, `chrome-prof-${process.pid}-${k}`); PROFS.push(prof);
  const browser = await puppeteer.launch({ executablePath: CHROME, headless: 'shell',
    args: ['--allow-file-access-from-files', '--disable-web-security', '--force-color-profile=srgb', '--hide-scrollbars', `--user-data-dir=${prof}`] });
  const page = await browser.newPage();
  await page.setViewport({ width: 1080, height: 1920, deviceScaleFactor: 1 });
  await page.goto(pathToFileURL(path.join(HERE, 'engine.html')).href, { waitUntil: 'load' });
  if (k === 0) { page.on('console', m => console.log('[page]', m.text())); page.on('pageerror', e => console.log('[page erro]', e.message)); }
  await page.evaluate(p => window.setup(p), page_plan);
  const stage = await page.$('#stage');
  return { page, stage, fechar: async () => { await browser.close(); limpar(prof); } };
}
const faixas = n => { const m = Math.max(1, Math.min(NW, n)); return Array.from({ length: m }, (_, k) => [Math.floor(n * k / m), Math.floor(n * (k + 1) / m)]); };

const outDir = path.dirname(plan.out); fs.mkdirSync(outDir, { recursive: true });
const preview = opt('--preview');
if (preview) {
  const ts = preview.split(',').map(Number);
  const pdir = path.join(work, 'preview'); fs.mkdirSync(pdir, { recursive: true });
  const W = await abrir(0);
  for (const t of ts) { await W.page.evaluate(t => window.renderFrame(t), t); await W.stage.screenshot({ path: path.join(pdir, `t${t.toFixed(2)}.jpg`), type: 'jpeg', quality: 85 }); }
  await W.fechar(); console.log('prévias em', pdir); process.exit(0);
}

const nOut = Math.round(totalDur * fps);
let t0 = Date.now();
const soAudio = args.includes('--so-audio');   // refaz só o áudio, reaproveitando a imagem do vídeo já pronto
// Quadro a quadro: lê o texto visível em cada quadro e confere cada palavra falada.
const lerQuadro = (W, t) => W.page.evaluate(async t => { await window.renderFrame(t); return [window.visibleText(), window.textOutside()]; }, t);
function relatorioQA(partesQA) {
  const vis = partesQA.flatMap(p => p.visP);
  const fora = new Map();
  for (const p of partesQA) for (const [b, t] of p.foraP) if (!fora.has(b.split(' [')[0])) fora.set(b.split(' [')[0], `${t.toFixed(2)}s ${b}`);
  const rep = []; let falta = 0, atraso = 0;
  for (const w of WORDS) {
    const n = norm(w.text); if (!n || w.atras) continue;
    const a = shift(w.start), b = shift(w.end);
    const fa = Math.max(0, Math.floor((a - 0.12) * fps)), fb = Math.min(nOut - 1, Math.ceil((b + 0.2) * fps));
    const vars = [n, ...Object.keys(SYN).filter(k => SYN[k] === n)];
    let first = -1; for (let f = fa; f <= fb; f++) if (vars.some(v => vis[f].includes(v))) { first = f; break; }
    if (first < 0) { falta++; rep.push(`FALTA  ${a.toFixed(2)}s  "${w.text}"`); continue; }
    const lag = first / fps - a; if (lag > 0.15) { atraso++; rep.push(`ATRASO ${a.toFixed(2)}s  "${w.text}" +${(lag * 1000).toFixed(0)} ms`); }
  }
  for (const c of ATRAS) {
    const a = Math.ceil(shift(c.t0) * fps), b = Math.min(nOut, Math.floor(shift(c.t1) * fps));
    for (let f = a; f < b; f++) if (vis[f]) { rep.push(`AVISO: texto na tela junto com o cartão atrás da cabeça em ${(f / fps).toFixed(2)}s: "${vis[f]}"`); break; }
  }
  for (const v of fora.values()) rep.push(`FORA DA ÁREA SEGURA ${v}`);
  const qaFile = plan.qaDir ? path.join(plan.qaDir, plan.key + '-checagem.txt') : plan.out.replace(/\.mp4$/, '') + ' - checagem.txt';
  fs.writeFileSync(qaFile, `${nOut} quadros, ${WORDS.length} palavras — faltando ${falta}, atrasadas ${atraso}\n` + rep.join('\n') + '\n');
  console.log(`QA ${plan.key}: ${nOut} quadros, ${WORDS.length} palavras, faltando ${falta}, atrasadas ${atraso}, fora da área segura ${fora.size}`); if (rep.length) console.log(rep.slice(0, 40).join('\n'));
  return falta + atraso + fora.size;
}
if (args.includes('--qa')) {
  const partesQA = await Promise.all(faixas(nOut).map(async ([a, b], k) => {
    const W = await abrir(k); const visP = [], foraP = [];
    for (let i = a; i < b; i++) { const t = i / fps; const [txt, out] = await lerQuadro(W, t); visP.push(norm(txt)); for (const x of out) foraP.push([x, t]); }
    await W.fechar(); return { visP, foraP };
  }));
  relatorioQA(partesQA);
  process.exit(0);
}
// --com-qa (02/12/2026): faz a mesma checagem durante o render, numa passada só. O vídeo sai de qualquer jeito;
// a linha "QA ..." diz se pode entregar (tudo zerado).
const comQA = args.includes('--com-qa');
const silent = soAudio ? path.join(work, 'video-pronto.mp4') : path.join(work, 'video.mp4');
if (soAudio) fs.copyFileSync(plan.out, silent);
if (!soAudio) {
t0 = Date.now(); let feitos = 0;
const fxs = faixas(nOut);
const partes = await Promise.all(fxs.map(async ([a, b], k) => {
  const W = await abrir(k);
  const arq = fxs.length === 1 ? silent : path.join(work, `video-parte${k}.mp4`);
  const enc = spawn(FF, ['-v', 'error', '-y', '-f', 'image2pipe', '-framerate', `${fn}/${fd}`, '-c:v', 'mjpeg', '-i', '-',
    // 03/12/2026: o print do Chrome é JPEG (BT.601, faixa cheia); o vídeo sai em BT.709 faixa normal, marcado, como as redes esperam
    '-vf', 'scale=in_range=pc:out_range=tv:in_color_matrix=bt601:out_color_matrix=bt709,format=yuv420p',
    '-c:v', 'libx264', '-preset', 'medium', '-crf', '16', '-pix_fmt', 'yuv420p',
    '-color_range', 'tv', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-r', `${fn}/${fd}`, arq], { stdio: ['pipe', 'inherit', 'inherit'] });
  const visP = [], foraP = [];
  for (let i = a; i < b; i++) {
    const t = i / fps;
    if (comQA) { const [txt, out] = await lerQuadro(W, t); visP.push(norm(txt)); for (const x of out) foraP.push([x, t]); }
    else await W.page.evaluate(t => window.renderFrame(t), t);
    const buf = await W.stage.screenshot({ type: 'jpeg', quality: 93 });
    if (!enc.stdin.write(buf)) await new Promise(r => enc.stdin.once('drain', r));
    if (feitos++ % 48 === 0) process.stdout.write(`\r${feitos - 1}/${nOut} quadros (${((Date.now() - t0) / 1000).toFixed(0)}s)`);
  }
  enc.stdin.end(); await new Promise(r => enc.on('close', r));
  await W.fechar(); return { arq, visP, foraP };
}));
if (partes.length > 1) {   // junta as faixas sem recodificar
  const lista = path.join(work, 'video-partes.txt');
  // barras normais: no Windows o caminho vem com barra invertida, que a lista do concat trataria como escape
  fs.writeFileSync(lista, partes.map(p => `file '${p.arq.replace(/\\/g, '/').replace(/'/g, "'\\''")}'`).join('\n') + '\n');
  run(FF, ['-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lista, '-c', 'copy', silent]);
  for (const p of [...partes.map(p => p.arq), lista]) limpar(p);
}
if (comQA) { console.log(''); relatorioQA(partes); }
}
console.log('\nvídeo ok; montando áudio');

// ---------- áudio com as pausas de silêncio ----------
// plan.audioFonte (wav da fonte): a voz é remontada dos mesmos trechos do corte com precisão de amostra,
// para ficar no relógio das palavras (o áudio da base do Pad Cut atrasa ~15 ms a cada emenda).
let fc = '', labels = '', ins = [];
if (plan.audioFonte) {
  clip.spans.forEach((sp, i) => { ins.push('-ss', sp.start.toFixed(4), '-t', (sp.end - sp.start).toFixed(4), '-i', plan.audioFonte);
    fc += `[${i}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS,afade=t=in:d=0.008,afade=t=out:st=${Math.max(0, sp.end - sp.start - 0.008).toFixed(4)}:d=0.008[v${i}];`; });
  fc += clip.spans.map((_, i) => `[v${i}]`).join('') + `concat=n=${clip.spans.length}:v=0:a=1,highpass=f=70[voz0];`;
} else { ins.push('-i', plan.base); fc += '[0:a]anull[voz0];'; }

const segs = []; let last = 0;
for (const p of pauses) { segs.push({ a: last, b: p.at }); segs.push({ sil: p.dur }); last = p.at; }
segs.push({ a: last, b: plan.end ?? baseDur });
const nv = segs.filter(x => x.sil == null).length;
fc += `[voz0]asplit=${nv}` + segs.filter(x => x.sil == null).map((_, i) => `[vz${i}]`).join('') + ';';
let vi = 0;
segs.forEach((sg, i) => {
  if (sg.sil != null) fc += `anullsrc=r=48000:cl=stereo,atrim=0:${sg.sil}[s${i}];`;
  else fc += `[vz${vi++}]atrim=${sg.a}:${sg.b},asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo,afade=t=out:st=${Math.max(0, sg.b - sg.a - 0.02)}:d=0.02[s${i}];`;
  labels += `[s${i}]`;
});
fc += `${labels}concat=n=${segs.length}:v=0:a=1[a]`;
let outA = '[a]';
if (plan.audioFonte) { fc += ';[a]loudnorm=I=-14:TP=-1.5:LRA=11[an]'; outA = '[an]'; }
if (SFXEV.length) {
  let mix = outA, n = 1, lab = '';
  SFXEV.forEach((e, q) => {
    const S = SFXLIB[e.k]; const idx = ins.filter(x => x === '-i').length;
    ins.push('-i', path.join(SFXDIR, S.f));
    const ini = Math.max(0, e.t - S.pico), cut = e.dur ? `atrim=0:${e.dur.toFixed(3)},afade=t=out:st=${Math.max(0, e.dur - 0.08).toFixed(3)}:d=0.08,` : '';
    fc += `;[${idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,${cut}volume=${S.db}dB,adelay=${Math.round(ini * 1000)}:all=1[fx${q}]`;
    lab += `[fx${q}]`; n++;
  });
  fc += `;${outA}${lab}amix=inputs=${n}:normalize=0:duration=first,alimiter=limit=0.84:level=0[amx]`; outA = '[amx]';
}
if (plan.fadeout != null) { fc += `;${outA}afade=t=out:st=${shift(plan.fadeout)}:d=0.45[a2]`; outA = '[a2]'; }
// plan.lufs (02/12/2026, opcional): mede o volume do áudio já montado e corrige a diferença para o alvo. O loudnorm de
// uma passada erra até ~2 LU em cortes curtos (no mesmo lote saiu um reel em −14,3 e outro em −16,3). Sem "lufs" no
// plano nada muda.
if (plan.lufs != null) {
  const med = spawnSync(FF, ['-hide_banner', '-nostats', ...ins, ...grafo(`${fc};${outA}ebur128=framelog=quiet[med]`), '-map', '[med]', '-f', 'null', '-'], { encoding: 'utf8', maxBuffer: 1 << 28 });
  const achou = [...(med.stderr || '').matchAll(/I:\s*(-?[\d.]+) LUFS/g)].pop();
  if (achou) {
    const dif = Math.max(-6, Math.min(6, Number(plan.lufs) - Number(achou[1])));
    if (Math.abs(dif) >= 0.3) { fc += `;${outA}volume=${dif.toFixed(2)}dB,alimiter=limit=0.84:level=0:latency=1[avol]`; outA = '[avol]'; }
    console.log(`volume: medido ${achou[1]} LUFS, alvo ${plan.lufs}, ajuste ${Math.abs(dif) >= 0.3 ? dif.toFixed(2) : '0'} dB`);
  } else console.log('volume: não consegui medir; segue sem ajuste');
}
const nIn = ins.filter(x => x === '-i').length; ins.push('-i', silent);
run(FF, ['-v', 'error', '-y', ...ins, ...grafo(fc), '-map', `${nIn}:v`, '-map', outA,
  '-c:v', 'copy', '-bsf:v', 'h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1:video_full_range_flag=0', '-c:a', 'aac', '-b:a', '256k', '-ar', '48000', '-shortest', '-movflags', '+faststart', plan.out]);
limpar(silent); limpar(path.join(work, 'audio-filtro.txt'));
console.log('pronto:', plan.out, `(${((Date.now() - t0) / 1000).toFixed(0)}s)`);
