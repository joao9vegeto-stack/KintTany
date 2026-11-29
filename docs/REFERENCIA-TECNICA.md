# Referência técnica e adaptação para iOS

## O que foi aproveitado

O port de Gears of War 2 mostra um fluxo que pode ser aplicado a outro XEX:

1. O jogador fornece seu próprio default.xex.
2. ReXGlue lê o XEX e gera código C++ nativo em uma pasta de build, fora do Git.
3. Um runtime hospeda as APIs Xbox 360 e traduz os comandos gráficos Xenos.
4. O host de cada plataforma cuida de controles, arquivos, áudio, tela e ciclo de vida.
5. A integração é validada por etapas observáveis do jogo, e não apenas pelo sucesso do linker.

O manifesto em xowue2_manifest.toml e a etapa local de codegen seguem essa separação.
Os hints de Gears 2 não são reutilizados: endereços e rotinas do Wolverine precisam ser
identificados a partir deste XEX.

## Diferenças que impedem uma cópia direta

- O app em android/ e os arquivos gow2_* integram Gears 2; não são uma camada genérica do SDK.
- O patch Android do SDK trata Bionic, Android NDK, carregamento de bibliotecas e barreiras
  ARM para aquele alvo. Ele não é um patch de iOS.
- O CMake do ReXGlue no commit 923c1a5 define REX_PLATFORM_MAC para alvos Apple e declara
  suporte a Windows, Linux e macOS. Isso não habilita iOS: UIKit, sandbox, entrypoint SDL,
  bibliotecas embutidas e ciclo de vida de app precisam de tratamento próprio.
- O renderer de referência usa Vulkan. No iPhone, isso exige validar a combinação do backend
  Xenos com MoltenVK e a superfície Metal de iOS, além de verificar recursos e shaders usados
  pelo Wolverine.
- As correções de jogo do port Gears 2 não devem ser transportadas por endereço ou nome.
  Primeiro é necessário observar o Wolverine recompilado e então adicionar apenas os hooks
  sustentados por evidência do seu XEX.

## Sequência de implementação

1. Confirmar a entrada do XEX e gerar o AOT limpo com a versão de SDK fixada.
2. Construir um alvo ReXGlue iOS arm64: CMake para iphoneos, SDL3/iOS, runtime e GPU Xenos,
   sem assumir que o alvo macOS já funciona no iOS.
3. Integrar o host iOS e a importação segura da pasta do jogo; manter jogo e saves fora do IPA.
4. Resolver compatibilidade de imports, instruções, arquivos, áudio, vídeos, controles e render
   com logs do Wolverine.
5. Publicar uma IPA apenas após validar em dispositivo o vídeo inicial, a resposta ao botão A,
   o menu principal e uma cena jogável.

## Proveniência

Referência do fluxo Android:
https://github.com/santiquiroz/gears-of-war-2-pc-port/tree/master/android

Documentação do fluxo Android:
https://github.com/santiquiroz/gears-of-war-2-pc-port/blob/master/docs/ANDROID.md

SDK ReXGlue usado como referência:
https://github.com/rexglue/rexglue-sdk/tree/923c1a5

