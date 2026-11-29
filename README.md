# XOWUE2iOS — X-Men Origins: Wolverine

Branch de trabalho: XOWUE2iOS. Esta árvore inicia um caminho de recompilação estática do
executável Xbox 360 com ReXGlue, usando como referência técnica o port Android de Gears of War 2:

https://github.com/santiquiroz/gears-of-war-2-pc-port/tree/master/android

## Estado

O bootstrap do projeto está feito; ainda não há IPA nem execução do jogo nesta branch.
O manifesto e a validação de entrada estão preparados para o default.xex enviado pelo João.
O próximo bloqueio técnico é adicionar suporte iOS ao runtime ReXGlue. Na versão fixada pelo
projeto de referência, o CMake do SDK declara suporte a Windows, Linux e macOS, mas não iOS.

O projeto de Gears 2 serve como referência de recompilação e integração do runtime. Seus fontes,
patches, endereços, tabelas e interface Android são específicos de Gears 2 e não foram copiados.

## Entrada do jogo

Coloque uma cópia local do arquivo fornecido em game/default.xex. O arquivo e toda saída gerada
estão ignorados pelo Git. A identidade conhecida do arquivo consta em docs/XEX_INPUT.json.

Para validar o arquivo e gerar o C++ AOT no Windows:

    powershell -ExecutionPolicy Bypass -File scripts/codegen.ps1 -SdkRoot C:\caminho\para\rexglue-sdk

O SDK precisa ser o ReXGlue 0.10.0.9-dev, commit 923c1a5. Essa etapa executa somente o codegen;
ela ainda não compila nem empacota um app iOS.

## Escopo da branch

Esta branch começa com os arquivos do projeto XOWUE2iOS e não traz os diretórios, workflows ou
regras de build dos outros ports do KintTany. Nenhum default.xex, conteúdo do jogo ou saída
recompilada é versionado.

