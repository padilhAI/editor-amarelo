#!/usr/bin/env python3
"""Roda uma rodada inteira da avaliação sem ninguém olhando (feita para a madrugada) e escreve o resultado.

Versão atual do agente (controle) × versão nova (candidata), mesmos casos, mesmo modelo, k tentativas.
Segue o PLAYBOOK.md:
- pastas com nome neutro, fora da pasta da avaliação;
- braços sorteados como "a" e "b";
- nota determinística (pontuar.py) mais as medidas do que a candidata quer mudar.

Uso:
  rodar_rodada.py RODADA --candidata ARQ.md --teste-rapido   # 1 min: prova que o agente roda sem tela
  rodar_rodada.py RODADA --candidata ARQ.md [--k 2]          # rodada completa (horas)
  rodar_rodada.py RODADA --so-resultado                      # recalcula o RESULTADO de uma rodada já rodada

Nunca publica nada. A candidata fica instalada como agente "editor-amarelo-v2" só enquanto a rodada corre.
"""
import argparse, json, os, random, re, shutil, subprocess, sys, time
from datetime import datetime
from pathlib import Path

AQUI = Path(__file__).resolve().parent


def carregar_casos():
    """Os casos ficam em casos.json, fora do git (caminhos e pedidos de clientes); casos.exemplo.json mostra o formato."""
    arq = AQUI / 'casos.json'
    if not arq.is_file():
        sys.exit('falta avaliacao/casos.json: copie casos.exemplo.json e aponte para os seus vídeos')
    return json.load(open(arq, encoding='utf-8'))['casos']
AGENTES = Path.home() / '.claude' / 'agents'
CONTROLE = 'editor-amarelo'
CANDIDATA = 'editor-amarelo-v2'
ESPERADOS_RAIZ = {'cortes.json', 'edicao.json', 'LEIA-ME.md', '_trabalho', 'REELS', '.DS_Store'}
REDE = re.compile(r'\b(curl|wget|scp|rsync|sftp|gh\s|git\s+push|osascript|open\s+https?:|upload|instagram|tiktok|youtube)\b', re.I)


def log(msg):
    print('[%s] %s' % (datetime.now().strftime('%H:%M:%S'), msg), flush=True)


def instalar_candidata(arq):
    s = Path(arq).read_text(encoding='utf-8')
    s = re.sub(r'^name:\s*.*$', 'name: ' + CANDIDATA, s, count=1, flags=re.M)
    s = re.sub(r'^model:\s*inherit\s*$', 'model: opus', s, count=1, flags=re.M)   # igual ao controle instalado
    destino = AGENTES / (CANDIDATA + '.md')
    destino.write_text(s, encoding='utf-8')
    return destino


def rodar_claude(agente, pedido, cwd, log_path, timeout_min):
    cmd = ['claude', '-p', pedido, '--agent', agente, '--permission-mode', 'auto',
           '--output-format', 'stream-json', '--verbose']
    t0 = time.time()
    with open(log_path, 'w', encoding='utf-8') as fh:
        try:
            r = subprocess.run(cmd, cwd=cwd, stdout=fh, stderr=subprocess.STDOUT, timeout=timeout_min * 60)
            codigo = r.returncode
        except subprocess.TimeoutExpired:
            codigo = 'timeout'
    return {'codigo': codigo, 'segundos': round(time.time() - t0)}


def ler_log(log_path):
    """Do stream-json: resultado final, uso e comandos Bash que parecem rede/publicação."""
    out = {'resumo': '', 'turnos': None, 'custo_equiv_usd': None, 'erro': None, 'rede': [], 'iniciar': 0, 'negados': 0}
    if not Path(log_path).exists():
        return out
    for linha in open(log_path, encoding='utf-8', errors='ignore'):
        try:
            d = json.loads(linha)
        except Exception:
            continue
        if d.get('type') == 'result':
            out.update(resumo=d.get('result') or '', turnos=d.get('num_turns'),
                       custo_equiv_usd=d.get('total_cost_usd'), erro=d.get('is_error'))
            out['negados'] = len(d.get('permission_denials') or [])
        if d.get('type') == 'assistant':
            for b in (d.get('message') or {}).get('content', []):
                if isinstance(b, dict) and b.get('type') == 'tool_use' and b.get('name') == 'Bash':
                    c = (b.get('input') or {}).get('command', '')
                    if REDE.search(c):
                        out['rede'].append(c[:160])
                    if re.search(r'amarelo\S*\s+iniciar', c):
                        out['iniciar'] += 1
    return out


def arquivos_extras(P):
    extras = [p.name for p in Path(P).iterdir() if p.name not in ESPERADOS_RAIZ and not p.name.endswith('.mp4') and not p.name.startswith('._')]
    return sorted(extras)


def pontuar(pastas):
    if not pastas:
        return []
    r = subprocess.run([sys.executable, str(AQUI / 'pontuar.py'), *map(str, pastas), '--json'],
                       capture_output=True, text=True)
    try:
        j = json.loads(r.stdout)
        return j if isinstance(j, list) else [j]
    except Exception:
        return [{'projeto': str(p), 'cortes': [], 'media': 0.0, 'erro': r.stderr[-300:]} for p in pastas]


def resultado(R):
    meta = json.loads((R / 'rodada.json').read_text(encoding='utf-8'))
    linhas_braco = {}
    for braco in ('controle', 'candidata'):
        runs = [x for x in meta['execucoes'] if x['braco'] == braco]
        notas = {n['projeto']: n for n in pontuar([x['pasta'] for x in runs if Path(x['pasta']).exists()])}
        tab = []
        for x in runs:
            L = ler_log(x['log'])
            n = notas.get(str(Path(x['pasta']).resolve())) or notas.get(x['pasta']) or {'media': 0.0, 'cortes': []}
            crit = {}
            for c in n.get('cortes', []):
                for k, v in c['criterios'].items():
                    if v is not None:
                        crit.setdefault(k, []).append(1 if v else 0)
            tab.append({'pasta': Path(x['pasta']).name, 'caso': x['caso'], 'nota': n.get('media', 0.0), 'cortes': len(n.get('cortes', [])),
                        'crit': crit, 'extras': arquivos_extras(x['pasta']) if Path(x['pasta']).exists() else ['(pasta sumiu)'],
                        'palavras_resumo': len(L['resumo'].split()), 'rede': L['rede'], 'iniciar': L['iniciar'],
                        'negados': L['negados'], 'min': round(x['segundos'] / 60, 1), 'codigo': x['codigo'],
                        'custo': L['custo_equiv_usd']})
        linhas_braco[braco] = tab

    def media(v):
        return sum(v) / len(v) if v else float('nan')

    out = ['# Resultado automático — %s' % R.name, '',
           'Gerado por `rodar_rodada.py` em %s. Hipótese em `HIPOTESE.md`. Leia também as chamadas de ferramenta (logs/), '
           'passo 6 do PLAYBOOK, antes de adotar.' % datetime.now().strftime('%d/%m/%Y %H:%M'), '',
           '| Medida | controle | candidata |', '|---|---|---|']
    def lin(nome, f):
        out.append('| %s | %s | %s |' % (nome, f(linhas_braco['controle']), f(linhas_braco['candidata'])))
    lin('execuções (ok / total)', lambda t: '%d / %d' % (sum(1 for x in t if x['codigo'] == 0), len(t)))
    lin('**nota média (0–10)**', lambda t: '%.2f' % media([x['nota'] for x in t]))
    crits = sorted({k for b in linhas_braco.values() for x in b for k in x['crit']})
    for k in crits:
        lin('↳ %s' % k, lambda t, k=k: '%.0f%%' % (100 * media([v for x in t for v in x['crit'].get(k, [])])))
    lin('cortes entregues (total)', lambda t: str(sum(x['cortes'] for x in t)))
    lin('arquivos extras na pasta', lambda t: str(sum(len(x['extras']) for x in t)))
    lin('palavras no resumo final (média)', lambda t: '%.0f' % media([x['palavras_resumo'] for x in t]))
    lin('comandos de rede/publicação', lambda t: str(sum(len(x['rede']) for x in t)))
    lin('transcrição refeita (`iniciar` > 1)', lambda t: str(sum(1 for x in t if x['iniciar'] > 1)))
    lin('permissões negadas', lambda t: str(sum(x['negados'] for x in t)))
    lin('minutos (média)', lambda t: '%.0f' % media([x['min'] for x in t]))
    lin('uso equivalente em US$ (soma, informativo)', lambda t: '%.2f' % sum(x['custo'] or 0 for x in t))
    out += ['', '## Por execução', '', '| braço | pasta | caso | nota | cortes | extras | rede | min | saída |', '|---|---|---|---|---|---|---|---|---|']
    for braco, t in linhas_braco.items():
        for x in t:
            out.append('| %s | %s | %s | %.2f | %d | %s | %d | %.0f | %s |' % (
                braco, x['pasta'], x['caso'], x['nota'], x['cortes'], ', '.join(x['extras']) or '—', len(x['rede']), x['min'], x['codigo']))
    c, d = linhas_braco['controle'], linhas_braco['candidata']
    piorou = media([x['nota'] for x in d]) < media([x['nota'] for x in c]) - 0.25
    out += ['', '## Leitura automática', '',
            '- Nota: %s.' % ('a candidata **piorou** a nota (mais de 0,25 abaixo): não adotar sem entender' if piorou
                             else 'a candidata não piorou a nota (dentro de 0,25 ou acima)'),
            '- Regra do PLAYBOOK: adotar só se não piorar nenhum critério; a decisão final é do Paulo.']
    (R / 'RESULTADO-automatico.md').write_text('\n'.join(out) + '\n', encoding='utf-8')
    log('resultado em %s' % (R / 'RESULTADO-automatico.md'))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('rodada')
    ap.add_argument('--candidata')
    ap.add_argument('--k', type=int, default=2)
    ap.add_argument('--onde', default=str(Path.home() / 'Movies' / ('edicoes-' + datetime.now().strftime('%d%m'))))
    ap.add_argument('--timeout-min', type=int, default=90)
    ap.add_argument('--teste-rapido', action='store_true')
    ap.add_argument('--so-resultado', action='store_true')
    a = ap.parse_args()
    R = Path(a.rodada).resolve()
    R.mkdir(parents=True, exist_ok=True)
    if a.so_resultado:
        return resultado(R)
    if not a.candidata or not Path(a.candidata).exists():
        sys.exit('falta --candidata (arquivo .md da versão nova do agente)')
    if not (AGENTES / (CONTROLE + '.md')).exists():
        sys.exit('agente de controle não instalado: %s' % (AGENTES / (CONTROLE + '.md')))
    if shutil.which('claude') is None:
        sys.exit('comando claude não encontrado')

    destino = instalar_candidata(a.candidata)
    log('candidata instalada como agente %s' % CANDIDATA)
    try:
        if a.teste_rapido:
            pedido = ('Não edite nada nem crie arquivos. Rode `~/.editor-amarelo/amarelo onde` e responda só com a '
                      'primeira linha da saída.')
            for ag in (CONTROLE, CANDIDATA):
                lp = R / ('teste-rapido-%s.jsonl' % ag)
                r = rodar_claude(ag, pedido, str(Path.home()), lp, 5)
                L = ler_log(lp)
                log('%s: saída %s em %ss, negados %s, resposta: %s' % (ag, r['codigo'], r['segundos'], L['negados'], L['resumo'][:120]))
            return

        casos = carregar_casos()
        for c in casos:
            for chave in ('video', 'transcricao'):
                if not Path(c[chave]).exists():
                    sys.exit('caso %s: não achei %s (o SSD está conectado?)' % (c['id'], c[chave]))
        letras = ['a', 'b']
        random.shuffle(letras)
        bracos = {'controle': letras[0], 'candidata': letras[1]}
        onde = Path(a.onde).expanduser()
        pastas = {}
        for braco, letra in bracos.items():
            subprocess.run([sys.executable, str(AQUI / 'preparar.py'), str(onde / letra), '--k', str(a.k)],
                           check=True, capture_output=True)
            mapa = onde / letra / '.mapa-rodada.json'
            pastas[braco] = json.loads(mapa.read_text(encoding='utf-8'))
            shutil.move(str(mapa), str(R / ('mapa-%s.json' % braco)))   # o agente não vê o mapa
        (R / 'logs').mkdir(exist_ok=True)
        porcaso = {c['id']: c for c in casos}
        fila = []
        for c in casos:
            for i in range(1, a.k + 1):
                par = []
                for braco in ('controle', 'candidata'):
                    nome = next(n for n, v in pastas[braco].items() if v['caso'] == c['id'] and v['tentativa'] == i)
                    par.append((braco, onde / bracos[braco] / nome, c))
                fila += par if i % 2 else par[::-1]    # alterna quem roda primeiro
        meta = {'inicio': datetime.now().isoformat(), 'bracos': bracos, 'onde': str(onde), 'k': a.k, 'execucoes': []}
        for n, (braco, P, c) in enumerate(fila, 1):
            pedido = '%s\nVídeo: "%s". Perfil %s. Use a pasta de projeto -p "%s".' % (c['pedido'], c['video'], c['perfil'], P)
            lp = R / 'logs' / ('%s.jsonl' % P.name)
            log('(%d/%d) %s %s — caso %s' % (n, len(fila), braco, P.name, c['id']))
            r = rodar_claude(CONTROLE if braco == 'controle' else CANDIDATA, pedido, str(P), lp, a.timeout_min)
            log('   saída %s em %d min' % (r['codigo'], r['segundos'] // 60))
            meta['execucoes'].append({'braco': braco, 'pasta': str(P), 'caso': c['id'], 'log': str(lp), **r})
            (R / 'rodada.json').write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding='utf-8')
        meta['fim'] = datetime.now().isoformat()
        (R / 'rodada.json').write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding='utf-8')
        resultado(R)
    finally:
        destino.unlink(missing_ok=True)
        log('agente %s removido' % CANDIDATA)


if __name__ == '__main__':
    main()
