# Known Limitations & Honest Status

This file is the single source of truth for **what does not yet work, what is
unproven, and what is impossible with the current approach.** The project's
rules forbid presenting experimental features as functional — this file exists
to keep that honest.

Legend: ✅ works · 🟡 implemented but **needs live validation** · 🔬 experimental ·
⛔ not implemented / known blocker.

## Toolchain / environment (observed on this machine, 2026‑10‑26)
- Node **v24.22.1**, npm **11.19.1**. ✅
- `pnpm` **not installed** → project uses **npm workspaces**. ✅
- `git` **not installed** → no repo initialized; install Git if version control
  is wanted. ⛔ (not required to run the app)
- Persistence uses Node's **built‑in `node:sqlite`** (no native build needed).
  It is marked *experimental* by Node and may print a warning; chosen over
  `better-sqlite3` to avoid native‑compile failures. 🟡

## Zoom automation
- Launch persistent Chromium + navigate to Zoom Web. ✅ (prototype)
- Auth‑state detection (authenticated vs. sign‑in needed). 🟡 selector‑based,
  validate live.
- Assisted manual login (human does login + MFA in the visible window). ✅ flow;
  🟡 completion detection.
- Join existing meeting. ✅ VERIFIED live. An authenticated host is taken
  straight into `/start`; the adapter detects the in‑meeting toolbar.
- Auto‑join at startup + host entry. ✅ VERIFIED (re‑enters on restart).
- **Start meeting as host.** ✅ works in practice because the authenticated
  owner opening the join URL lands in `/start` (own PMI). The separate
  `/zoom/start` host‑start API stays 501 (not needed).
- Participant list. ✅ VERIFIED (2026‑10‑26) via `.participants-li` + aria‑label
  parsing. Shows name, host/co‑host, mute, hand. Panel is React‑Virtualized, so
  very large meetings can be partial (flagged); raised hands sort to the top so
  they stay visible.
- Raised‑hand detection. ✅ VERIFIED — read from the row aria‑label
  (`,hand raised`).
- **Raised‑hand ordering.** 🟡 approximated by our detection time
  (`handOrderSource: "detection-time"`); good enough as hands sort to the top.
- Mute flag per participant. ✅ from aria‑label (`audio muted`/`unmuted`); `null`
  when not stated.
- Auto‑admit from waiting room. ✅ VERIFIED (clicked "Admit"; `admitted` count
  returned). Needs a waiting participant to exercise.
- Lock "unmute themselves". 🟡 path VERIFIED (Host Tools → Participants →
  "Unmute Themselves" switch); not toggled on a live congregation yet.
- Hide browser off‑screen (CDP). 🟡 implemented; confirm visually on the host PC.

## Screen sharing (VERIFIED live 2026‑10‑26)
- **Entire‑monitor share is IMPOSSIBLE in Zoom Web.** Zoom calls
  `getDisplayMedia({video:{displaySurface:"window"}, monitorTypeSurfaces:"exclude"})`
  — it only offers a **window or a browser tab**, never a full screen. ⛔ (hard
  Zoom limitation, not a code issue).
- **Sharing the JW Library WINDOW works. ✅** With Chromium launched
  `--auto-select-desktop-capture-source-by-title="JW Library"`, clicking Zoom's
  Share auto‑picks that window (no OS picker) and the content broadcasts
  correctly — confirmed by a second viewer. JW Library is a UWP app yet still
  captures fine (not black). Sharing the window (not the monitor) is also safer:
  nothing else on the screen leaks.
- Stop share. ✅ clicks Zoom's "Stop Share".
- **Automatic trigger via UI Automation.** 🟡 implemented (2026-10-28), replacing
  projector-brightness polling. A persistent worker observes JW media controls
  and invokes the existing share flow on change. The idle JW Library case has
  been checked locally; image/video transitions and broadcast latency still
  need live validation. See [JW detection](jw-media-detection.md).
- Automatic stop waits 100ms after the media context disappears;
  temporary observation failures preserve the last activity state.
- **System/media audio sharing.** 🔬 getDisplayMedia requested audio too; whether
  JW media audio actually rides along is unconfirmed — validate with sound.
- Config: `share.mode="automatic"` + `share.autoSourceTitle="JW Library"` enables
  it; the capture flag is applied at Chromium launch (restart to change it).

## Presentation monitor (Windows)
- Enumerate displays. 🟡 via PowerShell/WMI query; stable monitor ids are
  best‑effort.
- Identify projector vs. primary. 🟡 heuristic + operator confirmation.
- Read-only UI Automation media detection. 🟡 event subscriptions plus a one-second
  reconciliation scan; no projector brightness threshold. Selectors are adapted
  from JarbasJWL and may require updates when JW Library changes its UI.
- A media UI context is not proof of actual projection or playback. Validate
  images, muted videos, hidden controls, and JW restart locally before use.

## Server / security
- REST + WebSocket + SQLite + state machine. ✅
- Admin vs. viewer roles with token auth. 🟡 basic; tighten before exposing.
- Bound to loopback / local network only by default. ✅
- No public exposure by default. ✅

## Assistência: tempo real e push para o Mapas JW (2026-11-07)
Integração **opcional e privada**: sem configuração o push fica inativo e nenhuma
requisição de rede é feita (um clone limpo deste repositório não fala com ninguém).
- Evento `attendance.changed`, assistência de HOJE no `Snapshot` (`attendance`),
  `GET /api/v1/attendance/today` e `:date` completo. ✅ cobertos por testes
  automatizados (Fastify `inject`, SQLite real em memória); 🟡 **não** exibidos
  ainda em tablet real — o consumo no tablet é outra tarefa.
- Outbox SQLite (`attendance_outbox`), worker com backoff 5 s → 5 min, timeout de
  10 s, 401/422/outros 4xx como erro permanente. 🟡 **NÃO validado contra um
  backend Laravel real**: o contrato (`POST /api/kmc/assistencia`) foi testado só
  com `fetch` simulado. Códigos HTTP, corpo de resposta e `Retry-After` reais
  ainda precisam ser observados ponta a ponta.
- Token e URL vêm do store local (`kv` `mapasjw.config`, gravado pelo pareamento)
  ou, como fallback, de `KMC_MAPASJW_URL`/`KMC_MAPASJW_TOKEN`/`KMC_MAPASJW_INSTANCE`.
  ⛔ O token do store fica em texto no SQLite local (mesmo nível de proteção do disco do PC).
- **Pareamento (implementado, NÃO validado ao vivo).** Painel "Mapas JW" em Configurações:
  o KMC pede (`POST <base>/api/kmc/instancias/solicitar`), mostra o CÓDIGO, um gestor
  aprova no Mapas JW conferindo o código, e o KMC consulta a cada 5 s (backoff até 30 s
  em erro de rede) até receber o token, que é gravado em `mapasjw.config` antes de
  qualquer outra coisa (o servidor só o entrega uma vez). Rotas admin:
  `POST/GET /api/v1/mapasjw/pair`, `POST .../pair/cancel`, `POST /api/v1/mapasjw/disconnect`
  (as de escrita exigem Origin == Host). Chaves do kv: `mapasjw.pairing` (solicitação,
  com o segredo só enquanto pendente), `mapasjw.config`, `mapasjw.authFailed`.
  🟡 Coberto só por testes com `fetch` simulado e pelo contrato descrito pelo outro
  lado; **o fluxo contra um Mapas JW real nunca foi exercitado a partir desta UI**, nem
  a tela em navegador (só typecheck e build do dashboard). Hipóteses não confirmadas:
  404/410 na consulta tratados como "expirada"; outros 4xx como erro final; 5xx, 429 e
  falha de rede como transitórios; "aprovada" sem token tratada como token perdido (o
  pareamento tem de ser refeito, revogando a aprovação antiga no Mapas JW).
  Desconectar apaga só a cópia local: a aprovação continua existindo no Mapas JW até um
  gestor revogá-la lá. Se a conexão vier de `KMC_MAPASJW_*`, Desconectar não a remove
  (o painel avisa); o que foi pareado pelo painel tem prioridade sobre o ambiente.
  Fila de saída e troca de congregação: Desconectar descarta os envios pendentes (a
  confirmação do painel informa quantos), e um pareamento novo também descarta o que
  estiver pendente antes de reenfileirar a assistência de hoje (o item que levou 401 não
  é reenviado sozinho). Além disso cada item da fila guarda a marca do destino
  (impressão digital de URL + token) e o envio recusa, como falha permanente e sem
  rede, qualquer item cuja marca não bata com a configuração atual, inclusive linhas
  antigas sem marca. Consequência: trocar o token (ou o `KMC_MAPASJW_*`) com itens
  pendentes os descarta em vez de entregá-los. Vencida a `expira_em`, o KMC faz UMA
  consulta final antes de marcar a solicitação como expirada.
- `tipo` (`meio_semana`/`fim_de_semana`/`outra`) vem de `meeting.kind`, validado
  contra a semana ISO e o dia da semana; reunião não carregada ou em conflito vira
  `outra`. 🟡 Heurística; depende de a reunião da semana estar carregada no KMC.
- Com `authEnabled=false` (sem `KMC_ADMIN_TOKEN`/`KMC_VIEWER_TOKEN`) qualquer
  aparelho da rede local é admin e vê a assistência no snapshot; o servidor emite
  `system.warning` na partida, mas o comportamento padrão **não** foi alterado.
- O presencial por data é podado em ~90 dias (`Db.setPresencial`); o outbox é
  independente e guarda 30 dias de histórico de envios.
- Os testes do servidor com SQLite exigem Node 22+ (`node:sqlite`) e usam um shim
  de alias no `vitest.config.ts`, porque o Vite 5 não resolve `node:sqlite`.

## PWA: papel Painel, barra inferior e Sala B no fim de semana (2026-11-07)
- **Papel `painel`** (campo `painel: boolean` por aparelho em `remote.devices`, separado de
  `DeviceAccess`). Nasce `false`; aparelhos antigos migram como `false`; só o operador liga, em
  `POST /api/v1/remote/devices/:id/painel` (admin + Origin igual ao Host). Aparelhos com `painel`
  recebem no `RemoteTimerState` o campo opcional `painel` (mãos levantadas com nome, anúncios e
  assistência de hoje); os demais não recebem esses campos no payload. 🟡 Testado só com vitest
  sobre o payload (HTTP e WebSocket simulados). Ligar o painel faz **nomes de participantes
  saírem pela internet** (túnel Cloudflare) para aquele aparelho; o servidor não tem como saber
  quem de fato segura o celular.
- **Ordem das mãos.** `handRaisedAt` é o horário em que o servidor DETECTOU a mão, não o horário
  real; a aba Painel mostra "detectada há cerca de N min" e avisa quando a lista é parcial.
  A aba é somente leitura (não dispensa mãos, ao contrário do app da tribuna).
- **Sala B no fim de semana.** Regra: `deriveTipo(meeting.kind, dia)` (reunião carregada validada
  contra a semana ISO e o dia); `fim_de_semana` => sem Sala B, `meio_semana` => com Sala B, e sem
  reunião carregada/em conflito vale o dia (sábado/domingo = sem Sala B). Nesse caso o servidor
  devolve a Sala B sem partes, recusa comandos (`room_b_weekend`) e o PWA esconde seletor e aba.
  Aparelho com acesso só `b` vê uma mensagem explicando. 🟡 Heurística: uma reunião especial de
  Sala B num fim de semana não é suportada de propósito.
- **NÃO VALIDADO AO VIVO.** A nova tela (barra de 5 abas, aba Painel, mensagem da Sala B) foi
  compilada e tipada (`build:dashboard`, `typecheck`), mas **não foi aberta em navegador nem em
  celular real**: layout, safe-area, rolagem e a barra fixa sobre o conteúdo estão sem verificação
  visual. Também não foi exercitado com Zoom real nem pelo túnel Cloudflare. O botão central
  elevado do padrão do Mapas JW não foi reproduzido.

## Windows startup
- Task Scheduler "at logon" agent + watchdog. 🟡 script provided
  (`scripts/install-windows.ps1`), validate on the target PC.
- **Must run in the interactive session** (Chromium needs a desktop); a Session‑0
  Windows Service cannot drive the browser/capture. Documented, not attempted.

## Prévia da câmera do anfitrião e "Ocultar Zoom" (0.4.2)
- **A PARTE NATIVA NÃO FOI COMPILADA NEM EXECUTADA.** Esta máquina é Linux: nenhum trecho de
  C#/WinForms (`scripts/win/OperatorDesktop.cs`) foi compilado ou rodado. Só a lógica da página
  (regra de obstrução, máquina de estados) e um teste de contrato que compara os códigos de
  motivo do C# com os da página têm cobertura automática. Composição DWM, ordem Z, "Ocultar
  Zoom", o retorno host para página e o comportamento com vários monitores **só o Windows do
  usuário pode comprovar**. Erros de compilação são possíveis até que alguém rode a build.
- **Defeito corrigido:** com "Ocultar Zoom" a janela ia para fora do desktop virtual, deixava de
  ser composta e a miniatura DWM congelava no último quadro. Agora a janela fica dentro da área
  de trabalho, alinhada ao painel e no fim da ordem Z (o painel a cobre). **Premissa não
  verificada:** que o DWM continua compondo, e o Zoom continua desenhando, uma janela totalmente
  ocluída. Pode falhar com driver de vídeo que suspende janelas cobertas, com o Zoom pausando o
  render quando coberto, ou com janela maior que o painel (a parte que sobra aparece na área de
  trabalho). Com vários monitores o Zoom é levado ao monitor do painel.
- **Rede de segurança:** o DWM não informa se chegou quadro novo, então o app não consegue provar
  frescor. Em vez disso só mostra a prévia quando nenhum bloqueio conhecido existe (Zoom
  minimizado, invisível, em outra área de trabalho, sem área, recorte fora dos monitores, painel
  minimizado, varredura de acessibilidade com mais de 4 s). Fora disso a prévia é limpa e a
  página mostra "prévia pausada" com o motivo. Um congelamento que o Windows não sinalize por
  nenhum desses testes **continuaria passando como ao vivo**.
- **Prévia travando no Zoom 7.2.5 (corrigido na 0.5.10):** a varredura lia a janela inteira da
  reunião e levava de 12 a 15 s, então a prévia ficava em "aguardando nova leitura do Zoom" na
  maior parte do tempo. Agora lê só as janelas filhas do Zoom, onde o vídeo é desenhado, e
  ignora as de navegador embutido. Medido em reunião real com uma câmera em destaque: 0,1 a
  0,8 s. O modo galeria não foi medido.
- Janela do Zoom ainda existe e é enumerável (varredura) é tratada separadamente de "a composição
  está ativa" (verificação ao vivo a cada 250 ms em `AssessCamera`).
- A detecção de menus sobre a câmera usa hit-test em grade (passo de 16 px, até 10x10 pontos).
  Elementos com `pointer-events: none` não são vistos pelo hit-test; um menu estreito (menos
  de ~16 px) que passe entre dois pontos também não. Menus só com `:hover` são pegos pela
  verificação periódica (500 ms), com atraso de até esse tempo.
- O estado do host para a página usa `PostWebMessageAsString` (novo canal host para página),
  reenviado a cada 2 s; sem mensagem por mais de 6 s a página mostra "o app Windows não responde".

## Atualização automática do Windows (0.4.1)
- **NÃO VALIDADO NUM WINDOWS REAL.** Esta máquina é Linux: o instalador Inno, o PowerShell
  auxiliar e o fechamento do launcher nunca foram executados. Só estão cobertos por testes
  (mocks) a montagem dos argumentos, o SHA256, o tratamento de erro do lançamento e o fato de
  `applyUpdate` não devolver sucesso quando o auxiliar não sobe. A correção do lançamento e do
  rollback ("Desfazendo") só será comprovada instalando a 0.4.1 e depois uma versão seguinte.
- **Quem está na 0.3.0/0.4.0 não se beneficia sozinho:** o botão "Atualizar agora" executa o
  código antigo, que é o que falha. A 0.4.1 precisa ser instalada uma vez à mão (baixar
  `KingdomMeetingControl-setup.exe` da release, fechar o app e executar). As atualizações
  seguintes é que usam o fluxo novo.
- O auxiliar fecha o launcher com `CloseMainWindow`, depois encerra à força o que restar na
  pasta do app e só então roda o instalador. Se a instalação falhar, o app antigo é reaberto e
  uma caixa mostra o código de saída e os caminhos do instalador e do log
  (`kmc-update.log`, em `%TEMP%\kmc-update-*`).
- O SHA256 só é conferido se a release tiver `KingdomMeetingControl-setup.exe.sha256`. As
  releases até a 0.4.0 não têm: nesse caso a atualização segue só com tamanho e cabeçalho `MZ`
  (aviso no log do servidor). Hash divergente, malformado ou inacessível (não-404) aborta.
- Rollback: cada versão fica também numa release imutável `v<versão>`. O updater lê apenas
  `pc-latest`; reverter exige baixar o instalador da release antiga e executá-lo à mão
  (ou republicar `pc-latest`).

## Recommended authoritative alternative
For reliable participant/reaction/host data, the **Zoom Meeting SDK + REST API +
Webhooks** is the correct long‑term source and avoids DOM fragility entirely. It
requires a Zoom Marketplace app and is out of scope for this browser‑automation
phase, but is the recommended next architectural step.
