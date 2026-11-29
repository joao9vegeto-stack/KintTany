# Decisão de arquitetura

## O que cada referência prova

| Referência | Evidência útil para Wolverine | O que não transportar |
| --- | --- | --- |
| [Gears of War 2 Android](https://github.com/santiquiroz/gears-of-war-2-pc-port/tree/master/android) | ReXGlue recompila o XEX em C++, mantém os dados fora do app e integra runtime, SDL e Xenos/Vulkan. A etapa de recompilação gera fontes locais. | Atividade Java, SAF Android, caminhos Android, configuração, endereços, patches e UI de Gears. |
| [Skate 3 iOS](https://github.com/andrewnakas/skate3-ios-setup) | Port UE3 para iOS em ARM64 com ReXGlue, Vulkan e MoltenVK estático; o SDK tem alvo iOS e bundle nativo. | Pastas do jogo, title update, patches, shaders, controles e renderer de Skate 3. |
| [NFSMW iOS](https://github.com/bep1s69/nfsmw-ios) | Outro Xbox 360 ReXGlue no iOS, com patches específicos de plataforma e renderer Metal próprio. | Renderer, shaders, rotinas, configuração e patches exclusivos de NFSMW. |
| [Unleashed Recompiled iOS](https://github.com/DevZer0D4Y/UnleashedRecompilediOS) | Separação do executável e assets do jogo e padrões de instalação/controles iOS. | XenonRecomp/XenosRecomp e HLSL gerado: não são o runtime ReXGlue escolhido para este port. |
| [XOWUE anterior](https://github.com/joao9vegeto-stack/KintTany/tree/XOWUE) | Mesmo XEX, hash já conhecido, histórico de boot e critérios para provar a passagem do último vídeo ao menu; ícone e marca do Wolverine. | Runtime Xenia customizado, backend Vulkan antigo, saída XenonRecomp e patches de link específicos daquela implementação. |

## Implementação escolhida

1. ReXGlue SDK andrewnakas/rexglue-skate3, commit 68d11470a0500f6b15f7426d90999ee73aba7b6c, registrado em sdk.lock. Essa revisão declara versão 0.8.1.19 e inclui o caminho iOS no runtime.
2. Recompilação AOT do default.xex para ARM64; fontes geradas em generated/default/, sempre locais.
3. Runtime ReXGlue estático e backend Xenos/Vulkan.
4. MoltenVK estático para iOS, com a biblioteca ios-arm64 ligada ao runtime, sem loader Vulkan dinâmico.
5. Bundle iOS próprio. O launcher permanece visível sem o jogo e libera a inicialização quando encontra um `default.xex` XEX2 em Documents/game. O caminho vem de Foundation para contornar `HOME` virtualizado; logs `XOWUE2iOS.log` e `XOWUE2iOS-stderr.log` ficam visíveis em Documents; cache permanece no sandbox.
6. O patch pós-codegen traduz as barreiras PPC para ARM64, dá ao `isync` um ISB real e reduz os `db*cyc` a uma barreira de compilador, sem usar ISB como atraso. O patch falha se encontrar qualquer `REX_UNIMPLEMENTED` e valida todas as fontes antes de gravar. FPSCR e patches de fluxo do runtime antigo ficam fora até confirmação de que ReXGlue precisa deles.

As observações de travamento e os pontos de instrumentação da execução anterior estão em [XOWUE-ANTERIOR.md](XOWUE-ANTERIOR.md). Os endereços antigos servem para localizar evidência no mesmo XEX; nenhuma escrita de memória ou desvio de fluxo foi transplantado.

A revisão do SDK usada em Gears 2 não tem o alvo iOS demonstrado pelo projeto Skate 3. Mantemos uma única revisão do SDK em vez de misturar arquivos de runtime incompatíveis.

## Escopo adiado até evidência do Wolverine

O log mais recente confirma XEX carregado, swapchain Vulkan criada, montagem em `.../game/game`, busca sem resultado por `default.xexp`, duas chamadas guest através do endereço nulo e apenas um swap antes de o app ser suspenso. Não prova que `default.xexp` ausente seja a causa. A hipótese anterior de que essas chamadas eram parte da criação de shader foi retirada: `0x8236D788` e `0x8236D7F0` são instruções comuns, não chamadas de shader; os hooks que as observavam foram removidos. O launcher compara a pasta externa e a pasta aninhada, mostra o volume de dados detectado e pode expor um XEXP irmão na raiz escolhida. Ainda não há confirmação de primeiro quadro, menu ou gameplay; isso depende do próximo log de execução.
