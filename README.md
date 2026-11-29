# XOWUE2iOS — X-Men Origins: Wolverine

Branch de uma nova implementação iOS por recompilação estática do executável Xbox 360.

## Rota técnica

A base de execução usa ReXGlue, com o fork que já contém suporte a iOS/Vulkan/MoltenVK pinado em sdk.lock. O jogo é recompilado de PowerPC para ARM64; a apresentação gráfica usa o backend Xenos/Vulkan do runtime e MoltenVK para chegar ao Metal do iOS.

As referências têm papéis distintos:

- Gears of War 2 Android: pipeline AOT, runtime ReXGlue, código gerado fora do repositório e dados do jogo fornecidos pelo usuário.
- Skate 3 iOS: prova direta da combinação UE3 + ReXGlue + Vulkan/MoltenVK em iOS e do empacotamento como app iOS.
- Need for Speed: Most Wanted iOS: referência de trabalho iOS específico sobre ReXGlue; seu renderer Metal é próprio do jogo e não é transplantado.
- Unleashed Recompiled iOS: referência de experiência iOS e separação dos arquivos do jogo; usa XenonRecomp/XenosRecomp, então não compartilha o pipeline AOT escolhido aqui.

Esta branch não copia código, patches de jogo, endereços, shaders ou arquivos de Gears, Skate, NFSMW ou Sonic. Só serão adicionados patches de plataforma genéricos depois de identificados e licenciados.

## Arquivos do jogo

O arquivo default.xex fornecido foi identificado e tem sua impressão digital registrada em docs/XEX_INPUT.json. O XEX e o código gerado não são publicados neste repositório.

O XEX sozinho não contém os dados completos do jogo. Para execução, a pasta privada game/ precisa preservar a estrutura extraída do disco do Wolverine e conter default.xex e os dados que o XEX abre em runtime. Requisitos de Title Update serão determinados a partir do conteúdo do dump, sem importar suposições de outros jogos.

No iPhone, o caminho adotado é Arquivos > No Meu iPhone > XOWUE2iOS > game. O bundle e o IPA não recebem os arquivos do jogo. Veja docs/ENTRADAS-E-EXECUCAO.md.

## Preparar e compilar em um Mac

Requisitos: macOS com Xcode completo e SDK iOS, CMake, Ninja, Git e Python 3.

1. Extraia sua cópia própria do jogo para game/, mantendo a árvore original.
2. Rode ./scripts/build-ios.sh. O script prepara o SDK fixado, gera o AOT localmente, prepara MoltenVK, compila o app e empacota a IPA sem assinatura. O codegen é reutilizado quando o XEX, o manifesto e o SDK não mudam.

A IPA é criada em out/ipa/XOWUE2iOS.ipa. Ela não inclui a pasta game/; copie os dados próprios para a pasta do app pelo app Arquivos depois de instalar.

Os caminhos foram preparados, mas ainda não houve compilação ou execução em iOS nesta branch. O workspace desta etapa não tem Xcode. Por isso, este README não declara IPA funcional nem avanço confirmado até o menu do Wolverine.

## Regras desta branch

Somente arquivos pertinentes ao XOWUE2iOS. O XEX, dados extraídos, código recompilado, SDK externo, MoltenVK e saídas ficam fora do Git. Nenhum workflow foi adicionado ou disparado. Nenhuma outra branch foi alterada.
