# Launcher Cosmos

UI original do projeto, com identidade celestial e metálica: céu procedural, anéis zodiacais, emblema alado, tipografia CoreText e componentes em dourado/azul. O tema mantém as ações reais do host (importação, verificação, gerenciamento de saves, jogar, sair) e desativa a inicialização automática. Layout adaptativo para orientação horizontal e vertical.

## Aplicação

```sh
python3 launcher/prepare.py --kit /caminho/do/checkout/web-recomp-kit
```

A adaptação é limitada ao commit de host fixado. Ela não dispara GitHub Actions. Executar antes de configurar CMake e compilar a próxima build. O patch adiciona CoreText/CoreGraphics no iOS e fallback portátil de texto no Linux.

Preferências de exibição persistidas no perfil em `ssss-display-request.txt`: índices de resolução (480, 720, 1080, 1440, 2160), FPS (30, 60, 120), HDR e HUD FPS. São solicitações locais, **não configurações já ligadas ao renderizador**. Devem ser conectadas e testadas antes de anunciar efeito real.

## Validação pendente

- Compilar a integração em Linux/iOS; executar testes de launcher e conferir layout em iPhone/iPad.
- Confirmar que o launcher abre mesmo sem o jogo, sem inicialização automática.
- Testar importação, navegação com toque/controle, persistência de preferências e saves.
- Integrar seleção de resolução/FPS/HDR com capacidades reais do renderer.
- Confirmar dados CPK e logs da execução. Arte procedural original; ícone original do executável depende da etapa de extração e empacotamento.
