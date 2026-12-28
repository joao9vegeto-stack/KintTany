# SSSS2iOS · Saint Seiya: Soldiers' Soul

**Port experimental para iPhone e iPad — iOS 26, ARM64, Direct3D 9 → Metal.**

Projeto de recompilação estática do executável Windows x86-32, sem JIT, usando um runtime de compatibilidade Win32 e um host gráfico Metal. Não é um produto oficial da Bandai Namco; não distribui os arquivos originais do jogo.

## Estado técnico

| Etapa | Estado confirmado |
| --- | --- |
| Catálogo e recompilação AOT | 150.512 entradas ARM64 compiladas |
| Recuperação do entrypoint | compilado e vinculado |
| PE32 e memória convidada | carregamento validado |
| Host Metal | integração inicial vinculada |
| Importações | 221 de 502 registradas; 263 pendentes; 18 de autenticação |
| Testes de compatibilidade | 40 verificações sintéticas, zero falhas |
| Launcher Cosmos | código-fonte e adaptação ao host preparados; build pendente |
| IPA jogável | ainda não validada |

O número de entradas compiladas não mede a porcentagem de gameplay funcional. Chamadas registradas não garantem semântica completa. Threads, callbacks, x87, ABI C++ 2010, autenticação legítima e execução real ainda exigem validação.

## Arquitetura

- `ssss/`: transferência privada de arquivos.
- `ssss-audit/`: inventário do PE e dependências.
- `ssss-port/`: análise estática e pré-requisitos.
- `ssss-native/`: AOT inicial, memória convidada.
- `ssss-full/`: catálogo amplo e compilação.
- `ssss-cfg/`: recuperação incremental e biblioteca ARM64.
- `ssss-runtime/`: carregador e testes Win32.
- `ssss-host/`: integração com o host, importações e ponte CPU.
- `launcher/`: identidade visual Cosmos, adaptação de UI e instruções.
- `.github/workflows/`: oito workflows exclusivos do SSSS2iOS.

## Arquivos do jogo

Use uma cópia legítima da instalação Windows, preservando a hierarquia original. O executável esperado é `SSSS.exe`; recursos incluem `resource.cpk` e `localize.cpk`. O SHA-256 do PE deve corresponder ao usado na recompilação. A localização exata dos CPKs deve seguir a instalação original; o launcher não cria arquivos ausentes. Binários, CPKs e biblioteca recompilada ficam em armazenamento privado, não no Git.

## Build e launcher

O workflow `ssss-host.yml` valida primeiro o runtime e as importações no Linux e, apenas se passar, compila o host ARM64/Metal em macOS. O fluxo recupera a biblioteca anterior do Drive e não recompila todo o catálogo. Os demais workflows são etapas de engenharia recuperáveis.

O tema Cosmos usa a lógica de importação, validação de versão, navegação por controle, saves e saída do launcher original do host. A adaptação `python launcher/prepare.py --kit /caminho/do/host` deve ser chamada **antes do CMake** em um checkout isolado do host fixado. As preferências de resolução, FPS, HDR e HUD são pedidos persistidos, não recursos gráficos validados. A primeira build integrada precisa verificar orientação, safe areas, tipografia, seleção de pasta, inicialização e logs no iPhone.

A execução atual não contém as alterações do launcher. Este commit de organização não toca nos caminhos de disparo de nenhum workflow.

## Segurança e manutenção

- Não alterar outras branches.
- Manter os oito workflows e seus filtros de caminho.
- Não publicar arquivos proprietários do jogo ou segredos do Drive.
- Usar autenticação legítima; não substituir verificações de licença.
- Reaproveitar a biblioteca compilada e preservar saves.
- Relatórios e logs devem distinguir compilação, link e execução efetiva.

## Referências técnicas

- [pcrecomp](https://github.com/sp00nznet/pcrecomp) — recompilação x86 estática.
- [web-recomp-kit](https://github.com/A1isandr/web-recomp-kit) — host e camada de compatibilidade.
- [Última integração em validação](https://github.com/joao9vegeto-stack/KintTany/actions/runs/52322297718).

