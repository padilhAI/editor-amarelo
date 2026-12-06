#!/bin/bash
# Instalação DESTA máquina (cópia de desenvolvimento): o agente chama a ferramenta direto desta pasta, com o
# local.json daqui (motor do SSD, efeitos sonoros do pacote comprado, enquadramento pelo Pad Cut AI instalado).
# Rodar de novo sempre que agente/editor-amarelo.md mudar.
#   - cria ~/.editor-amarelo/amarelo apontando para esta pasta (é o caminho que o texto do agente usa);
#   - cria ~/.editor-amarelo/aprendizados.md, perfis/ e luts/ se não existirem;
#   - copia as instruções do agente para as duas contas do Claude Code, com model: opus (o validado aqui).
# O pacote para outras pessoas é outra coisa: pacote/empacotar.py.
set -e
AQUI="$(cd "$(dirname "$0")" && pwd)"
CASA="$HOME/.editor-amarelo"
mkdir -p "$CASA/perfis" "$CASA/luts"
cat > "$CASA/amarelo" <<LANCADOR
#!/bin/sh
# Editor Amarelo nesta máquina: cópia de desenvolvimento (gerado por $AQUI/instalar.sh).
exec /usr/bin/env python3 "$AQUI/amarelo.py" "\$@"
LANCADOR
chmod 755 "$CASA/amarelo"
echo "comando: $CASA/amarelo -> $AQUI/amarelo.py"
if [ ! -f "$CASA/aprendizados.md" ]; then
  if [ -f "$AQUI/aprendizados.md" ]; then mv "$AQUI/aprendizados.md" "$CASA/aprendizados.md"; else
    printf '# Aprendizados do Editor Amarelo\n\nPreferências gerais que o dono do trabalho passou ao corrigir cortes. O agente lê este arquivo antes de cada trabalho e trata cada linha como regra.\n\nFormato: `- AAAA-MM-DD — regra. Motivo: por quê. (de onde veio: projeto/corte)`\n\n## Regras\n\n(nenhuma ainda)\n' > "$CASA/aprendizados.md"
  fi
  echo "aprendizados: $CASA/aprendizados.md"
fi
for CONTA in "$HOME/.claude" "$HOME/.claude-conta2"; do
  [ -d "$CONTA" ] || continue
  mkdir -p "$CONTA/agents"
  sed 's/^model: inherit$/model: opus/' "$AQUI/agente/editor-amarelo.md" > "$CONTA/agents/editor-amarelo.md"
  echo "agente instalado: $CONTA/agents/editor-amarelo.md ($(grep -m1 '^model:' "$CONTA/agents/editor-amarelo.md"))"
done
