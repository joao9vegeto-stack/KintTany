# Launcher Cosmos

Arte procedural original, sem nenhum arquivo do jogo.

- `cosmos.metal`: o céu (nebulosa, estrelas, constelação de Pégaso, meteoros, toque), em dois passos de GPU, o segundo com o brasão em relevo. `cosmos-test.cpp` roda o mesmo arquivo na CPU.
- `theme.inc`: as páginas (principal, configurações, última partida, arquivos, avisos) sobre o modelo do host.
- `paint.h`: formas suavizadas e texto CoreText; os contadores do jogo também usam.
- `prepare.py`: aplica o modelo e as páginas ao host fixado; `sky.py` (chamado no fim de `ssss-dedicated-metal/prepare.py`) liga o céu ao laço do launcher.

`ssss-display-request.txt` no perfil: resolução (0-4: 480, 720, 1080, 1440, 2160), FPS (0-2: 30, 60, 120), HDR, contador técnico, formato (3), contador simples. O host lê no JOGAR.
`ssss-last-session.txt`: resumo da última partida, escrito pelo apresentador (`ssss-dedicated-metal/play-stats.h`).
