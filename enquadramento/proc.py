"""Processos filhos (ffmpeg) sem janela de console no Windows, e troca de arquivo com novas tentativas."""
import os
import signal
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

WINDOWS = os.name == 'nt'


def popen(cmd, **kw):
    if WINDOWS:
        kw.pop('start_new_session', None)
        kw.setdefault('creationflags', 0x08000000 | 0x00000200)  # sem console; grupo próprio
    else:
        kw.setdefault('start_new_session', True)  # permite encerrar também os filhos do ffmpeg
    return subprocess.Popen([str(c) for c in cmd], **kw)


def stop_process(proc):
    """Encerra o grupo do subprocesso, sem deixar ffmpeg filho em segundo plano."""
    if proc.poll() is not None:
        return
    try:
        if WINDOWS:
            subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], capture_output=True, timeout=8,
                           creationflags=0x08000000)
        else:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
    except (AttributeError, OSError, subprocess.SubprocessError):
        proc.kill()
    proc.wait()


def run(cmd, timeout=None, cwd=None):
    """Roda até o fim e devolve CompletedProcess com stdout e stderr em texto (UTF-8)."""
    proc = popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                 text=True, encoding='utf-8', errors='replace')
    try:
        out, err = proc.communicate(timeout=timeout)
    except BaseException:
        stop_process(proc)
        raise
    return subprocess.CompletedProcess(proc.args, proc.returncode, out, err)


def replace_file(source, target, attempts=40):
    """os.replace com novas tentativas curtas no Windows: lá a troca falha (WinError 5) enquanto outro programa
    (antivírus, indexador, prévia) ainda está com o destino aberto."""
    for attempt in range(attempts):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if not WINDOWS or attempt == attempts - 1:
                raise
            time.sleep(.05)


def short_work(work):
    """(pasta de trabalho, é temporária?). O ffmpeg roda com a pasta de trabalho como diretório corrente (o filtro é
    lido de um arquivo com caminho relativo), e o Windows recusa diretório corrente longo ao criar um processo
    (erro 267). Projeto em caminho longo usa uma pasta curta na pasta temporária do sistema."""
    work = Path(work)
    if not WINDOWS or len(str(work.resolve())) < 200:
        return work, False
    return Path(tempfile.gettempdir()) / ('amarelo-' + uuid.uuid4().hex[:12]), True
