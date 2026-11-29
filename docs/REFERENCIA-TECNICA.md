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

O log mais recente confirma que o XEX é encontrado e a swapchain Vulkan é criada, mas o quadro permanece preto e surgem chamadas guest em endereço nulo dentro do caminho de criação de shader. A abertura de `ShaderDumpxe:\CompareBackEnds` é registrada pelo SDK como um diagnóstico opcional, portanto não é tratada como causa confirmada. A inicialização iOS desta revisão desliga explicitamente `skate3_native_render_scene`, `native_render_suppress_emulated_draws` e `native_render_suppress_mode`, pois Wolverine não tem o renderer nativo específico de Skate 3 e precisa manter os draws do Xenos. A próxima execução precisa mostrar no log se o objeto de shader deixa de ser nulo; ainda não há confirmação de imagem ou menu.
