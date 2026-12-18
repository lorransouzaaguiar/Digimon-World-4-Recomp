# STATUS — Digimon World 4 (Xbox NTSC-U) → Linux nativo

Última atualização: 2026-12-15 (release v1.2.0: relatório de problema e "Relatar um problema"; issue #24)

| Marco | Estado |
|---|---|
| **M1** Ambiente & Análise | ✅ concluído |
| **M2** Recompilação Estática | ✅ concluído |
| **M3** Build Nativo Limpo | ✅ concluído |
| **M4** Boot & Tela Título | ✅ concluído (com ressalva: vídeo por rasterizador em CPU, não `d3d8_gl.c`) |

## M1 — Ambiente & Análise ✅

- Pacotes: `cmake 4.5.1`, `clang/llvm 23.1.5`, `python 3.14`, `sdl2-compat`, `libepoxy`, `mesa`, `glu`,
  `openal`, `ffmpeg`, `openssl`, `gdb` — todos presentes.
- **Faltando no sistema:** `ninja` → `sudo pacman -S --needed ninja`.
  Contornado sem sudo: `.venv/` do projeto tem `ninja` e `capstone` (o pipeline Python exige capstone,
  que também não está no sistema). Use `export PATH=$PWD/.venv/bin:$PATH` antes do cmake.
- Toolkit: `./xboxrecomp` @ `37b61d5` (v0.18.0), libs estáticas compiladas em `./xboxrecomp/build`.
- JSON de análise: `analysis/Default_analysis.json` (fora de `game_data/`, senão o jogo o vê em `D:\\`).
- XBE: o arquivo no disco chama-se `game_data/Default.xbe` (D maiúsculo) — o host procura sem
  distinguir caixa.

### Análise do XBE (`analysis/Default_analysis.json`)

| Campo | Valor |
|---|---|
| Título / Title ID | `DigimonWorld4` / `0x42410002`, Retail, NTSC-U |
| Build | 2005-02-18, debug path `c:\Alchemy\sources\apps\insight\XboxRelease\NewDigimonWorld.exe` (engine **Alchemy**) |
| Base / Entry point | `0x00010000` / `0x000121A4` |
| Kernel thunks | `0x00309BC0`, **128 imports** |
| TLS | index `0x003B55C8`, zero-fill 144 bytes |
| XDK | 1.0.5849 — XAPILIB, LIBCMT, LIBCPMT, **D3D8, D3DX8, XGRAPHC, DSOUND linkados estaticamente** |
| Rede | nenhuma lib XONLINE/XNET no XBE (não há Xbox Live para stubar) |
| Middleware | CRI Sofdec (seções `PSFD_I/B/P/00`) para FMV; `DOLBY` |

Seções de código: `.text` (2,6 MB), `PSFD_*`, `D3D`, `D3DX`, `XGRPH`, `DSOUND`, `XPP`, `DOLBY`.
Dados: `.rdata` `0x00309BC0`, `.data` `0x0038B4A0` (1,4 MB virtual, 172 KB inicializados).

Assets: `area.afs` (489 MB), `ndmw.afs` (660 MB), `ndmw.igb` — tudo na raiz de `D:\`.

## M2 — Recompilação Estática ✅

Comandos (rodados de dentro de `./xboxrecomp`, com `P=../.venv/bin/python`):

```bash
$P -m tools.xbe_parser   ../game_data/Default.xbe --json ../analysis/Default_analysis.json
$P -m tools.disasm       ../game_data/Default.xbe --analysis-json ../analysis/Default_analysis.json -v -o ../analysis/disasm        # todas as seções de código
$P -m tools.func_id      ../game_data/Default.xbe --functions ../analysis/disasm/functions.json \
      --strings ../analysis/disasm/strings.json --xrefs ../analysis/disasm/xrefs.json -o ../analysis/func_id -v
$P -m tools.abi_analysis ../game_data/Default.xbe --disasm-dir ../analysis/disasm \
      --func-id-dir ../analysis/func_id --output-dir ../analysis/abi -v
$P -m tools.recomp       ../game_data/Default.xbe --game-name "Digimon World 4" --all --split 250 \
      --gen-dir ../src/recompiled --disasm-dir ../analysis/disasm --func-id-dir ../analysis/func_id \
      --abi-dir ../analysis/abi -o ../analysis/recomp
```

Resultado inicial: **23.047 funções** (hoje **23.472**, com as sementes de `config/` — rode `scripts/regen.sh`), 0 falhas, 2,25 M linhas de C em 94 chunks (`src/recompiled/`),
2.912 `thiscall`, 7 alvos não resolvidos (stubs em `recomp_stubs_unresolved.c`), 470 instruções sem
tradução (`RECOMP_UNIMPL`; quase todas são dados desmontados como código em `DSOUND` — `outsb/insd/arpl` —
mais `pfmul/pfadd` 3DNow! num caminho alternativo de CPU).

## M3 — Build Nativo Limpo ✅

```bash
export PATH=$PWD/.venv/bin:$PATH      # só enquanto o ninja do sistema não estiver instalado
cmake -S . -B build -G Ninja -DCMAKE_C_COMPILER=clang
cmake --build build -j$(nproc)        # ~16 s em 16 threads, gera build/dw4_recomp
```

- `CMakeLists.txt`: toolkit via `add_subdirectory`, código gerado como object library (`-O1 -fno-strict-aliasing -fwrapv`),
  `-rdynamic` para o crash handler resolver `sub_XXXXXXXX`.
- `src/main.c`: host POSIX (o template do toolkit é Win32) — handler `sigaction` → `xbox_PosixMmioFault`,
  relatório de crash com registradores/pilha do guest, `D:\` → `game_data/`, saves → `save_data/`.
- `src/hooks/recomp_manual.c`: `recomp_lookup_manual`, logs de ICALL, `recomp_unimpl`, defaults de ambiente.
- Nenhum erro de compilação/link; nenhum arquivo gerado foi editado.

## M4 — Boot & Tela Título ✅

```bash
./run.sh                               # RECOMP_KEYBOARD=1 por padrão; D:\ = ./game_data
DW4_SHOT=build/shots/s ./run.sh        # grava BMPs do que está na tela
```

Verificado em 2026-11-23 (captura em `docs/title_screen.png`):

1. tela **"Loading…"**
2. logos **Sofdec / ADX**
3. **FMV de abertura** (CRI Sofdec recompilado — sem stub de vídeo)
4. **tela título** "DIGIMON WORLD 4 — > Press START button <"
5. loop de demonstração (FMVs) alternando com a tela título, estável por ~3 min sem crash,
   sem `[ICALL] Failed`, sem `[UNIMPL]`, sem erro de decodificação de MMIO.

Kernel 128/128 imports resolvidos; `D:\` montado em `game_data/` (busca sem distinção de caixa);
NV2A via executor de pushbuffer; APU emulada com saída SDL2.

Bloqueios resolvidos no caminho (detalhes em `PORT_NOTES.md`):
funções só alcançadas por ponteiro (281 sementes) · alocador do Alchemy (`RECOMP_EXT_VMA`) ·
semáforo da GPU (`src/hooks/d3d_fence.c`) · KEVENT do vblank (`RECOMP_TITLE_KEVENTS`) ·
caminhos de arquivo no heap alto (patch no toolkit) · DirectSound/AC'97 (`RECOMP_AC97_READY`
+ 2 patches no toolkit).

### Entrada e menus ✅ (2026-11-23)

START pula o FMV → tela título → menu **Entry** (Controller 1–4 / Player 1) → tela de
**nome do Digimon** com teclado virtual. Verificado com roteiro (`DW4_INPUT_SCRIPT`) e com
controle físico (Spark N5 em modo Xbox, lido via SDL). Folha de capturas: `docs/menus_sheet.png`.

Três coisas faltavam para existir controle na porta 0 (detalhes em `PORT_NOTES.md` §3.7):
`xbox_OhciInit()` nunca era chamado · `RECOMP_USB=1` · `RECOMP_CONTIG_AVOID_IMAGE=1`.

Teste automatizado: `scripts/play.sh 75 "22:enter 30:enter 36:enter" 3` → `build/shots/sheet.png`.

### Lobby (Terminal Area: Home Server) ✅ (2026-11-23)

Criação do Digimon → "press START to log into the Digital World" → o lobby 3D carrega, a câmera
de apresentação roda e o diálogo do Digi-Elf aparece. O congelamento que havia aqui era a espera
de fence do D3D (`PORT_NOTES.md` §3.8).

`./quickstart.sh` faz esse caminho sozinho (pula a abertura, START, cria o Digimon) e deixa o
jogo aberto no lobby.

### Back end OpenGL 3.3 ✅ (2026-11-23) — `src/hooks/nv2a_gl_backend.c`

O rasterizador em CPU fazia ~3 fps no lobby. Com o back end OpenGL (interface `nv2a_backend.h`,
como os ports Linux Amped 2 / SSX 3 fazem com Vulkan) o lobby roda a **~60 fps**, com ~4.800 draws
e ~31 mil triângulos por frame — medido ainda em **`llvmpipe`** (OpenGL por software), porque a
GPU estava indisponível (ver abaixo). Imagem conferida em `docs/lobby_gl_sheet.png`: logos, título,
menus, criação do Digimon, lobby com HUD e diálogos, Heal Circle e Commander Room, sem os polígonos
pretos do caminho em CPU.

- Seletor: `DW4_SW_RENDER=1` volta ao rasterizador em CPU. `DW4_GL_STATS=1` mostra fps/draws.
- Texturas paletizadas (P8) precisaram de um patch no toolkit (a interface não repassava a paleta;
  sem ela 90% da tela saía branca).
- Limite conhecido: só estágio de textura 0 × cor difusa (a interface não passa combiners nem os
  estágios 1–3); sem mipmaps; retângulo de clip/scissor não é repassado.

**Validado na GPU (2026-11-23, após reboot):** `[GL] back end OpenGL em EGL device 0 (NVIDIA):
NVIDIA GeForce RTX 5070 … 3.3.0 NVIDIA 620.73.04`. Menus e título a 60 fps; lobby entre **45 e
60 fps** (~4.800 draws / ~31 mil triângulos por frame). O limite agora é a CPU: o executor
decodifica e transforma tudo numa thread e o back end faz um `glBufferData` + troca de estado por
draw. Folha de capturas: `docs/lobby_gl_sheet.png`.

- `RECOMP_FLIP_PACING=1` virou default: sem ele, com a GPU, o jogo passava de 2000 fps e caía em
  segundos com `malloc(): unaligned tcache chunk detected`. **A corrida que corrompe o heap não foi
  encontrada, só deixou de ser provocada** (não reproduz sob gdb); se o crash voltar, é por aí.
- (Histórico) antes do reboot a NVIDIA estava inutilizável — driver 620.73 instalado com módulo
  620.70 carregado — e tudo caía no `llvmpipe`. `DW4_GL_ALLOW_SW=1` aceita `llvmpipe` se precisar.

### Ressalvas / não verificado

- **Vídeo não passa pelo `d3d8_gl.c`.** O jogo linka o D3D8 do XDK estaticamente e escreve direto
  no pushbuffer NV2A; o frame é rasterizado em **CPU** pelo executor do toolkit e apresentado numa
  janela SDL2 (renderer OpenGL). Um back end OpenGL 3.3 próprio (`nv2a_backend.h`) é o próximo passo.
- **Além do lobby/Commander Room nada foi verificado** (sair para uma fase, combate, save).
- **Artefatos nos menus 3D:** algumas capturas mostram polígonos pretos/faixas. Pode ser a captura
  lendo o buffer no meio do desenho ou erro real do rasterizador — falta conferir na janela.
- `cli`/`sti` em `0x00308809`/`0x0030881A` (seção XPP, driver USB) são alcançados e tratados como
  no-op; sem efeito visível até aqui.
- **Áudio não ouvido.** A APU inicializa e o DirectSound roda, mas não conferi a saída de som.
- **Desempenho não medido** além de "60 flips/s na tela título"; o FMV roda pelo rasterizador em CPU.
- 8 patches locais em `./xboxrecomp` (`patches/xboxrecomp-dw4.patch`) — um `git pull` no toolkit
  pode conflitar.

## Ferramentas de teste e diagnóstico ✅ (2026-11-23)

Feitas a partir do que os ports de referência têm (implementação própria; detalhes em
`PORT_NOTES.md` §8):

| Ferramenta | Onde | Estado |
|---|---|---|
| Rodar **sem janela** e classificar ok/crash/travou/incompleto | `scripts/soak.py` | validado (lobby em ~95 s, GPU ativa) |
| Roteiro de entrada ancorado em **frames do jogo** | `src/hooks/input_script.c`, `tests/scenarios/` | validado tela a tela |
| Frames de referência | `scripts/golden.py`, `tests/golden/` (4 frames) | validado (2 runs conferem) |
| Triagem de log numa tela | `scripts/triage.py` | validado |
| Amostrador de travamento | `src/hooks/stall_watch.c` (`DW4_STALL_MS`) | validado com limiar baixo |
| Crash handler com `SIGABRT`; log com buffer | `src/main.c` | compilado; `SIGABRT` ainda não exercitado |
| Build com AddressSanitizer | `-DDW4_ASAN=ON` → `build-asan/` | 3 runs sem detecção |

Não ficou bom: o passo `tecla!` (esperar a tela mudar) não é confiável com os fundos animados dos
menus; os cenários usam contagem de frames.

`./quickstart.sh` agora usa `tests/scenarios/quickstart.txt` (mesmo caminho validado, sem encerrar).
**A versão com janela do quickstart não foi rodada depois da troca para frames** — o caminho foi
validado só sem janela.

## Back end Vulkan ✅ (2026-11-24, branch `DW4R-1`) — `src/hooks/nv2a_vk_backend.c`

Segunda API gráfica, **ao lado** do OpenGL (que continua existindo). **Desde 2026-11-24 o Vulkan
é o padrão** (launcher e binário; cai no OpenGL se não subir) — `soak.py` sem opção roda Vulkan,
`--opengl` roda o outro. O jogador escolhe
no launcher: Gráficos → **API gráfica** → OpenGL 3.3 / Vulkan / CPU. Sem launcher:
`DW4_RENDERER=vulkan ./run.sh`. Se a API escolhida não sobe, o jogo abre com a outra (e, por último,
com a CPU). Desenho e diferenças para os ports de referência em `PORT_NOTES.md` §7.5.

- **Verificado sem janela** (RTX 5070): `scripts/soak.py --vulkan --golden` → os 4 frames de
  referência conferem com os do OpenGL; lobby a 60 fps (~4.000 draws → ~20 lotes, 10 pipelines);
  fallback Vulkan → OpenGL; recarga a quente (`cmake --build build --target dw4_vk`);
  OpenGL sem regressão (`scripts/soak.py --golden`); launcher `--selftest` e captura da tela Gráficos.
- **Confirmado pelo usuário (2026-11-24):** jogou com janela em Vulkan, "funcionando legal".
- **Não verificado:** além do que o usuário jogou nessa sessão; AMD/Intel; pacote de release com `libdw4_vk.so` (o script foi atualizado, não rodado);
  camadas de validação do Vulkan (não instaladas).
- Só no OpenGL: captura F9 com rastreio e sonda de pixel. Bug de imagem se investiga no OpenGL e a
  correção de shader é repetida em `shaders/nv2a_vk.frag`.
- Build: precisa do `glslc` (pacote `shaderc`) e do submódulo `third_party/Vulkan-Headers`
  (`git submodule update --init`); sem eles o CMake avisa e compila só o OpenGL.

## Recarga a quente do renderizador ✅ (2026-11-24)

`cmake --build build --target dw4_gl` com o jogo aberto troca o renderizador no próximo flip
(`[GL] renderizador RECARREGADO`), sem reiniciar e sem perder o ponto do jogo. Detalhes e limites
em `PORT_NOTES.md` §7.0. Validado sem janela (2 reloads durante o cenário do lobby).

## Bugs de imagem

- **Ponte invisível no fim do tutorial** e **transição cinza antes do "Press START"**: mesma causa —
  o executor não aplicava a matriz de textura da função fixa (patch 4.8 no toolkit). Transição do
  título validada sem janela; **ambas confirmadas pelo usuário jogando em 2026-11-24**
  (`PORT_NOTES.md` §7.3). Progresso verificado no jogo: tutorial completo até a ponte para o portão.

- **Fundo colorido na arena de um chefe (2026-11-26, `DW4R-13`, v1.0.1) — corrigido:** o executor
  não calculava a distância de névoa da função fixa, então a névoa preta da arena não agia (patch
  4.22, `PORT_NOTES.md` §7.12). Goldens passam no Vulkan, no OpenGL e no Wine. **O usuário jogou a
  arena no Linux com OpenGL depois da correção:** "melhor que antes", o original ainda é um pouco
  mais escuro, e ele decidiu deixar assim. Depois jogou várias outras áreas e relatou a névoa
  normal em todas. Não visto: a arena no Vulkan e no Windows.

- **Importar save de Xbox pelo launcher (2026-11-26, `DW4R-14`, na v1.1.0):** "Importar
  .zip…" aceita um `.zip` com `UDATA/42410002/` (console, emulador, site de saves) e assina o
  `SaveData.dat` de novo com a chave do port; sem isso o jogo diz "This game is corrupted and cannot
  be used" (`launcher/xsave.py`, `PORT_NOTES.md` §8). Só os arquivos do save são trocados, depois
  do backup de sempre. `scripts/test_xsave.py` passa (saves sintéticos, `.zip` malformados, fluxo
  pelo Backend do Qt); com um save real do GameFAQs o resultado é idêntico ao arquivo que carregou
  no jogo sem janela e com o qual o usuário jogou. Não testado: o botão na tela, o Windows, saves
  com mais de um Digimon ou de outra região do jogo.

- **Modelos 3D salpicados de preto na seleção de Digimon**: giro das tiras de triângulos + sentido
  de face no renderizador (`PORT_NOTES.md` §7.4). Validado sem janela e confirmado pelo usuário.

## Resolução interna e widescreen ✅ (2026-11-24) — `src/hooks/render_opts.h`

Launcher: Gráficos → **Imagem** → Resolução interna (480p original, 720p, 1080p, 1440p, 4K) e
Proporção (4:3 original, 16:9, 21:9; **16:10 foi retirada em 2026-11-24**, decisão do usuário: não
vamos dar suporte — uma configuração salva com 16:10 vira 16:9). Sem launcher: `DW4_RES=1440 DW4_ASPECT=16:9`. Vale
para Vulkan e OpenGL. Em widescreen o cenário fica mais largo sem esticar; HUD, menus e vídeos
ficam em 4:3 no meio. Detalhes e limites em `PORT_NOTES.md` §7.6.

- **Verificado sem janela** em 2560×1440 16:9, nos dois renderizadores: seleção de Digimon, login
  e lobby com imagem correta e 60 fps; `soak.py --golden` e `--vulkan --golden` continuam passando
  na configuração original.
- **Confirmado pelo usuário (2026-11-24):** jogando em 1440p 16:9, "rodando bem".
- **A tela pisca distorcida por um quadro** (Vulkan; no OpenGL, "o chão pisca preto"), mais em
  áreas pesadas. Causa achada com a caixa-preta de quadros (`PORT_NOTES.md` §7.7): a cada volta
  do anel do pushbuffer o executor pulava os primeiros comandos (patch 4.11 no toolkit).
  Verificado sem janela: nenhum clarão detectado e o estado misturado sumiu dos logs (1440p
  16:9, Vulkan e OpenGL). **Aguardando o usuário confirmar jogando.**
- **Confirmado pelo usuário (2026-11-24):** a piscada com distorção sumiu no Vulkan; "jogo mais
  fluido, parecendo o original".
- **Observação do usuário (2026-11-24, DW4R-2):** jogando, o chão que escurece aparece **menos no
  OpenGL** e a imagem fica mais estável do que no Vulkan. Não foi medido nem explicado; é uma
  pista nova para o defeito abaixo (os dois renderizadores diferem na apresentação — o Vulkan não
  espera a GPU e não traz o quadro de volta — e não no desenho). O launcher passou a dizer isso
  na descrição do OpenGL e em Suporte.
- **Corrigido em 2026-11-26 (falta rodar os testes sem janela): o chão que escurecia.** Causa: o
  passe de sombra projetada usa texgen (EYE_LINEAR), que o executor ignorava; o piso inteiro
  amostrava um ponto só do alvo de sombra e, de quebra, nenhum personagem tinha sombra.
  Implementado em `ffp_vertex()` no toolkit (`PORT_NOTES.md` §4.8, §7.8). **Confirmado pelo
  usuário jogando** (Linux, Vulkan, 1440p 16:9; Central Area e cavernas, onde acontecia com
  muita frequência): o chão não escurece mais, os Digimon têm sombra e ela está correta.
  **Sem janela (2026-11-26):** `soak.py --golden`, `--opengl --golden` e `--wine --golden`
  passam; as capturas do lobby mostram a sombra sob os personagens no Vulkan e no OpenGL
  (ausente nas referências antigas, que foram atualizadas). Depois o usuário repetiu os mesmos cenários com **OpenGL** e também
  funcionou ("tá 100%"). **Não verificado:** Windows real. O texto abaixo é o histórico do defeito.
- **(histórico) o chão escurece por alguns quadros** (Central Area, caverna; Vulkan e OpenGL).
  Acontece também em 480p 4:3 (não é do widescreen). Causa não determinada; tudo o que foi medido
  e descartado está em `PORT_NOTES.md` §7.8. **Defeito conhecido, não resolvido** (decisão do
  usuário); cosmético.
- **Fade / escurecimento em 4:3 no widescreen — corrigido (2026-11-24, DW4R-2); confirmado pelo
  usuário jogando ("melhorou muito os efeitos"):** o fade de troca de cenário e o escurecimento atrás de menus cobriam só o
  meio da tela (`PORT_NOTES.md` §7.6). Verificado sem janela na transição login → lobby, Vulkan e
  OpenGL. A tela de loading agora ocupa a tela larga, esticada.
- **HUD em widescreen (2026-11-24, DW4R-2), aguardando o usuário confirmar:** a faixa do HUD vai
  de borda a borda e o retrato/HP/MP ficam ancorados no canto, com a proporção certa
  (`PORT_NOTES.md` §7.6). Verificado sem janela em 16:9, 21:9 e 16:10, 1 jogador.
- **Minimapa das fases enorme — corrigido (2026-11-24, DW4R-2); confirmado pelo usuário em 4:3,
  16:9 e 21:9 no OpenGL, e em 21:9 no Vulkan:**
  o recorte de 120×120 do mapa não era aplicado (valia também em 4:3). Agora os dois
  renderizadores cortam, e em tela larga o minimapa fica ancorado no canto (`PORT_NOTES.md`
  §7.6, patch 4.15). Goldens iguais; o mapa em si só o usuário alcança.
- **Menu do START em 21:9 — corrigido (2026-11-24); confirmado pelo usuário ("está perfeito agora"):** a regra da
  faixa do HUD pegava a barra de ajuda do menu (`PORT_NOTES.md` §7.6). Verificado sem janela em
  21:9 e 16:9.
- **Launcher sem a API "CPU" (2026-11-24, decisão do usuário):** o seletor oferece só Vulkan e
  OpenGL; uma configuração salva com "cpu" vira Vulkan. O rasterizador em CPU continua existindo
  para desenvolvimento (`DW4_SW_RENDER=1 ./run.sh`, `soak.py --sw`): é o árbitro dos bugs de imagem.
- **Launcher (2026-11-24, DW4R-2):** Gráficos na ordem API → Imagem → Janela → Desempenho; a
  janela abre maior (até 1120×940, limitada pelo monitor) e a barra de rolagem fica sempre à
  vista quando há mais conteúdo; só a descrição da API escolhida aparece.
- **Launcher (2026-11-24):** visual novo inspirado nos menus do jogo, API gráfica como primeiro
  item de Gráficos, limite de quadros **30 (padrão, a velocidade do jogo no Xbox segundo o
  usuário)** / 60. A lógica do jogo anda por quadro: a 60 tudo roda no dobro da velocidade
  (`PORT_NOTES.md` §7.9).
- **4K (3840×2160) a 60: 30–48 fps na Central Area** (usuário, Vulkan). Causa medida: a cópia
  do quadro da GPU para a janela custa ~15 ms por quadro em 4K (`PORT_NOTES.md` §7.6). Solução
  conhecida e não feita: apresentar direto pela GPU (swapchain).
- **Aberto: 60 → 34–47 fps em áreas pesadas** (32–38 mil draws por frame). Não investigado.
- **Confirmado pelo usuário:** o popping nas laterais "melhorou bastante" com o gancho de descarte.
- **Histórico:** objetos surgindo/sumindo nas laterais em widescreen — correção em
  `src/hooks/widescreen.c` + gancho `sub_000BC050_enter` (alarga o teste de descarte do motor,
  `PORT_NOTES.md` §7.6), compilada mas ainda não executada. A primeira tentativa (escala
  `_outerFrustCullScale`) não resolveu.
- **Não verificado:** 16:10 / 21:9 / 4K, fases além do que o usuário jogou.

## Tela branca depois de alguns minutos — memória do guest nunca era devolvida (2026-11-24, DW4R-3)

**Sintoma (usuário, v0.3.0):** ao salvar e voltar para a Central Area a tela ficou toda branca.
**Causa (log da sessão):** 60 mil `[CONTIG] arena exhausted`; `allocs=5695 frees=0`; os 64 MB de
memória contígua (onde o D3D põe texturas e vertex buffers) esgotados aos ~400 s. O toolkit só
devolve memória (contígua e heap) com `RECOMP_HEAP_RECLAIM`; sem ela toda troca de área só
acumula. Existia desde o primeiro release; aparece em qualquer sessão com várias trocas de área.
**Correção:** `RECOMP_HEAP_RECLAIM=1` como default (`recomp_manual.c`; `DW4_NO_HEAP_RECLAIM=1`
desliga). Amped 2 e Def Jam (v0.9.1) fazem o mesmo.
**Verificado sem janela:** no lobby, memória contígua em uso 22 MB → 8,5 MB (`frees=893`);
goldens iguais em Vulkan e OpenGL; cenário de ~105 s repetido 3× sem erro.
**Confirmado pelo usuário jogando (2026-11-24):** "parece que foi corrigido". Não sei quanto
tempo nem quantas trocas de área teve essa sessão. Muda o endereço de toda alocação depois do primeiro free: se aparecer
crash novo, comparar com `DW4_NO_HEAP_RECLAIM=1`.

## Caixa de diálogo de ponta a ponta em widescreen (branch `DW4R-4`, 2026-11-24)

Em 16:9 e 21:9 o fundo e as linhas da caixa de diálogo (fala de NPC e mensagem do sistema) vão de uma
borda à outra, como em 4:3; retrato, nome, texto e seta ▼ ficam na coluna 4:3 do meio. O conteúdo
chegou a ser ancorado à esquerda (primeira escolha do usuário); jogando, ele viu que o texto não
aproveita a largura extra e pediu centralizado. Motivo: as quebras de linha estão escritas no
texto do jogo (`\r\n` em UTF-16 no `area.afs`, uma string por página), não são calculadas.
Regra em `ro_squeeze` (`src/hooks/render_opts.h`), comum aos dois renderizadores; detalhes em
`docs/WIDESCREEN_DIALOGO.md` e `PORT_NOTES.md` §7.6. `DW4_WS_DIALOG=0` volta ao comportamento antigo.

- **21:9: a mesma regra, conferida só pelo usuário jogando** ("conferi aqui também 21:9 e tá
  legal", 2026-11-24). Primeiro ele pediu para não mexer em 21:9; aprovado o 16:9, pediu o mesmo
  lá e dispensou o teste sem janela. Nenhuma execução do `soak.py` em 21:9 com essa regra.
- **Verificado sem janela** (Vulkan e OpenGL, 720p 16:9, lobby, `tests/scenarios/dialogo.txt`):
  os dois tipos de caixa parados, a entrada deslizando, o menu do START e o HUD iguais a antes;
  goldens 4:3 iguais nos dois renderizadores.
- **Confirmado pelo usuário jogando (2026-11-24):** testou em alguns personagens, "tá bom assim".
- **Rodapé do menu do START (mesmo dia, depois do commit `cb37217`):** as duas caixas do rodapé
  passavam da coluna 4:3 em tela larga; agora as tiras são cortadas em 0..640 antes de serem
  espremidas (`PORT_NOTES.md` §7.6). Verificado sem janela em 16:9 nos dois renderizadores;
  a animação do menu e outros menus não foram vistos sem janela. **Confirmado pelo usuário
  jogando:** "ficou ótimo assim, funcionou".
- **Não verificado:** lojas, perguntas com escolha, menu do portal, falas nas fases, retrato do
  lado direito (se existir), 2–4 jogadores.

### Loading do boot e faixa do título de ponta a ponta (2026-11-24)

Em 16:9 e 21:9 a linha do "Loading..." (antes dos logos) e a faixa escura atrás de "Press START
button" / "Game Start / Option" ficavam na coluna 4:3; agora não são espremidas. O texto
"Loading..." vai para o fim da linha, à direita. Regras em `ro_squeeze`; geometria em
`PORT_NOTES.md` §7.6. Sem execução sem janela (o usuário dispensou); **confirmado pelo usuário
jogando** ("ótimo, aprovado").

## Release v0.3.2 (2026-11-24)

Acabamento do widescreen: caixa de diálogo, rodapé do menu do START, loading do boot e faixa do
título. Notas em `docs/releases/v0.3.2.md`; PR #5 (`DW4R-4` → `main`), tag `v0.3.2` na `main`.
Pacote conferido fora do projeto (`--selftest` ok; boot sem janela até o menu do título pelo
AppImage, em 4:3: `Config: launcher v0.3.2`, renderizador Vulkan de dentro do pacote, saves na
pasta de teste, sem CRASH/STALL) e **AppImage aberto e testado pelo usuário antes de publicar**.
Goldens 4:3 conferem em Vulkan e OpenGL. Anexos no GitHub com tamanho e SHA-256 iguais aos de
`dist/SHA256SUMS-v0.3.2.txt`. Não conferido: o `.tar.gz` aberto; widescreen dentro do pacote sem
janela.

## Release v0.3.1 (2026-11-24)

Só a correção da tela branca (memória do guest devolvida). Notas em `docs/releases/v0.3.1.md`.
Pacote conferido fora do projeto (`--selftest`; boot → lobby sem janela com os 4 goldens;
`frees=893`, nenhuma `arena exhausted`) e **aberto e jogado pelo usuário antes de publicar**.

## Release v0.3.0 (2026-11-24)

Desempenho (espera por evento, Vulkan direto pela GPU, modo paralelo), widescreen (fade, HUD,
minimapa, menu do START em 21:9), recorte do minimapa, launcher e READMEs. Notas em
`docs/releases/v0.3.0.md`. Pacote conferido fora do projeto: `--selftest`, jogo sem janela até o
título e, dentro de um gamescope sem tela, janela com swapchain (`apresentacao: direta`).
Não conferido no pacote: janela real, som, controle, leitura de imagem de disco.

## Até onde o jogo foi testado (informado pelo usuário, 2026-11-24)

Terminal Area (lobby), Central Area, Death Valley e Humid Cave — a parte inicial do jogo. Nada
depois disso foi executado. É o que os READMEs passam a dizer.

**2026-11-26:** com um save importado (nível 956) o usuário jogou várias áreas mais adiante e a
arena de um chefe, no Linux, e segue avançando pelos chefes para zerar; os nomes das áreas não
foram informados.

## Desempenho: CPU, núcleos e GPU (2026-11-24, branch `DW4R-2`)

Detalhes e medições em `PORT_NOTES.md` §4.13, §4.14, §7.5b e §8.x.

- **Uso de CPU: de ~195% para ~28% de um núcleo no lobby.** Duas threads giravam à espera do
  vblank (a do jogo e a da GPU emulada); agora dormem e acordam por evento. Pesa sobretudo em
  máquinas de 2–4 núcleos e notebooks. Verificado sem janela, goldens iguais.
- **Vulkan apresenta direto pela GPU** (swapchain na janela, quadros em voo): o frame não é mais
  copiado GPU → CPU → janela. Lobby em 4K 16:9 com janela (dentro de um gamescope sem tela):
  49 → 60 fps, 15,9 → 1,2 ms por frame no renderizador. Sem janela, ou se o swapchain não sobe,
  vale o caminho antigo. O OpenGL não mudou.
- **Modo paralelo (experimental, desligado):** launcher → Gráficos → Desempenho, ou
  `RECOMP_KICK_AHEAD=1`. Jogo e executor deixam de se revezar (3,8 ms por frame de espera no
  lobby → 0). Validado só até o lobby.
- **Por máquina:** placa escolhida pela que apresenta na janela; modo de vsync pelo que o driver
  oferece; a thread de ack não gira em máquina de 1–2 núcleos.
- A caixa-preta de quadros passou a ser opcional (`DW4_FRAME_RING=1`).
- **Confirmado pelo usuário jogando (2026-11-24, RTX 5070, Vulkan, com janela):** 4K a 60 fps
  cravados nas áreas que antes ficavam abaixo de 40 fps; 1440p igual; uso de CPU do sistema de
  ~20% para 5–7%. "Perfeito em relação a performance nessa máquina."
  Esse teste foi com o modo paralelo **desligado**.
- **Modo paralelo confirmado pelo usuário (2026-11-24):** jogou com ele ligado sem problemas;
  uso de CPU e GPU na mesma faixa do teste desligado nesta máquina (já cravada em 60 fps, então
  o ganho não aparece aqui). Continua desligado por padrão.
- **Ainda não verificado:** tela
  cheia / redimensionar / minimizar, limite de 30 fps com janela, AMD/Intel e máquinas mais
  fracas, recarga a quente no modo direto.
- **Não feito:** paralelizar o executor do toolkit (é onde está o custo de CPU que sobrou);
  apresentação direta no OpenGL.

## Plugar o controle com o jogo aberto fechava o jogo — RESOLVIDO (2026-11-24)

`malloc(): unaligned tcache chunk detected` ao conectar o controle. Corrida entre a thread da
janela e a do USB emulado na lista de joysticks do `sdl2-compat` (patch 4.9 no toolkit,
`PORT_NOTES.md` §4.9; achado pelo core dump). Reproduzido sem jogo com `scripts/test_pad.sh`
(código antigo: 8/8 abortam; corrigido: 3/3 passam). **Falta o usuário confirmar com o controle de
verdade.** Não tem relação com o Vulkan (aconteceu numa sessão em Vulkan, mas o defeito é da
camada de entrada). É candidato a ser também a "corrida que corrompe o heap" nunca localizada
(mesma mensagem) — **não confirmado**.

## Crash ao pular o vídeo de abertura — CORRIGIDO (2026-11-26, `DW4R-12`, v1.0.0)

Causa: corrida entre a thread principal (destrói o filme) e a thread mwidle do CRI, que no
console não roda enquanto a principal trabalha (prioridade, uma CPU). Correção: a passada da
mwidle respeita a seção crítica do CRI e cede a vez (`recomp_manual.c`, `sub_00257FB0`;
`PORT_NOTES.md` §4.21; `DW4_CRI_IDLE_GATE=0` desliga). **Medido sem janela:** 128 de 128
execuções limpas no Linux (antes 3 em 64 no mesmo dia; histórico 11 em 231) e 16 de 16 no Wine;
goldens conferem nos dois renderizadores e no Wine. **Com janela:** o usuário, que sempre pula
o vídeo, rodou o pacote de teste em Windows 11 real em 2026-11-26 (2 execuções, Vulkan 1440p) sem
crash; como ele nunca viu o crash, isso não é um antes/depois. Na primeira dessas execuções houve
uma pausa de 16,6 s sem flip na tela de carregar o save (a abertura de `SaveMeta.xbx` em
`%APPDATA%` demorou; a leitura em fluxo do CRI seguiu durante a pausa); não se repetiu na segunda
nem aparece nos 8 logs da v0.5.2. Causa não determinada (o despejo de threads não existe no Windows). O travamento único
de 2026-11-24 no mesmo ponto (abaixo) não reapareceu, mas era 1 em ~14 e pode ter outra causa.
O histórico da investigação segue abaixo.

## Crash intermitente conhecido (histórico)

- **Pular a abertura com START durante o vídeo às vezes encerra o jogo** (2 de 8 execuções sem
  janela em 2026-11-24, tanto no build de desenvolvimento quanto no de release). Assinatura no log:
  `[ICALL] alvo 0x00000000 ... ret guest 0x00277028` (ou `0x0026A1E0`) logo após o START, depois
  `HalReturnToFirmware routine=2` (o próprio jogo desiste) e um SIGSEGV em `glBindFramebuffer` na
  saída. É o mesmo caso visto antes e não reproduzido (`ret guest 0x00277037`). Reproduzir:
  roteiro `f1000:enter` + `wait_flips:500`, várias vezes. Causa não investigada.
- **2026-11-24 (DW4R-4): travamento, não crash, no mesmo ponto.** 1 de ~14 execuções sem janela do
  roteiro `dialogo.txt` (Vulkan, 720p 16:9, com o jogo do usuário aberto ao mesmo tempo): START
  em `f1060` pulou o vídeo, o jogo parou de dar flips no 1171 (~1,9 s depois) e ficou assim até
  o tempo estourar. **Sem** `[ICALL] alvo 0x00000000`. Despejo: thread principal em `003BEA20 ←
  0024D2E5 ← 00257F47 …`, worker de leitura em `sub_00012E72 → sub_0029E4C1`. Log:
  `build/soak/20261124-230844/01/run.log`. Não investigado; a repetição seguinte passou.
- **2026-11-24 (DW4R-2):** o usuário, jogando com janela, relata que pula o vídeo sempre e nunca
  mais viu o crash. Sem janela ele **continua**: `soak.py --scenario tests/scenarios/title.txt
  --runs 16` → 2 CRASH + 1 execução com o mesmo `[ICALL] alvo 0x00000000` que sobreviveu
  (`ret guest 0x002773A6` / `0x0026A1E0`, logo após o `f1000 enter`). O roteiro aperta START
  sempre no flip 1000 (~17,5 s); não se sabe se a diferença é o instante do aperto ou a janela.

## Launcher e pacote de release

**Release v0.2.0 (2026-11-24):** gerado a partir da `main` depois do merge do PR #1. Primeiro
pacote com `libdw4_vk.so`. Conferido fora do projeto: AppImage `--selftest`; jogo sem janela até a
tela título com o Vulkan carregado de dentro do pacote, limite de 30 fps, saves e capturas na
pasta de dados de teste. No pacote, F9/F12 gravam em `~/.local/share/dw4-recomp/shots/`
(`DW4_SHOT_DIR`, definido pelo launcher). Não conferido: janela, som e controle com as
bibliotecas do pacote; outra distribuição.

- **Launcher** (`./launcher.sh`, PySide6 + QML, `launcher/`): telas Jogar, Gráficos, Controles,
  Saves e dados, Suporte; pt-BR/en. Lê a imagem do disco direto (`launcher/xiso.py`) ou uma pasta.
  `--play`, `--selftest`, `--screenshot`.
- **Pacote** (`scripts/package_release.sh <versão>`): `dist/*.AppImage` (69 MB) + `.tar.gz` +
  `SHA256SUMS`. Traz launcher congelado (PyInstaller sobre Python portátil), jogo e bibliotecas
  (SDL2 da roda `pysdl2-dll`, libepoxy, libcrypto). glibc mínima 2.38, imposta pelo script.
  Dados gravados em `~/.local/share/dw4-recomp/`.
- **Conferido:** AppImage roda `--selftest`, renderiza as telas fora da tela e inicia o jogo sem
  janela até a tela título com as bibliotecas do pacote; importação de imagem testada com imagens
  **sintéticas** (partição e completa).
- **Não conferido:** imagem de disco real; a SDL2 embutida abrindo janela/áudio/controle de
  verdade; os diálogos de arquivo; qualquer outra distribuição.

## Estudo dos ports de referência

`docs/REFERENCIAS.md` (2026-11-23): comparação dos 5 clones em `refs/`, o que têm em comum para
jogar e para desenvolver, correções de runtime candidatas a portar e a discussão OpenGL × Vulkan.

## Direção: Vulkan e três plataformas (decidido em 2026-11-24)

- Alvo do projeto: **Linux, macOS e Windows**. Hoje só Linux funciona.
- **Back end Vulkan em desenvolvimento** (`src/hooks/nv2a_vk_backend.c`, `src/hooks/shaders/`,
  `third_party/Vulkan-Headers`); o OpenGL 3.3 segue como padrão e referência até o Vulkan passar
  nos mesmos frames de referência.
- Só Linux hoje, a portar: `CMakeLists.txt` (recusa Windows/macOS), `src/main.c` (sinais POSIX,
  falha de MMIO), `gl_host.c` (EGL, `dlopen`), `stall_watch.c` (`/proc`), empacotamento
  (AppImage), pasta de dados XDG do launcher. macOS em Apple Silicon precisa ainda de um decodificador
  de falhas de MMIO para aarch64 (o nosso é x86-64); BLiNX 2 e Def Jam já rodam em macOS com o
  mesmo toolkit (`docs/REFERENCIAS.md`).

## Port para Windows (branch `DW4R-5`, iniciado em 2026-11-25) — EM ANDAMENTO

- **Decisão:** Vulkan no Windows (mesmo `nv2a_vk_backend.c` e mesmos shaders); D3D11 fica para
  depois, se um dia fizer sentido. Desenvolvimento por compilação cruzada no Linux (MinGW-w64) e
  teste no Wine/Proton; Windows de verdade só para a conferência final.
- **Funciona (2026-11-25):** `scripts/build_win.sh` gera `build-win/dw4_recomp.exe` (MinGW GCC
  16.2) e `scripts/soak.py --wine --golden` passa: no Wine 11.22, sem tela, o `.exe` faz o boot,
  cria o dispositivo Vulkan (RTX 5070), roda o roteiro até o lobby a ~59 fps e os 4 frames de
  referência conferem. O `.exe` não importa nenhuma DLL do DirectX (só `SDL2.dll`, `vulkan-1.dll`,
  `KERNEL32`, `SHELL32`, `WINMM` e a CRT universal).
- **Como:** `build_win.sh` baixa o SDL2 2.32.10 para MinGW (SHA-256 fixo) e gera a biblioteca de
  importação da `vulkan-1.dll` dos cabeçalhos em `third_party/Vulkan-Headers`, tudo em
  `tools/win-deps/`. O que depende do sistema saiu de `main.c`, `gl_host.c` e `stall_watch.c` para
  `src/hooks/host_os.h` (`host_os_posix.c`, `host_os_win32.c`). No Windows o renderizador Vulkan
  entra no executável (`DW4_STATIC_RENDERERS`, sem recarga a quente) e o toolkit usa SDL2 para
  janela, controle e áudio (`XBOXRECOMP_SDL_HOST`, `PORT_NOTES.md` §4.16).
- **Com janela no Wine (usuário, 2026-11-25):** jogou lobby, Central Area, liberou o Death Valley e
  fez o tutorial, a 30 fps (`DW4_FPS_LIMIT=30`): imagem sem defeito novo (só o já conhecido chão que
  escurece), som normal (SDL2/WASAPI), controle de PS4 funcionando. No log: swapchain recriado ~25
  vezes ao redimensionar e ida e volta da tela cheia (2560x1366) sem erro; saída limpa ao fechar a
  janela. Saves em pasta separada (`build-win/save_data`).
- **Launcher com o build de Windows:** `./launcher.sh --wine` (só a partir do código) usa o launcher
  do Linux para iniciar `build-win/dw4_recomp.exe` no Wine, com as opções de vídeo salvas; força
  Vulkan, prefixo em `tools/win-deps/wineprefix`, saves em `build-win/save_data`. É ferramenta de
  desenvolvimento, não o launcher de Windows (que não existe ainda). Só o `--selftest --wine` rodou.
- **1440p 16:9 a 60 fps pelo `./launcher.sh --wine` (usuário, 2026-11-25):** estável no geral;
  Central Area cai a ~55 fps no trecho mais pesado e o Death Valley tem engasgos curtos até ~45 fps.
  No log (`logs/run-20261125-143212.log`), médias de 5 s: mediana 59,99, mínima 56,39 (os 45 são
  mais curtos que a janela de 5 s); nos quadros pesados o jogo passa ~9 ms esperando o executor
  NV2A. No Linux nativo a mesma placa segura 60 nessas áreas. Causa não investigada; não dá para
  separar ainda o custo do Wine do custo do build de Windows (no roteiro do lobby sem tela o `.exe`
  no Wine usou 35% de um núcleo contra 28% do build Linux). Descartado: TLS emulado (o MinGW usado
  tem TLS nativo; não há `__emutls` no `.exe`).
- **NÃO verificado:** teclado; Proton; Windows real; qualquer placa que não seja NVIDIA; fases além
  do tutorial; 60 fps com janela. O relatório de crash do Windows (`host_os_win32.c`) nunca foi
  exercitado.
- **OpenGL no Windows (2026-11-25):** os dois renderizadores ficam dentro do `.exe`
  (`DW4_STATIC_RENDERERS`); o contexto 3.3 core é WGL sobre uma janela escondida (`gl_host.c`) e a
  libepoxy 1.5.10 é compilada do código-fonte pelo `build_win.sh` (meson do `.venv`, SHA-256 fixo) e
  vai no pacote como `libepoxy-0.dll`. `soak.py --wine --gamescope --opengl --golden` passa (Wine
  dentro de um gamescope sem tela: sem tela nenhuma o Wine não cria janela, o WGL falha e o jogo cai
  no Vulkan — o soak agora acusa isso como INCOMPLETO). **Com janela (usuário, 2026-11-25, pelo
  `./launcher.sh --wine`, 1440p 16:9 a 60 fps): "rodou normal".** No log
  (`logs/run-20261125-153730.log`): contexto WGL na RTX 5070, imagem 2560x1440, controle de PS4 e
  áudio WASAPI, nenhum crash, saída limpa; sessão curta (~65 s, 13 medições de fps, mediana 59,3,
  mínima 44,9), então desempenho em área pesada não foi medido. Causa de um crash achado no caminho: PORT_NOTES §7.11.
- **Pacote (2026-11-25):** `scripts/package_win.sh vX` gera `dist/…-windows-x86_64.zip` (`.exe` sem
  símbolos, `SDL2.dll`, `libepoxy-0.dll`, `run.bat` com as opções no começo, README bilíngue,
  licenças) e guarda o `.exe` com símbolos em `dist/…debug.exe` (não publicar). Barreiras: arquivo
  do jogo, caminho da máquina de build, DLL fora da lista. O `.exe` do pacote passou no
  `soak.py --wine --golden` fora do projeto. O `run.bat` em si **não foi executado** (o Wine não
  tem PowerShell de verdade para o carimbo de hora do log; há reserva com número aleatório).
- **Release `v0.4.0`** (2026-11-25; publicado como release normal e "latest" depois que o usuário
  mesclou o PR #7 e pediu): primeiro com Linux **e** Windows — AppImage, `.tar.gz` e `.zip` de Windows, um
  `SHA256SUMS-v0.4.0.txt` só. O AppImage passou fora do projeto (`--selftest` e jogo sem janela até
  o lobby com os frames de referência, Vulkan e OpenGL); o build de Linux desta versão não foi
  jogado com janela. O usuário vai testar o `.zip` em Windows 11 real (dual boot) e voltar com os logs.
- **Ajustes pensados para Windows real, nunca exercitados:** sono do limitador de quadros pelo
  temporizador de alta resolução do toolkit (`fps_limit.c`); `SDL_WINDOWS_DPI_AWARENESS` para
  monitores com escala (`host_os_win32.c`).
- **Windows 11 real (usuário, 2026-11-25, v0.4.0 pelo `run.bat`): "funcionou".** Nenhum log foi
  trazido, então desempenho, API usada e resolução nesse teste não estão registrados.
- **Launcher no Windows (branch `DW4R-6`, 2026-11-25, publicado na v0.4.1):** o usuário esperava o
  launcher e o pacote só tinha o `run.bat`. Agora a entrada é `DigimonWorld4-Recomp.exe`
  (`packaging/windows/launcher_stub.c`: abre `python\pythonw.exe launcher\dw4_launcher.py`, define
  `DW4_PACKAGED` e `DW4_APP_DIR`). O pacote leva o Python embutível oficial 3.12.10 e o PySide6
  6.12.0 de Windows (versões e SHA-256 fixos em `package_win.sh`; PyInstaller não faz compilação
  cruzada), podado ao que o launcher usa: `.zip` de 53 MB, 142 MB extraído. Layout igual ao do
  Linux (`game/`, `launcher/`, `python/`). Dados do usuário em `%APPDATA%\dw4-recomp\`; o
  `run.bat` saiu. No `dw4_launcher.py`: `WIN`/`PACKAGED`, placa de vídeo e processador pelo
  registro, Vulkan por `vulkan-1.dll`, idioma `Portuguese_*`, relatório sem `freedesktop_os_release`.
  **Testado só no Wine**, com os arquivos do `.zip`: `--selftest`, as cinco telas capturadas e
  conferidas a olho (`DW4_QPA=windows` dentro do gamescope sem tela), e `--play` até o lobby com
  os frames de referência em Vulkan e OpenGL. **Não testado:** Windows real; seletores de arquivo,
  leitura de `.iso`, backup/importação de saves e relatório (nem no Wine).
  Armadilhas do teste no Wine: ele não repassa variáveis `QT_*` ao programa, e a plataforma
  "offscreen" do Qt no Windows não tem fontes (texto em quadradinhos) — por isso o `DW4_QPA`.
- **Falta:** despejo de threads no travamento (`dw4_dump_all_threads` é um aviso no Windows);
  amostrador de CPU (`prof.c` é só Linux). O `.exe` do jogo é de console, mas iniciado pelo
  launcher não abre terminal. A janela do OpenGL usa o renderizador padrão da SDL, que
  no Windows é Direct3D por dentro da SDL — o nosso código não usa DirectX.

## Issue #24 e relatório de problema (2026-12-15, `DW4R-17`)

**Issue #24 (aberta, sem causa conhecida):** `leofrederiche`, v1.1.0, Fedora 45, Xeon 2650 v4,
RX 580 4 GB (primeira placa AMD de que se tem notícia): a 60 fps, depois de 5 a 10 minutos a música
para às vezes, o som do menu de skills é cortado e o loading seguinte trava. Sem log anexado; foi
pedido na issue (esperar ~15 s no travamento, relatório + `run-*.log`, uma execução com
`DW4_CRI_TRACE=1`, pacote/API/resolução, se acontece a 30 fps). Hipótese sem prova: as threads de
fluxo/leitura do CRI, de que os três sintomas dependem. Não foi reproduzido aqui.

**Relatório mais completo e "Relatar um problema"** (`launcher/report.py`, `scripts/test_report.py`; publicado na v1.2.0 em 2026-12-15):

- O relatório antigo só levava as últimas 300 linhas do log; o despejo de um `[STALL]` (até ~45
  linhas por thread) e o que acontece minutos antes do travamento ficavam de fora.
- Agora o último log é lido inteiro: veredito, como o processo terminou (o launcher passou a anotar
  `[LAUNCHER] game process ended: exit code …` no fim do log), bloco `[CRASH]` e blocos `[STALL]`
  inteiros com as 40 linhas úteis anteriores, linhas de erro distintas com contagem, rastreio
  `[CRI]`, contagens (ICALL, UNIMPL, stubs), série de fps a cada 5 s, começo sem ruído e as 300
  linhas do fim. No cabeçalho entram também tipo de instalação, memória, monitores, loader do
  Vulkan, variáveis de ambiente relevantes, saves (quantidade e tamanho, sem conteúdo) e a lista
  das sessões guardadas com duração e como cada uma terminou.
- Suporte → **Relatar um problema** (mesmo desenho do launcher do Digimon World Data Squad Recomp):
  grava `relato-….zip` (relatório + os 3 últimos logs inteiros, até 20 MB cada, sem o nome da pasta
  pessoal), abre a pasta e abre no navegador uma issue nova já preenchida. Nada é enviado sozinho.
- Verificado: `scripts/test_report.py` (31 de 31), `./launcher.sh --selftest`, a aba Suporte
  capturada fora da tela em pt e en, e o diagnóstico lido de logs reais desta máquina (um com
  crash). O usuário clicou no botão no Linux em 2026-12-15 (pelo código-fonte): abriram o
  navegador com a issue e a tela para enviar o arquivo. **Não verificado:** o botão no Windows, o
  pacote congelado (AppImage) e o de Windows com o `report.py` novo, memória/monitores no Windows,
  e um log real com `[STALL]` (o teste usa um sintético).
- Pacotes da v1.2.0: quadros de referência conferem com os executáveis de dentro dos pacotes
  (Linux com Vulkan; Windows no Wine com Vulkan e com OpenGL); AppImage fora do projeto com
  `--selftest` e o jogo até a tela título pelo launcher (log com a linha `[LAUNCHER]`); launcher
  de Windows com `--selftest` no Wine (código de saída 0). O relatório e o botão não foram
  exercitados de dentro dos pacotes, só a carga do módulo.
- A resposta na issue #24 foi editada para pedir o `.zip` do Relatar um problema da v1.2.0.

## Relato do usuário sobre o estado geral (2026-11-26)

"O jogo no Windows e no Linux está jogável, estão no mesmo patamar de desempenho. Acredito que
como está hoje o jogo já dá para zerar, só não foi testado até o final ainda. Mas está fluido."
E depois: "o jogo já tem o desempenho excelente na minha máquina, porém só foi testado nela."
Mais tarde no mesmo dia, sobre o **Windows 11 real**: "roda a 60 fps em 4K também com Vulkan;
em OpenGL vi quedas de framerate em áreas pesadas para 40 fps". (Leituras dele jogando, sem log;
a resolução do teste com OpenGL não foi dita.)
Ou seja: Windows 11 real jogado e fluido; uma máquina só (RTX 5070,
Ryzen 7 5700X); o alcance testado continua sendo as primeiras áreas; "dá para zerar" é
expectativa dele, não teste. Os READMEs passaram a dizer isso no lugar de "só o começo foi
testado / nunca foi executado".

## Jogo zerado no Windows 11 (relato do usuário, 2026-11-30)

"Cheguei a zerar o jogo usando essa máquina (RTX 5070) jogando no Windows. O jogo está
completamente jogável." Relato dele, sem log; renderizador, resolução e save usados não foram
ditos (em 2026-11-26 ele avançava pelos chefes com o save de nível 956 importado do GameFAQs).
No Linux: várias áreas e chefes, não o jogo do começo ao fim. Multijogador continua sem teste.
Os READMEs passaram a dizer que o jogo foi zerado e que roda em máquina fraca (seção abaixo).

## Primeira máquina fraca e primeira placa que não é NVIDIA: notebook com Intel HD 5500 (2026-11-27)

Relato do usuário com os logs do launcher (4 execuções, ~25 min ao todo, AppImage v1.1.0):
notebook Lenovo, **i5-5200U (2 núcleos / 4 threads, 2,2 GHz), 12 GB, Intel HD Graphics 5500
(Broadwell GT2), Linux Mint 22.3, Mesa (Vulkan 1.3.318)**. "Rodou bem na faixa dos 30 fps."

- **Funciona:** Vulkan escolheu a Intel (placa 0) e não o llvmpipe (placa 1); swapchain em
  mailbox, quadros em voo; nenhum crash, erro do Vulkan ou travamento; as 4 execuções fecharam
  pelo atalho do controle. Só Vulkan foi usado; OpenGL nessa máquina não foi testado.
- **Limite de 30 fps, 480p 4:3:** mediana 30,0; 94 de 127 amostras de 5 s em 30, o resto entre
  20 e 29.
- **Limite de 60 fps, 480p:** mediana 43 fps (28 a 60). **720p 4:3:** mediana 28 (execução curta).
- **Três gargalos diferentes** (lidos das linhas `[VK] ... fps` e `[VK] jogo:`):
  1. *Vídeos (abertura/logos): ~19 fps em todas as execuções.* 42 ms por quadro de CPU no back
     end com a GPU ociosa (0,2 ms): é o decode da textura do vídeo, 1024×512 swizzled A8R8G8B8
     (fmt 0x06), um texel por vez em `nv2a_backend_decode_texture()` → `sample_tex()`. Na máquina
     de desenvolvimento o mesmo decode custa ~16 ms e passa despercebido. **Não corrigido**;
     candidato: caminho rápido (deswizzle direto) para os formatos de 32 bits.
  2. *Áreas de muita geometria (9–11 mil draws, 28–38 mil triângulos por quadro): 23–34 fps.*
     GPU ociosa (0,4 ms), back end 5–7 ms; o jogo passa 20–31 ms por quadro esperando o executor
     do pushbuffer (CPU, uma thread). É o **meio da Central Area** (o usuário ficou parado lá:
     ~9200 draws, ~30 mil triângulos, 25 kicks por quadro).
     **Modo paralelo não ajuda nesse ponto** (segunda bateria, mesmo dia, 480p 4:3, limite de 60,
     parado no mesmo lugar): desligado 27–30 fps, ligado 28–29 fps, duas execuções. Ligado, a
     espera pelo executor some do contador (0 ms) e o quadro continua em ~34 ms: o limite é CPU,
     e os logs não dizem em qual thread (jogo ou executor). O mostrador marcou 65% de CPU em
     média, pico de 73% (4 threads lógicas, 2 núcleos); sem número de GPU, como esperado (só há
     leitura de GPU para NVIDIA no Linux). Falta um perfil de CPU (`DW4_PROF`) desse ponto.
  3. *Uma área de pouca geometria (500–2500 draws, 4–10 mil triângulos): 28–45 fps com a GPU
     como limite* (14–28 ms por quadro esperando a GPU, mesmo em 480p). Não se sabe qual área
     nem qual efeito pesa na Intel; não apareceu na segunda bateria.
- **Não verificado:** imagem e som (só o usuário viu; ele não relatou defeito), se os vídeos
  ficam lentos ou fora de sincronia com o áudio a 19 fps, OpenGL, AMD.

## Gravar o que o usuário joga e reproduzir sem janela (2026-11-27)

Para ter um roteiro de teste que chegue a lugares além do lobby (o meio da Central Area, para o
perfil de CPU acima) sem escrever os passos à mão: `scripts/record_scenario.sh <nome>` abre o
jogo numa cópia do save e grava cada mudança do controle presa ao número do flip
(`src/hooks/input_record.c`, patch §4.23 no toolkit); `scripts/soak.py --replay tests/local/<nome>`
reproduz sem janela a partir do mesmo save.

- **Verificado sem janela:** o roteiro do lobby gravado e reproduzido a partir de save vazio,
  inclusive com `DW4_FPS_LIMIT=30` na reprodução (tempos de carregamento bem diferentes): chega
  às mesmas telas (capturas `02`–`04` conferem com as referências). `soak.py --golden` passa com
  a gravação ligada.
- **Primeira gravação do usuário (controle de verdade, save existente, até o portal da Central
  Area): a reprodução NÃO chegou**, 0 de 4. Causas e correção (âncora no título + ressincronia a
  cada leitura do jogo) em `PORT_NOTES.md` §4.23. A gravação precisa ser refeita com a versão
  nova; **uma gravação de pessoa reproduzida com sucesso ainda não existe.**
- **Não verificado:** áreas com inimigos (o jogo pode sortear coisas diferentes a cada execução).

## Atualização no Windows falhou por caminho longo; ícone genérico — corrigido na v0.5.2 (2026-11-25, `DW4R-8`)

**Release v0.5.2:** o usuário abriu o `.zip` da v0.5.2 em Windows 11 real e confirmou o ícone
("funcionou o ícone"). A atualização v0.5.1 → v0.5.2 pelo launcher **foi feita por ele em
Windows 11 real em 2026-11-25 e funcionou** (informado em 2026-11-26): é a primeira atualização
de verdade concluída. O AppImage se atualizando sozinho continua só testado contra o servidor
local.

Primeira atualização de verdade (v0.5.0 → v0.5.1), feita pelo usuário em **Windows 11 real**:

- **Falhou** com "Não foi possível gravar a atualização: [Errno 2] ... qrc_qmake_Qt_labs_assetdownloader_init.cpp.obj".
  O caminho completo do arquivo na pasta de preparo (`%APPDATA%\dw4-recomp\update\new\<pacote>\...`)
  tinha 262 caracteres, acima do limite de 260 do Windows. Nada foi instalado (a falha é antes da
  cópia) e o usuário atualizou baixando o `.zip`. Os 4 arquivos longos eram restos de compilação
  que vêm na roda do PySide6 (`objects-Debug`, `objects-RelWithDebInfo`), sem uso.
- **Correção em dois lados**, porque quem prepara a atualização é o launcher **já instalado**
  (v0.5.0/v0.5.1, que não sabe lidar com caminho longo): (1) `package_win.sh` tira esses restos e
  recusa pacote com caminho acima de 125 caracteres (o maior caiu de 219 para 109, sem contar a
  pasta do pacote); (2) `updater.py` usa caminhos `\\?\` no Windows para extrair e copiar.
  Em caso de erro a tela agora mostra também o botão da página de download.
- **Ícone:** a janela do launcher e a barra de tarefas mostravam o ícone genérico (a janela é do
  `pythonw.exe`). O launcher passa a definir o ícone da janela e um AppUserModelID próprio; o
  `dw4_recomp.exe` ganhou o ícone como recurso (a SDL o usa na janela do jogo).
- **Conferido no Wine:** a v0.5.1 publicada (atualizador antigo) preparando e instalando o pacote
  novo; o atualizador novo extraindo e copiando o pacote antigo com caminhos de 398 caracteres;
  `--wine --golden`. Depois o usuário confirmou a atualização em Windows real (acima).
- Do lado bom: no Windows real a consulta, o download e a conferência do hash funcionaram, e a
  v0.5.1 instalada à mão abriu normalmente.

## Áudio repetindo — RESOLVIDO, release v0.5.1 (2026-11-25)

Relato do usuário com o AppImage da v0.5.0: "áudio repetindo às vezes". Causa: na camada Linux
do toolkit, uma thread que voltava a esperar o vblank zerava o evento antes de as outras
acordarem; as threads de som do CRI perdiam vblanks seguidos e o buffer de 341 ms do som em
fluxo tocava de novo (`PORT_NOTES.md` §4.20). Existe desde sempre no Linux; o Windows não tem.
Corrigido em `win32_compat.c`. Medido sem janela: 4 de 5 execuções com repetição antes, 0 de 5
depois; goldens conferem. O usuário jogou com o build do código-fonte e com o AppImage v0.5.1
("funcionando perfeito") e a correção saiu na **v0.5.1** (a v0.5.0 tem o defeito). O `.zip` de
Windows da v0.5.1 só muda de versão: lá o defeito não existia. Diagnóstico novo: `DW4_CRI_TRACE=1`.

No caminho: o crash de pular o vídeo de abertura apareceu 3 vezes em ~55 execuções (2 SIGSEGV, 1
SIGFPE, todos logo após o START em `f1000`); segue aberto.

## Release v0.5.0 (2026-11-25)

Gerado da `main` depois do merge da `DW4R-6`: tudo da seção abaixo. Conferido fora do projeto: o
AppImage (`--selftest`; jogo iniciado pelo launcher de dentro do pacote, sem janela, até o lobby,
frames de referência conferem) e o `.zip` de Windows no Wine (o mesmo). Não conferido nos pacotes:
janela, som, controle; o atualizador rodando de dentro do launcher congelado (só o Python que o
congela consultou o GitHub); Windows real.

## Atalho de fechar, mostrador de desempenho e atualização pelo launcher (2026-11-25, branch `DW4R-6`, na v0.5.0)

Três funções para a próxima versão. Código em `src/hooks/quit_hotkey.c`, `src/hooks/osd.c`,
`launcher/updater.py`; opções na tela Controles e na tela Jogar do launcher.

| Função | Padrão | Conferido | Não conferido |
|---|---|---|---|
| **Fechar o jogo** por atalho (teclado na hora; controle segurando 1 s) | `Ctrl`+`Q`; `Back`+`Start` | sem janela e com janela num gamescope sem tela, Linux e `.exe` no Wine (`tests/scenarios/quit_*.txt`): fecha com a combinação, não fecha com tecla ou botão sozinho nem com toque curto | controle de verdade; tela cheia num monitor |
| **Mostrador** de FPS / CPU / GPU | escondido; `F2`; `L3`+`R3` | capturas sem janela em Vulkan e OpenGL, 4:3 / 16:9 / 21:9, boot e lobby; `.exe` no Wine; GPU pela NVML numa NVIDIA no Linux; frames de referência conferem com ele desligado | AMD e Intel; os contadores de GPU do Windows (`pdh.dll`) nunca rodaram; o número da GPU não foi comparado com outra ferramenta |
| **Atualização** pelos releases do GitHub | consulta ao abrir (no máx. a cada 6 h), instala só a pedido | `scripts/test_updater.py` (servidor local no lugar do GitHub: leitura do release, hash, cancelar, troca do AppImage, `.zip` malicioso, cópia sobre a instalação, fluxo inteiro pelo Backend do Qt); consulta real ao release v0.4.1 pelo Python do pacote de Linux e, no Wine, pelo do pacote de Windows; instalador do Windows no Wine sobre uma cópia do pacote v0.4.1 | uma atualização de verdade entre dois releases; o AppImage se reabrindo; Windows real (arquivos em uso se comportam diferente do Wine); os botões da tela, só capturados fora da tela |

- O launcher só captura teclas e marca botões na simulação fora da tela; ninguém usou a tela de
  verdade ainda.
- A v0.4.1 e as anteriores não têm atualizador: a primeira atualização automática só acontece a
  partir da versão que levar isto.
- `.tar.gz` de Linux e código-fonte não se atualizam sozinhos (abrem a página do release).
- **Confirmado pelo usuário jogando (2026-11-25, Linux):** "testado e tudo funcionando" — atalho de
  fechar, mostrador (com a CPU pela média dos núcleos), teclas trocadas e o jogo com as 4 portas
  e um controle só. Ele **não testou mais de um controle** (não tinha). Ele não disse quais
  telas ou combinações usou; a instalação de uma atualização não tem como ter sido exercitada
  (não existe release mais novo que a v0.4.1), nem Windows real.
- **Escolha do monitor** (Gráficos → Janela → Monitor; toolkit §4.19): o monitor é passado pela
  **disposição** (ordem esquerda→direita e ponto relativo ao conjunto), que não depende da origem
  das coordenadas de cada sistema. Com dois monitores, o usuário confirmou no Linux (sessão
  Wayland) e no `.exe` pelo Wine ("funcionou", 2026-11-25). Windows real: não testado.
- **Achado no caminho, aberto:** fechar pela janela (`exit()` com o swapchain vivo) caiu com
  SIGSEGV dentro do gamescope, 1 vez em 1 (`PORT_NOTES.md` §8). O atalho não usa esse caminho.
- Patch novo no toolkit: `xbox_InputPadHeld` (`PORT_NOTES.md` §4.17).
- **Pedidos seguintes do usuário (mesmo dia), implementados sem bateria de testes** (ele avisou que
  testa): a CPU do mostrador passou a ser a média de todos os núcleos do sistema; as teclas do
  teclado-controle são trocáveis no launcher (`RECOMP_KEYMAP`, patch §4.18); o jogo passa a
  enxergar 4 portas de controle (`RECOMP_USB_PADS=4`, opção 1–4 no launcher). Conferido só: o
  boot até o lobby com 4 portas (`soak.py --golden`), a tela do launcher numa captura e o build de
  Windows compilando. Não verificado: os três em jogo; multijogador; portas vazias; Wine.

## Próximos passos

1. Lobby a 60 fps estáveis: agrupar draws com o mesmo estado e evitar um `glBufferData` por draw.
1. Seguir do lobby até uma fase (novos alvos de ICALL → `tools.seed_from_log build/run.log …`
   + `scripts/regen.sh`).
3. Instalar `ninja` do sistema (`sudo pacman -S --needed ninja`) e, opcionalmente,
   `python-capstone`, para dispensar a `.venv`.

## Layout do projeto

| Caminho | Conteúdo |
|---|---|
| `xboxrecomp/` | toolkit (v0.18.0 + patches locais, `PORT_NOTES.md` §4) |
| `game_data/` | disco do jogo (`D:\`) |
| `src/recompiled/` | C gerado (não editar) |
| `src/hooks/`, `src/main.c` | host POSIX e hooks |
| `config/` | sementes de funções |
| `analysis/` | saídas do disasm/func_id/abi/recomp + logs |
| `scripts/` | `regen.sh`, `scan_code_pointers.py`, `gdb_threads.sh` |
| `patches/` | diff do toolkit |
| `save_data/` | saves/cache do guest |
| `build/` | build CMake + Ninja |
| `.venv/` | `capstone` + `ninja` (pip) |
