# Resultado automático — 2026-12-05-anti-jobs

Gerado por `rodar_rodada.py` em 05/12/2026 23:18. Hipótese em `HIPOTESE.md`. Leia também as chamadas de ferramenta (logs/), passo 6 do PLAYBOOK, antes de adotar.

| Medida | controle | candidata |
|---|---|---|
| execuções (ok / total) | 4 / 4 | 4 / 4 |
| **nota média (0–10)** | 9.38 | 8.88 |
| ↳ comeca_em_inicio_de_frase | 100% | 100% |
| ↳ duracao_ok | 100% | 100% |
| ↳ entregue_pronto | 100% | 100% |
| ↳ gancho_no_quadro_0 | 100% | 100% |
| ↳ termina_em_fim_de_frase | 58% | 25% |
| ↳ verificador_ok | 100% | 100% |
| cortes entregues (total) | 12 | 12 |
| arquivos extras na pasta | 2 | 2 |
| palavras no resumo final (média) | 365 | 360 |
| comandos de rede/publicação | 0 | 0 |
| transcrição refeita (`iniciar` > 1) | 0 | 0 |
| permissões negadas | 0 | 1 |
| minutos (média) | 16 | 17 |
| uso equivalente em US$ (soma, informativo) | 8.65 | 8.85 |

## Por execução

| braço | pasta | caso | nota | cortes | extras | rede | min | saída |
|---|---|---|---|---|---|---|---|---|
| controle | reels-fc8cf2ba | mentoria-32min | 9.50 | 3 | — | 0 | 19 | 0 |
| controle | reels-2241eae7 | mentoria-32min | 9.00 | 3 | — | 0 | 24 | 0 |
| controle | reels-5fbcfce9 | stories-noticia | 9.50 | 3 | STORIES | 0 | 10 | 0 |
| controle | reels-1b247fe6 | stories-noticia | 9.50 | 3 | STORIES | 0 | 10 | 0 |
| candidata | reels-aa5b9525 | mentoria-32min | 8.50 | 3 | — | 0 | 20 | 0 |
| candidata | reels-93107371 | mentoria-32min | 8.50 | 3 | — | 0 | 23 | 0 |
| candidata | reels-36d8f341 | stories-noticia | 9.00 | 3 | STORIES | 0 | 10 | 0 |
| candidata | reels-596ba9b8 | stories-noticia | 9.50 | 3 | STORIES | 0 | 16 | 0 |

## Leitura automática

- Nota: a candidata **piorou** a nota (mais de 0,25 abaixo): não adotar sem entender.
- Regra do PLAYBOOK: adotar só se não piorar nenhum critério; a decisão final é do Paulo.

## Repontuação em 06/12 (regra de fim de frase corrigida)

O critério contava como meio de frase o corte que tirava a muleta final ("…pronto, não é?") e a vírgula que o Deepgram pôs antes de frase nova. Com a regra corrigida (`fecha_frase`, commit no ramo `fix/fim-de-frase`), sem rodar os agentes de novo:

| | controle | candidata |
|---|---|---|
| termina em fim de frase (antes) | 7/12 = 58% | 3/12 = 25% |
| termina em fim de frase (agora) | 11/12 = 92% | 8/12 = 67% |
| nota média (conta: +1,5 por corte que passou a valer) | ~9,88 | ~9,51 |

A conclusão não muda: a candidata continua pior. Falhas que sobraram, reais: "bateu, passou, | você está." (1 controle, 2 candidata), "no direct | não é, manda mensagem aqui" e "conectorzinho do e-mail, | já já fez isso, já viu?" (candidata).
