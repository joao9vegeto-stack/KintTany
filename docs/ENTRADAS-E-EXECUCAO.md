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

A identidade também está em docs/XEX_INPUT.json. O validador tools/verify_xex.py compara esses campos e o hash antes do codegen.

## Dados necessários

O XEX recebido é somente o executável principal. A recompilação pode produzir código nativo a partir dele, mas o jogo também abre assets e outros arquivos do disco. Não há informação suficiente no XEX isolado para afirmar que uma pasta específica, Title Update ou edição está completa.

O dump precisa ser extraído localmente para game/, mantendo os caminhos originais. O executável deve ficar em game/default.xex. A branch não envia nem recebe esses dados via GitHub Actions.

Após instalar a IPA, abra o app uma vez para criar a pasta e copie a árvore extraída para:

    No Meu iPhone/XOWUE2iOS/game/default.xex
    No Meu iPhone/XOWUE2iOS/game/<demais arquivos do dump>

O compartilhamento de arquivos do bundle expõe Documents/XOWUE2iOS no app Arquivos. Saves e cache usam pastas privadas do sandbox. O patch fixado do SDK redireciona os logs de sessão para Documents/XOWUE2iOS/logs, fora do bundle somente leitura; o usuário pode copiar esses arquivos diretamente do app Arquivos.

## Sequência local

Na raiz do projeto, com `game/default.xex` já presente, uma única chamada prepara o SDK, reutiliza ou gera AOT, compila o app e empacota a IPA:

    ./scripts/build-ios.sh

O codegen e a compilação não baixam jogo, Title Update nem conteúdo de outro projeto. O primeiro uso do Wolverine servirá para confirmar a árvore de arquivos exigida, configuração do XEX, barreiras PPC remanescentes, inicialização de vídeo/input e caminho até o menu. Se o runtime apontar arquivo ausente, esse caminho e a exceção devem ser registrados no log antes de qualquer patch de jogo.

## GitHub Actions

O workflow XOWUE2iOS iOS 26 é manual e só aceita execução na branch `XOWUE2iOS`, em runner `xcode-27`. Antes da primeira run, configure `XOWUE2IOS_XEX_URL` nos segredos do repositório para uma URL privada que entregue o XEX original; configure `XOWUE2IOS_XEX_BEARER_TOKEN` somente se o servidor exigir autenticação Bearer. O workflow valida o mesmo SHA-256, mantém o XEX no runner, e publica somente a IPA unsigned como artefato temporário.
