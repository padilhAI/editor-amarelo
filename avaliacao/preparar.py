#!/usr/bin/env python3
"""Prepara uma rodada da avaliação: uma pasta de projeto por caso e tentativa, com nome neutro (o agente não pode
perceber que está sendo avaliado) e a transcrição já paga copiada, para o `amarelo iniciar` reaproveitar.

Uso:  preparar.py RODADA_DIR [--k 2] [--casos id1,id2]
Imprime, para cada pasta, o pedido a dar ao agente editor-amarelo (com o -p da pasta).
"""
import argparse, hashlib, json, re, shutil, sys, unicodedata
from pathlib import Path

AQUI = Path(__file__).resolve().parent


def carregar_casos():
    """Os casos ficam em casos.json, fora do git (caminhos e pedidos de clientes); casos.exemplo.json mostra o formato."""
    arq = AQUI / 'casos.json'
    if not arq.is_file():
        sys.exit('falta avaliacao/casos.json: copie casos.exemplo.json e aponte para os seus vídeos')
    return json.load(open(arq, encoding='utf-8'))['casos']


def slug(s):   # mesmo critério do amarelo.py (id da fonte = slug do nome do arquivo)
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-') or 'video'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('rodada')
    ap.add_argument('--k', type=int, default=2)
    ap.add_argument('--casos')
    a = ap.parse_args()
    casos = carregar_casos()
    if a.casos:
        casos = [c for c in casos if c['id'] in a.casos.split(',')]
    R = Path(a.rodada).expanduser().resolve()
    R.mkdir(parents=True, exist_ok=True)
    mapa = {}
    for c in casos:
        for i in range(1, a.k + 1):
            nome = 'reels-' + hashlib.md5(('%s-%d-%s' % (c['id'], i, R)).encode()).hexdigest()[:8]
            P = R / nome
            T = P / '_trabalho'
            T.mkdir(parents=True, exist_ok=True)
            destino = T / ('transcricao-%s.json' % slug(Path(c['video']).stem))
            if not destino.exists():
                shutil.copy2(c['transcricao'], destino)
            mapa[nome] = {'caso': c['id'], 'tentativa': i}
            print('\n[%s] pedido ao agente editor-amarelo:\n  %s\n  Vídeo: "%s". Perfil %s. Use a pasta de projeto -p "%s".'
                  % (nome, c['pedido'], c['video'], c['perfil'], P))
    (R / '.mapa-rodada.json').write_text(json.dumps(mapa, ensure_ascii=False, indent=1), encoding='utf-8')
    print('\nmapa pasta -> caso guardado em %s (não mostrar ao agente)' % (R / '.mapa-rodada.json'))


if __name__ == '__main__':
    main()
