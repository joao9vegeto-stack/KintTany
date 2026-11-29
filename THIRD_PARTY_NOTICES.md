# Avisos de terceiros

## ReXGlue SDK

O SDK usado para recompilação e runtime é o fork andrewnakas/rexglue-skate3, revisão registrada em sdk.lock. Os avisos da revisão compilada devem acompanhar qualquer distribuição do app.

## MoltenVK

MoltenVK fornece Vulkan sobre Metal e é ligado estaticamente ao runtime iOS. O build usa a versão indicada em sdk.lock; preserve o aviso e a licença dessa versão na distribuição.

## Patch genérico de barreiras PPC

tools/patch_ios_memory_barriers.py adapta o procedimento de pós-codegen descrito no port Gears of War 2 Android, sob BSD 3-Clause. Atribuição e licença estão no cabeçalho do arquivo e em third_party/licenses/BSD-3-Clause.txt.

## Referências

Os repositórios Unleashed Recompiled iOS, NFSMW iOS, Skate 3 iOS Setup e Gears of War 2 Android são referências técnicas. Este projeto não redistribui executáveis recompilados, assets, shaders ou conteúdo desses jogos.
