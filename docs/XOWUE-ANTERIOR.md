# Conhecimento Wolverine mantido do XOWUE anterior

A nova branch troca o runtime, o renderer host e o recompiler. Ela não descarta os fatos observados com o mesmo arquivo do jogo.

## Dados que permanecem válidos

- O XEX em docs/XEX_INPUT.json tem o mesmo hash registrado pelo XOWUE: b5afa6ff191194e5cc0a29302878b154baccfa7073868108c5e7416d08b3aa9a.
- Os testes anteriores paravam depois do vídeo UE3_logo.bik, sem menu e sem resposta consistente ao botão A. Esses são os sintomas de comparação no primeiro boot do novo runtime.
- A evidência antiga aponta a função PPC 0x82575250 e a região 0x82575510/0x824ACC1C como locais de observação da espera de mídia. Esses endereços são pistas de instrumentação ligadas ao mesmo XEX, não patches prontos para a geração ReXGlue.
- O critério de sucesso continua sendo: worker de Bink conclui a leitura real, sinaliza o evento esperado, o thread PPC sai da espera, VdSwap/PM4 volta a submeter quadros, os pixels mudam, o menu aparece e aceita input.

## Semântica que foi reaproveitada

A patcher pós-codegen desta branch carrega para ARM64 as barreiras PPC e hints Xenon que já foram identificados no XOWUE, ajustando a tradução para preservar a semântica de cada instrução:

- sync, ptesync, eieio e msync: ordem sequencial consistente;
- lwsync e sync 1: acquire-release;
- isync: ISB ARM64 com clobber de memória para impedir reordenação pelo compilador;
- db8cyc, db10cyc, db12cyc, db14cyc e db16cyc: barreira de compilador sem atraso artificial. Esses opcodes pedem um atraso de ciclos no Xenon; não existe atraso equivalente e portátil em ARM64, e ISB não é uma tradução correta desse atraso.

Ela valida todas as fontes antes de gravar, falha se sobrar qualquer macro REX_UNIMPLEMENTED e não altera outros trechos gerados. A tabela FPSCR antiga e os patches de fluxo de execução continuam fora do port até comparar com a semântica do ReXGlue.

## Código que não é transplantado

O XOWUE anterior combina XenonRecomp, um runtime derivado/adaptado de Xenia, um caminho de GPU Vulkan próprio e uma app SwiftUI/UIKit ligada àquela engine. Essas interfaces não são ABI nem renderer do ReXGlue iOS. Reusar esses arquivos como se fossem módulos compatíveis misturaria dois runtimes e repetiria o acoplamento que a branch nova está removendo.

O ícone e a marca do Wolverine do app anterior foram mantidos no catálogo de assets iOS.
