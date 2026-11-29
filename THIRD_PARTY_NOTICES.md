# Avisos de terceiros

## ReXGlue SDK

O SDK usado para recompilação e runtime é o fork andrewnakas/rexglue-skate3, revisão registrada em sdk.lock. Os avisos da revisão compilada devem acompanhar qualquer distribuição do app.

## MoltenVK

MoltenVK fornece Vulkan sobre Metal e é ligado estaticamente ao runtime iOS. O build usa a versão indicada em sdk.lock; preserve o aviso e a licença dessa versão na distribuição.

## Referência Gears of War 2 Android

O port Android do Gears of War 2 foi consultado como referência de arquitetura e disponibiliza código sob BSD 3-Clause. Nenhum arquivo, patch específico do jogo ou fonte daquele port foi incorporado nesta branch. O texto da licença consultada permanece em third_party/licenses/BSD-3-Clause.txt para rastreabilidade.

## Tradução de instruções PPC

tools/patch_ios_memory_barriers.py é uma implementação desta branch. Ela traduz as barreiras e hints encontrados no AOT; não copia o código-fonte do projeto Gears.

## Referências

Os repositórios Unleashed Recompiled iOS, NFSMW iOS, Skate 3 iOS Setup e Gears of War 2 Android são referências técnicas. Este projeto não redistribui executáveis recompilados, assets, shaders ou conteúdo desses jogos.
