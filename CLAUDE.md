# KintTany: o que qualquer sessão precisa saber

Port nativo de God of War: Ascension (PS3) para iPhone por recompilação estática.
Estado, objetivos e histórico da não renderização: `docs/M10-ESTADO-E-OBJETIVOS.md`.

- Alvo: iPhone 17 Pro, sem JIT, 30 fps estáveis. Sem atalhos específicos de cena.
- Repositório **público**: nunca entram ELF, código traduzido, dados do jogo, shaders
  extraídos dele, capturas de SPU, tokens nem IPA sem senha.
- O código vivo são os patches em `.github/patches/m10/`, `ios/m10/` e `tools/m10_*`.
  Os documentos M0 a M9 são históricos.

## Lições que valem para todos os ports

### 1. Shaders: descobrir e montar antes, guardar na pasta do app
Compilar um shader no meio do quadro trava o jogo. Em qualquer port:

1. Compilar fora da thread de desenho, em paralelo.
2. Gravar em `Documents/shaders` (visível no app Arquivos, sobrevive à limpeza de
   cache) o shader já traduzido **e uma lista dos pipelines pedidos**: par de shaders,
   estado de desenho, layout de vértices e formato do alvo. Só o shader não basta,
   porque o pipeline também custa caro.
3. Na abertura, montar a lista inteira em segundo plano com prioridade baixa; o que o
   jogo pedir agora passa na frente.
4. Gravar cada pipeline novo na hora em que aparece, para valer mesmo se o app morrer.
5. Pôr a versão do tradutor no nome do arquivo, para uma mudança invalidar o antigo.

Isso elimina **travadas**. Não aumenta o fps de uma cena já montada.

### 2. SPU: conferir o que ainda cai no interpretador
Jobs copiam trechos de código para endereços escolhidos em execução, e uma tradução
por endereço fixo não os alcança: eles rodam interpretados, sem erro nenhum, só muito
devagar. Procurar as tabelas de trechos no ELF e traduzi-los como independentes de
posição (`scripts/lift_spu_fragments.py --tables`). O que restar aparece em
`SPU_PIC_CAPTURE` (no iPhone, `Documents/m10-spu-pendentes.txt`; contém código do
jogo, é privado). `tools/m10_spu_fragments.txt` guarda só os offsets.

### 3. ARM não herda os atalhos de x86
Um `#ifdef __SSE__` com versão escalar no `#else` funciona e é lento em todo iPhone.
Cada rotina vetorial precisa da versão NEON, testada contra a de referência.

### 4. Variável `_Thread_local` é chamada de função no iOS
No Linux é um acesso direto. Nada de TLS no caminho de cada desvio, chamada ou acesso
à memória: o campo vai no contexto da CPU emulada.

### 5. Filas de trabalho não podem dividir thread por conta fixa
Um job longo atrasa todas as filas que moram na mesma thread. Medir por fila.

### 6. Medir antes de concluir
Separar CPU gasta de tempo **esperando**: um perfil de CPU não mostra a espera, e é
ela que costuma limitar o quadro. Amostrar a pilha da thread principal responde rápido.
E reproduzir no Linux primeiro: se o defeito aparece lá, não é do Metal nem do iPhone.

### 7. Estado gráfico desconhecido tem de aparecer no log
Um `default:` silencioso vira defeito visual sem pista. Casos reais: fator de mistura
por cor constante virava `ONE` (brilho estourado), textura 3D de correção de cor era
lida como 2D (imagem sem azul), e um passe que lê o próprio alvo lia memória vazia
(menu de pausa preto). Para achar o passe culpado: `RSX_ENGINE_PASS_DUMP` com
`RSX_ENGINE_PASS_DUMP_WHEN=<arquivo>`, e comparar com um quadro bom.

### 8. Mais paralelismo que o console é risco, não ganho garantido
Uma thread por fila de SPU (18) fez o jogo pedir memória de vídeo inexistente e
travar; com 6, como no PS3, não. Mudança de concorrência exige repetir a mesma
corrida várias vezes antes de ir para o aparelho.

### 9. A cópia da DMA de SPU tem de parecer inteira para a GPU
O PS3 entrega linhas de 128 bytes de uma vez. O jogo deixa um "pare aqui" no começo de
cada linha da fila de comandos e a sobrescreve quando os comandos ficam prontos. Com
`memcpy`, a GPU emulada lia o começo novo e o resto velho, pulava para um quadro antigo e
esperava para sempre: travava cerca de 1 entrada de fase em 8. Copiar da última linha
para a primeira, com os 16 bytes iniciais por último e barreiras (`spu_put_copy`).
Para testar este tipo de corrida, **alargar a janela de propósito** (`SPU_PUT_TEAR`): o que
levava dez entradas de fase para aparecer passa a travar em segundos.

### 10. O código SPU traduzido precisa de um segundo passo
O tradutor gera uma função por bloco e guarda os 128 registradores em memória.
`tools/spu_optimize.py` (no patch do ps3recomp) põe os registradores em variáveis locais e
troca a volta ao despachante por salto direto. Ganho medido com o jogo sozinho no Linux:
**só cerca de 8% de CPU** nas threads de SPU (o custo do runtime caiu quase à metade, mas cada
bloco ainda carrega e grava registradores demais na entrada e na saída). No iPhone o ganho ainda não foi medido. Juntar num
corpo só as funções que formam um laço (`--fuse`, desligado) passou no teste diferencial, mas
rendeu só uns 4% numa medição, com 40% mais código. Toda mudança nele passa por `spu_optimize_diff.py`, que executa o original e o
otimizado com as mesmas entradas e compara registradores e memória.
O clang do Xcode pode cair em recursão infinita com esse código: compilar com o clang 19 no
Linux, com alvo arm64, reproduz a queda sem gastar um run.

### 11. Ler a imagem da GPU pode ser parte do jogo
Ascension faz MLAA nos SPUs: copia o quadro para a memória principal no meio do desenho.
Evitar a cópia quebra o efeito. O que dá para fazer é mandar o trabalho à GPU cedo, para ela
andar junto com a CPU, e ler sem esperar o que só serve ao quadro seguinte (exposição).

### 12. Medir com o jogo sozinho na máquina
O SDL captura o SIGTERM, então `kill` e `pkill` comuns **não encerram o jogo**: usar `-9` e
conferir com `pgrep`. Dois jogos ao mesmo tempo já estragaram medições e esgotaram a memória.
Ao comparar duas versões, alternar A, B, A, B.
