# Decisão de arquitetura

## O que cada referência prova

| Referência | Evidência útil para Wolverine | O que não transportar |
| --- | --- | --- |
| Gears of War 2 Android | ReXGlue recompila o XEX em C++, mantém os dados fora do app e integra runtime, SDL e Xenos/Vulkan. A etapa de recompilação gera fontes locais. | Atividade Java, SAF Android, caminhos Android, configuração, endereços, patches e UI de Gears. |
| Skate 3 iOS | Port UE3 para iOS em ARM64 com ReXGlue, Vulkan e MoltenVK estático; o SDK tem alvo iOS e bundle nativo. | Pastas do jogo, title update, patches, shaders, controles e renderer de Skate 3. |
| NFSMW iOS | Outro Xbox 360 ReXGlue no iOS, com patches específicos de plataforma e renderer Metal próprio. | Renderer, shaders, rotinas, configuração e patches exclusivos de NFSMW. |
| Unleashed Recompiled iOS | Separação do executável e assets do jogo e padrões de instalação/controles iOS. | XenonRecomp/XenosRecomp e HLSL gerado: não são o runtime ReXGlue escolhido para este port. |

## Implementação escolhida

1. ReXGlue SDK andrewnakas/rexglue-skate3, commit 68d11470a0500f6b15f7426d90999ee73aba7b6c, registrado em sdk.lock. Essa revisão declara versão 0.8.1.19 e inclui o caminho iOS no runtime.
2. Recompilação AOT do default.xex para ARM64; fontes geradas em generated/default/, sempre locais.
3. Runtime ReXGlue estático e backend Xenos/Vulkan.
4. MoltenVK estático para iOS, com a biblioteca ios-arm64 ligada ao runtime, sem loader Vulkan dinâmico.
5. Bundle iOS próprio. O app aponta o runtime para Documents/XOWUE2iOS/game; logs e dados de usuário ficam no sandbox do app.
6. O único patch pós-codegen previsto até agora traduz as barreiras de memória PPC que o gerador deixa sem semântica suficiente para ARM64. O patch verifica cada fonte e falha antes de gravar se encontrar barreiras sem tratamento.

A revisão do SDK usada em Gears 2 não tem o alvo iOS demonstrado pelo projeto Skate 3. Mantemos uma única revisão do SDK em vez de misturar arquivos de runtime incompatíveis.

## Escopo adiado até evidência do Wolverine

Nenhum endereço de função, patch de gameplay, Title Update, perfil de performance ou alteração de renderização foi inferido de outro jogo. Isso requer análise do XEX e observação do Wolverine no runtime. O primeiro marco é gerar, compilar, instalar, abrir o XEX com os dados completos, atravessar os vídeos, chegar ao menu e guardar logs reproduzíveis.
