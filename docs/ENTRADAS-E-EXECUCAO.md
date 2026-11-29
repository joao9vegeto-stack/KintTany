# Entrada, dados e execução

## XEX recebido

O arquivo enviado para este projeto tem:

- Nome: default.xex
- Tamanho: 23.052.288 bytes
- SHA-256: b5afa6ff191194e5cc0a29302878b154baccfa7073868108c5e7416d08b3aa9a
- Magic: XEX2
- Title ID lido do cabeçalho: 41560816
- Media ID: 09ff5403
- Execution version: 0x00000101

A identidade também está em docs/XEX_INPUT.json. O validador confirma o magic XEX2 e o SHA-256 exato antes do codegen, o que identifica sem ambiguidade o executável registrado.

## Dados necessários

O XEX recebido é somente o executável principal. A recompilação pode produzir código nativo a partir dele, mas o jogo também abre assets e outros arquivos do disco. Não há informação suficiente no XEX isolado para afirmar que uma pasta específica, Title Update ou edição está completa.

O dump completo precisa ser extraído localmente para game/, mantendo os caminhos originais. O executável usado no codegen é obtido pelo workflow a partir do Drive privado; demais dados de runtime não são enviados ao GitHub Actions.

O launcher abre antes de o jogo estar presente. Depois, copie a árvore extraída para:

    No Meu iPhone/XOWUE2iOS/game/default.xex
    No Meu iPhone/XOWUE2iOS/game/<demais arquivos do dump>

O compartilhamento de arquivos expõe o Documents do app no app Arquivos. O launcher verifica periodicamente se `default.xex` está em `game/` e habilita Iniciar quando o cabeçalho XEX2 está válido. O caminho é obtido pelo iOS e não depende do `HOME` que SideStore/LiveContainer podem virtualizar. Os logs de sessão ficam em `XOWUE2iOS.log` e `XOWUE2iOS-stderr.log` na raiz visível do app. Cache permanece no sandbox.

## Sequência local

Na raiz do projeto, com `game/default.xex` já presente, uma única chamada prepara o SDK, reutiliza ou gera AOT, compila o app e empacota a IPA:

    ./scripts/build-ios.sh

O codegen e a compilação não baixam jogo, Title Update nem conteúdo de outro projeto. O último log mostra swapchain criada e duas chamadas guest por ponteiro nulo no caminho de criação de shader, seguidas de tela preta. Esta revisão desliga o renderer nativo e a supressão de draws herdados do perfil Skate 3. A próxima execução precisa verificar se o objeto de shader passa a ser criado e se o Wolverine avança para o primeiro quadro e menu; o aviso `ShaderDumpxe:\CompareBackEnds` é mantido como diagnóstico opcional, não como causa comprovada.

## GitHub Actions

O workflow XOWUE2iOS iOS 26 dispara apenas por alterações de build na branch `XOWUE2iOS`, em runner `xcode-27`. Configure a variável de repositório `XOWUE2IOS_XEX_DRIVE_FILE_ID` com o ID do `default.xex`; o arquivo deve estar compartilhado com o service account do Actions, já presente no segredo `GOOGLE_SERVICE_ACCOUNT_JSON`. O workflow autentica no Drive, verifica nome, tamanho, magic e SHA-256, mantém o XEX somente no runner e publica a IPA unsigned como artefato temporário.
