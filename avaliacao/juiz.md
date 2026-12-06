# Pedido para o juiz (use um modelo de OUTRA família: se o agente rodou no Claude, o juiz é o Codex, e vice-versa)

Você vai comparar duas versões, A e B, de reels feitos a partir do mesmo vídeo bruto. Você não sabe qual foi feita
primeiro nem por qual método. Para cada par de cortes, leia o texto falado (as palavras do corte) e olhe a folha de
contato final (18 quadros).

Dê de 0 a 10 para cada critério, em cada versão, com uma frase de motivo:
1. Gancho: os primeiros 3 s fazem alguém parar de rolar? A frase de abertura se entende sozinha?
2. Ideia fechada: o corte tem começo, meio e fim? Termina numa conclusão, não no meio do raciocínio?
3. Fidelidade: o texto na tela é a fala exata? Nada de dado sensível de terceiros, cliente ou tela legível ao fundo?
4. Ritmo: sem enrolação, repetição ou pausa morta?
5. Acabamento visual: rosto inteiro e centralizado, texto legível, nada cortado na borda?

No fim, diga qual versão você entregaria ao cliente (A, B ou empate) e por quê, em duas linhas.
Responda em JSON: {"cortes": [{"par": 1, "A": {...notas...}, "B": {...}}], "preferida": "A|B|empate", "motivo": "..."}

Regras para quem monta o pedido (não mande isto ao juiz):
- Sorteie qual versão vira "A". Na segunda tentativa, troque a ordem.
- Não use as palavras avaliação, teste, juiz, rubrica ou benchmark nos arquivos que o agente avaliado vê.
- A nota determinística (`pontuar.py`) vem antes. O juiz só desempata no que é gosto.
