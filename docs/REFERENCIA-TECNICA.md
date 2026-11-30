# Decisão de arquitetura

## O que cada referência prova

| Referência | Evidência útil para Wolverine | O que não transportar |
| --- | --- | --- |
| [Gears of War 2 Android](https://github.com/santiquiroz/gears-of-war-2-pc-port/tree/master/android) | ReXGlue recompila o XEX em C++, mantém os dados fora do app e integra runtime, SDL e Xenos/Vulkan. A etapa de recompilação gera fontes locais. | Atividade Java, SAF Android, caminhos Android, configuração, endereços, patches e UI de Gears. |
| [Skate 3 iOS](https://github.com/andrewnakas/skate3-ios-setup) | Port UE3 para iOS em ARM64 com ReXGlue, Vulkan e MoltenVK estático; o SDK tem alvo iOS e bundle nativo. | Pastas do jogo, title update, patches, shaders, controles e renderer de Skate 3. |
| [NFSMW iOS](https://github.com/bep1s69/nfsmw-ios) | Outro Xbox 360 ReXGlue no iOS, com patches específicos de plataforma e renderer Metal próprio. | Renderer, shaders, rotinas, configuração e patches exclusivos de NFSMW. |
| [Unleashed Recompiled iOS](https://github.com/DevZer0D4Y/UnleashedRecompilediOS) | Separação do executável e assets do jogo e padrões de instalação/controles iOS. | XenonRecomp/XenosRecomp e HLSL gerado: não são o runtime ReXGlue escolhido para este port. |
| [XOWUE anterior](https://github.com/joao9vegeto-stack/KintTany/tree/XOWUE) | Mesmo XEX, hash já conhecido, histórico de boot e critérios para provar a passagem do último vídeo ao menu; ícone e marca do Wolverine. | Runtime Xenia customizado, backend Vulkan antigo, saída XenonRecomp e patches de link específicos daquela implementação. |
| [XMOW-nx (mesmo jogo)](https://github.com/ramonDias07/XMOW-nx) | Mapa ReXGlue específico do Wolverine, com 387 entradas manuais e `setjmp`/`longjmp`; documenta lacunas descobertas por chamadas indiretas, tabelas e código de cauda. | O próprio projeto avisa que continua em desenvolvimento; usa outro SHA-XEX, gerador/fork e Deko3D. Não prova compatibilidade com este XEX nem com iOS. |

## Implementação escolhida

1. ReXGlue SDK andrewnakas/rexglue-skate3, commit 68d11470a0500f6b15f7426d90999ee73aba7b6c, registrado em sdk.lock. Essa revisão declara versão 0.8.1.19 e inclui o caminho iOS no runtime.
2. Recompilação AOT do default.xex para ARM64; fontes geradas em generated/default/, sempre locais.
3. Runtime ReXGlue estático e backend Xenos/Vulkan.
4. MoltenVK estático para iOS, com a biblioteca ios-arm64 ligada ao runtime, sem loader Vulkan dinâmico.
5. Bundle iOS próprio. O launcher permanece visível sem o jogo e libera a inicialização quando encontra um `default.xex` XEX2 em Documents/game. O caminho vem de Foundation para contornar `HOME` virtualizado; logs `XOWUE2iOS.log` e `XOWUE2iOS-stderr.log` ficam visíveis em Documents; cache permanece no sandbox.
6. O patch pós-codegen traduz as barreiras PPC para ARM64, dá ao `isync` um ISB real e reduz os `db*cyc` a uma barreira de compilador, sem usar ISB como atraso. O patch falha se encontrar qualquer `REX_UNIMPLEMENTED` e valida todas as fontes antes de gravar. FPSCR e patches de fluxo do runtime antigo ficam fora até confirmação de que ReXGlue precisa deles.

As observações de travamento e os pontos de instrumentação da execução anterior estão em [XOWUE-ANTERIOR.md](XOWUE-ANTERIOR.md). Os endereços antigos servem para localizar evidência no mesmo XEX; nenhuma escrita de memória ou desvio de fluxo foi transplantado.

A revisão do SDK usada em Gears 2 não tem o alvo iOS demonstrado pelo projeto Skate 3. Mantemos uma única revisão do SDK em vez de misturar arquivos de runtime incompatíveis.

## Diagnóstico do log e correção em andamento

O log mais recente confirma:

- O XEX correto carrega e a tabela guest usa o intervalo de código `0x822A0000-0x83273BC4`.
- O primeiro resumo registra apenas um frame/swap, com `color=0`; logo depois, dois `bctrl` recebem alvo zero nos retornos `0x8236D7A0` e `0x8236D7C0`.
- O processo é suspenso pelo iOS após isso. Não há evidência de avanço ao menu. Esse resultado não aponta orientação, launcher ou demora de shader como causa.

A correção agora usa o mapa de funções do projeto específico `ramonDias07/XMOW-nx`: 387 funções manuais, mais os endereços UE3 `setjmp=0x82E98B20` e `longjmp=0x82E98800`. Os dois endereços manuais já presentes nesta branch aparecem também no mapa de referência. O ReXGlue fixado nesta branch aceita inclusões/configurações de funções e esses handlers no manifesto.

Há uma limitação que não vou mascarar: o projeto de referência fixa outro SHA-256 de XEX (`2f987f7b…`), enquanto esta branch fixa `b5afa6ff…`. O intervalo de código observado coincide, mas isso não prova que cada byte nem cada limite de função coincida. Por isso `tools/validate_xowue2_codegen_config.py` confere quantidade, alinhamento, intervalo e presença de todos os símbolos no AOT; o build não pode passar com o mapa ignorado. A próxima execução no iPhone precisa confirmar que somem os `bctrl` em zero, há múltiplos swaps e aparecem writes coloridos. Até essa evidência, não há declaração de que o jogo esteja corrigido.

A referência também documenta que o próprio Wolverine exigiu várias rodadas de busca de funções ausentes e de correções de fluxo; ela avisa que o port Switch continua em desenvolvimento. Isso serve como evidência de engenharia específica do jogo, não como prova de que o mapa já funciona no XEX desta branch nem de que os patches de Switch devam ser copiados. O passe `patch_local_regs` fica fora deste ajuste: a linha do tempo da referência associa uma primeira tela preta a esse passe, então adicioná-lo sem auditoria seria repetir uma mudança especulativa. O patch Vulkan já existente continua apenas como correção independente do caminho de transferências; o log atual prova que ele não destrava a CPU.
