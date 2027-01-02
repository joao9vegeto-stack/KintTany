# M10: causa, correção, estágio e objetivos

Atualizado em 02/01/2027. Este documento vale mais que qualquer `.md` de M0 a M9.

## 1. Por que nunca renderizou

O workflow antigo (`ascension-recomp-m0.yml`) teve 498 execuções entre 15 e 28
de outubro de 2026, 205 delas verdes. Nenhuma mostrou uma imagem do jogo.

**A causa, em uma frase: os trabalhos que o jogo entrega aos SPUs não terminavam,
e sem eles quase nada chega à GPU para ser desenhado.**

Ascension monta e altera pequenos programas SPU na memória enquanto roda. Eles
não existem no ELF na forma final, então a tradução prévia não os cobre. O port
de PC que funciona executa esses trechos com um interpretador. Interpretar não
é JIT, portanto é permitido no iOS.

### O que cada fase fez com isso

| Fase | Runs | O que impedia a imagem |
|---|---|---|
| M0 a M7.94 | até cerca de 405 | O caminho completo ainda não existia: ferramentas, Metal com cenas sintéticas, início do PPU e montagem dos arquivos. O jogo chegava aos SPUs sem ter como executar o código criado em tempo de execução |
| M7.95 a M8.10 | cerca de 406 a 433 | O interpretador entrou, mas sobre um runtime antigo, remendado por substituição de texto e sem as correções de SPURS do port de PC. Os seis trabalhadores SPU começavam e não terminavam. No M8.10 foram só 2 desenhos |
| M8.11 a M8.19 | cerca de 434 a 486 | Para ser "100% nativo", o app **proibiu** o interpretador. A partir daí, a imagem era impossível |
| M9 | 487 a 507 | Trocou para a base certa, mas não gerava um app nem tinha saída para a tela |

Ou seja, os mais de 400 builds não falharam todos pelo mesmo erro de código, mas
pararam no mesmo lugar. Corrigir shaders, texturas ou Metal não mudava nada,
porque quase nenhum desenho chegava até eles.

### O bloqueio do M8.11

| Onde | O que fazia |
|---|---|
| `ios/ARProbeApp.m:1565-1568` | Desligava `SPU_INTERP_UNLIFTED` e ligava `ASCENSION_SPU_NATIVE_ONLY` |
| `tools/m812_spurs2_policy_runtime.py:117` | Com essa opção ligada, não executava o código que o jogo altera na memória |
| `tools/m772_build_ios.py:468` e `:506` | **Reprovava o build** se alguém retirasse a proibição |
| `tools/m819_interp_default_on.py` | Tentou religar o interpretador, mas mudou só a primeira opção; a segunda continuou bloqueando |

### A prova

O mesmo jogo, com os mesmos dados, no Linux, em 02/01/2027:

| Configuração | Máximo de desenhos por quadro | Resultado |
|---|---|---|
| M10 | 179 | Logotipo e tela de brilho |
| Só `SPU_INTERP_UNLIFTED` desligado | 262 | Também chega à tela de brilho |
| Os dois caminhos desligados, como no M8.11 em diante | **2** | **Tela preta, e para aos 23 s com um trabalho SPU suspenso** |

A terceira linha repete o sintoma dos relatórios do iPhone: 2 desenhos e tela
preta no M8.10; nenhum desenho e 1.382.478 falhas de código SPU no M8.12. Ela
também mostra que o caminho decisivo, até essa tela, é o do código alterado na
memória, justamente o que o M8.19 não religou.

Limite da prova: o teste reproduz o bloqueio sobre o runtime atual. As falhas do
runtime antigo, entre M7.95 e M8.10, foram deduzidas dos relatórios da época e
não foram reproduzidas uma a uma.

### Por que demorou tanto para aparecer

- **Contadores de progresso artificiais.** `tools/m818_render_unblock.py` somava
  métricas de trabalho que não tinha acontecido. Os relatórios do aparelho
  pareciam avançar.
- **Testes sintéticos.** Os marcos M4 e M5 provaram triângulos e texturas criados
  pelo próprio app, não pelo jogo.
- **CI verde com erro escondido.** No M9, o run `40785668566` foi marcado como
  sucesso com a mesma falha de link que o seguinte mostrou.

### A linha M9 também não mostraria imagem

O M9 trocou para um port de PC que funciona, o que foi a decisão certa, mas:

- não linkava: pedia o `AppKit`, que só existe no Mac;
- não tinha o tradutor de shaders, e o motor de desenho depende dele;
- no iOS, desenhava numa textura que nunca ia para a tela;
- não tinha app, pasta do jogo, configuração nem IPA;
- o áudio "mudo" nunca avisava o jogo para continuar, o que travaria o início.

## 2. A correção

| Problema | O que o M10 fez |
|---|---|
| Trabalhos SPU que não terminavam | Runtime do port de PC que funciona, com o interpretador só para o que não pode ser traduzido antes. O build reprova se o bloqueio voltar |
| Base remendada | Port e runtime em versões fixas, com patches pequenos em `.github/patches/m10/` |
| Nada ia para a tela | App UIKit com uma camada Metal de verdade, entregue ao motor do jogo |
| Sem shaders | glslang e SPIRV-Cross compilados para iOS, traduzindo os shaders do jogo para Metal |
| Texturas DXT | Convertidas quando a GPU do iPhone não as lê |
| Áudio | Saída pelo sistema de som do iOS, com o aviso de tempo de que o jogo depende |
| Versão digital tratada como disco | Montagem como título instalado, `NPUA80918` |
| Três listas perdidas na cópia para o iPhone | O app confere os arquivos, avisa o que falta e fornece as listas |
| Vídeo de abertura travava | FFmpeg estático para o MPEG-2 do jogo |
| Relatórios enganosos | Todos os números vêm do runtime, e o quadro real é salvo em arquivo |

### O que ainda travou depois da primeira imagem

No primeiro teste com imagem, a tela ficou preta depois do ajuste de brilho. A
causa era o vídeo de abertura sem decodificador, não o Metal. A mesma sequência
foi reproduzida no Linux, com o decodificador desligado: tela preta com 124 a
128 desenhos por quadro e depois parada. No iPhone foram 124 a 128 também.

A revisão do Metal encontrou ainda defeitos reais que apareceriam adiante:

- uma textura de profundidade criada a cada leitura e nunca liberada;
- limpezas de tela perdidas quando havia superfícies de tamanhos diferentes;
- cópias, limpezas parciais e gravações que só existiam na versão Vulkan;
- leitura de superfícies em outro formato passando pela CPU, com a GPU parada.

As correções estão no commit `d3025b3`, em compilação e teste quando este
documento foi escrito. **Ainda não foram verificadas no iPhone.**

## 3. Estágio atual

**Fase: o jogo chega à primeira fase no iPhone. Faltam desempenho e confirmação visual.**

Visto no iPhone (A19 Pro, iOS 26, LiveContainer), nos builds 14 e 15: abertura,
menu, pausa e o Kratos acorrentado, desenhado em tempo real, a cerca de 12
quadros por segundo, com iluminação errada e vários defeitos gráficos.

Corrigido depois desses builds e conferido no Linux, ainda sem teste no iPhone:

- brilho estourado, falta de azul, textura 3D lida como 2D e menu de pausa preto;
- opções de unidade de textura que o motor ignorava sem avisar;
- código SPU reescrito depois da tradução: registradores em variáveis locais,
  desvios diretos e rotinas NEON;
- trabalho enviado à GPU em partes, em vez de só quando o jogo pede a imagem;
- vértices lidos por atributo, e não mais um a um.

O jogo faz a suavização de bordas nos SPUs: no meio de cada quadro ele copia a
imagem pronta para a memória principal. Essa espera pela GPU é parte do jogo.

### Próximos passos, em ordem

1. Confirmar no iPhone a iluminação e a pausa com um build posterior ao 17.
2. Comparar no log o tempo de `spurs-kern-*`, `rsx-draw` e das esperas da GPU.
3. Atacar o maior dos três.
4. Chegar ao controle do jogador e jogar o primeiro trecho.
5. Atacar o desempenho, avaliando a migração para o Ascension-R, que declara
   mais de 30 quadros por segundo no PC com este mesmo ELF. O app, o Metal e os
   controles do M10 foram feitos para ser reaproveitados.

## 4. Objetivos do port

O alvo abaixo foi definido no início do projeto (`HANDOFF-M0.md`) e continua valendo.

| Objetivo | Critério para dizer que foi alcançado | Hoje |
|---|---|---|
| Nativo no iPhone 17 Pro | ARM64, sem JIT, sem emulador completo | Alcançado, com uma exceção: o código SPU criado em tempo de execução é interpretado |
| Fiel ao original | Cenas comparadas com o RPCS3, sem atalhos por cena | Comparação não iniciada |
| **30 quadros por segundo reais e estáveis** | Medidos no aparelho, durante o jogo, em sessões longas | Longe: cerca de 12 na primeira fase (build 15) |
| 60 quadros por segundo | Meta secundária, só depois dos 30 estáveis | Não iniciado |
| Nada proprietário em público | Jogo, ELF e código traduzido fora do repositório | Parcial: falta tratar os arquivos antigos em `runtime/` |

Do que foi pedido durante o M10, também fazem parte do alvo:

- funcionar pelo LiveContainer, com a pasta do jogo escolhida no aparelho e sem
  criar cópias dela;
- controles na tela bons de usar, além de controle físico;
- sair do jogo pelo próprio app;
- diagnóstico que mostre o que aconteceu de verdade.

**Pronto, para este projeto, é:** instalar no iPhone, abrir, jogar a campanha do
começo ao fim a 30 quadros por segundo estáveis, com imagem e som corretos e
saves confiáveis.

## 5. Regras aprendidas

1. Imagem do jogo na tela vale mais que qualquer contador.
2. Nunca somar métrica de trabalho que não aconteceu.
3. Falha de build ou de teste não pode virar sucesso no CI.
4. Antes de culpar o Metal, reproduzir no Linux com os mesmos dados.
5. Uma trava de segurança do build também precisa ser questionada: foi uma delas
   que manteve o defeito principal vivo.
