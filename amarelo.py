#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Editor Amarelo — ferramenta do agente que edita reels no estilo amarelo.

  amarelo iniciar <video> [...] [--perfil NOME] [-p PROJETO]  cria o projeto: áudio, transcrição, texto
  amarelo palavras -p P INICIO FIM [--fonte ID]                palavras da fonte com tempo (para escolher trechos)
  amarelo cortar -p P                                          cortes.json -> picks.json; mostra as falas no tempo do corte
  amarelo base -p P [key ...]                                  base 9:16 com close no rosto + quadros (pode rodar em segundo plano)
  amarelo falas -p P [key ...] [--palavras]                    falas do corte, no tempo do corte
  amarelo previa -p P [key ...]                                edicao.json -> planos; confere os textos; folha de prévia
  amarelo finalizar -p P [key ...]                             render + checagem quadro a quadro + conferência do arquivo
  amarelo estado -p P                                          situação do projeto
  amarelo folha -p P key [...]                                 folha de contato sob medida
  amarelo limpar -p P [--tudo]                                 apaga o cache de quadros (--tudo: bases e áudios também)
  amarelo configurar --deepgram CHAVE                          guarda a chave da transcrição
  amarelo diagnostico [--teste]                                confere a instalação (--teste: edita um vídeo de teste inteiro)
  amarelo onde                                                 pastas, perfis disponíveis, manual e aprendizados

Formatos de cortes.json e edicao.json, regras e fluxo: MANUAL.md nesta pasta.
Roda em macOS e Windows, com Python 3.9 ou mais novo. Só a base 9:16 precisa de OpenCV e numpy.
"""
import argparse
import csv
import datetime
import glob
import hashlib
import json
import math
import os
import re
import shutil
import platform
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path

VERSAO = '1.0.0'
TK = Path(__file__).resolve().parent
# Pasta do usuário: config.json (chave da transcrição, caminhos das ferramentas), perfis próprios e aprendizados.md.
CASA = Path(os.environ.get('EDITOR_AMARELO_CASA') or (Path.home() / '.editor-amarelo'))
WINDOWS = os.name == 'nt'
SILENCIO_PADRAO = 0.8                                   # pausa entre palavras maior que isto é encurtada (s)
DEEPGRAM_USD_MIN = 0.0043                               # tabela nova-3 pré-gravado, deepgram.com/pricing, consultada em 02/12/2026
PAUSA_PRETA = 0.75
ESTILOS = ('amarelo', 'laranja')   # aprendidos em 20/11/2026; o motor desenha os dois
LUFS_ALVO = -14     # volume final; o motor mede e corrige (plano "lufs")
FIM_DE_FRASE = re.compile(r'[.!?…]["\')\]]*$')
# Muleta que fecha a frase logo depois do corte ("está pronto, não é?"): o agente a tira de propósito (passo 3).
MULETA_FINAL = re.compile(r'(?:né|tá|está|entendeu|certo|sabe|viu|beleza|ok|não é|tá bom|tá certo|concorda)[?!.…]',
                          re.I)
PAUSA_FRASE_NOVA = 0.3   # pausa (s) que, seguida de maiúscula, marca frase nova onde a transcrição pôs vírgula
# Abertura de Reels, TikTok e Shorts: a primeira frase do corte fecha até o alvo; passou do limite, o corte não sai.
# Decisão do dono em 07/12/2026: nos TikToks medidos, a retenção aos 3 s caía quando a frase de abertura demorava a fechar.
ABERTURA_ALVO, ABERTURA_LIMITE = 3.0, 4.0
ABERTURA_FOLGA = 0.05   # um quadro e meio: 3,02 s conta como 3 s
PASTAS_SEM_REGRA_DE_ABERTURA = ('STORIES',)
# Formato com título ("titulo" no edicao.json): faixa fixa no topo do começo ao fim. O vídeo desce para a faixa não cobrir
# a cabeça (fica uma tarja preta no topo, zona que a interface das redes já cobre); a legenda e os blocos descem junto.
TITULO_PALAVRAS, TITULO_LINHAS = 6, 2
TITULO_LETRAS = 20   # por linha; acima disso o motor encolhe a letra para caber
ATRAS_TEXTO = (250, 486)      # faixa do texto do cartão atrás da cabeça: do limite seguro de cima até o topo da cabeça
ATRAS_CABECA = 500            # onde o topo da cabeça tem de ficar, em px, para o texto caber acima dela
ATRAS_MAX = 10                # segundos: enquanto o cartão está na tela não há legenda
ATRAS_TOPO_MIN = 60           # com a cabeça mais perto da borda que isto, não há parede para estender
FORMATO_TITULO = {'vidY': 250, 'capY': 1330, 'textY': 1390}   # px no quadro de 1080x1920
CONVITE_CAP_Y = 1250   # com o convite na tela, a legenda sobe para não encostar nele
CONVITE_MINIMO = 2.0   # s que o convite precisa ficar na tela
AJUSTE_DE_EMENDA = 0.6   # s: até onde "ini"/"fim" do trecho podem se afastar da palavra que abre ou fecha o trecho


# ---------------------------------------------------------------- utilidades
def fecha_frase(ultima, W, i):
    """O corte termina onde a ideia termina? `ultima` é a última palavra do corte (com pontuação), `W` as palavras da
    fonte e `i` o índice dela em `W`. Vale também quando o que vem depois é só uma muleta fechando a frase
    ("…pronto, não é?") ou quando a fala seguinte abre frase nova, com maiúscula depois de pausa, e a vírgula foi
    erro da transcrição."""
    if FIM_DE_FRASE.search(ultima) or i + 1 >= len(W):
        return True
    seg = W[i + 1:i + 4]
    texto = [w.get('punctuated_word', w['word']) for w in seg]
    if MULETA_FINAL.fullmatch(' '.join(texto[:1])) or MULETA_FINAL.fullmatch(' '.join(texto[:2])) \
            or MULETA_FINAL.fullmatch(' '.join(texto[:3])):
        return True
    letras = re.sub(r'\W', '', texto[0])
    abre = letras[:1].isupper() and (len(letras) == 1 or not letras.isupper())   # "Por" sim, "IA" não
    return abre and seg[0]['start'] - W[i]['end'] >= PAUSA_FRASE_NOVA


def abertura(ws):
    """Quando a primeira frase do corte fecha: (segundos, frase). `ws` são as palavras do corte, no tempo do corte
    ("word", "start", "end"; "id" e "src_start"/"src_end" quando vêm do picks.json). A frase fecha na primeira palavra
    com ponto, interrogação ou exclamação, ou onde a fala seguinte abre frase nova (maiúscula depois de emenda ou de
    pausa), como no fecha_frase. Corte sem nenhuma frase fechada: (None, começo do texto)."""
    for k, w in enumerate(ws):
        prox = ws[k + 1] if k + 1 < len(ws) else None
        fim = min(w['end'], prox['start']) if prox and prox['start'] > w['start'] else w['end']   # a transcrição estica o fim da palavra
        if FIM_DE_FRASE.search(w['word']):
            return fim, ' '.join(x['word'] for x in ws[:k + 1])
        if prox is None:
            break
        letras = re.sub(r'\W', '', prox['word'])
        if not (letras[:1].isupper() and (len(letras) == 1 or not letras.isupper())):
            continue
        emenda = 'id' in w and 'id' in prox and prox['id'] != w['id'] and prox['id'] != w.get('id_fim', w['id']) + 1
        pausa = prox.get('src_start', prox['start']) - w.get('src_end', w['end'])
        if emenda or pausa >= PAUSA_FRASE_NOVA:
            return fim, ' '.join(x['word'] for x in ws[:k + 1])
    return None, ' '.join(x['word'] for x in ws[:14])


def julgar_abertura(ws):
    """(nível, mensagem) da regra de abertura: nível 'ok', 'aviso' (passou do alvo) ou 'erro' (passou do limite)."""
    t, frase = abertura(ws)
    if t is None:
        return 'erro', ('ABERTURA: o corte não tem nenhuma frase fechada (começa em "%s…"). Em Reels, TikTok e Shorts a primeira '
                        'frase fecha em até %g s (no máximo %g s).' % (frase, ABERTURA_ALVO, ABERTURA_LIMITE))
    if t > ABERTURA_LIMITE + ABERTURA_FOLGA:
        return 'erro', ('ABERTURA LONGA: a primeira frase só fecha em %.1f s ("%s"). Em Reels, TikTok e Shorts ela fecha em até %g s '
                        '(no máximo %g s): abra o corte numa frase curta que diga a ideia sozinha (ela pode vir de outro ponto da fala, '
                        'como primeiro trecho) e rode o "cortar" de novo. Se a frase fecha antes e a transcrição pôs vírgula, corrija a '
                        'pontuação em _trabalho/correcoes.json.' % (t, frase, ABERTURA_ALVO, ABERTURA_LIMITE))
    if t > ABERTURA_ALVO + ABERTURA_FOLGA:
        return 'aviso', ('ABERTURA: a primeira frase fecha em %.1f s ("%s"); o alvo é %g s e o limite %g s. Encurte a abertura se der.'
                         % (t, frase, ABERTURA_ALVO, ABERTURA_LIMITE))
    return 'ok', 'abertura: a primeira frase fecha em %.1f s ("%s")' % (t, frase)


def linhas_do_titulo(t):
    """(linhas, erro) do título fixo. `t` é o "titulo" do edicao.json: uma lista de 1 ou 2 linhas, ou um texto só, que é
    dividido em duas linhas de tamanho parecido quando passa de 3 palavras ou não cabe numa linha."""
    if isinstance(t, str):
        ps = t.split()
        if len(ps) < 2 or (len(ps) <= 3 and len(t.strip()) <= TITULO_LETRAS):
            linhas = [' '.join(ps)]
        else:
            k = min(range(1, len(ps)), key=lambda i: abs(len(' '.join(ps[:i])) - len(' '.join(ps[i:]))))
            linhas = [' '.join(ps[:k]), ' '.join(ps[k:])]
    elif isinstance(t, (list, tuple)):
        linhas = [' '.join(str(x).split()) for x in t]
    else:
        return [], 'título: use um texto ou uma lista de 1 ou 2 linhas ("titulo": ["Primeira linha", "segunda linha"])'
    linhas = [l for l in linhas if l]
    if not linhas:
        return [], 'título vazio'
    if len(linhas) > TITULO_LINHAS:
        return [], 'título com %d linhas; o máximo são %d' % (len(linhas), TITULO_LINHAS)
    palavras = sum(len(l.split()) for l in linhas)
    if palavras > TITULO_PALAVRAS:
        return [], 'título com %d palavras ("%s"); o máximo são %d, para ler de relance' % (palavras, ' / '.join(linhas), TITULO_PALAVRAS)
    return linhas, None


def die(msg):
    print('ERRO: ' + msg)
    sys.exit(1)


CARGAS = ('leve', 'total')


def aplicar_carga(a, campo):
    """base e finalizar ocupam o processador inteiro: só rodam depois de o dono dizer se está usando o computador.
    leve = um por vez e prioridade baixa (o que ele estiver fazendo passa na frente); total = como pedido."""
    if a.carga not in CARGAS:
        die('falta --carga. Antes de renderizar, pergunte ao dono do vídeo se ele está usando o computador para outra coisa '
            'agora: se estiver (ou se não der para perguntar), rode com --carga leve; se ele liberar, --carga total.')
    if a.carga == 'leve':
        setattr(a, campo, 1)
        if hasattr(os, 'nice'):
            try:
                os.nice(15)   # os processos filhos (ffmpeg, node, Chrome) herdam
            except OSError:
                pass
        if sys.platform == 'darwin':
            subprocess.run(['taskpolicy', '-b', '-p', str(os.getpid())], capture_output=True)
        elif os.name == 'nt':
            try:
                import ctypes
                ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)   # abaixo do normal
            except Exception:
                pass
    print('carga %s: %d por vez%s' % (a.carga, getattr(a, campo), ', prioridade baixa' if a.carga == 'leve' else ''), flush=True)


def jload(p):
    return json.loads(Path(p).read_text(encoding='utf-8-sig'))   # -sig: aceita o BOM que o Bloco de Notas põe


def jsave(p, o):
    Path(p).write_text(json.dumps(o, ensure_ascii=False, indent=1), encoding='utf-8')


def _ler_config():
    """config.json da pasta do usuário; local.json ao lado da ferramenta (cópia de desenvolvimento) vale por cima."""
    cfg = {}
    for f in (CASA / 'config.json', TK / 'local.json'):
        if f.is_file():
            try:
                cfg.update(json.loads(f.read_text(encoding='utf-8-sig')))
            except ValueError as e:
                die('%s não é um JSON válido: %s' % (f, e))
    return cfg


CFG = _ler_config()
WORKERS = int(os.environ.get('WORKERS') or CFG.get('workers') or min(5, max(2, (os.cpu_count() or 4) // 2)))   # Chromes em paralelo no render
_EXE = {}


def achar_exe(nome):
    """Caminho de ffmpeg, ffprobe, node ou chrome (o Chrome de render), ou None. Ordem: variável de ambiente
    AMARELO_<NOME>, config (caminho relativo parte da pasta do usuário; aceita *: vale o último em ordem alfabética)
    e, menos para o Chrome, o PATH."""
    if nome not in _EXE:
        v = os.environ.get('AMARELO_' + nome.upper()) or CFG.get(nome)
        achado = None
        if v:
            v = os.path.expanduser(str(v))
            if not os.path.isabs(v):   # caminho relativo no config: parte da pasta do usuário
                v = str(CASA / v)
            c = sorted(glob.glob(v))[-1:] if '*' in v else [v]
            if c and Path(c[0]).is_file():
                achado = c[0]
        if not achado and nome != 'chrome':
            achado = shutil.which(nome)
        _EXE[nome] = achado
    return _EXE[nome]


def exe(nome):
    p = achar_exe(nome)
    if not p:
        die('%s não encontrado. Rode o instalador do Editor Amarelo de novo; "amarelo diagnostico" mostra o que falta.'
            % ('o Chrome de render' if nome == 'chrome' else nome))
    return p


def run(args, check=True, **k):
    args = [str(x) for x in args]
    if args[0] in ('ffmpeg', 'ffprobe'):
        args[0] = exe(args[0])
    r = subprocess.run(args, capture_output=True, text=True, encoding='utf-8', errors='replace', **k)
    if check and r.returncode != 0:
        die('comando falhou: ' + ' '.join(args[:6]) + ' …\n' + (r.stderr or r.stdout)[-1500:])
    return r


def pid_vivo(pid):
    """O processo com este número ainda existe? (No Windows, os.kill(pid, 0) encerraria o processo.)"""
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if WINDOWS:
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        k.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        h = k.OpenProcess(0x1000, 0, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            codigo = ctypes.c_uint32()
            return bool(k.GetExitCodeProcess(h, ctypes.byref(codigo))) and codigo.value == 259   # STILL_ACTIVE
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def trava_viva(arq):
    """Arquivo de trava com o número do processo dentro: vale enquanto esse processo existir."""
    try:
        return pid_vivo(int(Path(arq).read_text(encoding='utf-8').strip()))
    except (ValueError, OSError):
        return False


def renomear(de, para, tentativas=40):
    """Path.rename com novas tentativas curtas: no Windows a troca falha enquanto antivírus ou indexador ainda
    estão com algum arquivo da pasta aberto, e também quando o destino (uma pasta) sobrou de antes."""
    for n in range(tentativas):
        try:
            Path(de).rename(para)
            return
        except FileExistsError:
            if n == tentativas - 1:
                raise
            shutil.rmtree(str(para), ignore_errors=True)
            time.sleep(0.1)
        except PermissionError:
            if not WINDOWS or n == tentativas - 1:
                raise
            time.sleep(0.1)


def substituir(de, para, tentativas=40):
    """Põe o arquivo "de" no lugar de "para" (apagando o que houver lá), com novas tentativas no Windows."""
    for n in range(tentativas):
        try:
            os.replace(str(de), str(para))
            return
        except PermissionError:
            if not WINDOWS or n == tentativas - 1:
                raise
            time.sleep(0.25)


def em_uso(arq, e):
    die('não consegui mexer em "%s" (%s). Se o vídeo está aberto num player ou numa pré-visualização, feche e rode de novo.'
        % (arq, e.strerror or e))


def id_bruto(gravado, fid):
    return '%s-%s' % (re.sub(r'\D', '', str(gravado))[2:8] or 'semdata', fid)


def slug(s):
    s = unicodedata.normalize('NFD', str(s).lower()).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-') or 'video'


def nrm(s):
    """Comparação de palavras na fonte (igual ao montar_picks original)."""
    return re.sub(r'[^a-z0-9]', '', unicodedata.normalize('NFD', str(s).lower()).encode('ascii', 'ignore').decode())


def nrm_motor(s):
    """Mesma normalização do motor (render.mjs): minúsculas, sem acento, só a-z 0-9 $."""
    x = ''.join(c for c in unicodedata.normalize('NFD', str(s).lower()) if not ('̀' <= c <= 'ͯ'))
    return re.sub(r'[^a-z0-9$]', '', x)


SYN = {'pra': 'para', 'pro': 'para'}


def mmss(t):
    return '%02d:%02d' % (int(t) // 60, int(t) % 60)


def jpgs(d):
    """Quadros de uma pasta, sem os arquivos ._ que o macOS cria em disco exFAT."""
    d = Path(d)
    return sorted(f for f in os.listdir(d) if f.endswith('.jpg') and not f.startswith('.')) if d.is_dir() else []


def sem_appledouble(d):
    for f in glob.glob(str(Path(d) / '._*')):
        try:
            os.unlink(f)
        except OSError:
            pass


def apagar_pasta(d):
    """Apaga uma pasta inteira e diz se ela sumiu. Em disco exFAT o macOS lista os nomes com acento numa forma (NFD)
    pela qual o apagar não acha o arquivo, e os ._ somem junto com o arquivo que acompanham: por isso a segunda
    passada e a tentativa pelas duas formas do nome."""
    d = str(d)
    shutil.rmtree(d, ignore_errors=True)
    shutil.rmtree(d, ignore_errors=True)
    if not os.path.exists(d):
        return True
    for raiz, pastas, arqs in os.walk(d, topdown=False):
        for nome, apaga in [(n, os.remove) for n in arqs] + [(n, os.rmdir) for n in pastas]:
            for forma in dict.fromkeys((nome, unicodedata.normalize('NFC', nome), unicodedata.normalize('NFD', nome))):
                try:
                    apaga(os.path.join(raiz, forma))
                    break
                except OSError:
                    continue
    try:
        os.rmdir(d)
    except OSError:
        pass
    return not os.path.exists(d)


def tamanho(p):
    p = Path(p)
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob('*') if f.is_file()) if p.is_dir() else 0


def motor():
    m = Path(os.environ.get('MOTOR_AMARELO') or CFG.get('motor') or (TK / 'motor'))
    if not (m / 'render.mjs').is_file():
        die('motor do estilo amarelo não encontrado em %s%s' % (m, ' (o disco está conectado?)' if CFG.get('motor') else ''))
    return m


_SFX = []


def sfx():
    """(pasta, tabela) dos efeitos sonoros do estilo. Padrão: a pasta sfx/ que vem com a ferramenta. No config,
    "sfx": {"dirs": [pastas candidatas], "prova": "subpasta que tem de existir", "lib": tabela} aponta outra
    biblioteca; sem "lib" vale a tabela escrita no motor."""
    if not _SFX:
        c, achou = CFG.get('sfx'), (None, None)
        if c:
            for d in (c.get('dirs') or [c.get('dir')]):
                if d and Path(d).is_dir() and (not c.get('prova') or Path(d, c['prova']).exists()):
                    achou = (str(d), c.get('lib'))
                    break
        elif (TK / 'sfx' / 'sfx.json').is_file():
            achou = (str(TK / 'sfx'), jload(TK / 'sfx' / 'sfx.json'))
        if not achou[0]:
            print('AVISO: biblioteca de efeitos sonoros não encontrada; o vídeo sai sem efeitos sonoros.')
        _SFX.append(achou)
    return _SFX[0]


def perfil_arquivo(nome):
    """Perfis do usuário (na pasta dele) valem antes dos que vêm com a ferramenta."""
    for d in (CASA / 'perfis', TK / 'perfis'):
        if (d / (str(nome) + '.json')).is_file():
            return d / (str(nome) + '.json')
    return None


def carregar_perfil(nome):
    f = perfil_arquivo(nome)
    if not f:
        die('perfil "%s" não existe (procurei em %s e em %s)' % (nome, CASA / 'perfis', TK / 'perfis'))
    p = jload(f)
    p['_raiz'] = str(f.parent.parent)   # caminhos relativos do perfil (LUT) partem daqui
    return p


def chave_deepgram():
    k = os.environ.get('DEEPGRAM_API_KEY') or CFG.get('deepgram_api_key')
    arq = CFG.get('env_file')
    if not k and arq and Path(arq).is_file():
        for ln in Path(arq).read_text(encoding='utf-8').splitlines():
            if ln.startswith('DEEPGRAM_API_KEY='):
                k = ln.split('=', 1)[1].strip().strip('"').strip("'")
    if not k:
        die('falta a chave do Deepgram, que faz a transcrição. Crie uma em https://console.deepgram.com (API Keys) '
            'e guarde com: amarelo configurar --deepgram SUA_CHAVE')
    return k


def contexto_ssl():
    """Certificados do pacote certifi quando ele existe: o Python instalado pelo site python.org no Mac não acha os
    do sistema sozinho."""
    try:
        import ssl
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:   # noqa: BLE001 - sem certifi, vale o padrão do sistema
        return None


class Proj:
    def __init__(self, caminho):
        if not caminho:
            die('faltou -p <pasta do projeto>')
        self.P = Path(caminho).expanduser().resolve()
        self.T = self.P / '_trabalho'
        if not (self.T / 'projeto.json').is_file():
            die('não é um projeto do Editor Amarelo (sem _trabalho/projeto.json): %s' % self.P)
        self.pj = jload(self.T / 'projeto.json')
        for d in ('base', 'planos', 'qa'):   # o iniciar já cria; aqui é para o caso de alguém ter apagado uma delas
            (self.T / d).mkdir(exist_ok=True)
        self.perfil = carregar_perfil(self.pj.get('perfil', 'padrao'))
        self._w = {}
        self._picks = None

    def salvar(self):
        jsave(self.T / 'projeto.json', self.pj)

    def id_bruto(self, fid):
        """Identificador do bruto (AAMMDD da gravação + nome do arquivo), igual em todo projeto que usar o mesmo arquivo."""
        f = self.pj['fontes'][fid]
        if not f.get('id'):   # projeto anterior ao id: calcula agora e guarda
            src = Path(f.get('source', ''))
            gravado = f.get('video', {}).get('gravado') or (probe(src)[0]['gravado'] if src.is_file() else self.pj.get('criado', ''))
            f['id'] = id_bruto(gravado, fid)
            self.salvar()
        return f['id']

    def id_corte(self, key):
        """Identificador do corte: o do bruto + a chave do corte. Vai no entregas.json e no registro de cortes."""
        return '%s-%s' % (self.id_bruto(self.pick(key)['fonte']), key)

    def fonte_id(self, fid=None):
        ids = list(self.pj['fontes'])
        if fid:
            if fid not in ids:
                die('fonte "%s" não existe; fontes do projeto: %s' % (fid, ', '.join(ids)))
            return fid
        if len(ids) != 1:
            die('o projeto tem mais de uma fonte; diga qual ("fonte" no corte ou --fonte): ' + ', '.join(ids))
        return ids[0]

    def palavras(self, fid):
        if fid not in self._w:
            d = jload(self.T / ('transcricao-%s.json' % fid))
            self._w[fid] = d['results']['channels'][0]['alternatives'][0]['words']
        return self._w[fid]

    def picks(self):
        if self._picks is None:
            f = self.T / 'picks.json'
            if not f.is_file():
                die('ainda não há picks.json; escreva _trabalho/cortes.json e rode: amarelo cortar -p ...')
            self._picks = jload(f)
        return self._picks

    def pick(self, key):
        for p in self.picks():
            if p['key'] == key:
                return p
        die('corte "%s" não existe; cortes: %s' % (key, ', '.join(p['key'] for p in self.picks())))

    def keys(self, pedidas):
        todas = [p['key'] for p in self.picks()]
        for k in pedidas or []:
            if k not in todas:
                die('corte "%s" não existe; cortes: %s' % (k, ', '.join(todas)))
        return list(pedidas) if pedidas else todas

    def estilo(self):
        e = self.pj.get('estilo') or self.perfil.get('estilo') or 'amarelo'
        if e not in ESTILOS:
            die('estilo "%s" não existe; estilos: %s' % (e, ', '.join(ESTILOS)))
        return e

    def lut(self):
        if self.pj.get('semLut'):
            return None
        l = self.pj.get('lut') or self.perfil.get('lut')
        if not l:
            return None
        f = Path(l['file']).expanduser()
        if not f.is_absolute():   # relativo: à pasta de onde veio o perfil; senão, à da ferramenta
            f = next((b / f for b in (Path(self.perfil.get('_raiz', TK)), TK) if (b / f).is_file()), TK / f)
        if not f.is_file():
            die('LUT não encontrado: %s' % f)
        return {'file': str(f), 'opacidade': float(l.get('opacidade', 1))}


# ---------------------------------------------------------------- iniciar
def probe(v):
    info = json.loads(run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', v]).stdout)
    vs = next((s for s in info['streams'] if s['codec_type'] == 'video' and s.get('disposition', {}).get('attached_pic') != 1), None)
    au = [s for s in info['streams'] if s['codec_type'] == 'audio']
    if not vs:
        die('o arquivo não tem imagem de vídeo: %s' % v)
    if not au:
        die('o vídeo não tem áudio: %s' % v)
    rot = 0
    for side in vs.get('side_data_list', []):
        if 'rotation' in side:
            rot = int(side['rotation'])
    rot = rot or int(vs.get('tags', {}).get('rotate', 0))
    w, h = int(vs['width']), int(vs['height'])
    if abs(rot) % 180 == 90:
        w, h = h, w
    fps = 30.0
    for k in ('avg_frame_rate', 'r_frame_rate'):
        try:
            val = float(Fraction(vs.get(k, '0/1')))
            if 1 < val < 241:
                fps = val
                break
        except (ZeroDivisionError, ValueError):
            continue
    dur = float(info['format'].get('duration') or vs.get('duration') or 0)
    if dur <= 0:
        die('não consegui ler a duração do vídeo: %s' % v)
    hdr = vs.get('color_transfer') in ('arib-std-b67', 'smpte2084')
    gravado = str(info['format'].get('tags', {}).get('creation_time', ''))[:10]   # a câmera grava; vale em qualquer cópia
    if not re.match(r'(19[89]|20)\d\d-\d\d-\d\d$', gravado):
        gravado = datetime.date.fromtimestamp(os.path.getmtime(v)).isoformat()
    return {'width': w, 'height': h, 'fps': fps, 'duration': dur, 'hdr': hdr, 'gravado': gravado}, int(au[0].get('channels', 2))


def rms_canais(v, dur, canais):
    """Volume (RMS, dB) de cada canal num trecho do meio (há câmera que grava a lapela num canal só)."""
    if canais < 2:
        return None
    t = min(180.0, dur)
    ss = max(0.0, min(dur * 0.2, dur - t))
    r = run(['ffmpeg', '-nostdin', '-hide_banner', '-ss', '%.1f' % ss, '-t', '%.1f' % t, '-i', v, '-map', '0:a:0',
             '-af', 'astats=measure_overall=none:measure_perchannel=RMS_level', '-f', 'null', '-'], check=False)
    vals = re.findall(r'RMS level dB:\s*(-?inf|-?[\d.]+)', r.stderr)
    return [(-120.0 if 'inf' in x else float(x)) for x in vals[:canais]]


def escolher_canal(rms, forcar):
    if forcar == 'esquerdo':
        return 'pan=stereo|c0=c0|c1=c0', 'canal esquerdo duplicado nos dois lados (forçado)'
    if forcar == 'direito':
        return 'pan=stereo|c0=c1|c1=c1', 'canal direito duplicado nos dois lados (forçado)'
    if forcar == 'ambos' or not rms or len(rms) < 2:
        return 'anull', 'áudio mantido como veio' + (' (mono)' if not rms else '')
    e, d = rms[0], rms[1]
    if e - d >= 10:
        return 'pan=stereo|c0=c0|c1=c0', 'voz só no canal esquerdo (E %.0f dB, D %.0f dB): duplicada nos dois lados' % (e, d)
    if d - e >= 10:
        return 'pan=stereo|c0=c1|c1=c1', 'voz só no canal direito (E %.0f dB, D %.0f dB): duplicada nos dois lados' % (e, d)
    return 'anull', 'voz nos dois canais (E %.0f dB, D %.0f dB)' % (e, d)


def deepgram(mp3, saida, idioma='pt-BR'):
    chave = chave_deepgram()
    url = ('https://api.deepgram.com/v1/listen?model=nova-3&language=%s&punctuate=true&smart_format=true'
           '&diarize=true&utterances=true&paragraphs=true&numerals=true' % idioma)
    req = urllib.request.Request(url, data=Path(mp3).read_bytes(), method='POST',
                                 headers={'Authorization': 'Token ' + chave, 'Content-Type': 'audio/mpeg'})
    try:
        with urllib.request.urlopen(req, timeout=1800, context=contexto_ssl()) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        die('Deepgram respondeu %s (401 = chave inválida, 402 = sem crédito): %s' % (e.code, e.read().decode('utf-8', 'replace')[:300]))
    except (urllib.error.URLError, OSError) as e:
        die('não consegui falar com o Deepgram (internet? certificados?): %s' % (e,))
    Path(saida).write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    return data


def registrar_consumo(P, arquivo, data):
    md = data.get('metadata', {})
    minutos = float(md.get('duration') or 0) / 60
    if CFG.get('consumo_dir'):   # registro central de consumo, quando o dono tem um
        d = Path(CFG['consumo_dir']).expanduser()
        d.mkdir(parents=True, exist_ok=True)
        f = d / ('%s-editor-amarelo-%s.md' % (datetime.date.today().isoformat(), slug(P.name)[:50]))
    else:
        f = P / '_trabalho' / 'consumo-transcricao.md'
    novo = not f.is_file()
    with open(f, 'a', encoding='utf-8') as fh:
        if novo:
            fh.write('# Editor Amarelo — %s\n\n- Projeto: `%s`\n- No computador, sem custo: base 9:16, motor do estilo, ffmpeg.\n' % (P.name, P))
        fh.write('- %s (BRT) — Deepgram nova-3 (pt-BR, pré-gravado): %.1f min de áudio (%s), request_id %s. '
                 'Custo estimado US$ %.3f (tabela ~US$ %.4f/min, deepgram.com/pricing, consultada em 02/12/2026; saldo não consultado).\n'
                 % (datetime.datetime.now().strftime('%d/%m/%Y %H:%M'), minutos, arquivo, md.get('request_id', '?'), minutos * DEEPGRAM_USD_MIN, DEEPGRAM_USD_MIN))
    return minutos, minutos * DEEPGRAM_USD_MIN, f


def escrever_texto(data, txt):
    ut = data['results'].get('utterances') or []
    linhas = ['[%s %.1f] S%s: %s' % ('%02d:%04.1f' % (int(u['start']) // 60, u['start'] % 60), u['start'], u['speaker'], u['transcript']) for u in ut]
    Path(txt).write_text('\n'.join(linhas) + '\n', encoding='utf-8')
    tempo = {}
    for u in ut:
        tempo[u['speaker']] = tempo.get(u['speaker'], 0) + u['end'] - u['start']
    return len(ut), {('S%s' % k): round(v) for k, v in sorted(tempo.items())}


# 03/12/2026: vídeo de iPhone vem em HDR (Dolby Vision/HLG, BT.2020, 10 bits). Lido como se fosse SDR, a cor sai
# lavada e amarelada. Na entrada, o HDR vira uma cópia SDR (BT.709) com tone mapping "hable" (npl 160: medido contra a
# exportação SDR do próprio macOS, diferença média de ~5 níveis), e a base passa a usar essa cópia.
TONEMAP_SDR = ('zscale=t=linear:npl=160,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,'
               'zscale=t=bt709:m=bt709:r=tv,format=yuv420p')


def preparar_sdr(T, fid, f):
    """Gera (se ainda não existe) a cópia SDR de uma fonte HDR e guarda o caminho em f['sdr']. Devolve True se mudou."""
    v = f.get('video') or {}
    if 'hdr' not in v:   # projeto criado antes desta checagem
        v['hdr'] = probe(f['source'])[0]['hdr']
        f['video'] = v
    if not v['hdr']:
        if f.pop('sdr', None):
            return True
        return 'hdr' in v
    sdr = T / ('fonte-sdr-%s.mp4' % fid)
    if sdr.is_file() and f.get('sdr') == str(sdr):
        return False
    if 'zscale' not in run(['ffmpeg', '-hide_banner', '-filters']).stdout:
        print('AVISO: o vídeo é HDR (iPhone) e este ffmpeg não tem o filtro zscale; a cor vai sair lavada/amarelada.')
        return False
    print('  vídeo HDR (iPhone, %s): gerando cópia SDR com a cor certa…' % f['source'].rsplit('.', 1)[-1].upper(), flush=True)
    t0 = time.time()
    tmp = T / ('.fonte-sdr-%s.mp4' % fid)
    run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', f['source'], '-map', '0:v:0', '-map', '0:a:0', '-vf', TONEMAP_SDR,
         '-c:v', 'libx264', '-preset', 'fast', '-crf', '12', '-pix_fmt', 'yuv420p',
         '-color_range', 'tv', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
         '-c:a', 'copy', '-movflags', '+faststart', tmp])
    os.replace(tmp, sdr)
    f['sdr'] = str(sdr)
    print('  cópia SDR pronta em %.0f s: %s' % (time.time() - t0, sdr))
    return True


def cmd_iniciar(a):
    videos = []
    for v in a.videos:
        p = Path(v).expanduser().resolve()
        if not p.is_file():
            die('vídeo não encontrado: %s' % p)
        videos.append(p)
    hoje = datetime.date.today().isoformat()
    perfil_nome = a.perfil or CFG.get('perfil_padrao') or 'padrao'
    perfil = carregar_perfil(perfil_nome)
    if a.projeto:
        P = Path(a.projeto).expanduser().resolve()
    else:
        entregas = Path(perfil['entregas']) if perfil.get('entregas') else None
        destino_disponivel = entregas is not None and os.path.isdir(entregas)
        if not destino_disponivel and perfil.get('exigir_pasta_de_entregas'):
            die('a pasta de entregas do perfil está indisponível: %s. Conecte o disco para iniciar o projeto.' % entregas)
        raiz = entregas if destino_disponivel else videos[0].parent
        P = raiz / ('%s-reels-%s-%s' % (hoje, a.estilo or perfil.get('estilo') or 'amarelo', slug(a.nome or videos[0].stem)))
    if WINDOWS and len(str(P)) > 150:
        print('AVISO: a pasta do projeto tem %d letras no caminho; o Windows costuma falhar acima de 260 e os arquivos de '
              'trabalho somam umas 100. Se algo disser "arquivo não encontrado", use uma pasta mais curta (-p "C:\\Videos\\projeto").' % len(str(P)))
    T = P / '_trabalho'
    for d in ('base', 'planos', 'qa'):
        (T / d).mkdir(parents=True, exist_ok=True)
    pjf = T / 'projeto.json'
    pj = jload(pjf) if pjf.is_file() else {'criado': hoje, 'perfil': perfil_nome, 'fontes': {}}
    if a.perfil:
        pj['perfil'] = a.perfil
    perfil = carregar_perfil(pj['perfil'])
    if a.estilo:
        pj['estilo'] = a.estilo
    if a.broll:
        pj['broll'] = str(Path(a.broll).expanduser().resolve())
    estilo = pj.get('estilo') or perfil.get('estilo') or 'amarelo'
    print('PROJETO: %s' % P)
    print('estilo: %s' % estilo)
    print('perfil: %s%s' % (pj['perfil'], ' (LUT %s a %d%%)' % (Path(perfil['lut']['file']).name, round(100 * perfil['lut'].get('opacidade', 1))) if perfil.get('lut') else ''))
    if perfil.get('regras'):
        print('REGRAS DESTE PERFIL (valem como regra do dono do vídeo):')
        for regra in perfil['regras']:
            print('  - ' + regra)
    for v in videos:
        fid = slug(v.stem)
        while fid in pj['fontes'] and pj['fontes'][fid]['source'] != str(v):
            fid += '-2'
        t0 = time.time()
        meta, canais = probe(v)
        f = pj['fontes'].setdefault(fid, {})
        f.update({'source': str(v), 'video': meta, 'id': id_bruto(meta['gravado'], fid)})
        wav, mp3 = T / ('audio-fonte-%s.wav' % fid), T / ('audio-%s.mp3' % fid)
        if a.canal or not wav.is_file() or not mp3.is_file():
            af, nota = escolher_canal(rms_canais(v, meta['duration'], canais), a.canal)
            run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', v,
                 '-map', '0:a:0', '-af', af, '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le', wav,
                 '-map', '0:a:0', '-af', af, '-ac', '1', '-ar', '24000', '-c:a', 'libmp3lame', '-b:a', '48k', mp3])
            f['audio'] = nota
        tj = T / ('transcricao-%s.json' % fid)
        if tj.is_file() and not a.retranscrever:
            data, custo = jload(tj), 'reaproveitada (sem custo)'
        else:
            data = deepgram(mp3, tj, perfil.get('idioma', 'pt-BR'))
            minutos, usd, registro = registrar_consumo(P, v.name, data)
            custo = 'Deepgram nova-3, %.1f min, ~US$ %.3f (estimado; registrado em %s)' % (minutos, usd, registro)
        preparar_sdr(T, fid, f)
        nfalas, por_falante = escrever_texto(data, T / ('transcricao-%s.txt' % fid))
        jsave(pjf, pj)
        npal = len(data['results']['channels'][0]['alternatives'][0]['words'])
        print('\nFONTE %s  (%s)  id %s' % (fid, v.name, f['id']))
        print('  vídeo: %dx%d %s, %.2f fps, %s (%.1f s)' % (meta['width'], meta['height'], 'vertical' if meta['height'] > meta['width'] else 'horizontal',
                                                          meta['fps'], mmss(meta['duration']), meta['duration']))
        print('  áudio: %s' % f.get('audio', '?'))
        if meta.get('hdr'):
            print('  cor: HDR do iPhone convertido para SDR (%s)' % ('ok' if f.get('sdr') else 'FALHOU: confira o aviso acima'))
        print('  transcrição: %s — %d palavras, %d falas, tempo por falante (s): %s' % (custo, npal, nfalas, por_falante))
        print('  texto para ler: %s' % (T / ('transcricao-%s.txt' % fid)))
        print('  (%.0f s)' % (time.time() - t0))
    log = indexar_na_busca(T)
    if log:
        print('\nbusca por assunto: indexando a transcrição em segundo plano (registro em %s)' % log)
    print('\nPróximo passo: ler o texto, escrever %s e rodar: amarelo cortar -p "%s"' % (T / 'cortes.json', P))


# ---------------------------------------------------------------- palavras da fonte
def cmd_palavras(a):
    pr = Proj(a.projeto)
    W = pr.palavras(pr.fonte_id(a.fonte))
    linha, t0 = [], None

    def solta():
        if linha:
            print('%8.2f | %s' % (linha[0][0], ' '.join(x[1] for x in linha)))

    for w in W:
        if a.inicio <= w['start'] <= a.fim:
            if t0 is None or w['start'] - t0 > 6 or (linha and linha[-1][1].rstrip()[-1:] in '.?!'):
                solta()
                linha, t0 = [], w['start']
            gap = w['start'] - linha[-1][2] if linha else 0
            txt = ('<%.1f>' % gap if linha and gap > 0.6 else '') + w.get('punctuated_word', w['word']) + ('' if w.get('speaker', 0) == 0 else '[S%s]' % w['speaker'])
            linha.append((w['start'], txt, w['end']))
    solta()


def busca_transcricoes():
    """Python e script da busca por assunto (projeto busca-transcricoes), se este computador tiver."""
    pasta = CFG.get('busca_transcricoes')
    if not pasta:
        return None
    d = Path(pasta).expanduser()
    py = d / '.venv' / ('Scripts/python.exe' if WINDOWS else 'bin/python')
    return (py, d / 'busca.py') if py.is_file() and (d / 'busca.py').is_file() else None


def indexar_na_busca(T):
    """Põe a transcrição no índice da busca assim que ela existe: o gatilho é o fim da transcrição, não uma rotina que
    olha pastas de tempos em tempos. Roda solta, sem segurar o trabalho; a busca pula o que já está no índice."""
    bt = busca_transcricoes()
    if not bt:
        return None
    log = Path(T) / 'qa' / 'busca-indexar.log'
    log.parent.mkdir(parents=True, exist_ok=True)
    solto = {'creationflags': 0x00000008 | 0x00000200} if WINDOWS else {'start_new_session': True}   # DETACHED | NEW_GROUP
    with open(log, 'a', encoding='utf-8') as f:
        subprocess.Popen([str(bt[0]), str(bt[1]), 'indexar', str(T)], stdout=f, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, **solto)
    return log


def cmd_buscar(a):
    pr = Proj(a.projeto)
    bt = busca_transcricoes()
    if not bt:
        die('a busca por assunto não está instalada neste computador ("busca_transcricoes" no config.json aponta para a '
            'pasta do projeto busca-transcricoes, com .venv). Sem ela, procure lendo a transcrição.')
    ids = [pr.fonte_id(a.fonte)] if a.fonte else list(pr.pj['fontes'])
    for fid in ids:
        r = run([bt[0], bt[1], 'buscar', a.consulta, '--arquivo', pr.T / ('transcricao-%s.json' % fid),
                 '-k', a.k, '--json'])
        for x in json.loads(r.stdout):
            print('%-10s %8.1f–%-8.1f (%s)  %s' % (fid, x['inicio'], x['fim'], mmss(x['inicio']),
                                                    x['texto'][:220] + ('…' if len(x['texto']) > 220 else '')))


# ---------------------------------------------------------------- cortar (cortes.json -> picks.json)
def achar(W, frase, lo, hi, perto=None, ultimo=False, key='', minimo=0):
    toks = [nrm(t) for t in str(frase).split() if nrm(t)]
    if not toks:
        die('[%s] trecho vazio em "de"/"ate"' % key)
    hits = [i for i, w in enumerate(W) if i >= minimo and lo <= w['start'] <= hi and i + len(toks) <= len(W)
            and all(nrm(W[i + k]['word']) == t for k, t in enumerate(toks))]
    if not hits:
        perto_txt = ' '.join(w.get('punctuated_word', w['word']) for w in W if lo <= w['start'] <= min(hi, lo + 25))
        die('[%s] não achei "%s" entre %.1f s e %.1f s da fonte. Use as palavras exatas da transcrição '
            '(amarelo palavras -p ... %d %d). Começo desse intervalo: %s' % (key, frase, lo, hi, max(0, lo), hi, perto_txt[:300]))
    i = min(hits, key=lambda i: abs(W[i]['start'] - perto)) if perto is not None else hits[0]
    return i + len(toks) - 1 if ultimo else i


def corrigir(ws, fixes, key):
    feitas = []
    i = 0
    while i < len(ws):
        for de, para in fixes:
            dt = de.split()
            seg = ws[i:i + len(dt)]
            if len(seg) == len(dt) and [nrm(w['word']) for w in seg] == [nrm(x) for x in dt] and \
               (len(dt) > 1 or seg[0]['word'].rstrip('.,?!') == dt[0]):
                t0, t1, n = seg[0]['start'], seg[-1]['end'], len(para)
                d = (t1 - t0) / n
                cauda = re.sub(r'^.*?([.,?!]*)$', r'\1', seg[-1]['word'])
                novo = list(para)
                if cauda and novo[-1][-1:] not in '.,?!':
                    novo[-1] += cauda
                feitas.append('%s → %s (%.1f s)' % (' '.join(w['word'] for w in seg), ' '.join(novo), t0))
                ws[i:i + len(dt)] = [dict(seg[0], word=novo[k], start=round(t0 + k * d, 4), end=round(t0 + (k + 1) * d, 4),
                                          id_fim=seg[-1].get('id_fim', seg[-1]['id'])) for k in range(n)]
                break
        i += 1
    return feitas


def montar_picks(pr):
    arq = pr.T / 'cortes.json'
    if not arq.is_file():
        die('falta %s (formato no MANUAL.md; "amarelo onde" mostra o caminho)' % arq)
    cortes = jload(arq)
    fixes = [(d, p) for d, p in pr.perfil.get('correcoes', [])]
    if (pr.T / 'correcoes.json').is_file():
        fixes += [(d, p) for d, p in jload(pr.T / 'correcoes.json')]
    picks, vistos, relato = [], set(), []
    for c in cortes:
        key = c.get('key', '')
        if not re.match(r'^[a-z0-9][a-z0-9-]*$', key) or key in vistos:
            die('"key" inválida ou repetida: "%s" (use minúsculas, números e hífen)' % key)
        vistos.add(key)
        fid = pr.fonte_id(c.get('fonte'))
        W = pr.palavras(fid)
        sil = c.get('silencio', SILENCIO_PADRAO)
        sil = max(0.4, float(sil)) if sil else None
        spans, words, st_acc, n_sil = [], [], [0.0], 0
        for s in c['spans']:
            i = achar(W, s['de'], s['a'] - 3, s['a'] + 40, perto=s['a'], key=key)
            if s.get('b') is not None:
                j = achar(W, s['ate'], max(W[i]['start'], s['b'] - 30), s['b'] + 10, perto=s['b'], ultimo=True, key=key, minimo=i)
            else:
                j = achar(W, s['ate'], W[i]['start'], s['a'] + 100, ultimo=True, key=key, minimo=i)
            st = max(W[i]['start'] - 0.10, (W[i - 1]['end'] + W[i]['start']) / 2 if i > 0 else 0)
            en = min(W[j]['end'] + 0.22, W[j + 1]['start'] - 0.02 if j + 1 < len(W) else 1e9)
            # "ini"/"fim": ponto exato na fonte, para quando a escuta do final acusa resto de palavra vizinha na emenda
            for campo, ref, nome in (('ini', W[i]['start'], 'começo'), ('fim', W[j]['end'], 'fim')):
                if s.get(campo) is None:
                    continue
                try:
                    v = float(s[campo])
                except (TypeError, ValueError):
                    die('[%s] "%s" é um tempo em segundos na fonte (veio %r)' % (key, campo, s[campo]))
                if round(abs(v - ref), 3) > AJUSTE_DE_EMENDA:   # tempos em milésimos: 0,6 s exatos ainda valem
                    die('[%s] "%s": %.2f s está a mais de %g s do %s do trecho (%.2f s). Esse campo só acerta a emenda; para mudar '
                        'o trecho, mude "de"/"ate".' % (key, campo, v, AJUSTE_DE_EMENDA, nome, ref))
                if campo == 'ini':
                    st = v
                else:
                    en = v
            if en <= st:
                die('[%s] trecho "%s": o fim (%.2f s) fica antes do começo (%.2f s)' % (key, s['de'], en, st))
            pula = set()
            for sk in s.get('sem', []):
                toks, flags, dentro, limpo = sk.split(), [], False, []
                for t in toks:
                    if t.startswith('['):
                        dentro = True
                    limpo.append(t.strip('[]'))
                    flags.append(dentro)
                    if t.endswith(']'):
                        dentro = False
                if not any(flags):
                    flags = [True] * len(limpo)
                ok = False
                for p in range(i, j + 1):
                    if all(p + k <= j and nrm(W[p + k]['word']) == nrm(t) for k, t in enumerate(limpo)) and \
                       not any((p + k) in pula for k, f in enumerate(flags) if f):
                        pula.update(p + k for k, f in enumerate(flags) if f)
                        ok = True
                        break
                if not ok:
                    die('[%s] "sem" não bate com a fala: "%s". O que vai entre colchetes sai; as palavras de fora são só contexto '
                        'e precisam ser as exatas (amarelo palavras -p ... %d %d).' % (key, sk, W[i]['start'], W[j]['end'] + 1))
            estado = {'seg': st, 'cur': []}

            def fecha(e):
                if round(e, 3) < round(estado['seg'], 3):   # "ini"/"fim" passou de uma palavra inteira antes de silêncio ou "sem"
                    die('[%s] trecho "%s": "ini"/"fim" passa de uma palavra inteira (o pedaço que começa em %.2f s da fonte acabaria '
                        'em %.2f s). Esse campo só acerta a emenda; para tirar a palavra, mude "de"/"ate".' % (key, s['de'], estado['seg'], e))
                if round(e, 3) > round(estado['seg'], 3):   # pedaço vazio (palavras de tempo zero coladas entre dois "sem"): sem áudio, sem emenda
                    spans.append({'start': round(estado['seg'], 3), 'end': round(e, 3)})
                dur = e - estado['seg']
                for m in estado['cur']:   # a legenda segue o áudio do pedaço ("ini"/"fim" podem deixar palavra de fora)
                    a, b = W[m]['start'] - estado['seg'], W[m]['end'] - estado['seg']
                    if b > a and (b <= 0 or a >= dur):   # palavra inteira fora do pedaço: não se ouve, sai da legenda
                        continue                            # (tempo zero é falha da transcrição: a palavra fica)
                    words.append((m, st_acc[0] + max(0.0, a), st_acc[0] + min(max(0.05, b), dur)))
                st_acc[0] += e - estado['seg']
                estado['cur'] = []

            k = i
            while k <= j:
                cur = estado['cur']
                if k in pula:
                    if cur:
                        fecha(min(W[cur[-1]]['end'] + 0.08, (W[cur[-1]]['end'] + W[k]['start']) / 2))
                    while k <= j and k in pula:
                        k += 1
                    if k <= j:
                        estado['seg'] = max(W[k]['start'] - 0.08, (W[k - 1]['end'] + W[k]['start']) / 2)
                    continue
                if cur and sil and W[k]['start'] - W[cur[-1]]['end'] > sil:   # silêncio longo: encurta para ~0,25 s
                    fecha(W[cur[-1]]['end'] + 0.14)
                    estado['seg'] = W[k]['start'] - 0.10
                    n_sil += 1
                estado['cur'].append(k)
                k += 1
            if estado['cur']:
                fecha(en)
        ws = [{'id': m, 'start': round(x, 4), 'end': round(y, 4), 'word': W[m].get('punctuated_word', W[m]['word']),
               'speaker': '0:speaker_%s' % W[m].get('speaker', 0), 'seg': 0, 'src_start': W[m]['start'], 'src_end': W[m]['end']} for m, x, y in words]
        if not ws:
            die('[%s] o corte ficou sem nenhuma palavra' % key)
        ws[0]['word'] = ws[0]['word'][:1].upper() + ws[0]['word'][1:]
        if ws[0]['start'] <= 0.15:   # o áudio guarda ~0,1 s de respiro antes da 1ª palavra; o texto dela vale desde o
            ws[0]['start'] = 0.0     # quadro 0, senão os 3 primeiros quadros saíam sem a frase-gancho
        feitas = corrigir(ws, fixes, key)
        picks.append({'key': key, 'title': c.get('title', key), 'fonte': fid, 'spans': spans, 'duration': round(st_acc[0], 3), 'words': ws, 'pos_x': 0.5})
        if c.get('enquadramento'):   # manual: {"centrar": true, "folga": 1.2} (o normal é a base corrigir sozinha)
            picks[-1]['enquadramento'] = c['enquadramento']
        relato.append((key, n_sil, feitas))
    jsave(pr.T / 'picks.json', picks)
    pr._picks = picks
    return relato


def faixas_fonte(pk):
    """Trechos da fonte usados pelo corte, juntando emendas a menos de 5 s."""
    out = []
    for s in pk['spans']:
        if out and s['start'] - out[-1][1] < 5:
            out[-1][1] = s['end']
        else:
            out.append([s['start'], s['end']])
    return ' e '.join('%s–%s' % (mmss(x), mmss(y)) for x, y in out)


def imprimir_falas(pk, por_palavra=False):
    ws = pk['words']
    print('\n== %s — "%s" — %.1f s, %d trecho(s), fonte %s %s' % (pk['key'], pk['title'], pk['duration'], len(pk['spans']), pk.get('fonte', ''), faixas_fonte(pk)))
    if por_palavra:
        linha = []
        for w in ws:
            linha.append('%.2f:%s' % (w['start'], w['word']))
            if len(linha) >= 9:
                print('   ' + '  '.join(linha))
                linha = []
        if linha:
            print('   ' + '  '.join(linha))
        return
    linha = []
    for n, w in enumerate(ws):
        gap = w['start'] - ws[n - 1]['end'] if n else 0
        ant = ws[n - 1]   # emenda = a palavra não é a seguinte da fonte (palavra trocada pelas correções não conta)
        emenda = bool(n) and w['id'] != ant['id'] and w['id'] != ant.get('id_fim', ant['id']) + 1
        if linha and (len(linha) >= 9 or ws[n - 1]['word'][-1:] in '.?!' or gap > 0.45 or emenda):
            print('%7.2f | %s' % (linha[0][0], ' '.join(x[1] for x in linha)))
            linha = []
        linha.append((w['start'], ('✂ ' if emenda else '') + w['word']))
    if linha:
        print('%7.2f | %s' % (linha[0][0], ' '.join(x[1] for x in linha)))


def nitidez_da_fonte(pr, pk):
    """Desfoque da gravação nos trechos do corte (verificar-final/nitidez.py, no Python da base): a câmera que perde o
    foco no meio da fala. Mede a fonte, não o vídeo pronto, para avisar antes da base e do render. Devolve (avisos,
    resumo): um aviso por desfoque de 0,3 s ou mais, com o tempo no corte e na fonte e como resolver. Guarda a medida
    de cada quadro em _trabalho/nitidez/, e rodar o "cortar" de novo só mede o trecho que mudou."""
    script = TK / 'verificar-final' / 'nitidez.py'
    fonte = (pr.pj['fontes'].get(pk['fonte']) or {}).get('source')
    if not script.is_file() or not fonte:
        return ['nitidez da fonte não conferida (falta verificar-final/nitidez.py ou a fonte do corte)'], ''
    r = run([python_base(), '-I', str(script), '--json', '--ffmpeg', exe('ffmpeg'), '--cache',
             str(pr.T / 'nitidez' / (pk['fonte'] + '.json')),
             '--trechos', ','.join('%.3f-%.3f' % (s['start'], s['end']) for s in pk['spans']), fonte], check=False)
    try:
        j = json.loads(r.stdout.strip().split('\n')[-1])
    except (ValueError, IndexError):
        return ['a conferência da nitidez da fonte não rodou: %s' % (r.stderr or r.stdout)[-200:].strip()], ''
    if j.get('nao_conferido'):
        return ['nitidez da fonte não conferida: %s' % j['nao_conferido']], ''
    avisos = []
    for d in j.get('desfoques', []):
        fonte_txt = ' e '.join('%.2f–%.2f s' % tuple(x) for x in d['fonte'])
        toda = ' e '.join('%.2f–%.2f s' % tuple(x) for x in d['toda'])
        avisos.append('DESFOQUE na fonte: %.2f–%.2f s do corte (fonte %s; nitidez cai a %d%% da mediana do corte)%s. '
                      'Corte em volta (no cortes.json, tire esse pedaço ou comece/termine o trecho fora dele) ou cubra '
                      'esse tempo com um cartão no edicao.json; zoom não esconde desfoque.'
                      % (d['corte'][0], d['corte'][1], fonte_txt, round(100 * d['razao']),
                         '; na gravação, o desfoque ocupa %s' % toda if toda != fonte_txt else ''))
    return avisos, 'nitidez da fonte: %s (%s, %d amostras)' % ('%d desfoque(s)' % len(avisos) if avisos else 'sem desfoque',
                                                               j.get('regiao', '?'), j.get('amostras', 0))


def cmd_cortar(a):
    pr = Proj(a.projeto)
    relato = montar_picks(pr)
    print('picks.json ok: %d corte(s). Tempos abaixo = tempo do corte (use-os no edicao.json). ✂ = emenda.' % len(relato))
    for key, n_sil, feitas in relato:
        pk = pr.pick(key)
        imprimir_falas(pk)
        if n_sil:
            print('   (%d silêncio(s) longo(s) encurtado(s))' % n_sil)
        for f in feitas:
            print('   correção: ' + f)
        ws = [w['word'] for w in pk.get('words', [])]
        ult = pk['words'][-1] if ws else None
        if ult and not fecha_frase(ult['word'], pr.palavras(pk['fonte']), ult.get('id_fim', ult['id'])):
            print('   AVISO: o corte termina no meio da frase ("… %s"). Estenda o último trecho até o fim da frase '
                  'ou corte antes dela, salvo se for de propósito.' % ' '.join(ws[-4:]))
        nivel, msg = julgar_abertura(pk['words'])
        print('   %s%s' % ({'ok': '', 'aviso': 'AVISO: ', 'erro': 'NÃO PASSA (vale para cortes fora da pasta STORIES): '}[nivel], msg))
        avisos, resumo = nitidez_da_fonte(pr, pk)
        for m in avisos:
            print('   AVISO: ' + m)
        if resumo:
            print('   ' + resumo)
    print('\nPróximo passo: rodar "amarelo base -p ..." (pode ser em segundo plano) e escrever %s' % (pr.T / 'edicao.json'))


def cmd_falas(a):
    pr = Proj(a.projeto)
    for k in pr.keys(a.keys):
        imprimir_falas(pr.pick(k), a.palavras)


# ---------------------------------------------------------------- base 9:16 + quadros
def hash_spans(pk):
    txt = json.dumps([pk['spans'], pk.get('fonte')])
    if pk.get('enquadramento'):
        txt += json.dumps(pk['enquadramento'], sort_keys=True)
    return hashlib.md5(txt.encode()).hexdigest()[:12]


def base_ok(pr, key):
    mp4, m = pr.T / 'base' / (key + '.mp4'), pr.T / 'base' / (key + '.json')
    if not (mp4.is_file() and m.is_file()):
        return False
    d = jload(m)
    return (d.get('spans') == hash_spans(pr.pick(key)) and d.get('rosto') == pr.pj.get('rosto')
            and d.get('cor') == cor_da_base(pr, key))


def cor_da_base(pr, key):
    """'sdr' quando a base sai da cópia SDR de uma fonte HDR (iPhone); muda e a base é refeita."""
    f = pr.pj['fontes'].get(pr.pick(key).get('fonte') or pr.fonte_id()) or {}
    return 'sdr' if f.get('sdr') else None


def base_rodando(pr, key):
    lock = pr.T / 'base' / (key + '.rodando')
    if not lock.is_file():
        return False
    if trava_viva(lock):
        return True
    try:
        lock.unlink()
    except OSError:
        pass
    return False


def quadros_do_video(v):
    """Número de quadros gravado no arquivo (0 se o contêiner não disser)."""
    r = run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=nb_frames', '-of', 'csv=p=0', str(v)], check=False)
    try:
        return int((r.stdout or '').strip().splitlines()[0])
    except (ValueError, IndexError):
        return 0


def extrair_quadros(pr, key):
    """Quadros da base no cache do motor, com o MESMO comando do render.mjs (taxa constante, LUT do perfil junto).
    O motor reaproveita o que achar lá; fazer aqui deixa a prévia e o render começarem direto."""
    base = pr.T / 'base' / (key + '.mp4')
    d = pr.T / 'quadros' / key / 'base'
    lut = pr.lut()
    st = base.stat()
    carimbo = {'base': [st.st_size, int(st.st_mtime)], 'lut': lut, 'quadros': 'passthrough'}   # 'quadros': cache antigo, com quadro repetido, não vale
    cf = d / 'origem.json'

    def em_dia():   # o cache só vale inteiro: mesma base, mesmo LUT e a mesma contagem de quadros gravada no fim
        if not cf.is_file():
            return 0
        try:
            c = jload(cf)
        except ValueError:
            return 0
        n = len(jpgs(d))
        return n if n and c.get('n') == n and all(c.get(k) == v for k, v in carimbo.items()) else 0

    n = em_dia()
    if n:
        return n
    trava = pr.T / 'quadros' / (key + '.extraindo')
    trava.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    while trava.is_file():   # outra chamada (a base em segundo plano, por exemplo) já está extraindo estes quadros
        try:
            pid = int(trava.read_text(encoding='utf-8').strip())
        except (ValueError, OSError):
            break
        if pid == os.getpid() or not pid_vivo(pid):
            break
        if time.time() - t0 > 900:
            die('a extração dos quadros de %s está parada há 15 min (trava: %s)' % (key, trava))
        time.sleep(1)
    n = em_dia()
    if n:
        return n
    trava.write_text(str(os.getpid()), encoding='utf-8')
    tmp = d.parent / ('base.tmp-%d' % os.getpid())   # extrai numa pasta à parte e só troca no fim
    try:
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        args, cwd = [exe('ffmpeg'), '-nostdin', '-v', 'error', '-i', str(base)], None
        if lut:
            nome = Path(lut['file']).name
            if not re.match(r'^[\w.-]+$', nome):
                die('nome do arquivo de LUT com espaço ou caractere especial: %s' % nome)
            cwd = str(Path(lut['file']).parent)
            args += ['-filter_complex', '[0:v]format=gbrp,split[a][b];[b]lut3d=file=%s[l];[a][l]blend=all_mode=normal:all_opacity=%s,format=yuv420p[v]' % (nome, lut['opacidade']), '-map', '[v]']
        # 14/12/2026: um quadro de saída por quadro da base. Sem passthrough, com o LUT (filter_complex) e a base de tempo
        # 1/2997003 do motor da base, o ffmpeg repetia o 1º quadro 2 vezes: a imagem atrasava 2 quadros em relação à voz.
        args += ['-fps_mode', 'passthrough']
        r = subprocess.run(args + ['-q:v', '2', str(tmp / '%05d.jpg')], cwd=cwd, capture_output=True, text=True, encoding='utf-8', errors='replace')
        sem_appledouble(tmp)   # em disco exFAT o macOS cria ._*.jpg, que o motor contaria como quadros
        n = len(jpgs(tmp))
        if r.returncode != 0 or not n:
            die('extração dos quadros da base falhou (%s):\n%s' % (key, (r.stderr or '')[-800:]))
        nb = quadros_do_video(base)
        if nb and n != nb:
            die('a extração de %s deu %d quadros e a base tem %d: a imagem sairia fora do tempo da voz' % (key, n, nb))
        jsave(tmp / 'origem.json', dict(carimbo, n=n))
        shutil.rmtree(d, ignore_errors=True)
        shutil.rmtree(d, ignore_errors=True)   # 2ª passada: no exFAT os ._ somem junto com o arquivo e atrapalham a 1ª
        renomear(tmp, d)
        sem_appledouble(d)
        return n
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            trava.unlink()
        except OSError:
            pass


def exe_pessoa():
    """Compila uma vez o recorte de pessoa (motor/pessoa.swift). Usa o Vision, que só existe no macOS."""
    if sys.platform != 'darwin':
        die('o cartão atrás da cabeça ("atras") só funciona no macOS: o recorte da pessoa usa o Vision, do sistema')
    fonte = motor() / 'pessoa.swift'
    bin_ = CASA / 'cache' / ('pessoa-' + hashlib.md5(fonte.read_bytes()).hexdigest()[:10])
    if not bin_.is_file():
        bin_.parent.mkdir(parents=True, exist_ok=True)
        tmp = bin_.with_name(bin_.name + '.tmp-%d' % os.getpid())
        r = subprocess.run(['/usr/bin/xcrun', 'swiftc', '-O', str(fonte), '-o', str(tmp)], capture_output=True, text=True)
        if r.returncode != 0:
            die('não consegui compilar o recorte de pessoa. Ele precisa das ferramentas da Apple: rode "xcode-select --install".\n' + r.stderr[-600:])
        os.replace(str(tmp), str(bin_))
    return bin_


def descida(topo):
    """Quanto o vídeo desce (px) para a cabeça ficar abaixo do texto do cartão, e a altura da faixa de parede limpa acima
    dela, que é espelhada e esticada para completar o topo. None = cabeça colada na borda, não dá para estender."""
    if topo < ATRAS_TOPO_MIN:
        return None
    return {'vidY': max(0, ATRAS_CABECA - topo), 'faixa': min(160, topo - 20)}


def garantir_recorte(pr, key, plano):
    """Máscaras da pessoa para os trechos com cartão atrás, no cache de quadros do corte (o motor lê de lá)."""
    if not plano.get('atras'):
        return
    base = Path(plano['base'])
    d = pr.T / 'quadros' / key / 'pessoa'
    n, dur = len(jpgs(pr.T / 'quadros' / key / 'base')), probe(str(base))[0]['duration']
    fps = n / dur
    trechos = [[max(1, int(c['t0'] * fps) - 1), min(n, int(c['t1'] * fps) + 3)] for c in plano['atras']]
    st = base.stat()
    carimbo = {'base': [st.st_size, int(st.st_mtime)], 'trechos': trechos}
    mf = d / 'medida.json'
    if mf.is_file() and all(jload(mf).get(k) == v for k, v in carimbo.items()):
        return
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    t0, bruto = time.time(), d / 'mascara.gray'
    r = subprocess.run([str(exe_pessoa()), str(base), str(bruto), ','.join('%d-%d' % (a, b) for a, b in trechos)], capture_output=True, text=True)
    if r.returncode != 0:
        die('[%s] o recorte da pessoa falhou: %s' % (key, r.stderr[-600:]))
    linhas = [tuple(int(x) for x in l.split()) for l in r.stdout.split('\n') if l.strip()]
    med = descida(min(t for _, t in linhas))
    if not med:
        die('[%s] "atras": a cabeça chega a %d px da borda de cima e não sobra parede para o cartão. Abra o close deste corte no '
            'cortes.json ("enquadramento": {"folga": 1.3}), rode "cortar" e "base" e tente de novo' % (key, min(t for _, t in linhas)))
    gravados = [q for q, _ in linhas if any(a <= q <= b for a, b in trechos)]
    run([exe('ffmpeg'), '-nostdin', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'gray', '-s', '1080x1920', '-r', '30', '-i', bruto,
         '-vf', 'split[a][b];[a]lutyuv=y=255[w];[w][b]alphamerge,format=ya8', '-fps_mode', 'passthrough', d / '%05d.png'])
    bruto.unlink()
    sem_appledouble(d)
    for i, q in reversed(list(enumerate(gravados, 1))):   # do fim para o começo: o número do quadro nunca é menor que a ordem
        if i != q:
            os.replace(str(d / ('%05d.png' % i)), str(d / ('%05d.png' % q)))
    if len(list(d.glob('[0-9]*.png'))) != len(gravados):
        die('[%s] o recorte da pessoa saiu com número de quadros errado' % key)
    jsave(mf, dict(carimbo, **med))
    print('recorte da pessoa ok %s: %d quadros em %.0f s; o vídeo desce %d px' % (key, len(gravados), time.time() - t0, med['vidY']))


def folha(imagens, saida, cols, w=270, h=480):
    """Folha de contato a partir de imagens soltas."""
    imagens = [str(x) for x in imagens]
    n = len(imagens)
    if not n:
        return None
    args = ['ffmpeg', '-nostdin', '-v', 'error', '-y']   # run() troca pelo caminho completo
    for f in imagens:
        args += ['-i', f]
    fc = ''.join('[%d:v]scale=%d:%d,setsar=1,format=yuv420p[s%d];' % (i, w, h, i) for i in range(n))
    fc += ''.join('[s%d]' % i for i in range(n)) + 'concat=n=%d:v=1:a=0,tile=%dx%d:padding=4:color=0x202020' % (n, cols, math.ceil(n / cols))
    run(args + ['-filter_complex', fc, '-frames:v', '1', '-q:v', '4', saida])
    return saida


def folha_base(pr, key):
    """Folha de enquadramento: um quadro a cada ~2,5 s (de 12 a 24), 6 por linha, grande o bastante para ver a cabeça inteira."""
    d = pr.T / 'quadros' / key / 'base'
    js = jpgs(d)
    if not js:
        return None
    q = max(12, min(24, int(round(pr.pick(key)['duration'] / 2.5))))
    idx = sorted(set(int(round(x * (len(js) - 1) / (q - 1))) for x in range(q)))
    return folha([d / js[i] for i in idx], pr.T / 'qa' / (key + '-base.jpg'), 6, 360, 640)


def texto_enquadramento(e):
    """Resumo da checagem automática de enquadramento da base (feita no _base, com o detector de rostos)."""
    if not e:
        return ''
    feito = []
    if e.get('centrar'):
        feito.append('close centrado na cabeça')
    if e.get('folga', 1) > 1:
        feito.append('close %d%% mais aberto' % round((e['folga'] - 1) * 100))
    partes = []
    if e.get('auto'):
        partes.append('corrigido sozinho (%s)' % ', '.join(feito))
    elif feito:
        partes.append(', '.join(feito))
    if e.get('cortada'):
        partes.append('AVISO: cabeça possivelmente cortada na borda em ' + ', '.join('%.1f–%.1f s' % (x[0], x[1]) for x in e['cortada'][:6]))
    if e.get('sem_rosto'):
        partes.append('AVISO: nenhum rosto achado em ' + ', '.join('%.1f–%.1f s' % (x[0], x[1]) for x in e['sem_rosto'][:6]))
    if not e.get('cortada') and not e.get('sem_rosto'):
        partes.append('cabeça inteira no quadro em todas as amostras')
    return 'enquadramento: ' + '; '.join(partes)


def fazer_base(pr, key):
    out = pr.T / 'base'
    lock, log, marca, enq = out / (key + '.rodando'), out / (key + '.log'), out / (key + '.json'), out / (key + '.enq.json')
    out.mkdir(parents=True, exist_ok=True)
    lock.write_text(str(os.getpid()), encoding='utf-8')
    try:
        for f in (marca, enq):   # a base só volta a valer quando TUDO terminar (vídeo, quadros e folha)
            try:
                f.unlink()
            except OSError:
                pass
        t0 = time.time()
        with open(log, 'w', encoding='utf-8') as lg:
            r = subprocess.run([python_base(), str(Path(__file__).resolve()), '_base', '-p', str(pr.P), key], stdout=lg, stderr=subprocess.STDOUT,
                               env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        if r.returncode != 0:
            return 'base FALHOU %s — fim do log (%s):\n%s' % (key, log, log.read_text(encoding='utf-8', errors='replace')[-1200:])
        shutil.rmtree(pr.T / 'quadros' / key, ignore_errors=True)
        t1 = time.time()
        n = extrair_quadros(pr, key)
        f = folha_base(pr, key)
        e = jload(enq) if enq.is_file() else None
        jsave(marca, {'spans': hash_spans(pr.pick(key)), 'rosto': pr.pj.get('rosto'), 'cor': cor_da_base(pr, key), 'enquadramento': e,
                      'feito': datetime.datetime.now().isoformat(timespec='seconds')})
        return 'base ok %s: %.1f s de vídeo em %.0f s (+%.0f s para %d quadros).\n   %s\n   folha para conferir o enquadramento: %s' % (
            key, pr.pick(key)['duration'], t1 - t0, time.time() - t1, n, texto_enquadramento(e) or 'enquadramento: sem checagem automática', f or '(sem folha)')
    finally:
        try:
            lock.unlink()
        except OSError:
            pass


def garantir_base(pr, key):
    if base_rodando(pr, key):   # primeiro a trava: a base só está pronta quando quadros e folha também terminaram
        print('esperando a base de %s (já em andamento)…' % key, flush=True)
        t0 = time.time()
        while base_rodando(pr, key):
            if time.time() - t0 > 1500:
                die('a base de %s está demorando mais de 25 min; veja %s' % (key, pr.T / 'base' / (key + '.log')))
            time.sleep(2)
    if base_ok(pr, key):
        return
    msg = fazer_base(pr, key)
    print(msg, flush=True)
    if 'FALHOU' in msg:
        sys.exit(1)


def cmd_base(a):
    aplicar_carga(a, 'paralelo')
    pr = Proj(a.projeto)
    mudou = False
    if a.sem_filtro_rosto and pr.pj.get('rosto'):
        pr.pj.pop('rosto')
        mudou = True
    if a.rosto_h_min is not None or a.rosto_cx_min is not None or a.rosto_cx_max is not None:
        r = dict(pr.pj.get('rosto') or {'soMaior': True})
        for nome, v in (('hMin', a.rosto_h_min), ('cxMin', a.rosto_cx_min), ('cxMax', a.rosto_cx_max)):
            if v is not None:
                r[nome] = v
        pr.pj['rosto'] = r
        mudou = True
    if mudou:
        pr.salvar()
    for fid, f in pr.pj['fontes'].items():
        mudou = preparar_sdr(pr.T, fid, f) or mudou
    if mudou:
        pr.salvar()
    python_base()
    pend = [k for k in pr.keys(a.keys) if a.refazer or not base_ok(pr, k)]
    pend = [k for k in pend if not base_rodando(pr, k)]
    if not pend:
        print('bases em dia: nada a fazer.')
        return
    (pr.T / 'base').mkdir(parents=True, exist_ok=True)
    for k in pend:   # trava todas já: a prévia que chegar antes da vez de um corte espera, em vez de renderizar em dobro
        (pr.T / 'base' / (k + '.rodando')).write_text(str(os.getpid()), encoding='utf-8')
    falhou = False
    with ThreadPoolExecutor(max_workers=max(1, a.paralelo)) as ex:
        for msg in ex.map(lambda k: fazer_base(pr, k), pend):
            print(msg, flush=True)
            falhou = falhou or 'FALHOU' in msg
    if falhou:
        sys.exit(1)


def python_base():
    """Python que renderiza a base (precisa de OpenCV e numpy): o do config ("python_base") ou este mesmo."""
    p = CFG.get('python_base') or sys.executable
    if not Path(p).is_file():
        die('Python da base não encontrado: %s' % p)
    return str(p)


MSG_PADCUT = ('"enquadramento": "padcut" no config não é mais aceito: a base do Pad Cut AI une imagem e som de cada trecho '
              'num concat só e a imagem escorrega até meio quadro por emenda, enquanto o motor remonta a voz no tempo exato '
              '(14/12/2026: boca até 160 ms atrás da voz em cortes de 16 trechos). Tire essa linha do config; a base usa o '
              'enquadramento que vem com a ferramenta.')


def motor_da_base():
    """(reframe, render, renderizar): o enquadramento que vem com a ferramenta, o único com a imagem no relógio da fala
    (test_base_sincronia.py). O do Pad Cut AI ("enquadramento": "padcut") foi tirado em 14/12/2026: ver MSG_PADCUT."""
    if CFG.get('enquadramento') == 'padcut':
        die(MSG_PADCUT)
    if str(TK) not in sys.path:
        sys.path.insert(0, str(TK))
    from enquadramento import reframe
    from enquadramento import render as pc_render
    pc_render.FFMPEG, pc_render.FFPROBE = exe('ffmpeg'), exe('ffprobe')

    def renderizar(fonte, pk, out, work):
        return pc_render.render_base(fonte['source'], fonte['video'], pk, out / ('.novo-%s.mp4' % pk['key']), work)
    return reframe, pc_render, renderizar


def cmd__base(a):
    """Interno: roda no Python da base e renderiza a base limpa (9:16, close no rosto, sem legenda/título/marca)."""
    reframe, pc_render, renderizar = motor_da_base()
    import numpy as np
    pr = Proj(a.projeto)
    pk = pr.pick(a.keys[0])
    fonte = pr.pj['fontes'][pk.get('fonte') or pr.fonte_id()]
    if fonte.get('sdr') and Path(fonte['sdr']).is_file():   # HDR do iPhone: a base sai da cópia SDR
        fonte = dict(fonte, source=fonte['sdr'])
    r = pr.pj.get('rosto')
    amostrar, detector = reframe.sample_faces, reframe.face_detector   # os originais do enquadramento
    close_min, close_face = pc_render.CLOSE_MIN, pc_render.CLOSE_FACE
    estado = {'centrar': False}

    def perfil_de(f, w):
        """Quanto o rosto está de perfil (0 = de frente, 1 = perfil): de perfil os dois olhos quase coincidem.
        Devolve também o lado para onde olha (+1 direita, -1 esquerda)."""
        olhos = abs(float(f[4]) - float(f[6])) / max(w, 1.0)
        return min(1.0, max(0.0, (0.26 - olhos) / 0.20)), (1 if float(f[8]) >= (float(f[4]) + float(f[6])) / 2 else -1)

    def detector_anotado(width, height):
        """O detector de rostos, guardando ao lado, por quadro, o perfil de cada rosto (o enquadramento não guarda os pontos)."""
        det = detector(width, height)
        notas = []

        class D(object):
            def detect(self, frame):
                res = det.detect(frame)
                linha = []
                for f in (res[1] if res[1] is not None else []):
                    x, y, w, h = (float(v) for v in f[:4])
                    p, lado = perfil_de(f, w)
                    linha.append(((x + w / 2) / width, (y + h / 2) / height, p, lado, h / width))
                notas.append(linha)
                return res
        d = D()
        d.notas = notas
        estado['notas'] = notas
        return d

    def amostras(*x, **k):
        """Rostos do enquadramento com dois ajustes opcionais: o filtro de rosto do projeto (sala com TV) e, quando a
        checagem acusa cabeça cortada, o centro deslocado do rosto para o meio da cabeça (de perfil, o detector
        marca só a frente do rosto e o close cortava a nuca)."""
        estado['notas'] = None
        out = amostrar(*x, **k)
        notas = estado.get('notas') or []
        if estado['centrar'] and len(notas) >= len(out):
            trilha = []   # por amostra: (perfil, lado, altura) do maior rosto
            for n, s in enumerate(out):
                f0 = s['faces'][0] if s['faces'] else None
                achou = min(notas[n], key=lambda q: abs(q[0] - f0['cx']) + abs(q[1] - f0['cy'])) if f0 and notas[n] else None
                trilha.append(achou)
            for n, s in enumerate(out):
                if not s['faces'] or not trilha[n]:
                    continue
                f0 = s['faces'][0]
                viz = []   # vizinhas na mesma pose (o rosto não saltou): mediana tira o ruído do detector
                for m in range(max(0, n - 3), min(len(out), n + 4)):
                    g = out[m]['faces'][0] if out[m]['faces'] else None
                    if g and trilha[m] and abs(g['cx'] - f0['cx']) < 0.05 and 0.8 < g['h'] / f0['h'] < 1.25:
                        viz.append(trilha[m])
                p = sorted(q[2] for q in viz)[len(viz) // 2]
                lado = 1 if sum(q[3] for q in viz) >= 0 else -1
                f0['cx_original'] = f0['cx']
                f0['cx_novo'] = f0['cx'] - lado * p * 0.5 * trilha[n][4]
            for s in out:   # aplica depois, para a vizinhança acima comparar as posições originais
                if s['faces'] and 'cx_novo' in s['faces'][0]:
                    s['faces'][0]['cx'] = s['faces'][0].pop('cx_novo')
        if r:   # ex.: sala com TV ao fundo mostrando rostos; fica só o maior rosto dentro dos limites
            for s in out:
                fs = s['faces'][:1] if r.get('soMaior', True) else s['faces']
                s['faces'] = [f for f in fs if f['h'] >= r.get('hMin', 0) and r.get('cxMin', 0) <= f.get('cx_original', f['cx']) <= r.get('cxMax', 1)]
                s['count'] = len(s['faces'])
        return out

    reframe.sample_faces = amostras
    reframe.face_detector = detector_anotado

    def medir(mp4):
        """Checagem da base pronta (9:16), 4 amostras por segundo: estima a cabeça inteira a partir do rosto (de perfil
        ela se estende para trás ~1,45x a altura do rosto) e acusa quando ela passa da borda do quadro."""
        W, H, FPS = 360, 640, 4
        p = subprocess.Popen([exe('ffmpeg'), '-nostdin', '-v', 'error', '-i', str(mp4), '-vf', 'fps=%d,scale=%d:%d' % (FPS, W, H),
                              '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], stdout=subprocess.PIPE)
        det, am, n = detector(W, H), [], 0
        while True:
            d = p.stdout.read(W * H * 3)
            if len(d) < W * H * 3:
                break
            _, found = det.detect(np.frombuffer(d, np.uint8).reshape(H, W, 3))
            t, n = n / float(FPS), n + 1
            if found is None or not len(found):
                am.append((t, None))
                continue
            f = max(found, key=lambda q: q[2] * q[3])
            x, y, w, h = (float(v) for v in f[:4])
            pf, lado = perfil_de(f, w)
            prof = h * (1.0 + 0.45 * pf)
            frente = x + w * 1.03 if lado > 0 else x - w * 0.03
            tras = frente - lado * prof
            am.append((t, max(-min(frente, tras), max(frente, tras) - W, 0.0) / W))
        p.wait()

        def grupos(cond, minimo, vao):
            out, cur = [], []
            for t, v in am:
                if cond(v):
                    if cur and t - cur[-1][0] > vao:
                        if len(cur) >= minimo:
                            out.append(cur)
                        cur = []
                    cur.append((t, v))
            if len(cur) >= minimo:
                out.append(cur)
            return out
        return {'cortada': [[g[0][0], g[-1][0] + 0.25, round(max(v for _, v in g), 3)] for g in grupos(lambda v: v is not None and v > 0.015, 2, 0.5)],
                'sem_rosto': [[g[0][0], g[-1][0] + 0.25] for g in grupos(lambda v: v is None, 8, 0.3)]}

    out = pr.T / 'base'
    work = out / ('work-' + pk['key'])
    final = out / (pk['key'] + '.mp4')
    manual = pk.get('enquadramento') or {}
    centrar, folga, auto, med = bool(manual.get('centrar')), float(manual.get('folga', 1.0)), False, None
    for tentativa in range(3):
        estado['centrar'] = centrar
        pc_render.CLOSE_MIN, pc_render.CLOSE_FACE = min(1.0, close_min * folga), close_face * folga
        shutil.rmtree(work, ignore_errors=True)
        t0 = time.time()
        feito = renderizar(fonte, pk, out, work)
        substituir(feito, final)
        shutil.rmtree(work, ignore_errors=True)
        print('ok %s: %.1f s de vídeo em %.0f s (centrar=%s, folga=%.2f)' % (pk['key'], pk['duration'], time.time() - t0, centrar, folga), flush=True)
        try:
            med = medir(final)
        except Exception as e:   # a checagem é um apoio; se ela falhar, a base vale e a folha é conferida no olho
            print('checagem de enquadramento falhou: %r' % (e,), flush=True)
            med = None
            break
        print('enquadramento: %s' % json.dumps(med), flush=True)
        if not med['cortada'] or manual.get('fixo'):
            break
        # cabeça cortada: 1º centra o close na cabeça (não muda o tamanho); se não bastar, abre o close 20%
        if not centrar:
            centrar = True
        elif folga < 1.19:
            folga = round(folga * 1.2, 2)
        else:
            break
        auto = True
    jsave(out / (pk['key'] + '.enq.json'), dict(med or {}, centrar=centrar, folga=folga, auto=auto, conferido=med is not None))


# ---------------------------------------------------------------- edicao.json -> plano do motor
def nome_arquivo(s):
    s = re.sub(r'[:/\\]+', ' -', str(s))
    s = re.sub(r'[()\[\]"?*<>|\x00-\x1f]+', '', s)
    s = re.sub(r'\s+', ' ', s).strip(' .')   # o Windows não aceita nome terminado em espaço ou ponto
    if re.match(r'^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$', s, re.I):   # nem estes nomes reservados
        s = '_' + s
    return s or 'corte'


def edicoes(pr):
    f = pr.T / 'edicao.json'
    if not f.is_file():
        die('falta %s (formato no MANUAL.md; "amarelo onde" mostra o caminho)' % f)
    return {e['key']: e for e in jload(f)}


FOTOS = {'.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tif', '.tiff'}


def broll_extracao(arq, de, dur, foto=False, tela='cheia', cx=None, cy=None):
    """Entrada do ffmpeg e filtro com que o motor tira os quadros do B-roll. Foto ou vídeo de qualquer proporção
    COBRE a área dele (1080x1920 na tela cheia, 1080x960 na metade de baixo da tela dividida): amplia até
    preencher e recorta o que sobra, sem barra, fundo ou caixa menor (09/12/2026: fotos em tela dividida saíram numa
    caixa menor). cx/cy (0 a 1) escolhem o que fica no recorte; o padrão é o centro, um pouco acima para cabeças."""
    w, h = (1080, 960) if tela == 'dividida' else (1080, 1920)
    cx = .5 if cx is None else min(1.0, max(0.0, float(cx)))
    cy = .4 if cy is None else min(1.0, max(0.0, float(cy)))
    vf = ('scale=%d:%d:force_original_aspect_ratio=increase:flags=lanczos,crop=%d:%d:(iw-%d)*%s:(ih-%d)*%s,setsar=1'
          % (w, h, w, h, w, cx, h, cy))
    entrada = (['-loop', '1', '-t', '%.3f' % dur] if foto else ['-ss', '%.3f' % de, '-t', '%.3f' % dur]) + ['-i', str(arq)]
    return {'entrada': entrada, 'vf': vf}


def montar_atras(lista, dur):
    """Cartão entre a pessoa e o fundo ("atras" no edicao.json). Devolve (cartões do plano, erros). O texto é apoio (fórmula,
    número): não precisa ser a fala exata. Enquanto ele está na tela não há legenda, então só entra onde há conta a mostrar."""
    out, erros = [], []
    if len(lista or []) > 1:
        erros.append('"atras": no máximo um cartão atrás da cabeça por corte (vieram %d)' % len(lista))
    for n, c in enumerate(lista or []):
        nome = 'cartão atrás %d' % (n + 1)
        try:
            t0, t1, passos = float(c['t']), min(float(c['ate']), dur), c['passos']
            tempos = [float(s.get('t', t0)) for s in passos]
        except (KeyError, TypeError, ValueError, AttributeError):
            erros.append('%s: use {"t": início, "ate": fim, "passos": [{"t": …, "linhas": ["…"]} ou {"t": …, "fracao": ["em cima", "embaixo"], '
                         '"nota": "…", "resultado": "…"}]}' % nome)
            continue
        if not passos or not (0 <= t0 and t1 - t0 >= 1.5):
            erros.append('%s: precisa de ao menos um passo e de 1,5 s na tela (veio %.1f–%.1f s)' % (nome, t0, t1))
            continue
        if tempos != sorted(tempos) or tempos[0] < t0 or tempos[-1] > t1 - 0.5:
            erros.append('%s: os passos entram em ordem, entre "t" e meio segundo antes de "ate"' % nome)
            continue
        if not any(s.get('fracao') for s in passos):
            erros.append('%s: sem "fracao" não há conta nem fórmula para mostrar; use bloco ou só a legenda' % nome)
            continue
        novos = []
        for s, t in zip(passos, tempos):
            linhas, fracao = s.get('linhas'), s.get('fracao')
            if bool(linhas) == bool(fracao) or (linhas and not 1 <= len(linhas) <= 2) or (fracao and len(fracao) != 2):
                erros.append('%s, passo de %.1f s: use "linhas" (1 ou 2) ou "fracao" (exatamente 2: em cima e embaixo; "" deixa vazio)' % (nome, t))
                continue
            if linhas and (s.get('nota') or s.get('resultado')):
                erros.append('%s, passo de %.1f s: "nota" e "resultado" acompanham a "fracao"' % (nome, t))
                continue
            novos.append(dict({'t': t}, **{k: s[k] for k in ('linhas', 'fracao', 'nota', 'resultado') if s.get(k)}))
        out.append({'t0': t0, 't1': t1, 'passos': novos})
    return out, erros


def montar_plano(pr, ed, pk):
    """Devolve (plano, erros, avisos, tempos_de_previa). Reproduz o alinhamento do motor para acusar texto que não bate."""
    erros, avisos, marcas = [], [], []
    estilo = pr.estilo()
    lar = estilo == 'laranja'
    W = [{'n': SYN.get(nrm_motor(w['word']), nrm_motor(w['word'])), 's': w['start'], 'e': w['end'], 'w': w['word'], 'rep': False} for w in pk['words']]

    def tok(txt):
        return [SYN.get(t, t) for t in (nrm_motor(x) for x in str(txt or '').split()) if t]

    def alinha(toks, perto, livre=True):
        melhor, bd = -1, 1e9
        for i in range(len(W) - len(toks) + 1):
            if all((not livre or not W[i + k]['rep']) and W[i + k]['n'] == t for k, t in enumerate(toks)):
                d = abs(W[i]['s'] - perto)
                if d < bd:
                    bd, melhor = d, i
        return melhor if bd < 4 else -1

    def fala_perto(t):
        return ' '.join(w['w'] for w in W if t - 2 <= w['s'] <= t + 4.5)

    def t_visivel(j):
        prox = W[j + 1]['s'] if j + 1 < len(W) else W[j]['e'] + 1
        return round(max(W[j]['s'] + 0.05, min(W[j]['e'] - 0.02, prox - 0.24)), 2)   # texto completo e ainda na tela

    inicios = []
    faixas = []   # (início, fim) de cada destaque, no tempo do corte
    cards = []
    for c in ed.get('cartoes', []):
        t = float(c.get('t', 0))
        if lar and 'digitado' in c:
            erros.append('cartão %.1f s: "digitado" é do estilo amarelo. No laranja use "antes": ["precisa de"], "grande": '
                         '"1 milhão", "depois": "de reais" (ou "palavras": ["UMA", "POR VEZ"])' % t)
            continue
        if lar and c.get('grande'):
            antes = [x for x in (c.get('antes') or []) if x]
            grande, depois = c['grande'], c.get('depois') or ''
            novos = antes + [grande] + ([depois] if depois else [])
            states = [{'t': t, 'lines': [{'text': x, 'cls': 'label'}]} for x in antes]
            states.append({'t': t, 'lines': [{'text': grande, 'cls': 'big'}]})
            if depois:
                states.append({'t': t, 'lines': [{'text': grande, 'cls': 'big'}, {'text': depois, 'cls': 'label'}]})
        elif 'digitado' in c:
            ls = c['digitado'] if isinstance(c['digitado'], list) else [c['digitado']]
            ls = [x for x in ls if x][:2]
            states = [{'t': t, 'lines': [{'text': ls[0], 'cls': 'thin', 'typed': True}]}]
            if len(ls) > 1:
                states.append({'t': t, 'lines': [{'text': ls[0], 'cls': 'thin', 'typed': True}, {'text': ls[1], 'cls': 'small', 'typed': True}]})
            novos = ls
        elif 'palavras' in c:
            novos = [x for x in c['palavras'] if x]
            states = [{'t': t, 'lines': [{'text': x, 'cls': 'big'}]} for x in novos]
            if any(novos[q] == novos[q - 1] for q in range(1, len(novos))):
                avisos.append('cartão %.1f s: palavra repetida em seguida ("palavras"); a segunda não troca' % t)
        else:
            erros.append('cartão %.1f s: use %s ou "palavras": ["UMA", "POR VEZ"]' % (
                t, '"antes": [...], "grande": "...", "depois": "..."' if lar else '"digitado": ["linha fina", "linha amarela"]'))
            continue
        ult, ini_c = -1, None
        for q, txt in enumerate(novos):
            toks = tok(txt)
            i = alinha(toks, W[ult]['e'] if ult >= 0 else t) if toks else -1
            if i < 0:
                erros.append('cartão %.1f s: "%s" não são palavras exatas e seguidas da fala. Fala perto de %.1f s: %s' % (t, txt, t, fala_perto(t)))
                continue
            for k in range(len(toks)):
                W[i + k]['rep'] = True
            if ult < 0:
                inicios.append(W[i]['s'])
                ini_c = W[i]['s']
            ult = i + len(toks) - 1
            marcas.append((t_visivel(ult), 'cartão'))
        if ult >= 0:
            faixas.append((ini_c, W[ult]['e']))
        cards.append({'t0': t, 't1': t + 2, 'states': states})

    locks = []
    for b in ed.get('blocos', []):
        t = float(b.get('t', 0))
        tipo = b.get('tipo', 'larga' if lar else 'serifa')
        cima, grande, baixo = b.get('cima', ''), b.get('grande', ''), b.get('baixo', '')
        if lar and tipo != 'larga':
            erros.append('bloco %.1f s: o estilo laranja só tem a palavra larga ("tipo": "larga", laranja; "branca": true '
                         'para branca). A serifa é do amarelo.' % t)
            continue
        if tipo not in ('serifa', 'larga'):
            erros.append('bloco %.1f s: "tipo" é "serifa" (amarela) ou "larga" (branca)' % t)
            continue
        if b.get('check') and not lar:
            erros.append('bloco %.1f s: o check é do estilo laranja' % t)
            continue
        if not grande or (tipo == 'serifa' and not cima):
            erros.append('bloco %.1f s: falta "grande"%s' % (t, ' ou "cima" (a serifa precisa da linha fina de cima)' if tipo == 'serifa' else ''))
            continue
        toks = tok(' '.join(x for x in (cima, grande, baixo) if x))
        i = alinha(toks, t)
        if i < 0:
            erros.append('bloco %.1f s: "%s / %s" não são palavras exatas e seguidas da fala (ou já estão em outro bloco/cartão). '
                         'Fala perto de %.1f s: %s' % (t, cima, grande, t, fala_perto(t)))
        else:
            j = i + len(toks) - 1
            for k in range(i, j + 1):
                W[k]['rep'] = True
            inicios.append(W[i]['s'])
            faixas.append((W[i]['s'], W[j]['e']))
            marcas.append((t_visivel(j), 'bloco'))
        if len(grande) > 24:
            avisos.append('bloco %.1f s: palavra grande com %d letras ("%s") fica pequena; prefira 1–3 palavras' % (t, len(grande), grande))
        L = {'t0': t, 't1': t + 2, 'big': grande, 'look': 'serif' if tipo == 'serifa' else 'wide'}
        if cima:
            L['top'] = cima
        if baixo:
            L['bot'] = baixo
        if tipo == 'larga' and (not lar or b.get('branca')):
            L['color'] = 'white'
        if b.get('check'):
            L['check'] = True
        locks.append(L)

    pauses = []
    if lar and ed.get('pausas'):
        erros.append('a pausa preta é do estilo amarelo; no laranja, a respiração vem do B-roll e do cartão')
    for p in ([] if lar else ed.get('pausas', [])):
        if isinstance(p, (int, float)):
            at = float(p)
        else:
            toks = tok(p.get('apos', ''))
            i = -1
            if toks and p.get('t') is not None:
                i = alinha(toks, float(p['t']), livre=False)
            elif toks:   # sem "t": vale se a frase aparece uma vez só
                cands = [q for q in range(len(W) - len(toks) + 1) if all(W[q + k]['n'] == x for k, x in enumerate(toks))]
                i = cands[0] if len(cands) == 1 else -1
            if i < 0:
                erros.append('pausa: "%s" não achado na fala (ou aparece mais de uma vez: informe "t")' % p.get('apos'))
                continue
            j = i + len(toks) - 1
            prox = W[j + 1]['s'] if j + 1 < len(W) else W[j]['e'] + 1
            at = round(max(W[j]['e'] - 0.02, min(W[j]['e'] + 0.04, prox - 0.05)), 2)
        dentro = [w for w in W if w['s'] + 0.03 < at < w['e'] - 0.12]
        if dentro:
            avisos.append('pausa em %.2f s cai no meio da palavra "%s" (%.2f–%.2f)' % (at, dentro[0]['w'], dentro[0]['s'], dentro[0]['e']))
        pauses.append({'at': at, 'dur': PAUSA_PRETA})

    zooms = []
    for z in ed.get('zooms', []):
        try:
            z0, z1, zs = float(z[0]), float(z[1]), float(z[2]) if len(z) > 2 else 1.12
        except (TypeError, ValueError, IndexError):
            erros.append('zoom inválido: %s (use [inicio, fim, escala])' % (z,))
            continue
        if not (z1 > z0 and 1.0 < zs <= 1.3):
            erros.append('zoom inválido: %s (fim > início e escala entre 1.05 e 1.3)' % (z,))
            continue
        zooms.append({'t0': z0, 't1': z1, 's': zs, 'oy': 0})

    dur = pk['duration']
    fx, pics, brolls = [], [], {}
    if lar:
        fx += [{'t': c['t0'], 'kind': 'ring'} for c in cards]   # onda antes de cada cartão (o motor acerta no início real)
    elif ed.get('brolls'):
        erros.append('B-roll é do estilo laranja; o amarelo fica no rosto de quem fala')
    fonte_info = pr.pj.get('fontes', {}).get(pk.get('fonte') or pr.fonte_id(), {})
    fonte_video = fonte_info.get('sdr') if fonte_info.get('sdr') and Path(fonte_info['sdr']).is_file() else fonte_info.get('source')
    faixas_br = []
    for n, br in enumerate(ed.get('brolls', []) if lar else []):
        foto = bool(br.get('arquivo')) and Path(str(br['arquivo'])).suffix.lower() in FOTOS
        try:
            t, ate, de = float(br['t']), float(br['ate']), float(br.get('de', 0) if foto else br['de'])
        except (KeyError, TypeError, ValueError):
            erros.append('B-roll %d: use {"t": início no corte, "ate": fim no corte, "de": segundo do vídeo de onde vem a imagem}' % (n + 1))
            continue
        tela = br.get('tela', 'cheia')
        if tela not in ('cheia', 'dividida'):
            erros.append('B-roll %.1f s: "tela" é "cheia" (padrão) ou "dividida" (quem fala em cima, a imagem embaixo)' % t)
            continue
        arq = None
        if br.get('arquivo'):
            arq = Path(br['arquivo']).expanduser()
            if not arq.is_absolute() and pr.pj.get('broll'):
                arq = Path(pr.pj['broll']) / arq
        elif fonte_video:
            arq = Path(fonte_video)
        if arq is None or not arq.is_file():
            erros.append('B-roll %.1f s: arquivo não encontrado (%s)' % (t, arq))
            continue
        if not (0 <= t < ate <= dur + 0.05):
            erros.append('B-roll %.1f–%.1f s: fora do corte (0 a %.1f s) ou com fim antes do início' % (t, ate, dur))
            continue
        if ate - t < 0.6:
            erros.append('B-roll %.1f s: %.1f s é rápido demais para ler a imagem (mínimo 0,6 s)' % (t, ate - t))
            continue
        if ate - t > 4.0:
            avisos.append('B-roll %.1f s: %.1f s seguidos sem o rosto; a referência usa de 1 a 3 s' % (t, ate - t))
        dur_arq = fonte_info.get('video', {}).get('duration') if not br.get('arquivo') else None
        if dur_arq and de + (ate - t) > dur_arq + 0.05:
            erros.append('B-roll %.1f s: "de" %.1f s passa do fim do vídeo (%.1f s)' % (t, de, dur_arq))
            continue
        if any(t < y and x < ate for x, y in faixas_br):
            erros.append('B-roll %.1f–%.1f s se sobrepõe a outro B-roll' % (t, ate))
            continue
        if any(t < c['t0'] + 1.0 and c['t0'] < ate for c in cards):
            avisos.append('B-roll %.1f–%.1f s encosta num cartão; o cartão cobre a imagem e o B-roll some' % (t, ate))
        faixas_br.append((t, ate))
        bid = 'b%d' % (n + 1)
        brolls[bid] = dict({'src': round(de, 3), 'dur': round(ate - t + 0.1, 3), 'file': str(arq)},
                           **broll_extracao(arq, de, ate - t + 0.1, foto, tela, br.get('cx'), br.get('cy')))
        pics.append(dict({'t0': t, 't1': ate, 'kind': 'broll', 'id': bid}, **({'tela': tela} if tela == 'dividida' else {})))
        if br.get('clarao'):
            fx.append({'t': t, 'kind': 'paper'})
        marcas.append((round((t + ate) / 2, 2), 'broll'))
    faixas += faixas_br   # no laranja, imagem também é destaque
    atras, erros_atras = montar_atras(ed.get('atras'), dur)
    erros += erros_atras
    if atras and ed.get('titulo'):
        erros.append('"atras" e "titulo" ocupam o mesmo lugar no topo; use só um deles')
    for c in atras:
        junto = [x for x, y in faixas + [(k['t0'], k['t0'] + 1.0) for k in cards] if x < c['t1'] and c['t0'] < y]
        if junto:
            erros.append('cartão atrás da cabeça %.1f–%.1f s: ele fica sozinho na tela; tire o bloco, cartão ou B-roll de %.1f s' % (c['t0'], c['t1'], min(junto)))
        if c['t1'] - c['t0'] > ATRAS_MAX:
            avisos.append('cartão atrás da cabeça: %.1f s sem legenda; deixe só o trecho da conta (até %d s)' % (c['t1'] - c['t0'], ATRAS_MAX))
        faixas.append((c['t0'], c['t1']))
        for s in c['passos']:
            marcas.append((round(min(c['t1'] - 0.1, s['t'] + 0.7), 2), 'atras'))
    if not locks and not cards and not atras:
        erros.append('edição sem nenhum bloco nem cartão')
    if ed.get('pasta', 'REELS') not in PASTAS_SEM_REGRA_DE_ABERTURA:
        nivel, msg = julgar_abertura(pk['words'])
        if nivel != 'ok':
            (erros if nivel == 'erro' else avisos).append(msg)
    if inicios and min(inicios) > 0.35:
        avisos.append('ABERTURA: o primeiro destaque só entra em %.1f s. A frase-gancho precisa estar na tela desde o quadro 0 (primeiro bloco em t=0, com as primeiras palavras da fala).' % min(inicios))
    # ritmo: tempo só de legenda = do fim de um destaque (última palavra dele) até a primeira palavra do seguinte
    fim_ant = 0.0
    for x, y in sorted(faixas) + [(dur, dur)]:
        if x - fim_ant > 7.0:
            avisos.append('%.0f s só de legenda, de %.1f s a %.1f s; o estilo pede um destaque (bloco ou cartão) a cada 3–5 s' % (x - fim_ant, fim_ant, x))
        fim_ant = max(fim_ant, y)

    fid = pk.get('fonte') or pr.fonte_id()
    nome = nome_arquivo(ed.get('nome') or pk['title'])
    pasta = ed.get('pasta', 'REELS')
    plano = {'style': estilo, 'key': pk['key'], 'picks': str(pr.T / 'picks.json'), 'base': str(pr.T / 'base' / (pk['key'] + '.mp4')),
             'out': str(pr.P / pasta / (nome + '.mp4')), 'locks': locks, 'cards': cards, 'fx': fx, 'pauses': pauses, 'zooms': zooms,
             'audioFonte': str(pr.T / ('audio-fonte-%s.wav' % fid)), 'qaDir': str(pr.T / 'qa'), 'lufs': LUFS_ALVO}
    if brolls:
        plano['brolls'], plano['pics'] = brolls, pics
    if atras:   # o vídeo desce para abrir espaço acima da cabeça; o quanto sai da medida do recorte (garantir_recorte)
        plano['atras'] = atras
        plano.update({k: v for k, v in FORMATO_TITULO.items() if k in ('capY', 'textY')})
    destaque = pr.perfil.get('destaque')
    if destaque:   # cor da identidade de quem fala (perfil): cartões, linha da tela dividida, título e convite
        if re.fullmatch(r'#[0-9a-fA-F]{6}', str(destaque)):
            plano['destaque'] = str(destaque).lower()
        else:
            avisos.append('perfil: "destaque" precisa ser uma cor como "#ff8c1a"; segue com a cor do estilo')
    pasta_sfx, tabela_sfx = sfx()
    if pasta_sfx:
        plano['sfxDir'] = pasta_sfx
    if tabela_sfx:
        plano['sfxLib'] = tabela_sfx
    lut = pr.lut()
    if lut:
        plano['lut'] = lut
    if ed.get('textY'):
        plano['textY'] = ed['textY']
    if ed.get('titulo'):
        linhas, erro = linhas_do_titulo(ed['titulo'])
        if erro:
            erros.append(erro)
        else:   # a última de duas linhas vai na cor do estilo
            plano['titulo'] = [dict({'text': l}, **({'acc': True} if len(linhas) > 1 and n == len(linhas) - 1 else {})) for n, l in enumerate(linhas)]
            plano.update({k: v for k, v in FORMATO_TITULO.items() if k != 'textY' or 'textY' not in plano})
            for l in linhas:
                if len(l) > TITULO_LETRAS:
                    avisos.append('título: a linha "%s" tem %d letras e vai sair com letra menor; até %d ela sai inteira' % (l, len(l), TITULO_LETRAS))
    elif pr.perfil.get('titulo_fixo') and pasta not in PASTAS_SEM_REGRA_DE_ABERTURA:
        avisos.append('TÍTULO: o perfil pede título fixo no topo e este corte não tem. Ponha "titulo": ["Primeira linha", '
                      '"segunda linha"] no edicao.json (até %d palavras).' % TITULO_PALAVRAS)
    legenda = ed.get('legenda') or pr.perfil.get('legenda') or ('grossa' if 'titulo' in plano else None)
    if legenda not in (None, 'grossa', 'fina'):
        erros.append('"legenda" é "grossa" ou "fina" (veio "%s")' % legenda)
    elif legenda == 'grossa':
        plano['capGrossa'] = True
    cv = ed.get('convite')
    if cv:
        pergunta = ' '.join(str(cv.get('pergunta') or '').split()) if isinstance(cv, dict) else ''
        try:
            t_cv = float(cv['t']) if cv.get('t') is not None else max(0.0, dur - 5.0)
        except (TypeError, ValueError, AttributeError):
            pergunta, t_cv = '', 0.0
        depois = [y for x, y in faixas if (x, y) not in faixas_br and y > t_cv + 0.05]
        if not pergunta:
            erros.append('convite: use {"pergunta": "A PERGUNTA?", "t": segundo do corte em que ele entra} ("t" é opcional: sem ele, '
                         'entra nos últimos 5 s; "linha" troca o "Comenta aqui embaixo")')
        elif not (0 < t_cv <= dur - CONVITE_MINIMO):
            erros.append('convite em %.1f s: ele precisa de pelo menos %g s na tela (o corte tem %.1f s)' % (t_cv, CONVITE_MINIMO, dur))
        elif depois:
            erros.append('convite em %.1f s: há bloco ou cartão ainda falando até %.1f s; o convite entra depois do último destaque' % (t_cv, max(depois)))
        else:
            linha = ' '.join(str(cv.get('linha', 'Comenta aqui embaixo')).split())
            plano['cta'] = {'t0': round(t_cv, 2), 'capY': CONVITE_CAP_Y,
                            'lines': [{'text': pergunta}] + ([{'text': linha, 'cls': 'cs'}] if linha else [])}
            marcas.append((round(min(dur - 0.2, t_cv + 0.8), 2), 'convite'))

    def shift(bt):
        return bt + sum(p['dur'] for p in pauses if bt >= p['at'])
    meio = sorted(set(round(shift(t), 2) for t, _ in marcas if t > 0.45))
    if len(meio) > 16:
        passo = (len(meio) - 1) / 15.0
        meio = [meio[int(round(q * passo))] for q in range(16)]
    tempos = [0.0, 0.4] + meio   # 0.0 e 0.4 = abertura (rosto nítido e frase-gancho entrando)
    return plano, erros, avisos, tempos


def preparar_planos(pr, keys):
    eds = edicoes(pr)
    keys = keys or [k for k in (p['key'] for p in pr.picks()) if k in eds]
    if not keys:
        die('edicao.json não tem nenhum corte que exista no picks.json')
    titulos, nomes = {p['key']: p['title'] for p in pr.picks()}, {}
    for k, e in eds.items():   # dois cortes com o mesmo nome de arquivo: um apagaria a entrega do outro
        if k in titulos:
            n = (e.get('pasta', 'REELS'), nome_arquivo(e.get('nome') or titulos[k]).lower())
            if n in nomes:
                die('edicao.json: os cortes "%s" e "%s" têm o mesmo nome de arquivo ("%s"); mude o "nome" de um deles' % (nomes[n], k, n[1]))
            nomes[n] = k
    planos, ruim = {}, False
    for key in keys:
        if key not in eds:
            die('edicao.json não tem o corte "%s"' % key)
        plano, erros, avisos, tempos = montar_plano(pr, eds[key], pr.pick(key))
        for e in erros:
            print('ERRO [%s] %s' % (key, e))
        for w in avisos:
            print('AVISO [%s] %s' % (key, w))
        ruim = ruim or bool(erros)
        jsave(pr.T / 'planos' / (key + '.json'), plano)
        planos[key] = (plano, tempos)
    if ruim:
        print('\nCorrija os ERROS no edicao.json (os textos de blocos e cartões são as palavras exatas e seguidas da fala; veja "amarelo falas -p ... --palavras").')
        sys.exit(1)
    return planos


def rodar_motor(pr, key, extra, log):
    env = dict(os.environ, CHROME=exe('chrome'), FF=exe('ffmpeg'), FFPROBE=exe('ffprobe'), SCRATCH=str(pr.T / 'quadros'))
    r = subprocess.run([exe('node'), str(motor() / 'render.mjs'), str(pr.T / 'planos' / (key + '.json'))] + extra,
                       capture_output=True, text=True, encoding='utf-8', errors='replace', env=env)
    out = (r.stdout + '\n' + r.stderr).replace('\r', '\n')
    out = '\n'.join(l for l in out.split('\n') if not re.match(r'^\d+/\d+ quadros', l.strip()) and 'ERR_FILE_NOT_FOUND' not in l)
    Path(log).write_text(out, encoding='utf-8')
    return r.returncode, out


def cmd_previa(a):
    pr = Proj(a.projeto)
    planos = preparar_planos(pr, a.keys)
    for key, (plano, tempos) in planos.items():
        garantir_base(pr, key)
        extrair_quadros(pr, key)
        garantir_recorte(pr, key, plano)
        pdir = pr.T / 'quadros' / key / 'preview'
        shutil.rmtree(pdir, ignore_errors=True)
        t0 = time.time()
        rc, out = rodar_motor(pr, key, ['--preview', ','.join('%.2f' % t for t in tempos)], pr.T / 'qa' / (key + '-previa.log'))
        for l in out.split('\n'):
            if 'AVISO' in l or 'não bate' in l or 'Error' in l or 'erro' in l:
                print('[%s] %s' % (key, l.strip()))
        if rc != 0:
            die('[%s] a prévia falhou; veja %s\n%s' % (key, pr.T / 'qa' / (key + '-previa.log'), out[-800:]))
        imgs = [pdir / ('t%.2f.jpg' % t) for t in tempos]
        imgs = [f for f in imgs if f.is_file()]
        f = folha(imgs, pr.T / 'qa' / (key + '-previa.jpg'), 6, 360, 640)
        print('prévia ok %s (%.0f s): %d quadros em %s' % (key, time.time() - t0, len(imgs), f))
        print('   tempos (s), na ordem da folha, 6 por linha: ' + ' '.join('%.2f' % t for t in tempos))
    print('\nOlhe a(s) folha(s): frase-gancho inteira no 1º quadro, nada cortado nas bordas, texto legível, rosto inteiro. Depois: amarelo finalizar -p ...')


# ---------------------------------------------------------------- finalizar
def conferir(arq, sem_rosto=(), topo_livre=0):
    """sem_rosto: trechos (início, fim) do corte final em que a tela não é o enquadramento do rosto (B-roll).
    topo_livre: altura (px em 1920) da tarja preta do formato com título, que não conta como barra."""
    info = json.loads(run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', arq]).stdout)
    v = next(s for s in info['streams'] if s['codec_type'] == 'video')
    au = next((s for s in info['streams'] if s['codec_type'] == 'audio'), None)
    dur = float(info['format']['duration'])
    r = run(['ffmpeg', '-nostdin', '-hide_banner', '-i', arq, '-map', '0:a:0', '-af',
             'ebur128,astats=measure_overall=none:measure_perchannel=RMS_level', '-f', 'null', '-'], check=False)
    m = re.findall(r'I:\s*(-?[\d.]+) LUFS', r.stderr)
    lufs = float(m[-1]) if m else None
    rms = [(-120.0 if 'inf' in x else float(x)) for x in re.findall(r'RMS level dB:\s*(-?inf|-?[\d.]+)', r.stderr)][:2]
    problemas = []
    if (int(v['width']), int(v['height'])) != (1080, 1920):
        problemas.append('resolução %sx%s (esperado 1080x1920)' % (v['width'], v['height']))
    if not au or int(au.get('channels', 0)) != 2:
        problemas.append('áudio não é estéreo')
    if lufs is None or not (-16.0 <= lufs <= -12.0):
        problemas.append('volume fora do padrão: %s LUFS (esperado perto de -14)' % lufs)
    if len(rms) == 2 and abs(rms[0] - rms[1]) > 3:
        problemas.append('um lado do áudio mais baixo que o outro (E %.0f dB, D %.0f dB)' % (rms[0], rms[1]))
    resumo = '%sx%s, %.2f fps, %.1f s, %.1f MB, áudio %s LUFS (E %s / D %s dB)' % (
        v['width'], v['height'], float(Fraction(v['r_frame_rate'])), dur, Path(arq).stat().st_size / 1e6, lufs,
        '%.0f' % rms[0] if rms else '?', '%.0f' % rms[1] if len(rms) > 1 else '?')
    vp, va = verificar_final(arq, sem_rosto, topo_livre)
    problemas += vp
    if va:
        resumo += ' | avisos: ' + '; '.join(va)
    return dur, resumo, problemas


def verificar_final(arq, sem_rosto=(), topo_livre=0):
    """Verificador do vídeo final (verificar-final/, nesta pasta): barras pretas, tremor, imagem
    congelada, pausa longa, áudio estourado e abertura preta. Roda no Python da base (tem numpy, para o tremor).
    Instalação sem o verificador (pacote em outra máquina): segue sem ele, com aviso. Os trechos sem_rosto
    (B-roll) ficam fora da medida de tremor: o movimento da imagem de apoio não é o acompanhamento do rosto."""
    script = Path(__file__).resolve().parent / 'verificar-final' / 'verificar_final.py'
    if not script.is_file():
        return [], ['verificador comum ausente nesta instalação (barras, tremor, congelado, pausa e pico não conferidos)']
    extra = ['--ignorar-tremor', ','.join('%.2f-%.2f' % (a, b) for a, b in sem_rosto)] if sem_rosto else []
    if topo_livre:
        extra += ['--topo-livre', str(int(topo_livre))]
    r = run([python_base(), '-I', str(script), '--json'] + extra + [arq], check=False)
    try:
        j = json.loads(r.stdout.strip().split('\n')[-1])
    except (ValueError, IndexError):
        return ['o verificador do vídeo final não rodou: %s' % (r.stderr or r.stdout)[-300:].strip()], []
    return j.get('problemas', []), j.get('avisos', [])


def sincronia_final(arq, base, pausas=()):
    """Voz em dia com a boca (verificar-final/sincronia.py): mede, em vários pontos, de que instante da base vêm
    o áudio e a imagem do final; reprova se diferirem mais de ~1,5 quadro. Pega a voz remontada que escorrega
    em relação à imagem (09/12/2026: +460 ms aos 90 s). Sem o script ou sem a base, segue com aviso."""
    script = Path(__file__).resolve().parent / 'verificar-final' / 'sincronia.py'
    if not script.is_file() or not Path(base).is_file():
        return [], ['sincronia de áudio e imagem não conferida (falta o verificador ou a base)']
    extra = ['--pausas', ','.join('%.4f:%.4f' % (p['at'], p['dur']) for p in pausas)] if pausas else []
    r = run([python_base(), '-I', str(script), '--json'] + extra + [arq, str(base)], check=False)
    try:
        j = json.loads(r.stdout.strip().split('\n')[-1])
    except (ValueError, IndexError):
        return [], ['a checagem de sincronia não rodou: %s' % (r.stderr or r.stdout)[-300:].strip()]
    return j.get('problemas', []), j.get('avisos', [])


def broll_cobre_final(arq, pics):
    """B-roll cobrindo a área dele no vídeo final (verificar-final/broll_cobre.py): reprova faixa lisa (barra, fundo
    aparecendo, caixa menor) na tela cheia ou na metade de baixo da tela dividida. Sem B-roll, não roda."""
    trechos = [(p['t0'], p['t1'], p.get('tela', 'cheia')) for p in pics if p.get('kind') == 'broll']
    script = Path(__file__).resolve().parent / 'verificar-final' / 'broll_cobre.py'
    if not trechos:
        return [], []
    if not script.is_file():
        return [], ['B-roll não conferido (falta verificar-final/broll_cobre.py)']
    r = run([python_base(), '-I', str(script), '--json', '--trechos', ','.join('%.2f-%.2f:%s' % x for x in trechos), arq], check=False)
    try:
        j = json.loads(r.stdout.strip().split('\n')[-1])
    except (ValueError, IndexError):
        return [], ['a checagem do B-roll não rodou: %s' % (r.stderr or r.stdout)[-300:].strip()]
    return j.get('problemas', []), j.get('avisos', [])


def emendas_do_corte(pk, pausas=()):
    """Instantes do vídeo final em que dois pedaços da fonte se juntam (trecho tirado, silêncio encurtado, troca de trecho)."""
    out, acc = [], 0.0
    for s in pk['spans'][:-1]:
        acc += s['end'] - s['start']
        out.append(round(acc + sum(p['dur'] for p in pausas if acc >= p['at']), 3))
    return out


def ouvir_final(pr, key, arq, pk, pausas=(), aceitas=()):
    """Escuta do vídeo final (verificar-final/escuta.py): transcreve o áudio pronto com o Whisper local do config
    ("whisper": pasta de um modelo faster-whisper, ou o nome de um) e compara com a legenda. Devolve (problemas, avisos):
    problema = sobra ouvida em cima de emenda, no começo ou colada no fim. É opcional: sem "whisper" no config não roda
    e não diz nada; com ele e sem conseguir ouvir, segue com um aviso."""
    script = Path(__file__).resolve().parent / 'verificar-final' / 'escuta.py'
    modelo = CFG.get('whisper')
    if not modelo or not script.is_file():
        return [], []
    if Path(str(modelo)).expanduser().exists():
        modelo = str(Path(str(modelo)).expanduser())

    def no_final(t):
        return t + sum(p['dur'] for p in pausas if t >= p['at'])
    arq_p = pr.T / 'qa' / (key + '-escuta-palavras.json')
    jsave(arq_p, [{'word': w['word'], 'start': round(no_final(w['start']), 3), 'end': round(no_final(w['end']), 3)} for w in pk['words']])
    cmd = [python_base(), '-I', str(script), '--json', '--palavras', str(arq_p), '--modelo', str(modelo), '--ffmpeg', exe('ffmpeg')]
    emendas = emendas_do_corte(pk, pausas)
    if emendas:
        cmd += ['--emendas', ','.join('%.3f' % e for e in emendas)]
    if aceitas:
        cmd += ['--aceitas', ','.join(str(x) for x in aceitas)]
    r = run(cmd + [arq], check=False)
    try:
        arq_p.unlink()
    except OSError:
        pass
    try:
        j = json.loads(r.stdout.strip().split('\n')[-1])
    except (ValueError, IndexError):
        return [], ['a escuta do vídeo final não rodou: %s' % (r.stderr or r.stdout)[-200:].strip()]
    if j.get('nao_ouvido'):
        return [], ['áudio final não ouvido: %s' % j['nao_ouvido']]
    (pr.T / 'qa' / (key + '-escuta.txt')).write_text(
        'OUVIDO: %s\n\nLEGENDA: %s\n\nigualdade %.2f | emendas (s): %s\n%s' % (
            j.get('ouvido', ''), ' '.join(w['word'] for w in pk['words']), j.get('igualdade', 0), ' '.join('%.1f' % e for e in emendas) or 'nenhuma',
            ''.join('PROBLEMA: %s\n' % x for x in j.get('problemas', [])) + ''.join('AVISO: %s\n' % x for x in j.get('avisos', []))), encoding='utf-8')
    return ['escuta: ' + x for x in j.get('problemas', [])], ['escuta: ' + x for x in j.get('avisos', [])]


def rosto_da_abertura(arq, sem_rosto=(), aceita=False):
    """Rosto da abertura (verificar-final/rosto.py): confere se quem está na tela nos primeiros 3 s do vídeo final é
    quem mais aparece no corte, com o modelo de reconhecimento do config ("sface": o arquivo
    face_recognition_sface_2021dec.onnx, do OpenCV Zoo). Devolve (problemas, avisos): problema = outro rosto na tela por
    1 s ou mais dentro da abertura. É opcional: sem "sface" no config não roda e não diz nada; com ele e sem conseguir
    conferir, segue com um aviso. Os trechos sem_rosto (B-roll) ficam fora. aceita: o corte abre com outra pessoa de
    propósito ("abre_com_outra_pessoa" no edicao.json) e não é conferido."""
    script = Path(__file__).resolve().parent / 'verificar-final' / 'rosto.py'
    modelo = CFG.get('sface')
    if aceita or not modelo or not script.is_file():
        return [], []
    cmd = [python_base(), '-I', str(script), '--json', '--modelo', str(Path(str(modelo)).expanduser()), '--ffmpeg', exe('ffmpeg')]
    if sem_rosto:
        cmd += ['--ignorar', ','.join('%.2f-%.2f' % (a, b) for a, b in sem_rosto)]
    r = run(cmd + [arq], check=False)
    try:
        j = json.loads(r.stdout.strip().split('\n')[-1])
    except (ValueError, IndexError):
        return [], ['a conferência do rosto da abertura não rodou: %s' % (r.stderr or r.stdout)[-200:].strip()]
    if j.get('nao_conferido'):
        return [], ['rosto da abertura não conferido: %s' % j['nao_conferido']]
    return j.get('problemas', []), j.get('avisos', [])


def folha_final(pr, key, arq, dur):
    n = 18
    saida = pr.T / 'qa' / (key + '-final.jpg')
    passo = max(dur / n, 0.2)
    run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', arq, '-vf',
         "select='eq(n,0)+gte(t-prev_selected_t,%.3f)',scale=360:640,tile=6x3:padding=4:color=0x202020" % passo,
         '-fps_mode', 'passthrough', '-frames:v', '1', '-q:v', '4', saida], check=False)
    return saida if saida.is_file() else None


def apagar(arq):
    """Apaga um arquivo. No exFAT do macOS, o nome com acento gravado em NFD é achado pelo nome em NFC (is_file dá
    True), mas apagar pelo NFC falha: nesse caso apaga pelo nome como está no disco (14/12/2026)."""
    arq = Path(arq)
    try:
        arq.unlink()
        return
    except FileNotFoundError:
        alvo = unicodedata.normalize('NFC', arq.name)
        for nome in os.listdir(arq.parent):
            if nome != arq.name and unicodedata.normalize('NFC', nome) == alvo:
                (arq.parent / nome).unlink()
                return
        raise


def guardar_anterior(pr, arq):
    """Move a versão anterior de um final para _trabalho/anteriores (nada de entrega é sobrescrito ou apagado)."""
    arq = Path(arq)
    if not arq.is_file():
        return None
    d = pr.T / 'anteriores'
    d.mkdir(parents=True, exist_ok=True)
    dest = d / ('%s--%s%s' % (arq.stem, time.strftime('%Y%m%d-%H%M%S'), arq.suffix))
    try:
        os.rename(str(arq), str(dest))   # mesma pasta de projeto: troca de nome, sem cópia
    except PermissionError as e:
        em_uso(arq, e)
    except OSError:
        shutil.move(str(arq), str(dest))   # outro disco: copia e apaga
    return dest


def assinatura(plano):
    return hashlib.md5(json.dumps(plano, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()[:12]


COLUNAS_AUTO = ['id', 'bruto_id', 'entregue_em', 'perfil', 'projeto', 'bruto', 'corte', 'titulo', 'abre_com',
                'inicio_no_bruto', 'fim_no_bruto', 'duracao', 'arquivo', 'ok']
COLUNAS_A_MAO = ['post_link', 'postado_em', 'visualizacoes', 'retencao_3s', 'refacoes', 'obs']   # o finalizar não mexe


def registro_cortes():
    return Path(os.environ.get('AMARELO_REGISTRO_CORTES') or CFG.get('registro_cortes') or (CASA / 'registro-cortes.csv')).expanduser()


def registrar_corte(pr, key, out, ok, dur):
    """Uma linha por corte no registro geral (CSV), pelo id: bruto → corte → arquivo → post → métricas.
    Renderizar de novo atualiza as colunas do Editor Amarelo e mantém as preenchidas depois (post, métricas)."""
    pk = pr.pick(key)
    ws = pk.get('words', [])
    linha = {'id': pr.id_corte(key), 'bruto_id': pr.id_bruto(pk['fonte']),
             'entregue_em': datetime.datetime.now().isoformat(timespec='minutes'), 'perfil': pr.pj.get('perfil', ''),
             'projeto': str(pr.P), 'bruto': pr.pj['fontes'][pk['fonte']].get('source', ''), 'corte': key,
             'titulo': pk.get('title', key), 'abre_com': ' '.join(w['word'] for w in ws[:8]),
             'inicio_no_bruto': '%.2f' % pk['spans'][0]['start'] if pk.get('spans') else '',
             'fim_no_bruto': '%.2f' % pk['spans'][-1]['end'] if pk.get('spans') else '',
             'duracao': '%.2f' % dur, 'arquivo': str(out), 'ok': 'sim' if ok else 'não'}
    arq = registro_cortes()
    linhas = []
    if arq.is_file():
        with open(arq, newline='', encoding='utf-8-sig') as f:
            linhas = list(csv.DictReader(f))
    ant = next((l for l in linhas if l.get('id') == linha['id']), None)
    if ant is not None:
        ant.update(linha)
    else:
        linhas.append(dict(linha, **{c: '' for c in COLUNAS_A_MAO}))
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_name(arq.name + '.tmp')
    with open(tmp, 'w', newline='', encoding='utf-8-sig') as f:   # -sig: o Excel abre com acento
        w = csv.DictWriter(f, fieldnames=COLUNAS_AUTO + COLUNAS_A_MAO, extrasaction='ignore')
        w.writeheader()
        w.writerows(linhas)
    os.replace(tmp, arq)
    return arq


def cmd_finalizar(a):
    aplicar_carga(a, 'workers')
    pr = Proj(a.projeto)
    planos = preparar_planos(pr, a.keys)
    reg = pr.T / 'entregas.json'
    entregas = jload(reg) if reg.is_file() else {}
    tudo_ok = True
    for key, (plano, _) in planos.items():
        garantir_base(pr, key)
        extrair_quadros(pr, key)
        garantir_recorte(pr, key, plano)
        Path(plano['out']).parent.mkdir(parents=True, exist_ok=True)
        ant = entregas.get(key)
        if isinstance(ant, str):
            ant = {'out': ant, 'ok': True}
        guardados = []   # (onde estava, onde ficou guardado)
        for velho in dict.fromkeys([(ant or {}).get('out'), plano['out']]):
            if not velho or not Path(velho).is_file():
                continue
            if ant and velho == ant.get('out') and not ant.get('ok'):
                try:
                    apagar(velho)   # render anterior reprovado na checagem: não é entrega, não se guarda
                except PermissionError as e:
                    em_uso(velho, e)
                continue
            g = guardar_anterior(pr, velho)
            if g:
                guardados.append((velho, g))
        t0 = time.time()
        rc, out = rodar_motor(pr, key, ['--workers', str(a.workers), '--com-qa'], pr.T / 'qa' / (key + '-render.log'))
        seg = time.time() - t0
        if rc != 0 or not Path(plano['out']).is_file():
            print('RENDER FALHOU [%s] — veja %s\n%s' % (key, pr.T / 'qa' / (key + '-render.log'), out[-1000:]))
            for velho, g in guardados:   # devolve a versão anterior ao lugar
                if not Path(velho).exists():
                    shutil.move(str(g), velho)
            tudo_ok = False
            continue
        for velho, g in guardados:
            print('   versão anterior guardada: %s' % g)
        qa = re.search(r'QA .*?: (\d+) quadros, (\d+) palavras, faltando (\d+), atrasadas (\d+), fora da área segura (\d+)', out)
        detalhes = [l.strip() for l in out.split('\n') if re.match(r'^\s*(FALTA|ATRASO|FORA DA ÁREA SEGURA)', l) or 'AVISO' in l or 'não bate' in l]
        sem_rosto = [(p['t0'], p['t1']) for p in plano.get('pics', []) if p.get('kind') == 'broll']
        dur, resumo, problemas = conferir(plano['out'], sem_rosto, plano.get('vidY', 0))
        ed = edicoes(pr)[key]
        pe, ae = ouvir_final(pr, key, plano['out'], pr.pick(key), plano.get('pauses', []), ed.get('escuta_aceita', []))
        pf, af = rosto_da_abertura(plano['out'], sem_rosto, ed.get('abre_com_outra_pessoa'))
        ps, as_ = sincronia_final(plano['out'], plano['base'], plano.get('pauses', []))
        pb, ab = broll_cobre_final(plano['out'], plano.get('pics', []))
        problemas += pe + pf + ps + pb
        af = af + as_ + ab
        if not qa:
            problemas.append('a checagem quadro a quadro não rodou')
        elif any(int(x) for x in qa.groups()[2:]):
            problemas.append('checagem: faltando %s, atrasadas %s, fora da área segura %s' % qa.groups()[2:])
        problemas += [d for d in detalhes if 'AVISO' in d or 'não bate' in d]
        f = folha_final(pr, key, plano['out'], dur)
        ok = not problemas
        tudo_ok = tudo_ok and ok
        mb = pr.T / 'base' / (key + '.json')
        entregas[key] = {'id': pr.id_corte(key), 'out': plano['out'], 'ok': ok, 'problemas': problemas,
                         'base': jload(mb).get('feito') if mb.is_file() else None, 'plano': assinatura(plano)}
        jsave(reg, entregas)
        reg_cortes = registrar_corte(pr, key, plano['out'], ok, dur)
        print('\n%s %s — %s' % ('PRONTO ' if ok else 'REVISAR', key, plano['out']))
        print('   id %s (registro de cortes: %s)' % (entregas[key]['id'], reg_cortes))
        print('   %s' % resumo)
        print('   checagem quadro a quadro: %s' % ('%s quadros, %s palavras, faltando %s, atrasadas %s, fora da área segura %s' % qa.groups() if qa else 'não rodou'))
        print('   render em %.0f s (%.1fx o tempo do vídeo), %d Chromes' % (seg, seg / max(dur, 0.1), a.workers))
        for p in problemas:
            print('   PROBLEMA: %s' % p)
        for x in ae + af:
            print('   AVISO: %s' % x)
        for d in detalhes[:25]:
            if 'AVISO' not in d and 'não bate' not in d:
                print('     ' + d)
        if f:
            print('   folha para conferir (18 quadros, 6 por linha): %s' % f)
        if ok and not a.manter_quadros:
            shutil.rmtree(pr.T / 'quadros' / key, ignore_errors=True)
    for lixo in glob.glob(str(pr.T / 'quadros' / 'chrome-prof*')):
        shutil.rmtree(lixo, ignore_errors=True)
    if not tudo_ok:
        print('\nHá cortes para revisar: FALTA/ATRASO/FORA se resolvem no edicao.json (texto que não bate com a fala, destaques colados); rode de novo só esses cortes. Só entregar com tudo zerado.')
        sys.exit(2)
    print('\nTudo zerado. Olhe a(s) folha(s) final(is) antes de entregar; depois escreva o LEIA-ME.md do projeto.')


VIDEOS_BROLL = ('.mp4', '.mov', '.m4v', '.mkv', '.webm')


def cmd_imagens(a):
    """Folhas de contato da gravação e da pasta de B-roll: o agente vê as imagens e escolhe o "de" de cada B-roll."""
    pr = Proj(a.projeto)
    if a.pasta:
        pr.pj['broll'] = str(Path(a.pasta).expanduser().resolve())
        jsave(pr.T / 'projeto.json', pr.pj)
    saida = pr.T / 'imagens'
    saida.mkdir(exist_ok=True)
    videos = []
    for fid, f in pr.pj.get('fontes', {}).items():
        v = f.get('sdr') if f.get('sdr') and Path(f['sdr']).is_file() else f.get('source')
        if v and Path(v).is_file():
            videos.append(('fonte ' + fid, Path(v), None))
    pasta = pr.pj.get('broll')
    if pasta and not Path(pasta).is_dir():
        print('AVISO: a pasta de B-roll não está acessível: %s' % pasta)
    elif pasta:
        for v in sorted(Path(pasta).rglob('*')):
            if v.suffix.lower() in VIDEOS_BROLL and not v.name.startswith('._'):
                videos.append(('broll', v, str(v.relative_to(pasta))))
    if not videos:
        die('nenhum vídeo para mostrar: a fonte não está acessível e não há pasta de B-roll (use --pasta)')
    n = max(4, min(a.n, 48))
    for tipo, v, rel in videos:
        dur = float(run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', v]).stdout.strip() or 0)
        if dur <= 0:
            print('AVISO: sem duração, pulei %s' % v)
            continue
        passo = dur / n
        folha = saida / (slug(v.stem)[:60] + '.jpg')
        if not folha.is_file() or a.refazer:
            colunas = 6 if n > 12 else 4
            run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-ss', '%.3f' % (passo / 2), '-i', v, '-vf',
                 'fps=1/%.4f,scale=320:-2,tile=%dx%d:padding=4' % (passo, colunas, -(-n // colunas)), '-frames:v', '1', '-q:v', '4', folha])
        print('\n%s: %s (%.0f s)' % (tipo, rel or v.name, dur))
        print('  folha: %s' % folha)
        print('  quadros (da esquerda para a direita, linha a linha), em segundos: ' +
              ' '.join('%.0f' % (passo / 2 + k * passo) for k in range(n)))
        if rel:
            print('  no edicao.json: "arquivo": "%s"' % rel)
    print('\nUse no "brolls" do edicao.json: "de" = o segundo do quadro escolhido (B-roll da gravação, sem "arquivo") '
          'ou com "arquivo" (caminho relativo à pasta de B-roll).')


def cmd_folha(a):
    """Folha de contato sob medida, da base ou do final: mais quadros, um trecho só, ou um recorte ampliado
    (ex.: a região de uma TV ao fundo, para ver se dá para ler o que está nela)."""
    pr = Proj(a.projeto)
    entregas = jload(pr.T / 'entregas.json') if (pr.T / 'entregas.json').is_file() else {}
    for key in pr.keys(a.keys):
        if a.de == 'final':
            ent = entregas.get(key)
            arq = Path(ent['out'] if isinstance(ent, dict) else ent) if ent else None
        else:
            arq = pr.T / 'base' / (key + '.mp4')
        if not arq or not arq.is_file():
            print('[%s] sem vídeo %s ainda' % (key, 'final' if a.de == 'final' else 'da base'))
            continue
        dur = float(run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(arq)]).stdout.strip())
        t0 = max(0.0, a.inicio or 0.0)
        t1 = min(dur, a.fim or dur)
        if t1 <= t0:
            die('trecho vazio: --inicio %.1f --fim %.1f (o vídeo tem %.1f s)' % (t0, t1, dur))
        n = a.n or max(12, min(36, int(round((t1 - t0) / 1.5))))
        rec, w, cols = '', 360, 6
        if a.recorte:
            try:
                x0, y0, x1, y1 = [float(v) for v in a.recorte.split(',')]
                assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1
            except (ValueError, AssertionError):
                die('--recorte é "x0,y0,x1,y1" em frações do quadro, ex.: 0.6,0,1,0.5 (metade direita de cima)')
            rec, w, cols = ',crop=iw*%.4f:ih*%.4f:iw*%.4f:ih*%.4f' % (x1 - x0, y1 - y0, x0, y0), 540, 4
        saida = pr.T / 'qa' / ('%s-folha-%s%s.jpg' % (key, a.de, '-recorte' if a.recorte else ''))
        run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-ss', '%.3f' % t0, '-t', '%.3f' % (t1 - t0), '-i', str(arq), '-vf',
             'fps=%.5f%s,scale=%d:-2,tile=%dx%d:padding=4:color=0x202020' % (n / (t1 - t0), rec, w, cols, int(math.ceil(n / float(cols)))),
             '-frames:v', '1', '-q:v', '3', str(saida)])
        print('[%s] folha %s: %d quadros de %.1f a %.1f s (um a cada %.1f s), %d por linha%s — %s' % (
            key, a.de, n, t0, t1, (t1 - t0) / n, cols, ', recorte ' + a.recorte if a.recorte else '', saida))


# ---------------------------------------------------------------- estado / limpar
# ---------------------------------------------------------------- revisar
def tempo_nota(t):
    return '%d:%04.1f' % (int(t) // 60, t % 60)


def faixa_bytes(cabecalho, tamanho):
    """Cabeçalho Range ("bytes=100-199", "bytes=500-", "bytes=-300") → (início, fim) inclusivos, ou None.
    O Chrome só deixa pular para um ponto do vídeo quando o servidor responde a faixa pedida (206)."""
    m = re.match(r'bytes=(\d*)-(\d*)$', (cabecalho or '').strip())
    if not m or tamanho <= 0 or m.groups() == ('', ''):
        return None
    a, b = m.groups()
    if a == '':
        n = int(b)
        return (max(0, tamanho - n), tamanho - 1) if n else None
    ini, fim = int(a), (int(b) if b else tamanho - 1)
    if ini >= tamanho or fim < ini:
        return None
    return ini, min(fim, tamanho - 1)


ASSUNTOS = [   # assunto da nota → padrão no texto sem acento e sem o que está entre aspas (fala citada)
    ('começo do corte', r'comec\w+|abre|abertura|gancho|inicio'),
    ('fim do corte', r'termina\w*|fim|final|fecha a frase|payoff'),
    ('pausa e silêncio', r'pausas?|silencios?|respiros?|gaguej\w+'),
    ('destaque', r'destaques?|palavra grande'),
    ('legenda e texto', r'legendas?|titulos?|fontes?|acentos?|ilegivel|letras?'),
    ('enquadramento e zoom', r'zoom|enquadr\w+|close|rosto|cabeca'),
    ('áudio', r'audio|som|trilha|volume|musica|voz|whoosh|ducking'),
    ('imagem de apoio', r'b-?roll|imagem|imagens|fotos?|cartao|cartoes'),
    ('cor', r'cor|cores|lut|escur[oa]|clar[oa]'),
    ('ritmo e duração', r'ritmo|lent[oa]|rapid[oa]|curto|longo|encurt\w+|estic\w+'),
]


def assuntos_da_nota(texto):
    """Assuntos citados na nota, por palavra. É só uma pista: quem decide se a causa é a mesma é quem lê."""
    x = unicodedata.normalize('NFD', re.sub(r'"[^"]*"|“[^”]*”', ' ', str(texto)).lower()).encode('ascii', 'ignore').decode()
    return [nome for nome, padrao in ASSUNTOS if re.search(r'\b(?:%s)\b' % padrao, x)]


def fila_revisao():
    return Path(os.environ.get('AMARELO_FILA_REVISAO') or CFG.get('fila_revisao') or (CASA / 'fila-revisao.json')).expanduser()


def ler_fila():
    arq = fila_revisao()
    return jload(arq) if arq.is_file() else []


def gravar_fila(itens):
    arq = fila_revisao()
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_name(arq.name + '.tmp')
    jsave(tmp, itens)
    os.replace(tmp, arq)


def atualizar_fila(projeto, notas, titulos, atendidas=()):
    """Espelha as notas abertas de um projeto na fila geral. Nota que saiu do projeto fica como atendida se o id está em
    `atendidas`; senão foi apagada (engano) e sai da fila."""
    abertas = {n['id']: n for n in notas}
    fila = []
    for i in ler_fila():
        if i['projeto'] == projeto and not i.get('atendida_em') and i['id'] not in abertas:
            if i['id'] not in atendidas:
                continue
            i['atendida_em'] = datetime.datetime.now().isoformat(timespec='seconds')
        fila.append(i)
    tem = {i['id'] for i in fila}
    fila += [{'id': n['id'], 'projeto': projeto, 'corte': n['key'], 'titulo': titulos.get(n['key'], n['key']), 't': n['t'],
              'texto': n['texto'], 'quando': n.get('quando', '')} for n in notas if n['id'] not in tem]
    gravar_fila(fila)


def codigo_nota(nid):
    return nid.rsplit('-', 1)[-1]


def cortes_por_assunto(itens):
    """{assunto: [(projeto, corte), ...]} sem repetir corte, na ordem dos ASSUNTOS."""
    por = {}
    for i in itens:
        for s in assuntos_da_nota(i['texto']):
            c = (i.get('projeto', ''), i['corte'])
            if c not in por.setdefault(s, []):
                por[s].append(c)
    return {nome: por[nome] for nome, _ in ASSUNTOS if nome in por}


def pedido_revisao(notas, cortes, antes=()):
    """Notas da revisão → pedido de correção no formato dos PEDIDOS-RAPIDOS (curto e com a prova pedida no fim).
    `antes` são as notas já atendidas da fila: assunto que se repete vem no topo."""
    ordem = [c['key'] for c in cortes]
    titulos = {c['key']: c['title'] for c in cortes}
    por = {}
    for n in notas:
        if n.get('texto', '').strip():
            por.setdefault(n['key'], []).append(n)
    if not por:
        return ''
    keys = sorted(por, key=lambda k: ordem.index(k) if k in ordem else len(ordem))
    agora = cortes_por_assunto([{'corte': k, 'texto': n['texto']} for k in keys for n in por[k]])
    ja = cortes_por_assunto(antes)
    repetidos = ['- %s: %s%s' % (s, ', '.join(c for _, c in cs), '; já corrigido antes em %d corte%s' % (len(ja[s]), 's' * (len(ja[s]) > 1)) if s in ja else '')
                 for s, cs in agora.items() if len(cs) > 1 or s in ja]
    linhas = []
    if repetidos:
        linhas += ['assunto que se repete (em outro corte ou em revisão anterior). antes de corrigir um por um, veja se a causa é uma só e me propõe um conserto único:']
        linhas += repetidos + ['']
    linhas.append('correções da revisão:')
    for k in keys:
        linhas.append('%s ("%s"):' % (k, titulos.get(k, k)))
        for n in sorted(por[k], key=lambda n: n['t']):
            q = ' (quadro: %s)' % n['quadro'] if n.get('quadro') else ''
            cod = ' [%s]' % codigo_nota(n['id']) if n.get('id') else ''
            linhas.append('- aos %s: %s%s%s' % (tempo_nota(n['t']), ' '.join(n['texto'].split()), q, cod))
    linhas.append('')
    if any(n.get('id') for ns in por.values() for n in ns):
        linhas.append('nota atendida sai da lista com: amarelo fila --atendida <código entre colchetes>')
    linhas += ['me mostra o quadro antes e depois de cada mudança.']
    return '\n'.join(linhas)


REVISAR_HTML = r'''<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>Revisão · Editor Amarelo</title>
<style>
body{margin:0;font:15px/1.4 -apple-system,system-ui,sans-serif;background:#111;color:#eee;display:flex;height:100vh}
#lista{width:240px;overflow:auto;border-right:1px solid #333}
#lista div{padding:10px 12px;cursor:pointer;border-bottom:1px solid #222}
#lista div.ativo{background:#ffd400;color:#111}
#lista small{display:block;opacity:.7}
#meio{flex:1;display:flex;align-items:center;justify-content:center;background:#000}
video{max-height:100vh;max-width:100%}
#lado{width:360px;display:flex;flex-direction:column;border-left:1px solid #333}
#ajuda{padding:12px;font-size:13px;opacity:.8;border-bottom:1px solid #333}
kbd{background:#333;border-radius:4px;padding:1px 5px}
#caixa{padding:12px;border-bottom:1px solid #333;display:none}
#caixa textarea{width:100%;height:70px;box-sizing:border-box;background:#222;color:#eee;border:1px solid #555;border-radius:6px;padding:8px;font:inherit}
#notas{flex:1;overflow:auto;padding:0 12px}
.nota{padding:8px 0;border-bottom:1px solid #222;display:flex;gap:8px}
.nota img{width:54px;border-radius:4px;cursor:pointer}
.nota b{color:#ffd400;cursor:pointer}
.botoes{margin-left:auto;display:flex;flex-direction:column;align-items:flex-end}
.nota button{background:none;border:0;color:#888;cursor:pointer}
#rodape{padding:12px;border-top:1px solid #333}
#rodape button{width:100%;padding:10px;background:#ffd400;border:0;border-radius:6px;font-weight:600;cursor:pointer}
</style></head><body>
<div id="lista"></div>
<div id="meio"><video id="v" controls></video></div>
<div id="lado">
 <div id="ajuda"><kbd>N</kbd> pausa e abre a nota no ponto atual · <kbd>Enter</kbd> salva · <kbd>Esc</kbd> desiste ·
 <kbd>espaço</kbd> toca/pausa · <kbd>←</kbd><kbd>→</kbd> 1 quadro · clique no tempo da nota para voltar ao ponto.<br>
 As notas ficam em <code>_trabalho/revisao/</code>; o agente lê o <code>PEDIDO.md</code>.</div>
 <div id="caixa"><div id="ponto"></div><textarea id="texto" placeholder="o que mudar aqui (ditado do Mac: aperte Fn duas vezes)"></textarea></div>
 <div id="notas"></div>
 <div id="rodape"><button id="copiar">Copiar o pedido</button></div>
</div>
<script>
const v=document.getElementById('v'),texto=document.getElementById('texto'),caixa=document.getElementById('caixa');
let cortes=[],atual=null,notas=[],tNota=0;
const fmt=t=>Math.floor(t/60)+':'+(t%60).toFixed(1).padStart(4,'0');
v.addEventListener('focus',()=>v.blur());   // o teclado fica com a página: com o vídeo em foco, Enter e espaço tocavam/pausavam por conta própria
async function carregar(){cortes=await (await fetch('/cortes')).json();notas=await (await fetch('/notas')).json();
 const l=document.getElementById('lista');l.innerHTML='';
 cortes.forEach(c=>{const d=document.createElement('div');d.innerHTML='<b>'+c.key+'</b><small></small>';d.querySelector('small').textContent=c.title;d.onclick=()=>abrir(c.key);d.id='c-'+c.key;l.appendChild(d);});
 if(cortes.length)abrir(cortes[0].key);}
function abrir(k){atual=k;document.querySelectorAll('#lista div').forEach(d=>d.classList.toggle('ativo',d.id==='c-'+k));v.src='/video/'+encodeURIComponent(k);mostrar();}
function mostrar(){const n=document.getElementById('notas');n.innerHTML='';
 notas.filter(x=>x.key===atual).sort((a,b)=>a.t-b.t).forEach(x=>{const d=document.createElement('div');d.className='nota';
  if(x.quadro){const i=document.createElement('img');i.src='/quadro/'+encodeURIComponent(x.quadro);i.onclick=()=>{v.currentTime=x.t};d.appendChild(i);}
  const s=document.createElement('div');const b=document.createElement('b');b.textContent=fmt(x.t);b.onclick=()=>{v.currentTime=x.t;v.pause()};
  s.appendChild(b);s.appendChild(document.createTextNode(' '+x.texto));d.appendChild(s);
  const bs=document.createElement('div');bs.className='botoes';
  [['atendida','já corrigida: sai do pedido e fica no histórico'],['apagar','engano: some da lista e do histórico']].forEach(([r,dica])=>{const b=document.createElement('button');b.textContent=r;b.title=dica;
   b.onclick=async()=>{await fetch('/'+r,{method:'POST',body:JSON.stringify({id:x.id})});notas=await (await fetch('/notas')).json();mostrar();};bs.appendChild(b);});
  d.appendChild(bs);n.appendChild(d);});}
function quadro(){if(v.readyState<2)return null;try{const c=document.createElement('canvas');c.width=270;c.height=Math.round(270*v.videoHeight/v.videoWidth)||480;
 c.getContext('2d').drawImage(v,0,0,c.width,c.height);return c.toDataURL('image/jpeg',0.8);}catch(e){return null}}
function abrirNota(){v.pause();tNota=v.currentTime;caixa.style.display='block';document.getElementById('ponto').textContent=atual+' aos '+fmt(tNota);texto.value='';texto.focus();}
async function salvar(){const t=texto.value.trim();caixa.style.display='none';texto.blur();if(!t)return;
 await fetch('/nota',{method:'POST',body:JSON.stringify({key:atual,t:tNota,texto:t,imagem:quadro()})});notas=await (await fetch('/notas')).json();mostrar();}
document.addEventListener('keydown',e=>{
 if(e.target===texto){if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();salvar();}else if(e.key==='Escape'){caixa.style.display='none';texto.blur();}return;}
 if(e.key==='n'||e.key==='N'){e.preventDefault();abrirNota();}
 else if(e.key===' '){e.preventDefault();v.paused?v.play():v.pause();}
 else if(e.key==='ArrowRight'){e.preventDefault();v.pause();v.currentTime+=1/30;}
 else if(e.key==='ArrowLeft'){e.preventDefault();v.pause();v.currentTime-=1/30;}});
document.getElementById('copiar').onclick=async()=>{const p=await (await fetch('/pedido')).text();await navigator.clipboard.writeText(p);document.getElementById('copiar').textContent=p?'Copiado':'Sem notas';setTimeout(()=>document.getElementById('copiar').textContent='Copiar o pedido',1500);};
carregar();
</script></body></html>'''


def atendidas_da_fila():
    try:
        return [i for i in ler_fila() if i.get('atendida_em')]
    except (OSError, ValueError):
        return []


def gravar_notas(pasta, notas, cortes, projeto=None, atendidas=()):
    """Grava notas.json e PEDIDO.md do projeto e espelha na fila geral. Problema na fila não perde a nota."""
    pasta = Path(pasta)
    jsave(pasta / 'notas.json', notas)
    if projeto:
        try:
            atualizar_fila(projeto, notas, {c['key']: c['title'] for c in cortes}, atendidas)
        except (OSError, ValueError) as e:
            print('AVISO: a nota ficou no projeto, mas não entrou na fila (%s): %s' % (fila_revisao(), e), flush=True)
    p = pedido_revisao(notas, cortes, atendidas_da_fila() if projeto else ())
    (pasta / 'PEDIDO.md').write_text((p + '\n') if p else '', encoding='utf-8')


def servidor_revisao(pasta, cortes, porta=0, projeto=None):
    """Servidor só deste computador (127.0.0.1) para revisar os finais: toca o vídeo e guarda as notas com o tempo e o
    quadro em <pasta>/notas.json, <pasta>/quadros/ e <pasta>/PEDIDO.md. Com `projeto`, também na
    fila geral. Devolve o servidor sem iniciar o laço."""
    import base64
    import http.server
    import threading
    pasta = Path(pasta)
    (pasta / 'quadros').mkdir(parents=True, exist_ok=True)
    arq = pasta / 'notas.json'
    trava = threading.Lock()
    por_key = {c['key']: c for c in cortes}

    def ler():
        return jload(arq) if arq.is_file() else []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def responder(self, corpo, tipo='application/json; charset=utf-8', codigo=200):
            if isinstance(corpo, str):
                corpo = corpo.encode('utf-8')
            self.send_response(codigo)
            self.send_header('Content-Type', tipo)
            self.send_header('Content-Length', str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def arquivo(self, f, tipo):
            tam = f.stat().st_size
            faixa = faixa_bytes(self.headers.get('Range'), tam)
            if self.headers.get('Range') and not faixa:
                self.send_response(416)
                self.send_header('Content-Range', 'bytes */%d' % tam)
                self.end_headers()
                return
            ini, fim = faixa or (0, tam - 1)
            self.send_response(206 if faixa else 200)
            self.send_header('Content-Type', tipo)
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Content-Length', str(fim - ini + 1))
            if faixa:
                self.send_header('Content-Range', 'bytes %d-%d/%d' % (ini, fim, tam))
            self.end_headers()
            with open(f, 'rb') as h:
                h.seek(ini)
                falta = fim - ini + 1
                try:
                    while falta > 0:
                        bloco = h.read(min(1 << 20, falta))
                        if not bloco:
                            break
                        self.wfile.write(bloco)
                        falta -= len(bloco)
                except (BrokenPipeError, ConnectionResetError):   # o navegador desiste da faixa ao pular no vídeo
                    pass

        def do_GET(self):
            from urllib.parse import unquote
            caminho = unquote(self.path.split('?')[0])
            if caminho == '/':
                return self.responder(REVISAR_HTML, 'text/html; charset=utf-8')
            if caminho == '/cortes':
                return self.responder(json.dumps([{'key': c['key'], 'title': c['title']} for c in cortes], ensure_ascii=False))
            if caminho == '/notas':
                return self.responder(json.dumps(ler(), ensure_ascii=False))
            if caminho == '/pedido':
                return self.responder(pedido_revisao(ler(), cortes, atendidas_da_fila() if projeto else ()), 'text/plain; charset=utf-8')
            if caminho.startswith('/video/') and caminho[7:] in por_key:
                return self.arquivo(Path(por_key[caminho[7:]]['out']), 'video/mp4')
            if caminho.startswith('/quadro/'):
                f = pasta / 'quadros' / Path(caminho[8:]).name
                if f.is_file():
                    return self.arquivo(f, 'image/jpeg')
            self.responder('{}', codigo=404)

        def do_POST(self):
            try:
                d = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
            except ValueError:
                return self.responder('{"erro": "json"}', codigo=400)
            atendidas = ()
            with trava:
                notas = ler()
                if self.path == '/nota':
                    if d.get('key') not in por_key or not str(d.get('texto', '')).strip():
                        return self.responder('{"erro": "corte ou texto"}', codigo=400)
                    t = max(0.0, float(d.get('t') or 0))
                    nid = '%s-%06d-%s' % (d['key'], round(t * 1000), os.urandom(3).hex())
                    nota = {'id': nid, 'key': d['key'], 't': round(t, 3), 'texto': str(d['texto']).strip(),
                            'quando': datetime.datetime.now().isoformat(timespec='seconds')}
                    img = str(d.get('imagem') or '')
                    if img.startswith('data:image/jpeg;base64,'):
                        nome = nid + '.jpg'
                        (pasta / 'quadros' / nome).write_bytes(base64.b64decode(img.split(',', 1)[1]))
                        nota['quadro'] = 'quadros/' + nome
                    notas.append(nota)
                elif self.path in ('/apagar', '/atendida'):
                    atendidas = (d.get('id'),) if self.path == '/atendida' else ()
                    notas = [n for n in notas if n.get('id') != d.get('id')]
                else:
                    return self.responder('{}', codigo=404)
                gravar_notas(pasta, notas, cortes, projeto, atendidas)
            self.responder(json.dumps({'ok': True}))

    return http.server.ThreadingHTTPServer(('127.0.0.1', porta), H)


def cmd_revisar(a):
    pr = Proj(a.projeto)
    entregas = jload(pr.T / 'entregas.json') if (pr.T / 'entregas.json').is_file() else {}
    cortes = []
    for k in pr.keys(a.keys):
        ent = entregas.get(k)
        out = ent if isinstance(ent, str) else (ent or {}).get('out')
        if out and Path(out).is_file():
            cortes.append({'key': k, 'title': pr.pick(k)['title'], 'out': out})
        else:
            print('AVISO: %s ainda não tem final; fica fora da revisão.' % k)
    if not cortes:
        die('nenhum corte com final para revisar; rode o finalizar antes.')
    pasta = pr.T / 'revisao'
    try:
        srv = servidor_revisao(pasta, cortes, a.porta, projeto=str(pr.P))
    except OSError as e:
        die('não deu para abrir a porta %d (%s); deixe sem --porta para usar uma livre.' % (a.porta, e.strerror))
    url = 'http://127.0.0.1:%d/' % srv.server_address[1]
    print('REVISÃO: %s  (%d cortes). Ctrl+C encerra.' % (url, len(cortes)))
    print('notas em %s' % (pasta / 'notas.json'), flush=True)   # quem roda em segundo plano precisa do endereço já
    if not a.sem_abrir:
        import webbrowser
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    p = (pasta / 'PEDIDO.md').read_text(encoding='utf-8').strip() if (pasta / 'PEDIDO.md').is_file() else ''
    print('\n' + (p + '\n\npedido em %s' % (pasta / 'PEDIDO.md') if p else 'nenhuma nota.'))


def cmd_fila(a):
    try:
        fila = ler_fila()
    except ValueError as e:
        die('a fila não abriu (%s): %s' % (fila_revisao(), e))
    if a.atendida:
        for cod in a.atendida:
            achou = [i for i in fila if not i.get('atendida_em') and cod in (i['id'], codigo_nota(i['id']))]
            if len(achou) != 1:
                die('código %s: %s.' % (cod, 'nenhuma nota aberta' if not achou else 'mais de uma nota; use o id inteiro: ' + ', '.join(i['id'] for i in achou)))
            i = achou[0]
            pasta = Path(i['projeto']) / '_trabalho' / 'revisao'
            if (pasta / 'notas.json').is_file():
                notas = [n for n in jload(pasta / 'notas.json') if n['id'] != i['id']]
                titulos = {x['corte']: x['titulo'] for x in fila if x['projeto'] == i['projeto']}
                gravar_notas(pasta, notas, [{'key': k, 'title': t} for k, t in titulos.items()], i['projeto'], (i['id'],))
            else:   # projeto apagado ou disco desligado: só a fila muda
                i['atendida_em'] = datetime.datetime.now().isoformat(timespec='seconds')
                gravar_fila(fila)
                print('AVISO: não achei as notas em %s; mudou só a fila. Se for um disco desligado, o PEDIDO.md de lá ainda traz esta nota.' % pasta)
            fila = ler_fila()
            print('atendida: %s aos %s: %s' % (i['corte'], tempo_nota(i['t']), i['texto']))
        return
    proj = str(Path(a.projeto).expanduser().resolve()) if a.projeto else None
    abertas = [i for i in fila if not i.get('atendida_em') and (not proj or str(Path(i['projeto']).resolve()) == proj)]
    if not abertas:
        print('FILA: nenhuma nota aberta.')
        return

    def mostrar(itens):
        for i in itens:
            print('  [%s] %s aos %s: %s  (%s)' % (codigo_nota(i['id']), i['corte'], tempo_nota(i['t']), ' '.join(i['texto'].split()), Path(i['projeto']).name))

    ja = cortes_por_assunto([i for i in fila if i.get('atendida_em')])
    grupos = {s: cs for s, cs in cortes_por_assunto(abertas).items() if len(cs) > 1 or s in ja}
    cortes = len({(i['projeto'], i['corte']) for i in abertas})
    print('FILA: %d nota%s aberta%s em %d corte%s' % (len(abertas), 's' * (len(abertas) > 1), 's' * (len(abertas) > 1), cortes, 's' * (cortes > 1)))
    if grupos:
        print('\nASSUNTO QUE SE REPETE, em outro corte ou em revisão anterior (agrupado por palavra; confira se a causa é uma só antes de corrigir)')
    for s, cs in grupos.items():
        print('%s: %d corte%s agora%s' % (s, len(cs), 's' * (len(cs) > 1), ', %d já corrigido%s antes' % (len(ja[s]), 's' * (len(ja[s]) > 1)) if s in ja else ''))
        mostrar([i for i in abertas if s in assuntos_da_nota(i['texto'])])
    resto = [i for i in abertas if not set(assuntos_da_nota(i['texto'])) & set(grupos)]
    if resto:
        print('\nSEM REPETIÇÃO')
        mostrar(resto)


def cmd_estado(a):
    pr = Proj(a.projeto)
    print('PROJETO: %s  (perfil %s, criado em %s)' % (pr.P, pr.pj.get('perfil'), pr.pj.get('criado')))
    for fid, f in pr.pj['fontes'].items():
        v = f['video']
        print('fonte %s: %s — %dx%d, %s, áudio: %s' % (fid, f['source'], v['width'], v['height'], mmss(v['duration']), f.get('audio', '?')))
    if not (pr.T / 'picks.json').is_file():
        print('sem cortes ainda (falta cortes.json + "amarelo cortar").')
        return
    eds = jload(pr.T / 'edicao.json') if (pr.T / 'edicao.json').is_file() else []
    eds = {e['key']: e for e in eds}
    entregas = jload(pr.T / 'entregas.json') if (pr.T / 'entregas.json').is_file() else {}
    for pk in pr.picks():
        key = pk['key']
        ent = entregas.get(key)
        if isinstance(ent, str):
            ent = {'out': ent, 'ok': True}
        final = Path(ent['out']) if ent else None
        tem_final = bool(final and final.is_file())
        chk = pr.T / 'qa' / (key + '-checagem.txt')
        tem_base = base_ok(pr, key)
        if not tem_final:
            sit = 'SEM FINAL'
        elif not ent.get('ok'):
            sit = 'REVISAR'
        elif not tem_base or (ent.get('base') and jload(pr.T / 'base' / (key + '.json')).get('feito') != ent['base']):
            sit = 'DESATUALIZADO (o corte ou a base mudou depois do render: rode finalizar de novo)'
        elif key in eds and ent.get('plano') and assinatura(montar_plano(pr, eds[key], pk)[0]) != ent['plano']:
            sit = 'DESATUALIZADO (a edição mudou depois do render: rode finalizar de novo)'
        else:
            sit = 'PRONTO'
        print('- %s "%s": %s — %.1f s, fonte %s %s | base %s | edição %s | final %s | checagem: %s' % (
            key, pk['title'], sit, pk['duration'], pk.get('fonte', ''), faixas_fonte(pk),
            'ok' if tem_base else ('rodando' if base_rodando(pr, key) else 'falta'),
            'ok' if key in eds else 'falta',
            final.name if tem_final else 'falta',
            chk.read_text(encoding='utf-8').split('\n')[0] if chk.is_file() else '—'))
        for x in (ent or {}).get('problemas') or []:
            print('     PROBLEMA: %s' % x)
        mb = pr.T / 'base' / (key + '.json')
        if tem_base and mb.is_file():
            te = texto_enquadramento(jload(mb).get('enquadramento'))
            if te:
                print('     %s' % te)
    print('ocupando: _trabalho %.0f MB (quadros %.0f MB, bases %.0f MB)' % (tamanho(pr.T) / 1e6, tamanho(pr.T / 'quadros') / 1e6, tamanho(pr.T / 'base') / 1e6))


def cmd_limpar(a):
    pr = Proj(a.projeto)
    alvos = [pr.T / 'quadros'] + [Path(x) for x in glob.glob(str(pr.T / 'base' / 'work-*'))]
    if a.tudo:
        alvos += [Path(x) for x in glob.glob(str(pr.T / 'base' / '*.mp4'))] + [Path(x) for x in glob.glob(str(pr.T / 'base' / '*.json'))]
        alvos += [Path(x) for x in glob.glob(str(pr.T / 'audio-fonte-*.wav'))] + [Path(x) for x in glob.glob(str(pr.T / 'audio-*.mp3'))]
        alvos += [pr.T / 'anteriores']
    livre, sobrou = 0, []
    for x in alvos:
        if not x.exists():
            continue
        antes = tamanho(x)
        if x.is_dir():
            apagar_pasta(x)
        else:
            try:
                x.unlink()
            except PermissionError as e:
                em_uso(x, e)
        resto = tamanho(x) if x.exists() else 0
        livre += antes - resto
        if resto:
            sobrou.append((x, resto))
    print('limpeza%s: %.0f MB liberados em %s. Ficam: transcrição, cortes, picks, edição, planos e folhas de conferência%s.' % (
        ' completa' if a.tudo else '', livre / 1e6, pr.T, '' if a.tudo else ', bases e áudios (para ajustes)'))
    for x, resto in sobrou:
        print('ATENÇÃO: não consegui apagar tudo em %s (%.0f MB ficaram). Feche o que estiver aberto e rode de novo, ou apague à mão.' % (x, resto / 1e6))
    print('espaço livre no disco do projeto: %.1f GB' % (shutil.disk_usage(str(pr.P)).free / 1e9))


# ---------------------------------------------------------------- configurar / diagnóstico
def cmd_configurar(a):
    f = CASA / 'config.json'
    cfg = jload(f) if f.is_file() else {}
    mudou = False
    chave = a.deepgram
    if chave == '-' or (not any([a.deepgram, a.workers, a.busca, a.mostrar]) and sys.stdin.isatty()):
        chave = input('Cole a chave do Deepgram (Enter para não mudar): ').strip()
    if chave and chave != '-':
        cfg['deepgram_api_key'] = chave.strip()
        mudou = True
    if a.workers:
        cfg['workers'] = int(a.workers)
        mudou = True
    if a.busca:
        cfg['busca_transcricoes'] = str(Path(a.busca).expanduser().resolve())
        mudou = True
    if mudou:
        CASA.mkdir(parents=True, exist_ok=True)
        jsave(f, cfg)
        if not WINDOWS:
            os.chmod(str(f), 0o600)   # a chave fica legível só para o dono do computador
        print('configuração gravada em %s' % f)
    visivel = dict(cfg)
    if visivel.get('deepgram_api_key'):
        visivel['deepgram_api_key'] = '…' + str(visivel['deepgram_api_key'])[-4:]
    print(json.dumps(visivel, ensure_ascii=False, indent=1) if visivel else 'nada configurado ainda em %s' % f)


def cmd_onde(a):
    """O que o agente precisa saber deste computador antes de começar."""
    comando = (CASA / 'amarelo.cmd') if WINDOWS else (CASA / 'amarelo')
    print('Editor Amarelo %s' % VERSAO)
    print('comando: %s%s' % (comando, '' if comando.is_file() else ' (não instalado: use este arquivo com o Python)'))
    print('pasta do usuário: %s' % CASA)
    print('ferramenta: %s' % TK)
    for nome, arq in (('manual (formatos de cortes.json e edicao.json)', TK / 'MANUAL.md'),
                      ('aprendizados (ler antes de cada trabalho)', CASA / 'aprendizados.md')):
        print('%s: %s%s' % (nome, arq, '' if arq.is_file() else ' (ainda não existe)'))
    print('perfis (use --perfil NOME no iniciar quando a descrição bater com o dono do vídeo; senão, sem --perfil):')
    vistos = set()
    for d in (CASA / 'perfis', TK / 'perfis'):
        for arq in (sorted(d.glob('*.json')) if d.is_dir() else []):
            if arq.stem in vistos or arq.name.startswith('.'):
                continue
            vistos.add(arq.stem)
            try:
                p = jload(arq)
            except (ValueError, OSError) as e:
                print('  %-12s ARQUIVO COM ERRO (%s): %s' % (arq.stem, e, arq))
                continue
            extras = [x for x in ('LUT' if p.get('lut') else '', ('entrega em %s' % p['entregas']) if p.get('entregas') else '',
                                  ('%d regras' % len(p['regras'])) if p.get('regras') else '') if x]
            print('  %-12s %s%s%s' % (arq.stem, p.get('nome', ''), (' — usar quando: ' + p['quando']) if p.get('quando') else '',
                                      (' [' + ', '.join(extras) + ']') if extras else ''))
    print('perfis novos: um arquivo .json em %s (modelo e campos no manual)' % (CASA / 'perfis'))


def _versao(args):
    try:
        r = subprocess.run([str(x) for x in args], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)
        return ((r.stdout or '') + (r.stderr or '')).strip().splitlines()[0][:90] if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, IndexError):
        return None


def cmd_diagnostico(a):
    print('Editor Amarelo %s' % VERSAO)
    print('ferramenta: %s' % TK)
    print('pasta do usuário: %s%s' % (CASA, '' if (CASA / 'config.json').is_file() else ' (sem config.json)'))
    print('sistema: %s %s %s — Python %s (%s)' % (platform.system(), platform.release(), platform.machine(), platform.python_version(), sys.executable))
    falta = []

    def linha(nome, ok, texto):
        print('  %-5s %-18s %s' % ('ok' if ok else 'FALTA', nome, texto))
        if not ok:
            falta.append(nome)

    f = achar_exe('ffmpeg')
    v = _versao([f, '-hide_banner', '-version']) if f else None
    if v:
        encs = subprocess.run([f, '-hide_banner', '-encoders'], capture_output=True, text=True, encoding='utf-8', errors='replace').stdout
        m = re.search(r'ffmpeg version n?(\d+)\.', v)
        velho = bool(m) and int(m.group(1)) < 7
        falhas = [x for x in ('libx264', 'libmp3lame') if (' %s ' % x) not in encs] + (['versão 7 ou mais nova'] if velho else [])
        linha('ffmpeg', not falhas, '%s — %s%s' % (v, f, (' — sem: ' + ', '.join(falhas)) if falhas else ''))
    else:
        linha('ffmpeg', False, 'não encontrado' if not f else 'não roda: %s' % f)
    f = achar_exe('ffprobe')
    v = _versao([f, '-hide_banner', '-version']) if f else None
    linha('ffprobe', bool(v), '%s — %s' % (v, f) if v else 'não encontrado')
    f = achar_exe('node')
    v = _versao([f, '--version']) if f else None
    m = re.match(r'v(\d+)', v or '')
    linha('node', bool(m) and int(m.group(1)) >= 22, '%s — %s' % (v, f) if v else 'não encontrado (precisa do 22 ou mais novo)')
    f = achar_exe('chrome')
    v = _versao([f, '--version']) if f else None
    linha('Chrome de render', bool(v), '%s — %s' % (v, f) if v else ('não roda: %s' % f if f else 'não encontrado'))
    try:
        m = Path(os.environ.get('MOTOR_AMARELO') or CFG.get('motor') or (TK / 'motor'))
        pecas = [m / 'render.mjs', m / 'engine.html', m / 'node_modules' / 'puppeteer-core' / 'package.json',
                 m.parent / '_fontes' / 'Montserrat[wght].ttf', m.parent / '_fontes' / 'PlayfairDisplay-Italic[wght].ttf']
        sem = [str(x) for x in pecas if not x.is_file()]
        linha('motor do estilo', not sem, str(m) if not sem else 'faltando: ' + ', '.join(sem))
    except OSError as e:
        linha('motor do estilo', False, str(e))
    pasta_sfx, tabela_sfx = sfx()
    sem = [x['f'] for x in (tabela_sfx or {}).values() if not Path(pasta_sfx, x['f']).is_file()] if pasta_sfx else []
    linha('efeitos sonoros', bool(pasta_sfx) and not sem, (pasta_sfx or 'não encontrados') + (' — faltando: ' + ', '.join(sem) if sem else ''))
    py = CFG.get('python_base') or sys.executable
    teste_cv = [py, '-c', 'import cv2, numpy; cv2.FaceDetectorYN; print("OpenCV", cv2.__version__, "numpy", numpy.__version__)']
    v = _versao(teste_cv)
    if v:
        linha('base 9:16', True, '%s — %s' % (v, py))
    else:
        try:
            r = subprocess.run(teste_cv, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
            erro = ((r.stderr or r.stdout or '').strip().splitlines() or ['sem resposta'])[-1][:200]
        except (OSError, subprocess.SubprocessError) as e:
            erro = str(e)[:200]
        dica = ''
        if WINDOWS and 'DLL' in erro:
            dica = (' — no Windows isso costuma ser falta do "Microsoft Visual C++ Redistributable" '
                    '(https://aka.ms/vs/17/release/vc_redist.x64.exe) ou, nas edições N do Windows, do "Media Feature Pack"')
        linha('base 9:16', False, 'OpenCV ou numpy não carregam em %s: %s%s' % (py, erro, dica))
    if CFG.get('enquadramento') == 'padcut':
        linha('enquadramento', False, MSG_PADCUT)
    else:
        mod = TK / 'enquadramento' / 'modelos' / 'face_detection_yunet_2023mar.onnx'
        linha('enquadramento', mod.is_file(), str(TK / 'enquadramento'))
    tem_chave = bool(os.environ.get('DEEPGRAM_API_KEY') or CFG.get('deepgram_api_key') or
                     (CFG.get('env_file') and 'DEEPGRAM_API_KEY=' in Path(CFG['env_file']).read_text(encoding='utf-8', errors='replace')
                      if CFG.get('env_file') and Path(CFG['env_file']).is_file() else False))
    print('  %-5s %-18s %s' % ('ok' if tem_chave else 'FALTA', 'chave do Deepgram',
                              'guardada' if tem_chave else 'crie em https://console.deepgram.com e rode: amarelo configurar --deepgram SUA_CHAVE'))
    print('  %-5s %-18s %s' % ('ok', 'render', '%d Chromes em paralelo (%d núcleos)' % (WORKERS, os.cpu_count() or 0)))
    if falta:
        print('\nFALTA: %s. Rode o instalador de novo.' % ', '.join(falta))
        sys.exit(1)
    if not a.teste:
        print('\nInstalação ok%s. Para editar um vídeo de teste inteiro (1 a 2 min, sem custo): amarelo diagnostico --teste'
              % ('' if tem_chave else ', mas sem a chave do Deepgram não há transcrição'))
        return
    teste_completo(a.manter, a.estilo)


def teste_completo(manter=False, estilo='amarelo'):
    """Edita um vídeo sintético de 7 s de ponta a ponta (sem transcrição paga): prova ffmpeg, OpenCV, Node, Chrome,
    fontes, motor, efeitos sonoros, volume e a checagem quadro a quadro neste computador."""
    d = Path(tempfile.mkdtemp(prefix='amarelo-teste-'))
    P, video = d / 'projeto', d / 'fonte-teste.mp4'
    eu = [sys.executable, str(Path(__file__).resolve())]
    t0 = time.time()

    def passo(nome, args, espera):
        t = time.time()
        r = subprocess.run(eu + args, capture_output=True, text=True, encoding='utf-8', errors='replace',
                           env=dict(os.environ, PYTHONIOENCODING='utf-8',
                                    AMARELO_REGISTRO_CORTES=str(d / 'registro-cortes.csv')))   # não é entrega: fica fora do registro do usuário
        ok = r.returncode == 0 and espera in r.stdout
        print('  %-5s %-10s %.0f s' % ('ok' if ok else 'FALHA', nome, time.time() - t), flush=True)
        if not ok:
            print('\n--- saída de "%s" ---\n%s\n%s' % (nome, r.stdout[-3000:], r.stderr[-1500:]))
            print('\nTESTE FALHOU no passo "%s". A pasta do teste ficou em %s para conferir.' % (nome, d))
            sys.exit(1)
        return r.stdout

    print('\nteste completo em %s' % d, flush=True)
    # quadro fixo com textura e panorâmica lenta: o testsrc2 animado tem partes que se mexem sozinhas e o verificador
    # as lê como tremor do enquadramento
    run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i',
         'testsrc2=s=1400x800:r=30:d=0.04,loop=loop=-1:size=1,trim=duration=7,setpts=N/30/TB,crop=1280:720:20+t*12:40',
         '-f', 'lavfi', '-i', 'sine=f=220:d=7', '-ac', '2', '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p',
         '-c:a', 'aac', '-shortest', video])
    frase = 'Este é um teste do Editor Amarelo. Tudo certo por aqui.'.split()
    palavras = [{'word': re.sub(r'[.,]', '', w).lower(), 'punctuated_word': w, 'start': round(0.4 + i * 0.5, 2),
                 'end': round(0.4 + i * 0.5 + 0.42, 2), 'confidence': 1.0, 'speaker': 0} for i, w in enumerate(frase)]
    (P / '_trabalho').mkdir(parents=True)
    jsave(P / '_trabalho' / 'transcricao-fonte-teste.json', {
        'metadata': {'duration': 7.0, 'request_id': 'teste-sem-custo'},
        'results': {'channels': [{'alternatives': [{'words': palavras}]}],
                    'utterances': [{'start': 0.4, 'end': palavras[-1]['end'], 'speaker': 0, 'transcript': ' '.join(frase)}]}})
    passo('iniciar', ['iniciar', str(video), '-p', str(P), '--perfil', 'padrao', '--estilo', estilo], 'reaproveitada')
    jsave(P / '_trabalho' / 'cortes.json', [{'key': 'teste', 'title': 'Teste de instalação',
                                             'spans': [{'a': 0.4, 'de': 'Este é um teste', 'ate': 'certo por aqui.'}]}])
    passo('cortar', ['cortar', '-p', str(P)], 'picks.json ok')
    passo('base', ['base', '-p', str(P), '--carga', 'leve'], 'base ok')
    if estilo == 'laranja':   # B-roll de outro arquivo, com imagem bem diferente da fonte, para a folha provar que ele entrou
        broll = d / 'broll-teste.mp4'
        run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'mandelbrot=s=1280x720:r=30', '-t', '3',
             '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', broll])
        foto = d / 'foto-teste.png'   # foto em pé na tela dividida: tem de cobrir a metade de baixo
        run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'mandelbrot=s=600x1200', '-frames:v', '1', foto])
        ed = {'blocos': [{'t': 0.0, 'cima': 'Este é um', 'grande': 'Teste'},
                         {'t': 2.0, 'cima': 'do Editor', 'grande': 'Amarelo.', 'check': True}],
              'cartoes': [{'t': 3.6, 'antes': ['Tudo certo'], 'grande': 'por aqui.'}],
              'brolls': [{'t': 1.0, 'ate': 2.0, 'de': 0.5, 'arquivo': str(broll), 'clarao': True},
                         {'t': 2.2, 'ate': 3.0, 'arquivo': str(foto), 'tela': 'dividida'}]}
    else:
        ed = {'blocos': [{'t': 0.0, 'cima': 'Este é um', 'grande': 'Teste', 'tipo': 'serifa'},
                         {'t': 2.0, 'cima': 'do Editor', 'grande': 'Amarelo.', 'tipo': 'larga'}],
              'cartoes': [{'t': 3.6, 'digitado': ['Tudo certo', 'por aqui.']}]}
    jsave(P / '_trabalho' / 'edicao.json', [dict({'key': 'teste', 'nome': '01 - Teste de instalação', 'pasta': 'REELS'}, **ed)])
    passo('previa', ['previa', '-p', str(P)], 'prévia ok')
    saida = passo('finalizar', ['finalizar', '-p', str(P), '--carga', 'leve'], 'PRONTO')
    for l in saida.splitlines():
        if 'x1920' in l or 'checagem quadro a quadro' in l or 'render em' in l:
            print('       ' + l.strip())
    print('\nTESTE OK em %.0f s: este computador edita no estilo %s de ponta a ponta.' % (time.time() - t0, estilo))
    if manter:
        print('pasta do teste mantida: %s' % d)
    elif not apagar_pasta(d):
        print('aviso: a pasta do teste não saiu inteira; apague à mão: %s' % d)


# ---------------------------------------------------------------- linha de comando
def cmd_parada(a):
    """Hook de parada do agente (cabeçalho do agente): sai com 2 e a lista se um corte do trabalho ficou REVISAR.
    Passa por aqui para usar o Python da instalação em qualquer sistema. Erro do hook nunca bloqueia."""
    import importlib.util
    try:
        spec = importlib.util.spec_from_file_location('sem_revisar', str(Path(__file__).resolve().parent / 'hooks' / 'sem-revisar-ao-parar.py'))
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
        codigo = hook.main()
    except Exception:
        codigo = 0
    sys.exit(codigo)


def main():
    for fluxo in (sys.stdout, sys.stderr):   # acentos e ✂ também no terminal do Windows
        try:
            fluxo.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    if sys.flags.ignore_environment:   # instalado: os Pythons que este chama também ignoram PYTHONHOME/PYTHONPATH do sistema
        for nome in ('PYTHONHOME', 'PYTHONPATH', 'PYTHONSTARTUP'):
            os.environ.pop(nome, None)
    if sys.flags.no_user_site:   # idem para pacotes instalados com "pip install --user" em outro Python 3.12
        os.environ['PYTHONNOUSERSITE'] = '1'
    ap = argparse.ArgumentParser(prog='amarelo', description='Editor Amarelo: reels no estilo amarelo.')
    sub = ap.add_subparsers(dest='cmd')

    def novo(nome, fn, ajuda):
        p = sub.add_parser(nome, help=ajuda)
        p.set_defaults(fn=fn)
        if nome not in ('iniciar', 'configurar', 'diagnostico', 'onde', 'parada', 'fila'):
            p.add_argument('-p', '--projeto', required=True)
        return p

    p = novo('iniciar', cmd_iniciar, 'cria o projeto: áudio, transcrição e texto')
    p.add_argument('videos', nargs='+')
    p.add_argument('-p', '--projeto', help='pasta do projeto (padrão: pasta de entregas do perfil ou ao lado do vídeo)')
    p.add_argument('--perfil', help='nome de um perfil (padrão: padrao)')
    p.add_argument('--estilo', choices=ESTILOS, help='estilo da edição (padrão: o do perfil, ou amarelo)')
    p.add_argument('--broll', help='pasta com vídeos de B-roll para o estilo laranja')
    p.add_argument('--nome', help='nome curto do projeto')
    p.add_argument('--canal', choices=['esquerdo', 'direito', 'ambos'], help='força o canal do áudio')
    p.add_argument('--retranscrever', action='store_true')
    p = novo('palavras', cmd_palavras, 'palavras da fonte com tempo')
    p.add_argument('inicio', type=float)
    p.add_argument('fim', type=float)
    p.add_argument('--fonte')
    p = novo('buscar', cmd_buscar, 'acha na transcrição os trechos sobre um assunto (por significado, não só palavra)')
    p.add_argument('consulta')
    p.add_argument('-k', type=int, default=5)
    p.add_argument('--fonte')
    novo('cortar', cmd_cortar, 'cortes.json -> picks.json + falas')
    p = novo('falas', cmd_falas, 'falas do corte no tempo do corte')
    p.add_argument('keys', nargs='*')
    p.add_argument('--palavras', action='store_true', help='uma por uma, com tempo')
    p = novo('base', cmd_base, 'base 9:16 com close no rosto + quadros')
    p.add_argument('keys', nargs='*')
    p.add_argument('--refazer', action='store_true')
    p.add_argument('--paralelo', type=int, default=2)
    p.add_argument('--carga', choices=CARGAS, help='leve = um por vez em prioridade baixa (o dono está usando o computador); total = processador liberado')
    p.add_argument('--rosto-h-min', type=float, help='ignora rostos menores que isto (fração da altura), ex. 0.18')
    p.add_argument('--rosto-cx-min', type=float)
    p.add_argument('--rosto-cx-max', type=float, help='ignora rostos à direita disto (0–1), ex. 0.68')
    p.add_argument('--sem-filtro-rosto', action='store_true')
    p = novo('_base', cmd__base, argparse.SUPPRESS)
    p.add_argument('keys', nargs=1)
    p = novo('previa', cmd_previa, 'planos + conferência dos textos + folha de prévia')
    p.add_argument('keys', nargs='*')
    p = novo('finalizar', cmd_finalizar, 'render + checagem + conferência')
    p.add_argument('keys', nargs='*')
    p.add_argument('--workers', type=int, default=WORKERS)
    p.add_argument('--manter-quadros', action='store_true')
    p.add_argument('--carga', choices=CARGAS, help='leve = um por vez em prioridade baixa (o dono está usando o computador); total = processador liberado')
    novo('estado', cmd_estado, 'situação do projeto')
    p = novo('revisar', cmd_revisar, 'abre os finais no navegador; N marca uma nota no ponto (vira o PEDIDO.md)')
    p.add_argument('keys', nargs='*')
    p.add_argument('--porta', type=int, default=0, help='porta local (padrão: uma livre)')
    p.add_argument('--sem-abrir', action='store_true', help='não abre o navegador sozinho')
    p = novo('fila', cmd_fila, 'notas abertas do revisar em todos os projetos, juntas por assunto')
    p.add_argument('-p', '--projeto', help='só as notas deste projeto')
    p.add_argument('--atendida', nargs='+', metavar='CODIGO', help='tira a nota do pedido e guarda no histórico')
    p = novo('folha', cmd_folha, 'folha de contato sob medida (mais quadros, trecho ou recorte ampliado)')
    p.add_argument('keys', nargs='*')
    p.add_argument('--de', choices=['base', 'final'], default='base')
    p.add_argument('--n', type=int, help='quantos quadros (padrão: um a cada 1,5 s, de 12 a 36)')
    p.add_argument('--inicio', type=float)
    p.add_argument('--fim', type=float)
    p.add_argument('--recorte', help='x0,y0,x1,y1 em frações do quadro; amplia só essa região')
    p = novo('imagens', cmd_imagens, 'folhas de contato da gravação e da pasta de B-roll (estilo laranja)')
    p.add_argument('--pasta', help='pasta com vídeos de B-roll (fica guardada no projeto)')
    p.add_argument('--n', type=int, default=24, help='quadros por vídeo (4 a 48, padrão 24)')
    p.add_argument('--refazer', action='store_true')
    p = novo('limpar', cmd_limpar, 'apaga o cache de quadros')
    p.add_argument('--tudo', action='store_true', help='apaga também bases, áudios e versões anteriores (só depois da aprovação)')
    p = novo('configurar', cmd_configurar, 'guarda a chave da transcrição (Deepgram) e mostra a configuração')
    p.add_argument('--deepgram', help='chave da API do Deepgram ("-" para digitar)')
    p.add_argument('--workers', type=int, help='Chromes em paralelo no render')
    p.add_argument('--busca', help='pasta do projeto busca-transcricoes (ativa o comando buscar)')
    p.add_argument('--mostrar', action='store_true')
    novo('onde', cmd_onde, 'pastas, perfis, manual e aprendizados deste computador')
    novo('parada', cmd_parada, 'uso interno: hook de parada do agente (lê o evento do Claude Code na entrada)')
    p = novo('diagnostico', cmd_diagnostico, 'confere a instalação')
    p.add_argument('--teste', action='store_true', help='edita um vídeo de teste inteiro (sem custo)')
    p.add_argument('--manter', action='store_true', help='não apaga a pasta do teste')
    p.add_argument('--estilo', choices=ESTILOS, default='amarelo', help='estilo do vídeo de teste')
    a = ap.parse_args()
    if not getattr(a, 'fn', None):
        ap.print_help()
        sys.exit(1)
    a.fn(a)


if __name__ == '__main__':
    main()
