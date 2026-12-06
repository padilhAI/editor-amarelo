#!/bin/zsh
# Deixa o Editor Amarelo trabalhando enquanto você dorme (hábito da Lauren Tan: pedir antes de dormir, revisar a prova de manhã).
# Uso:  noite.sh "/caminho/do/video.mp4" "pedido" [perfil] [pasta-do-projeto]
#   ex.: noite.sh "$HOME/Movies/aula.mp4" "3 reels da aula, sem dados de clientes" padrao
# O Mac fica acordado (caffeinate) só enquanto o agente trabalha. Nada é publicado: o agente para na entrega com a checagem.
# De manhã: abra o LEIA-ME.md da pasta do projeto e assista aos reels; o log fica em ~/Movies/editor-amarelo-noite/.
set -u
video="${1:?falta o caminho do vídeo}"; pedido="${2:?falta o pedido}"; perfil="${3:-${AMARELO_PERFIL:-padrao}}"; projeto="${4:-}"
[ -f "$video" ] || { echo "Não achei o vídeo: $video (o SSD está conectado?)"; exit 1; }
logs="$HOME/Movies/editor-amarelo-noite"; mkdir -p "$logs"
quando=$(date +%Y-%m-%d_%H%M); log="$logs/$quando.jsonl"
texto="$pedido
Vídeo: \"$video\". Perfil $perfil.${projeto:+ Use a pasta de projeto -p \"$projeto\".}
Trabalho de madrugada: ninguém vai acompanhar. Vá até a entrega com a checagem passada; não publique nem envie nada."
echo "Começou às $(date +%H:%M). Log: $log"
caffeinate -i claude -p "$texto" --agent editor-amarelo --permission-mode auto --output-format stream-json --verbose > "$log" 2>&1
codigo=$?
/usr/bin/python3 - "$log" "$logs/$quando-resumo.txt" <<'PY'
import json, sys
res = ''
for l in open(sys.argv[1], errors='ignore'):
    try: d = json.loads(l)
    except Exception: continue
    if d.get('type') == 'result': res = d.get('result') or ''
open(sys.argv[2], 'w').write(res or '(sem resumo: veja o log)')
print(res[:2000])
PY
osascript -e "display notification \"Terminou (saída $codigo). Resumo em editor-amarelo-noite.\" with title \"Editor Amarelo\"" 2>/dev/null
exit $codigo
