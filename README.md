# AscensionRecomp: God of War: Ascension nativo no iPhone

**Linha atual:** M10 · **Branch:** `claude/busy-lovelace-r4ma63` · **Atualizado em:** 02/01/2027

Recompilação estática de God of War: Ascension (PS3, `NPUA80918`, versão 1.12)
para iPhone. O código PowerPC e SPU do jogo é traduzido para C/C++ e compilado
para ARM64 antes da instalação. Não há JIT.

## Onde estamos

**O jogo já desenha no iPhone.** Em 02/01/2027, num iPhone com A19 Pro, ele
mostrou o logotipo da Santa Monica e a tela de ajuste de brilho. É a primeira
imagem real do jogo num aparelho neste projeto.

| Etapa | iPhone (Metal) | Linux (Vulkan, mesmo código do jogo) |
|---|---|---|
| Logotipo e tela de brilho | Sim | Sim |
| Vídeo de abertura | Som com tela preta no build testado; correção ainda não testada no aparelho | Sim, inteiro |
| Menu principal em 3D, perfil e save | Não testado | Sim |
| Primeira fase com o Kratos | Não testado | Desenha em tempo real |
| Jogador no controle | Não | Ainda não alcançado |
| 30 quadros por segundo estáveis | Não | Não |

Nada disso significa "jogável". O que falta está em
[Causa, correção, estágio e objetivos](docs/M10-ESTADO-E-OBJETIVOS.md).

## Por que mais de 400 builds nunca mostraram imagem

Os trabalhos que o jogo entrega aos SPUs não terminavam, e sem eles quase nada
chega à GPU. O jogo cria e altera código SPU enquanto roda, e esse código não
existe para ser traduzido antes. Nas primeiras fases não havia como executá-lo.
Depois houve, sobre um runtime incompleto. Do M8.11 em diante o próprio app
proibia, e o build falhava se alguém retirasse a proibição.

A prova foi feita com o mesmo jogo: com o bloqueio, 2 desenhos e tela preta; sem
ele, a tela de brilho aparece. Detalhes, com arquivo e linha, no
[documento do M10](docs/M10-ESTADO-E-OBJETIVOS.md#1-por-que-nunca-renderizou).

## Build

O workflow é `.github/workflows/m10-ios-first-frame.yml`. Ele só dispara com
mudanças em `ios/m10/`, `ios/ARGameFolderStore.*`, `tools/m10_*`,
`.github/patches/m10/` ou nele mesmo. Documentação não dispara build.

| Job | O que comprova |
|---|---|
| `ios` | O jogo inteiro compila e linka para ARM64, e o IPA é gerado |
| `macos-smoke` | O código real do jogo inicia num Mac ARM64, até onde dá sem os dados |
| `host` | Shaders e Metal desenham, e o app mostra um quadro no simulador |

CI verde não prova que o jogo funciona no iPhone. Isso só o aparelho prova.

Secrets necessários: `GOWA_ELF_TOKEN` (leitura do repositório privado do ELF) e
`IPA_PASSWORD` (o IPA é publicado num ZIP criptografado).

## Usar no iPhone

1. Instale o IPA pelo LiveContainer. Ele não é assinado.
2. Toque em **Escolher pasta NPUA80918**, a que tem `PARAM.SFO` e `USRDIR`.
3. Toque em **Importar GOWA.ELF**, o 1.12 descriptografado. O app confere o hash.
4. Toque em **Iniciar**.

Se algo der errado, `m10-log.txt` e `m10-ultimo-quadro.ppm` ficam na pasta do app.

## Regras do projeto

- Jogo, ELF, chaves, firmware e código traduzido não entram neste repositório,
  que é público. Versões antigas ainda têm código traduzido em `runtime/`;
  a recomendação é tornar o repositório privado.
- Nenhum atalho específico de cena e nenhum contador artificial.
- Só é "comprovado" o que foi visto: imagem na tela, log do aparelho ou teste.

## Bases usadas

- [gowa-pc](https://github.com/RichardFontoura/gowa-pc) e
  [o runtime dele](https://github.com/RichardFontoura/ps3recomp), em versões fixas
- [ps3recomp original](https://github.com/sp00nznet/ps3recomp)
- [Ascension-R](https://github.com/rigaz29/Ascension-R), candidato para a fase de desempenho
- FFmpeg 7.1.1 (LGPL), só para os vídeos do jogo

Os documentos M0 a M9 são histórico: veja o [índice](docs/README.md).
