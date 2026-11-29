# XOWUE2iOS — X-Men Origins: Wolverine

Branch de uma nova implementação iOS por recompilação estática do executável Xbox 360.

## Rota técnica

A base de execução usa ReXGlue, com o fork que já contém suporte a iOS/Vulkan/MoltenVK pinado em sdk.lock. O jogo é recompilado de PowerPC para ARM64; a apresentação gráfica usa o backend Xenos/Vulkan do runtime e MoltenVK para chegar ao Metal do iOS.

As referências têm papéis distintos:

- Gears of War 2 Android: pipeline AOT, runtime ReXGlue, código gerado fora do repositório e dados do jogo fornecidos pelo usuário.
- Skate 3 iOS: prova direta da combinação UE3 + ReXGlue + Vulkan/MoltenVK em iOS e do empacotamento como app iOS.
- Need for Speed: Most Wanted iOS: referência de trabalho iOS específico sobre ReXGlue; seu renderer Metal é próprio do jogo e não é transplantado.
- Unleashed Recompiled iOS: referência de experiência iOS e separação dos arquivos do jogo; usa XenonRecomp/XenosRecomp, então não compartilha o pipeline AOT escolhido aqui.

Esta branch não copia código, patches de jogo, endereços, shaders ou arquivos de Gears, Skate, NFSMW ou Sonic. A semântica de barreiras Xenon/PPC já aprendida no XOWUE foi reaplicada apenas à saída AOT equivalente; nenhum desvio de execução específico do Wolverine foi transplantado sem prova no novo runtime.

## Arquivos do jogo

O arquivo default.xex fornecido foi identificado e tem sua impressão digital registrada em docs/XEX_INPUT.json. O XEX e o código gerado não são publicados neste repositório.

O XEX sozinho não contém os dados completos do jogo. Para execução, a pasta privada game/ precisa preservar a estrutura extraída do disco do Wolverine e conter default.xex e os dados que o XEX abre em runtime. Requisitos de Title Update serão determinados a partir do conteúdo do dump, sem importar suposições de outros jogos.

O launcher abre mesmo antes de o jogo ser copiado e procura `default.xex` em `Documents/game`. No iPhone, copie a árvore extraída para Arquivos > No Meu iPhone > XOWUE2iOS > game. O bundle e o IPA não recebem os arquivos do jogo. O log da sessão e o stderr ficam visíveis em `XOWUE2iOS.log` e `XOWUE2iOS-stderr.log`. O caminho de Documents é obtido pelo iOS, sem depender do `HOME` virtualizado por SideStore/LiveContainer. Veja docs/ENTRADAS-E-EXECUCAO.md.

## Build iOS 26 no GitHub Actions

O workflow `.github/workflows/xowue2ios-ios26.yml` roda somente em alterações relevantes da branch `XOWUE2iOS`, em um runner `xcode-27`, e gera uma IPA unsigned com deployment target iOS 26. O XEX fica no Google Drive privado e é baixado pelo Actions usando o segredo já existente `GOOGLE_SERVICE_ACCOUNT_JSON`; configure a variável de repositório `XOWUE2IOS_XEX_DRIVE_FILE_ID` com o ID do arquivo. O XEX nunca entra no Git.

O workflow valida o arquivo e seu SHA-256, prepara o SDK fixado, gera o AOT, compila MoltenVK e o app, e publica apenas a IPA como artefato por sete dias. Em caso de falha, preserva o log da compilação. Em um Mac persistente, o codegen local é reutilizado quando XEX, manifesto e SDK não mudam; os runners do Actions são descartáveis e refazem essa etapa em cada execução.

Também é possível rodar `./scripts/build-ios.sh` em um Mac com Xcode 27, CMake 3.25+, Ninja, Git e Python 3.10+. A IPA fica em `out/ipa/XOWUE2iOS.ipa` e não inclui o XEX nem a pasta `game/`; copie os dados próprios para a pasta do app pelo app Arquivos depois de instalar.

O último teste abriu o bundle, encontrou o XEX e criou a swapchain, mas permaneceu preto. O log registra duas chamadas guest por ponteiro nulo no caminho de criação de shader. A mensagem `ShaderDumpxe:\CompareBackEnds` aparece logo antes, mas o SDK a classifica como diagnóstico opcional; não há evidência suficiente para tratá-la como causa. Esta revisão mantém o launcher disponível sem o jogo, usa o caminho Documents resolvido por Foundation, grava logs com nomes do projeto e desliga explicitamente o renderer nativo e a supressão de draws de Skate 3 para preservar o Xenos emulado. A chamada guest nula ainda precisa ser reavaliada depois dessa correção, e o aparelho precisa confirmar que a imagem deixa de ficar preta e avança até o menu.

## Regras desta branch

Somente arquivos pertinentes ao XOWUE2iOS. O XEX, dados extraídos, código recompilado, SDK externo, MoltenVK e saídas ficam fora do Git. O único workflow desta implementação dispara somente por alterações relevantes nesta branch. Nenhuma outra branch foi alterada.
