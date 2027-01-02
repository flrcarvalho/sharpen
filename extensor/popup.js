// Popup SharpenUp: parear (trocar código por token), mostrar estado, disparar captura.
const $ = (id) => document.getElementById(id);

const telaConectar = $("tela-conectar");
const telaConectado = $("tela-conectado");
const msg = $("msg");

// Versão desta instalação (do manifest) — reportada ao backend nos handshakes p/ ele
// detectar instalações antigas. O backend responde se está desatualizada.
const VERSAO = chrome.runtime.getManifest().version;
let _versaoInfo = { desatualizada: false, versao_atual: "" };

// Domínio da casa p/ o favicon (grayscale, cosmético — some se não carregar).
const DOMINIOS = {
  "Superbet": "superbet.com", "Betano": "betano.com", "Bet365": "bet365.com",
  "Betfair": "betfair.com", "KTO": "kto.com", "Pinnacle": "pinnacle.com",
  "Betnacional": "betnacional.com", "Lottu": "lottu.com", "Vitória Bet": "vitoriabet.com",
  "BETesporte": "betesporte.bet.br", "Stake": "stake.bet.br",
};

// Amarração casa↔site (Fix cliente): domínios operacionais (BR) das casas de robô. Ao
// capturar, o popup exige que a aba ativa seja da casa CONECTADA — impede (ex.) capturar
// na Superbet com um código de Betfair. Casa fora deste mapa (print, domínio desconhecido)
// → não checa (não bloqueia captura legítima que não temos como verificar). Desde a s456 a
// captura só barra aba de OUTRA casa deste mapa (`abaDeOutraCasa`): domínio novo da própria
// casa passa sem entrar aqui. Listar continua valendo para o servidor e o manifest. Espelha o
// _HOSTS_POR_CASA do backend (captura.py), que é o backstop que não dá pra burlar.
const CASA_HOSTS = {
  "Superbet":   ["superbet.bet.br", "superbet.com"],
  "Betano":     ["betano.bet.br"],
  // Bet365 fora do Brasil (s392): Austrália e Argentina têm domínio próprio; a Guatemala
  // usa o `bet365.com`. Espelha o `_HOSTS_POR_CASA` do captura.py.
  "Bet365":     ["bet365.com", "bet365.bet.br", "bet365.com.au", "bet365.bet.ar"],
  "BETesporte": ["betesporte.bet.br"],
  "Betfair":    ["betfair.bet.br"],
  "Pinnacle":   ["pinnacle.bet.br"],
  "KTO":        ["kto.bet.br"],
  // Stake: mesma Kambi da KTO, mas atrás de REST próprio → inject e formatador PRÓPRIOS
  // (não é casa espelho, ao contrário de Betfast/Tivo e Betboom/Jonbet).
  "Stake":      ["stake.bet.br"],
  "Tivo":       ["tivo.bet.br"],
  "VaideBet":   ["vaidebet.bet.br"],
  "Esportiva":  ["esportiva.bet.br"],  // espelho da VaideBet · mesmo motor Altenar/BIA
  "Jogo de Ouro": ["jogodeouro.bet.br"],  // 3ª casa Altenar · captura na TELA CHEIA do histórico
  "Betpix365":  ["betpix365.bet.br"],  // 4ª casa Altenar · captura em Minhas Apostas (replay busca o expandido)
  // 5ª casa Altenar (s303) · a tela cheia do histórico já dispara o expandido sozinha; o que
  // ela tem de próprio é o gateway recusar `credentials:"include"` (tratado no vb_inject).
  "Estrela Bet": ["estrelabet.bet.br"],
  // 6ª casa Altenar (s395), grega · `integration=betrebels`, SDK em `/sports`. O `.com` (s418)
  // é o domínio que o Lava usa (`/pt/sports?page=betHistory`); sem ele o popup barrava a aba.
  "Betrebels":  ["betrebels.gr", "betrebels.com"],
  // 7ª casa Altenar (s402) · `integration=betmartini`, SDK em `/en-gb/sports`.
  "BetMartini": ["betmartini.com"],
  // 8ª casa Altenar (s403) · `integration=vavada`, SDK em `/pt-br/sports`.
  "Vavada":     ["vavada.com"],
  // 9ª casa Altenar (s404) · `integration=kikobet`. `kikobet.com` redireciona para o espelho
  // numerado da vez (`kikobet23.com` em 09/10/2026); espelho novo precisa entrar aqui e no manifest.
  "Kikobet":    ["kikobet.com", "kikobet23.com"],
  // 10ª casa Altenar (s428) · `integration=tornadobet`, SDK em `/sportsbook`. Espelho numerado:
  // o da vez muda por pessoa e por dia; espelho novo precisa entrar aqui e no manifest.
  "Tornadobet": ["tornadobet.com", "tornadobet82.com", "tornadobet34.com"],
  // 11ª casa Altenar (s434) · `integration=sportaza`, SDK em `/pt/sports`. Espelho numerado
  // (`sportaza-5178.com` em 30/10/2026); espelho novo precisa entrar aqui e no manifest.
  "Sportaza":   ["sportaza.com", "sportaza-5178.com"],
  // 12ª casa Altenar (s472) · `integration=24games1` (da plataforma, não da marca), SDK em
  // `/sports`. Recon sem login: o host da aba de histórico não foi visto.
  "99play":     ["99play.io"],
  // 13ª casa Altenar (s473), veio pelo ensino · `integration=apuesterapido4`, SDK em `/sports`.
  "Velvetspin": ["velvetspin.io"],
  // 14ª casa Altenar (s474), veio pelo ensino · `integration=betbluff.io`. Espelho NUMERADO:
  // número novo precisa entrar aqui, no manifest e no `_HOSTS_POR_CASA`.
  "Betbluff":   ["betbluff10.io", "betbluff.io"],
  // 15ª casa Altenar (s480), veio pelo ensino (pacote #9) · `integration=apuesterapido4`.
  "Betaro Bet": ["betarobet.com"],
  // 16ª casa Altenar (s486), veio pelo ensino (pacote #13) · `integration=weiss`.
  "Weiss":      ["weiss.bet"],
  "Betfast":    ["betfast.bet.br"],   // espelho da Tivo · `hostBate` cobre o www por sufixo
  "Faz1bet":    ["faz1.bet.br"],      // 3ª casa BetConstruct (s284) · o domínio não tem o "bet"
  "MyStake":    ["mystake.bet", "mystake.com", "mystake2.com"],   // 4ª BetConstruct (s392)
  "Jack":       ["jack.com"],         // 5ª BetConstruct, espelho da MyStake (s424)
  "GoldenBet":  ["goldenbet.com"],    // 6ª BetConstruct, espelho da MyStake, conta em USD (s436)
  "DonBet":     ["donbet.com"],       // 8ª BetConstruct, espelho da MyStake, veio pelo ensino #7 (s476)
  // 7ª BetConstruct, espelho da MyStake (s437). `locas.bet` é o fixo; o `locasbetNN.com` RODA o número (12 a 20 adiantados).
  "Locasbet":   ["locas.bet", "locasbet.com", "locasbet12.com", "locasbet13.com", "locasbet14.com", "locasbet15.com", "locasbet16.com", "locasbet17.com", "locasbet18.com", "locasbet19.com", "locasbet20.com"],
  "Betnacional": ["betnacional.bet.br"],
  "Jonbet":     ["jonbet.bet.br"],
  "Betboom":    ["betboom.bet.br"],   // espelho da Jonbet · mesmo motor BetBy (sptpub.com)
  // 3ª casa BetBy (s336) · MESMO cluster e MESMO hash de operador da Jonbet
  // (`api-31-sp-c7818b61-…`). O sportsbook vive em `/pt/sports`.
  "Blaze":      ["blaze.bet.br"],
  // 4ª casa BetBy (s391) · MESMO hash de operador (`api-a-c7818b61-600`). O sportsbook vive
  // em `/pt/sportsbook/?bt-path=%2Fbets`.
  "Betpanda":   ["betpandacasino.io"],
  // 5ª e 6ª casas BetBy (s393) · MESMO hash de operador (`c7818b61`). BetFury: API em
  // `api-g-c7818b61-607`, sportsbook em `/sports`. Duel: API em `api-a-c7818b61-600` (o host
  // da Betpanda), sportsbook em `/sports`. `betfury.io` (s456, 17/11/2026) é o domínio de
  // origem da casa, usado pelo arrudex: fora daqui o popup barrava a aba.
  "Betfury":    ["betfury.com", "betfury.io"],
  "Duel":       ["duel.com"],
  // 7ª casa BetBy (s395) · MESMO hash de operador (`c7818b61`). API em `api-i-c7818b61-624`,
  // sportsbook em `/sportbook/` (sem o "s": `/sports` dá 404).
  "Betcoin":    ["betcoin.ag"],
  // 8ª casa BetBy (s470) · MESMO hash de operador (`c7818b61`). API em `api-g-c7818b61-607`
  // (o host da Betfury), sportsbook em `/pt/sports`.
  "Roobet":     ["roobet.com"],
  // Plataforma própria (s391). O histórico vive no SDK de esportes: Esportes → Minhas apostas.
  "DEX Sport":  ["dexsport.io"],
  // Plataforma própria, GraphQL (s401). O histórico: Esportes → Minhas Apostas.
  "Shuffle":    ["shuffle.com"],
  // Plataforma própria `top-parser` (s413). O histórico: Esportes → Histórico de apostas. A
  // API sai de `api-gateway.top-parser.com`; a ABA é o site da casa. `1win.com` (s413, 14/10) é
  // espelho com o MESMO gateway, medido no Chrome do Feca: fora daqui o popup barra a aba.
  "1win":       ["1win.io", "1win.com"],
  // Vave (s425), 20bet (s428) e Ivibet (s487), espelhos dela, FICAM FORA de propósito: rodam em
  // domínio NUMERADO ou alternativo (`34evav91.com`, `20betz0ne1.com`, `ivi-betwins.com`) e
  // casa sem domínio listado não é checada aqui, senão o endereço novo travaria a captura. A
  // amarração casa↔site segue no servidor (`casa_de_host`). O `vv_inject` não precisa do
  // desvio da 1xBet (`X1_ESPELHOS_MOVEIS`): injetado tarde pelo popup, ele parte do token do
  // `localStorage` e busca o histórico sozinho.
  // Sportsbet.io (s428): plataforma própria GraphQL, API no MESMO domínio da aba.
  "Sportsbet.io": ["sportsbet.io"],
  // Stake.com (s428): a Stake internacional, GraphQL no mesmo domínio. `mystake.com` não casa
  // aqui (o `hostBate` compara por sufixo com ponto).
  "Stake.com":  ["stake.com"],
  // Thunderpick (s426): plataforma própria, API no MESMO domínio da aba.
  "Thunderpick": ["thunderpick.io"],
  // 3et (s441): plataforma própria, API `/betting/v3/eurasian/` no MESMO domínio da aba.
  "3et":         ["3et.com"],
  // Cloudbet (s442): plataforma própria, API `/sports-betting/v4/` no MESMO domínio da aba.
  "Cloudbet":    ["cloudbet.com"],
  // CopaWin (s451): plataforma própria, API `/api/bet/my-bets` no MESMO domínio da aba.
  "CopaWin":     ["wncopa.com"],
  // GiroCerto (s455): plataforma própria, API `/api/esportes/bets` no MESMO domínio da aba.
  "GiroCerto":   ["girocerto.fun"],
  "Betako":      ["betako.space"],   // s492, espelho da GiroCerto (ensino #16)
  // Oddsturbo (s473): plataforma própria, API `…/apostas?aba=` no MESMO domínio da aba.
  "Oddsturbo":   ["oddsturbo.com"],
  // Espelhos da Oddsturbo (s481, Solutiplay), vindos do ensino (pacotes #10 e #11).
  "Craque VIP":  ["craque.vip"],
  "Acerta Gol":  ["acertagol.vip"],
  "Jogano":      ["jogano.net"],   // s484, ensino #12
  // Chute da Sorte (s473, veio pelo ensino): plataforma própria, API `/api/my-slips` no MESMO domínio.
  "Chute da Sorte": ["br-chutedasorte.com"],
  // Superscore (s474, veio pelo ensino): ESPELHO da Chute da Sorte, mesma API `/api/my-slips`.
  "Superscore":  ["superscore.pro"],
  // Super Beteiros (s474, veio pelo ensino): plataforma OddsIQ, API `/bets/c/_api/<portal>/v2/apostas`
  // no MESMO domínio da aba.
  "Superbeteiros": ["superbeteiros.com"],
  // DeuSorte (s475, veio pelo ensino): plataforma própria, API `/api/sportsbook/my-bets` no MESMO
  // domínio da aba, com o Bearer da sessão.
  "Deu Sorte":   ["deusorte.bet"],
  // Epicbet (s462): plataforma própria, API tRPC `/s/sport-bet/...` no MESMO domínio da aba.
  "Epicbet":     ["epicbet.com"],
  // Vem com Sorte (s467): plataforma própria, API `/api/bettor/bet:history` no MESMO domínio da aba.
  "Vem com Sorte": ["vemcomsorte.com"],
  // Antiga "Rei do Pitaco" (grafia unificada no banco na s270). Plataforma própria,
  // gRPC-Web/protobuf — inject próprio.
  "Pitaco":     ["pitaco.bet.br"],
  // Plataforma própria (gateway BlueBrown). A API mora no MESMO host da casa (`/spt/api/…`).
  "Novibet":    ["novibet.bet.br"],
  "1xBet":      ["1xbet.bet.br"],
  // Espelhos da 1xBet (s391). Só a PariPesa tem domínio estável. SapphireBet e Megapari
  // FICAM FORA de propósito: trocam de domínio (Megapari → `2479527mp.pro`), e casa sem
  // domínio listado não é checada aqui — senão o espelho novo travaria a captura. A
  // amarração casa↔site continua no servidor (`casa_de_host`). A 1xBit (s399) fica fora pelo
  // mesmo motivo: roda em espelho numerado (`1xbit1.com`, `1xbit2.com`…). A MelBet (s420)
  // também: a marca é conhecida por rodar em espelhos, e ninguém aqui mediu o domínio logado.
  "PariPesa":   ["paripesa.com"],
  "SportingBet": ["sportingbet.bet.br"],  // motor bwin/Entain (s289) · inject próprio
  // Betboo (s372) — 2ª casa bwin/Entain, ESPELHO da SportingBet (reusa o spb_inject).
  // ⚠ NÃO é a Betboom (motor BetBy): os nomes diferem por uma letra, e `betboo` é substring
  // de `betboom`. O `hostBate` compara host EXATO ou subdomínio, nunca substring — é isso
  // que impede a extensão de aceitar a captura na casa errada.
  "Betboo":     ["betboo.bet.br"],
  "Lottu":      ["lottu.bet.br"],         // motor NGBras (s290) · API em alpha-sb.ngbras.com
  // Bolsa de Aposta (s299) — DOIS ambientes em iframes de origens diferentes. Aqui vai só o
  // domínio da CASCA, que é a página em que o operador está; os hosts dos iframes
  // (`mexchange*.bolsadeaposta.bet.br` e `*.msjxk.com`) vivem no manifest.
  "Bolsa de Aposta": ["bolsadeaposta.bet.br"],
  // Betbra (s343) — a MESMA plataforma da Bolsa, com outra marca. Mesmas rotas de casca
  // (`/b/exchange` · `/fbook`) e os mesmos dois injects; muda so o dominio. Os hosts dos
  // iframes (`mexchange.betbra.bet.br` e `*.msjxk.com`) vivem no manifest.
  "Betbra":     ["betbra.bet.br"],
  // Motor Rogue (s335) — TRES casas espelho, um inject so (`rg_inject.js`). Como na
  // Novibet, a API mora no proprio dominio da casa (`/api/sportsbook/rogue/v1/...`),
  // entao nao ha host de gateway para listar. A amarracao casa<->site importa mais
  // aqui do que de costume: o payload nao traz nada que identifique a casa (o espaco
  // de ids e compartilhado entre as tres), entao capturar na aba errada gravaria os
  // bilhetes na casa errada sem nenhum sinal.
  "Betão":      ["betao.bet.br"],
  "R7":         ["r7.bet.br"],
  "7Games":     ["7games.bet.br"],
};
function hostBate(host, casa) {
  const hosts = CASA_HOSTS[casa];
  if (!hosts) return true;                 // casa sem domínio conhecido → não checa
  const h = (host || "").toLowerCase();
  return hosts.some((x) => h === x || h.endsWith("." + x));
}

// A aba é de OUTRA casa conhecida? Devolve o nome dela, ou null. É a régua da CAPTURA (s456):
// barra só a aba que o mapa prova ser de outra casa (código da Betfair na Superbet) e deixa
// passar domínio desconhecido. Casa troca de endereço sem avisar: o `betfury.io` do arrudex
// (17/11/2026) foi barrado como "outra casa" por não estar na lista, e todo espelho novo
// repetiria isso. É a mesma régua do servidor (`captura.casa_de_host`, que "só barra domínio
// de OUTRA casa conhecida"). O `hostBate` segue estrito para quem pergunta "esta aba É a
// casa?" (`_abaResolver` da Bet365), onde domínio desconhecido não pode valer como sim.
function abaDeOutraCasa(host, casa) {
  const h = (host || "").toLowerCase();
  const bate = (hosts) => hosts.some((x) => h === x || h.endsWith("." + x));
  if (CASA_HOSTS[casa] && bate(CASA_HOSTS[casa])) return null;
  for (const [outra, hosts] of Object.entries(CASA_HOSTS)) {
    if (outra !== casa && bate(hosts)) return outra;
  }
  return null;
}

// ── Espelho da 1xBet em domínio NOVO (s410) ─────────────────────────────────────────────
// Megapari, SapphireBet e 1xBit trocam de endereço (`2479527mp.pro` → `4569421mp.pro`). Num
// domínio fora do manifest o `x1_inject` só entra pelo popup, DEPOIS que a página buscou o
// histórico, e o replay não tem o que copiar: "hook ATIVO · respostas 0", sem erro. Em vez
// de esperar alguém pôr o domínio no manifest, o popup registra o domínio para o inject
// entrar no CARREGAMENTO (`document_start`), recarrega a aba e o background retoma o robô.
const X1_ESPELHOS_MOVEIS = new Set(["Megapari", "SapphireBet", "1xBit", "MelBet"]);
const X1_DINAMICO_ID = "x1-espelho-dinamico";

// O host já está nos `matches` do `x1_inject` no manifest? (mesma semântica do Chrome:
// `*.x` cobre `x` e qualquer subdomínio dele, nunca substring.)
function x1NoManifest(host) {
  const h = (host || "").toLowerCase();
  const cs = (chrome.runtime.getManifest().content_scripts || [])
    .filter((c) => (c.js || []).includes("x1_inject.js"));
  return cs.some((c) => (c.matches || []).some((m) => {
    const p = ((m.match(/^[^:]+:\/\/([^/]+)\//) || [])[1] || "").toLowerCase();
    if (p.startsWith("*.")) { const base = p.slice(2); return h === base || h.endsWith("." + base); }
    return h === p;
  }));
}

async function x1Registrar(host) {
  const novos = ["*://" + host + "/*"];
  const [atual] = await chrome.scripting.getRegisteredContentScripts({ ids: [X1_DINAMICO_ID] });
  if (atual) {
    const matches = Array.from(new Set([...(atual.matches || []), ...novos]));
    if (matches.length !== (atual.matches || []).length) {
      await chrome.scripting.updateContentScripts([{ id: X1_DINAMICO_ID, matches }]);
    }
  } else {
    await chrome.scripting.registerContentScripts([{
      id: X1_DINAMICO_ID, matches: novos, js: ["x1_inject.js"],
      runAt: "document_start", world: "MAIN", persistAcrossSessions: true,
    }]);
  }
}

// true = a aba vai recarregar e o background retoma o robô; o popup não faz mais nada.
// false = o hook entrou cedo (ou a casa não é espelho móvel): segue o caminho de sempre.
async function x1RecarregarSeAtrasado(tab, host, casa) {
  if (!X1_ESPELHOS_MOVEIS.has(casa) || !host) return false;
  let cedo = false;
  try {
    const [r] = await chrome.scripting.executeScript({
      target: { tabId: tab.id }, world: "MAIN", func: () => window.__suX1Cedo === true,
    });
    cedo = !!(r && r.result);
  } catch (_) {}
  if (cedo) return false;
  if (!x1NoManifest(host)) {
    try { await x1Registrar(host); } catch (_) { return false; }   // sem registro, recarregar não adianta
  }
  await chrome.storage.local.set({ roboPendente: { tabId: tab.id, host, ate: Date.now() + 90000 } });
  await chrome.tabs.reload(tab.id);
  return true;
}

function setMsg(texto, tipo) {
  msg.textContent = texto || "";
  msg.className = "msg" + (tipo ? " " + tipo : "");
}

function setStatusPill(online) {
  $("status-pill").className = "status " + (online ? "on" : "off");
  $("status-txt").textContent = online ? "online" : "offline";
}

// Formata o código: MAIÚSCULO + hífen automático (ABCD-EFGH).
$("codigo").addEventListener("input", (e) => {
  let v = e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 8);
  if (v.length > 4) v = v.slice(0, 4) + "-" + v.slice(4);
  e.target.value = v;
});
$("codigo").addEventListener("keydown", (e) => { if (e.key === "Enter") conectar(); });

$("lookback").addEventListener("change", (e) => {
  const n = Math.max(1, Math.min(365, Number(e.target.value) || 30));
  e.target.value = n;
  chrome.storage.local.set({ lookbackDias: n });
});
$("stopid").addEventListener("input", (e) => {
  const v = e.target.value.trim().toUpperCase();
  e.target.value = v;
  chrome.storage.local.set({ stopId: v });
});
// Betfair: quantidade (freio principal, padrão 100) + dias opcional + varrer tudo.
$("bf-qtd").addEventListener("change", (e) => {
  const n = Math.max(1, Math.min(5000, Number(e.target.value) || 100));
  e.target.value = n;
  chrome.storage.local.set({ bfQtd: n });
});
$("bf-dias").addEventListener("change", (e) => {
  const v = (e.target.value || "").trim();
  const n = v ? Math.max(1, Math.min(365, Number(v) || 0)) : 0;   // 0 = sem limite de dias
  e.target.value = n || "";
  chrome.storage.local.set({ bfDias: n });
});
$("bf-full").addEventListener("change", (e) => {
  chrome.storage.local.set({ bfFull: !!e.target.checked });
  _bfToggleFull(e.target.checked);
});
// Varrer tudo desativa (visualmente) quantidade + dias — os limites são ignorados.
function _bfToggleFull(on) {
  $("bf-qtd").disabled = on;
  $("bf-dias").disabled = on;
  $("bf-qtd-wrap").style.opacity = on ? ".45" : "";
  $("bf-dias-wrap").style.opacity = on ? ".45" : "";
}

$("btn-resolver").addEventListener("click", resolverAbertas);
$("btn-conectar").addEventListener("click", conectar);
$("btn-desconectar").addEventListener("click", desconectar);
$("btn-capturar").addEventListener("click", capturar);
$("btn-reenviar").addEventListener("click", reenviar);

// "Atualizar" → abre a página de instalação/atualização com a versão instalada na URL
// (a página mostra atualizado ✓ / desatualizado ⚠ e o link do .zip novo).
$("btn-atualizar").addEventListener("click", async () => {
  const base = await getApiBase();
  chrome.tabs.create({ url: `${base}/extensao?v=${encodeURIComponent(VERSAO)}` });
});

// Rodapé mostra a versão real do manifest (nunca um número hardcoded que dessincroniza).
const _verEl = document.querySelector(".foot .ver");
if (_verEl) _verEl.textContent = "v" + VERSAO;

async function conectar() {
  const codigo = $("codigo").value.trim().toUpperCase();
  if (codigo.replace(/[^A-Z0-9]/g, "").length < 8) {
    setMsg("Digite o código completo (ABCD-EFGH).", "erro");
    return;
  }
  setMsg("Conectando…", "info");
  try {
    const base = await getApiBase();
    const r = await fetch(`${base}/captura/conectar`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ codigo, versao: VERSAO }),
    });
    if (r.status === 404) { setMsg("Código inválido ou expirado. Gere outro no dashboard.", "erro"); return; }
    if (!r.ok) {
      // O servidor escreve o motivo de toda recusa em `detail` (426 = versão abaixo da mínima
      // da casa, com a versão exigida e a instalada). Mostrar só o número deixava o tester sem
      // saber o que fazer (s462, 426 na Epicbet). Sem motivo legível, a reserva por status.
      let motivo = "";
      try { motivo = ((await r.json()) || {}).detail; } catch (_) {}
      if (typeof motivo === "string" && motivo.trim()) setMsg(motivo.trim(), "erro");
      else if (r.status === 426) setMsg("Sua extensão está desatualizada para esta casa. Baixe a versão nova em sharpen.bet/extensao, atualize e gere um código novo.", "erro");
      else setMsg("Erro ao conectar (" + r.status + ").", "erro");
      return;
    }
    const d = await r.json();
    _versaoInfo = { desatualizada: !!d.desatualizada, versao_atual: d.versao_atual || "" };
    await chrome.storage.local.set({
      token: d.token, casa: d.casa, parceiro: d.parceiro,
      modo: d.modo, dono: d.dono, codigo,
    });
    await chrome.storage.local.remove("lastError");
    setMsg("", "");
    render();
  } catch (e) {
    setMsg("Falha de rede. Confira a URL do servidor.", "erro");
  }
}

async function desconectar() {
  await chrome.storage.local.remove(["token", "casa", "parceiro", "modo", "dono", "codigo"]);
  $("codigo").value = "";
  setMsg("", "");
  render();
}

// s459 (auditoria de 17/11, EXTENSÃO A2): a aba carregou ANTES da última atualização da
// extensão e tem o gancho de um inject (`__su*` no `fetch`/XHR)? Então o código que vai
// responder à captura é o da versão anterior: o inject novo encontra o gancho velho e não
// instala o dele, e o content termina no primeiro `fim` que chega, o do velho. Rodar assim
// entrega captura errada ou vazia com cara de certa; pedir F5 é a única saída honesta.
async function abaComInjectAnterior(tab) {
  try {
    const { atualizadaEm } = await chrome.storage.local.get("atualizadaEm");
    if (!atualizadaEm) return false;
    const [res] = await chrome.scripting.executeScript({
      target: { tabId: tab.id }, world: "MAIN",
      func: (t) => {
        const temGancho = (o) => !!o && Object.keys(o).some((k) => k.indexOf("__su") === 0);
        const gancho = temGancho(window.fetch) || temGancho(XMLHttpRequest.prototype.open) ||
                       temGancho(XMLHttpRequest.prototype.send);
        return gancho && performance.timeOrigin < t;
      },
      args: [atualizadaEm],
    });
    return !!(res && res.result);
  } catch (_) { return false; }
}

async function capturar() {
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab || /^(chrome|edge|about|chrome-extension):/.test(tab.url || "")) {
      setMsg("Abra a página da casa antes de capturar.", "erro");
      return;
    }
    // Garante o content script presente (abas abertas antes de instalar não o têm).
    try { await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["content.js"] }); } catch (_) {}
    const { modo, casa } = await chrome.storage.local.get(["modo", "casa"]);
    // Amarração casa↔site: não deixa capturar numa casa diferente da conectada (ex.:
    // código de Betfair rodando na Superbet). O backend tem o mesmo check como backstop.
    let host = "";
    try { host = new URL(tab.url).hostname; } catch (_) {}
    const outra = abaDeOutraCasa(host, casa);
    if (outra) {
      setMsg("Conectado como " + casa + ", mas esta aba é da " + outra +
             ". Abra o site da " + casa + " ou gere um código para a casa certa.", "erro");
      return;
    }
    if (modo === "texto") {
      // Interceptor de API no mundo MAIN (be/sb_inject): o content_script declarativo só
      // roda em page LOAD. Se a aba já estava aberta antes de recarregar a extensão, injeta
      // agora (idempotente — guarda interna). Sem isso o robô roda mas capta zero.
      const inj = casa === "BETesporte" ? "be_inject.js"
                : casa === "Superbet" ? "sb_inject.js"
                : casa === "Betano" ? "bn_inject.js"
                : casa === "Betfair" ? "bf_inject.js"
                : casa === "Pinnacle" ? "pn_inject.js"
                : casa === "KTO" ? "kto_inject.js"
                : casa === "Stake" ? "stk_inject.js"
                : casa === "Tivo" ? "tv_inject.js"
                // Betfast é espelho da Tivo (mesmo motor BetConstruct, mesmo endpoint):
                // MESMO inject, de propósito. Duplicar seria manter 270 linhas gêmeas.
                : casa === "Betfast" ? "tv_inject.js"
                // Faz1bet: 3ª casa do mesmo motor (s284) — MESMO inject, mesma razão.
                // Linha PRÓPRIA de propósito, não `(a || b) ?`: o `injects_popup()` do
                // audit casa por `casa === "X" ? "y.js"` e não enxerga a forma com `||`
                // (é por isso que Jonbet/Betboom passam sem a checagem de manifest).
                : casa === "Faz1bet" ? "tv_inject.js"
                // MyStake: 4ª casa do mesmo motor (s392) — MESMO inject, linha própria pelo audit.
                : casa === "MyStake" ? "tv_inject.js"
                // Jack: 5ª casa do mesmo motor (s424), espelho da MyStake. MESMO inject.
                : casa === "Jack" ? "tv_inject.js"
                // GoldenBet: 6ª casa do mesmo motor (s436), espelho da MyStake. MESMO inject.
                : casa === "GoldenBet" ? "tv_inject.js"
                // Locasbet: 7ª casa do mesmo motor (s437), espelho da MyStake. MESMO inject.
                : casa === "Locasbet" ? "tv_inject.js"
                // DonBet: 8ª casa do mesmo motor (s476), espelho da MyStake. MESMO inject.
                : casa === "DonBet" ? "tv_inject.js"
                : casa === "VaideBet" ? "vb_inject.js"
                // Espelho da VaideBet (Altenar/BIA, mesmo gateway): MESMO inject.
                : casa === "Esportiva" ? "vb_inject.js"
                : casa === "Jogo de Ouro" ? "vb_inject.js"
                // Betrebels: 6ª casa Altenar (s395) — MESMO inject.
                : casa === "Betrebels" ? "vb_inject.js"
                : casa === "BetMartini" ? "vb_inject.js"
                : casa === "Vavada" ? "vb_inject.js"
                : casa === "Kikobet" ? "vb_inject.js"
                : casa === "Tornadobet" ? "vb_inject.js"
                : casa === "Sportaza" ? "vb_inject.js"
                : casa === "99play" ? "vb_inject.js"
                : casa === "Velvetspin" ? "vb_inject.js"
                : casa === "Betbluff" ? "vb_inject.js"
                : casa === "Betaro Bet" ? "vb_inject.js"
                : casa === "Weiss" ? "vb_inject.js"
                : casa === "Betnacional" ? "bnc_inject.js"
                // Betboom é espelho da Jonbet (mesmo motor BetBy/sptpub, mesmo endpoint
                // `/api/v1/my_bets/list`): MESMO inject, de propósito.
                : (casa === "Jonbet" || casa === "Betboom") ? "jb_inject.js"
                // Blaze: 3ª casa BetBy (s336) — MESMO inject. Linha PRÓPRIA de propósito:
                // o `injects_popup()` do audit casa por `casa === "X" ? "y.js"` e não
                // enxerga a forma com `||` (por isso Jonbet/Betboom passam sem a checagem
                // de manifest, e a Blaze não vai passar).
                : casa === "Blaze" ? "jb_inject.js"
                // Bet Panda: 4ª casa BetBy (s391) — MESMO inject, linha própria pelo mesmo
                // motivo da Blaze (o audit lê a forma `casa === "X" ? "y.js"`).
                : casa === "Betpanda" ? "jb_inject.js"
                // BetFury e Duel: 5ª e 6ª casas BetBy (s393) — MESMO inject, linha própria
                // cada uma, pelo motivo da Blaze.
                : casa === "Betfury" ? "jb_inject.js"
                : casa === "Duel" ? "jb_inject.js"
                // Betcoin: 7ª casa BetBy (s395) — MESMO inject, linha própria.
                : casa === "Betcoin" ? "jb_inject.js"
                // Roobet: 8ª casa BetBy (s470) — MESMO inject, linha própria.
                : casa === "Roobet" ? "jb_inject.js"
                : casa === "DEX Sport" ? "dx_inject.js"
                : casa === "Shuffle" ? "shf_inject.js"
                // 1win: plataforma `top-parser`. `tp_`, e não `1w_`, para o nome não começar
                // por dígito (mesmo motivo do `x1_` da 1xBet).
                : casa === "1win" ? "tp_inject.js"
                // Vave: plataforma própria `softlabs` (s425).
                : casa === "Vave" ? "vv_inject.js"
                // 20bet: espelho da Vave (s428), o mesmo inject.
                : casa === "20bet" ? "vv_inject.js"
                // Ivibet: espelho da Vave (s487), o mesmo inject.
                : casa === "Ivibet" ? "vv_inject.js"
                // Sportsbet.io: plataforma própria GraphQL (s428).
                : casa === "Sportsbet.io" ? "sbi_inject.js"
                // Stake.com: a Stake INTERNACIONAL (s428). ⚠ "Stake" é a stake.bet.br (stk_).
                : casa === "Stake.com" ? "stc_inject.js"
                // Thunderpick: plataforma própria (s426). `thp_`, porque `tp_` é da 1win.
                : casa === "Thunderpick" ? "thp_inject.js"
                // 3et: plataforma própria (s441). `et_`, das letras da marca sem o dígito.
                : casa === "3et" ? "et_inject.js"
                // Cloudbet: plataforma própria (s442). `cb_`, das letras da marca.
                : casa === "Cloudbet" ? "cb_inject.js"
                // CopaWin: plataforma própria (s451). `cw_`, das letras da marca.
                : casa === "CopaWin" ? "cw_inject.js"
                // GiroCerto: plataforma própria (s455). `gc_`, das letras da marca.
                : casa === "GiroCerto" ? "gc_inject.js"
                // Betako: espelho da GiroCerto (s492), o mesmo inject.
                : casa === "Betako" ? "gc_inject.js"
                // Oddsturbo: plataforma própria (s473). `ot_`, das letras da marca.
                : casa === "Oddsturbo" ? "ot_inject.js"
                // Craque VIP e Acerta Gol (s481): espelhos da Oddsturbo, o MESMO inject.
                : casa === "Craque VIP" ? "ot_inject.js"
                : casa === "Acerta Gol" ? "ot_inject.js"
                : casa === "Jogano" ? "ot_inject.js"
                // Chute da Sorte: plataforma própria (s473). `cds_`, das iniciais da marca.
                : casa === "Chute da Sorte" ? "cds_inject.js"
                // Superscore: espelho da Chute da Sorte (s474), o mesmo inject.
                : casa === "Superscore" ? "cds_inject.js"
                // Super Beteiros: plataforma OddsIQ (s474). `oq_`, das letras da plataforma.
                : casa === "Superbeteiros" ? "oq_inject.js"
                // DeuSorte: plataforma própria (s475). `ds_`, das letras da marca.
                : casa === "Deu Sorte" ? "ds_inject.js"
                // Epicbet: plataforma própria, tRPC (s462). `eb_`, das letras da marca.
                : casa === "Epicbet" ? "eb_inject.js"
                // Vem com Sorte: plataforma própria (s467). `vcs_`, das iniciais da marca.
                : casa === "Vem com Sorte" ? "vcs_inject.js"
                : casa === "Pitaco" ? "pt_inject.js"
                : casa === "Novibet" ? "nv_inject.js"
                // Motor Rogue: TRES casas espelho, MESMO inject — como Tivo/Betfast/Faz1bet.
                // Linhas PROPRIAS de proposito, nao `(a || b || c) ?`: o `injects_popup()`
                // do audit casa por `casa === "X" ? "y.js"` e nao enxerga a forma com `||`.
                : casa === "Betão" ? "rg_inject.js"
                : casa === "R7" ? "rg_inject.js"
                : casa === "7Games" ? "rg_inject.js"
                // 1xBet: plataforma própria (app Vue, API em `/service/`). `x1_`, e não
                // `1x_`, para o nome não começar por dígito.
                : casa === "1xBet" ? "x1_inject.js"
                : casa === "SapphireBet" ? "x1_inject.js"
                : casa === "PariPesa" ? "x1_inject.js"
                : casa === "Megapari" ? "x1_inject.js"
                : casa === "1xBit" ? "x1_inject.js"
                : casa === "MelBet" ? "x1_inject.js"
                // SportingBet: 1º motor bwin/Entain do Sharpen — inject próprio.
                // `spb_`, e não `sb_`, porque `sb_inject.js` já é da Superbet.
                : casa === "SportingBet" ? "spb_inject.js"
                // Betboo: espelho da SportingBet. O `spb_inject` casa por PATH
                // (`/mybets/betslips`) e monta a URL de `location.origin`, então serve as
                // duas sem uma linha de mudança (provado em harness/casos/betboo.mjs).
                : casa === "Betboo" ? "spb_inject.js"
                // Lottu: motor NGBras. `lt_`, e não `l_`, para não colidir com nada.
                : casa === "Lottu" ? "lt_inject.js"
                // Bolsa de Aposta: DOIS ambientes, DOIS injects, e nenhum deles roda no frame
                // de topo — a casca Angular não faz uma única requisição de bilhete. Por isso
                // a lista, e por isso o `allFrames` abaixo. Cada arquivo tem trava de host e
                // sai fora sozinho do frame que não é dele.
                : casa === "Bolsa de Aposta" ? ["bda_inject.js", "bds_inject.js"] : null;
      // Frame de topo (onde vivem os bilhetes na Betfair — confirmado). O manifest cobre os
      // sub-frames betfair.bet.br no carregamento (all_frames); aqui é o backup p/ aba já aberta.
      // Casa cujo inject vive em SUB-FRAME entra como lista e vai com `allFrames: true`.
      // Espelho da 1xBet em domínio novo (s410): recarrega com o hook cedo e o background
      // dispara o robô quando a página terminar de carregar.
      if (await x1RecarregarSeAtrasado(tab, host, casa)) { window.close(); return; }
      if (await abaComInjectAnterior(tab)) {
        setMsg("Esta aba foi aberta antes da atualização do SharpenUp e ainda roda a versão " +
               "anterior. Recarregue a página da casa (F5) e capture de novo.", "erro");
        return;
      }
      if (inj) {
        const arquivos = Array.isArray(inj) ? inj : [inj];
        const emFrames = Array.isArray(inj);
        try { await chrome.scripting.executeScript({ target: { tabId: tab.id, allFrames: emFrames }, files: arquivos, world: "MAIN" }); } catch (_) {}
      }
      // Dispara o robô (rola/pagina + colhe + envia texto).
      try { await chrome.tabs.sendMessage(tab.id, { type: "START_ROBOT" }); } catch (_) {}
    } else {
      // Print: liga o modo moldura — desenhar 1x → Snap várias vezes.
      await chrome.storage.local.set({ frameAtivo: true, frameCount: 0 });
    }
    window.close();
  } catch (e) {
    setMsg("Não foi possível abrir a captura nesta página.", "erro");
  }
}

// Reenvia o texto bancado (`envioPendente`) que ficou de um envio que caiu — SEM re-raspar
// nada. Vai pelo mesmo caminho ENVIAR_TEXTO do background (sem aba → sem checagem casa↔site,
// que aqui é só backstop). Só limpa o banco quando o servidor confirma {ok}; falhou de novo →
// mantém guardado. Se a sessão morreu de novo (401), o background limpa o token → reconectar.
async function reenviar() {
  const st = await chrome.storage.local.get(["token", "casa", "parceiro"]);
  const { minhas } = await _pendFila(st);
  if (!minhas.length) { $("pendente").hidden = true; return; }
  if (!st.token) { setMsg("Reconecte primeiro (cole um novo código) e reenvie.", "erro"); return; }
  setMsg("Reenviando…", "info");
  $("btn-reenviar").disabled = true;
  let enviados = 0, falhou = null;
  for (const pend of minhas) {
    let resp = null;
    try { resp = await chrome.runtime.sendMessage({ type: "ENVIAR_TEXTO", texto: pend.texto, parcial: pend.parcial || "" }); } catch (e) {}
    if (!(resp && resp.ok)) {
      falhou = resp || {};
      if (resp && resp.motivo) await _pendAnotarPopup(pend.id, resp.tipo || "", resp.motivo);
      break;
    }
    await _pendTirar(pend.id);
    enviados += pend.n || 0;
  }
  $("btn-reenviar").disabled = false;
  if (!falhou) {
    $("pendente").hidden = true;
    setMsg(enviados + " bilhete(s) reenviados ✓ — abra o dashboard para processar.", "ok");
  } else {
    setMsg((enviados ? enviados + " reenviados; " : "") + _restoGuardado(falhou), "erro");
  }
}

// s471: por que o Reenviar não passou. Só a rede é "confira a conexão": a recusa do servidor
// (conta errada, casa errada) se repete igual a cada clique, e mandar conferir a conexão fazia
// o tester reinstalar a extensão em vez de trocar a conta.
function _restoGuardado(resp) {
  if (resp && resp.tipo === "recusa" && resp.motivo) return "o resto segue guardado. O Sharpen recusou: " + resp.motivo;
  if (resp && resp.tipo === "sessao") return "o resto segue guardado. A sessão expirou: reconecte e reenvie.";
  return "o resto segue guardado. Confira a conexão e tente de novo.";
}
async function _pendAnotarPopup(id, tipo, motivo) {
  try {
    const raw = await chrome.storage.local.get("enviosPendentes");
    await chrome.storage.local.set({ enviosPendentes: (raw.enviosPendentes || []).map((p) =>
      (p.id === id ? Object.assign({}, p, { falhaTipo: tipo, falhaMotivo: String(motivo).slice(0, 400) }) : p)) });
  } catch (e) {}
}

// ── Fila de envios pendentes (7.2, s460) ──────────────────────────────────────────────────
// `enviosPendentes` (lista que o content grava a cada rodada; o slot único `envioPendente` da
// 0.7.88 e anteriores entra nela). Validade de 30 dias, com aviso: nada some calado. O destino
// vale: o Reenviar só manda para a MESMA casa e conta da rodada (o slot antigo não guardava a
// conta; nele vale a casa).
const PEND_VALIDADE = 30 * 24 * 3600 * 1000;
async function _pendFila(st) {
  const raw = await chrome.storage.local.get(["enviosPendentes", "envioPendente", "pendDescartados"]);
  let fila = Array.isArray(raw.enviosPendentes) ? raw.enviosPendentes.slice() : [];
  if (raw.envioPendente && raw.envioPendente.texto) {
    fila.push(Object.assign({ id: "legado", parceiro: "", dono: "" }, raw.envioPendente));
  }
  const agora = Date.now();
  const vencidas = fila.filter((p) => p.ts && agora - p.ts > PEND_VALIDADE);
  fila = fila.filter((p) => !(p.ts && agora - p.ts > PEND_VALIDADE));
  const descartadas = (raw.pendDescartados || 0) + vencidas.length;
  try {
    await chrome.storage.local.set({ enviosPendentes: fila });
    await chrome.storage.local.remove(["envioPendente", "pendDescartados"]);
  } catch (e) {}
  const minha = (p) => p.casa === (st.casa || "") && (!p.parceiro || p.parceiro === (st.parceiro || ""));
  return { minhas: fila.filter(minha), outras: fila.filter((p) => !minha(p)), descartadas };
}
async function _pendTirar(id) {
  try {
    const raw = await chrome.storage.local.get("enviosPendentes");
    await chrome.storage.local.set({ enviosPendentes: (raw.enviosPendentes || []).filter((p) => p.id !== id) });
  } catch (e) {}
}
function _pendIdade(ts) {
  const h = Math.floor((Date.now() - (ts || Date.now())) / 3600000);
  return h < 1 ? "agora há pouco" : h < 48 ? "há " + h + " h" : "há " + Math.floor(h / 24) + " dias";
}

// Re-renderiza quando o estado de conexão muda no storage (ex.: o background
// remove o token ao expirar a sessão → o popup sai de "Conectado" na hora, sem
// ficar mostrando estado velho). Não re-renderiza em writes de lookback/stopId.
chrome.storage.onChanged.addListener((ch, area) => {
  if (area === "local" && ("token" in ch || "casa" in ch || "modo" in ch || "lastError" in ch)) render();
});

// Valida o token contra a sessão viva no servidor. "ok" = conectado; "expired" (401) =
// sessão morta (limpar token órfão); "offline" = servidor inacessível (não afirmar online).
async function validarToken(token) {
  try {
    const base = await getApiBase();
    const r = await fetch(`${base}/captura/validar`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token, versao: VERSAO }),
    });
    if (r.ok) {
      try {
        const d = await r.json();
        _versaoInfo = { desatualizada: !!d.desatualizada, versao_atual: d.versao_atual || "" };
        // 7.6 (s460): o robô usa o MAIOR entre a janela do usuário e este número (ver content.js).
        await chrome.storage.local.set({ horizonteServidor: {
          casa: d.casa || "", parceiro: d.parceiro || "", dias: Number(d.horizonte_dias) || 0, ts: Date.now() } });
      } catch (_) {}
      return "ok";
    }
    if (r.status === 401) return "expired";
    return "offline";
  } catch (e) {
    return "offline";
  }
}

// Faixa de aviso: some quando atualizado, aparece com a versão-alvo quando atrás.
function renderAvisoVersao() {
  const el = $("aviso-versao");
  if (!el) return;
  if (_versaoInfo.desatualizada) {
    $("aviso-versao-txt").textContent = _versaoInfo.versao_atual
      ? `Versão ${VERSAO} desatualizada — atualize para ${_versaoInfo.versao_atual}.`
      : "Versão desatualizada — atualize.";
    el.hidden = false;
  } else {
    el.hidden = true;
  }
}

// ── "Resolver apostas abertas" (Bet365) ──────────────────────────────────────
// Ele morava flutuando na página da casa e o Feca o viu aparecer sobre QUALQUER site: o
// guard perguntava `st.casa` (a casa da SESSÃO DE CAPTURA), não o host da aba. A pergunta
// certa já tinha resposta pronta aqui — `hostBate`, a mesma régua que impede capturar a
// Betfair com um código da Superbet. Duas condições, e as duas são necessárias:
//
//   • a conta CONECTADA é da Bet365 (sem isso não há abertas a resolver);
//   • a ABA ATIVA está na bet365 (sem isso o inject não alcança a lista da casa).
//
// O TRABALHO continua na aba, não aqui: é lá que o inject vive, e é lá que o ensaio dos
// dois cliques sobrevive ao popup fechar (o popup do Chrome fecha ao clicar fora, e o
// estado morreria no caminho até o 2º clique). Este arquivo pergunta e pinta.
async function _abaResolver() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || /^(chrome|edge|about|chrome-extension):/.test(tab.url || "")) return null;
  let host = "";
  try { host = new URL(tab.url).hostname; } catch (_) { return null; }
  return hostBate(host, "Bet365") ? tab : null;
}

function setResolverMsg(texto, tipo) {
  const el = $("resolver-msg");
  el.textContent = texto || "";
  el.className = "resolver-msg" + (tipo ? " " + tipo : "");
  el.hidden = !texto;
}

async function renderResolver(casa) {
  const wrap = $("resolver-wrap");
  const tab = casa === "Bet365" ? await _abaResolver() : null;
  wrap.hidden = !tab;
  if (!tab) return;
  // O ensaio já feito vive na ABA. Sem perguntar, reabrir o popup mostraria "Resolver
  // apostas abertas" com N apostas esperando o 2º clique, e o operador refaria o ensaio.
  let est = null;
  try { est = await chrome.tabs.sendMessage(tab.id, { type: "RESOLVER_ESTADO" }); } catch (_) {}
  if (est && est.ocupado) {
    $("btn-resolver").disabled = true;
    $("btn-resolver").textContent = "Procurando na casa…";
    setResolverMsg("", "");
  } else {
    $("btn-resolver").disabled = false;
    $("btn-resolver").textContent = (est && est.prontas)
      ? "Gravar " + est.prontas + (est.prontas === 1 ? " aposta" : " apostas")
      : "Resolver apostas abertas";
    if (est && est.texto) setResolverMsg(est.texto, est.prontas ? "aviso" : "");
  }
}

async function resolverAbertas() {
  const tab = await _abaResolver();
  if (!tab) {
    setResolverMsg("Abra a aba da bet365 antes de resolver.", "erro");
    return;
  }
  const btn = $("btn-resolver");
  const aplicar = /^Gravar /.test(btn.textContent);
  btn.disabled = true;
  btn.textContent = aplicar ? "Gravando…" : "Procurando na casa…";
  setResolverMsg("Isto leva alguns segundos. Não feche este popup.", "");
  try {
    // A aba pode ter sido aberta antes da extensão: garante o content script.
    try { await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["content.js"] }); } catch (_) {}
    const r = await chrome.tabs.sendMessage(tab.id, { type: "RESOLVER_RODAR" });
    setResolverMsg((r && r.texto) || "Sem resposta da aba.", (r && r.tipo) || "erro");
    btn.textContent = (r && r.prontas)
      ? "Gravar " + r.prontas + (r.prontas === 1 ? " aposta" : " apostas")
      : "Resolver apostas abertas";
  } catch (e) {
    // `sendMessage` LANÇA quando o content não está lá (aba recarregada, extensão
    // atualizada). Erro mudo aqui deixaria o botão parado em "Procurando…".
    setResolverMsg("Não consegui falar com a aba da casa. Recarregue a página (F5) e tente de novo.", "erro");
    btn.textContent = "Resolver apostas abertas";
  } finally {
    btn.disabled = false;
  }
}

async function render() {
  renderAvisoVersao();
  const st = await chrome.storage.local.get(["token", "casa", "parceiro", "modo", "lastError"]);
  // Envios guardados de quedas no envio (7.2, s460): fila, validade de 30 dias com aviso.
  const filaPend = await _pendFila(st);
  const todas = filaPend.minhas.concat(filaPend.outras);
  const pend = todas.length ? { n: todas.reduce((s, p) => s + (p.n || 0), 0) } : null;
  const avisoDescartadas = filaPend.descartadas
    ? filaPend.descartadas + " envio(s) guardado(s) foram descartados (mais de 30 dias, ou mais de 10 na fila). "
    : "";
  if (!st.token) {
    telaConectar.hidden = false;
    telaConectado.hidden = true;
    setStatusPill(false);
    // Pendência guardada tem prioridade sobre o lastError: reassegura o usuário na hora ("nada
    // foi perdido") e diz o próximo passo (reconectar → o banner de Reenviar aparece).
    if (pend) setMsg(avisoDescartadas + pend.n + " bilhete(s) de envios que caíram ficaram guardados. Reconecte na MESMA conta para reenviar — nada foi perdido.", "info");
    else if (avisoDescartadas) setMsg(avisoDescartadas, "erro");
    else if (st.lastError) setMsg(st.lastError, "erro");
    return;
  }
  // Token salvo ≠ sessão viva: a sessão mora em memória no servidor (some no restart do
  // Railway / TTL de 6h). Valida ANTES de afirmar "Conectado" — pill/tela só dizem
  // conectado se a sessão existir de fato.
  const estado = await validarToken(st.token);
  // validarToken acabou de popular _versaoInfo (a resposta do /validar traz o sinal de
  // versão) — re-renderiza a faixa agora, senão ela só apareceria no próximo render.
  renderAvisoVersao();
  if (estado === "expired") {
    // Sessão morta → limpa o token órfão + volta a parear (onChanged re-renderiza com o aviso).
    await chrome.storage.local.set({ lastError: "Sessão expirada. Gere um novo código no dashboard e reconecte." });
    await chrome.storage.local.remove(["token", "casa", "parceiro", "modo", "dono", "codigo"]);
    return;
  }
  // "ok" (online) OU "offline" (servidor inacessível): mostra o slot pareado, mas o pill só
  // acende no "ok"; no "offline" avisa e NÃO afirma conexão.
  telaConectar.hidden = true;
  telaConectado.hidden = false;
  setStatusPill(estado === "ok");
  setMsg(estado === "offline" ? "Sem conexão com o servidor — reabra o popup para tentar de novo." : "",
         estado === "offline" ? "erro" : "");
  $("c-casa").textContent = st.casa || "—";
  $("c-parceiro").textContent = st.parceiro || "—";
  const dom = DOMINIOS[st.casa];
  const fav = $("c-favicon");
  if (dom) { fav.style.display = ""; fav.src = `https://icons.duckduckgo.com/ip3/${dom}.ico`; }
  else { fav.style.display = "none"; }
  const texto = st.modo === "texto";
  // Bet365: nada extra — o robô detalha por rota e o backend pré-dedupa/pagina (não precisa
  // mais de marco/teto). Betfair: quantidade + dias + varrer tudo. Betano/Superbet/BETesporte:
  // janela de dias + ID.
  const isBet365 = texto && st.casa === "Bet365";
  const isBetfair = texto && st.casa === "Betfair";
  const isBetSup = texto && !isBet365 && !isBetfair;
  $("nota-texto").hidden = !texto;
  $("janela-wrap").hidden = !isBetSup;
  $("stopid-wrap").hidden = !isBetSup;
  $("bf-qtd-wrap").hidden = !isBetfair;
  $("bf-dias-wrap").hidden = !isBetfair;
  $("bf-full-wrap").hidden = !isBetfair;
  $("btn-capturar").hidden = false;   // vale nos dois modos
  $("cap-label").textContent = texto ? "Copiar bilhetes" : "Capturar";
  if (isBetSup) {
    const cfg = await chrome.storage.local.get(["lookbackDias", "stopId"]);
    $("lookback").value = cfg.lookbackDias || 30;
    $("stopid").value = cfg.stopId || "";
  } else if (isBetfair) {
    const cfg = await chrome.storage.local.get(["bfQtd", "bfDias", "bfFull"]);
    $("bf-qtd").value = cfg.bfQtd || 100;
    $("bf-dias").value = cfg.bfDias || "";
    $("bf-full").checked = !!cfg.bfFull;
    _bfToggleFull(!!cfg.bfFull);
  }
  await renderResolver(st.casa);
  // Banner de reenvio: aparece quando há texto bancado de um envio que caiu. O botão só
  // funciona de fato com sessão viva; se estiver "offline", reenviar falha e mantém guardado.
  const pendEl = $("pendente");
  const minhas = filaPend.minhas;
  const nMinhas = minhas.reduce((s, p) => s + (p.n || 0), 0);
  if (minhas.length) {
    // s471: a causa vem da última tentativa anotada. Recusa do servidor não é queda de conexão.
    const recusada = minhas.slice().reverse().find((p) => p.falhaTipo === "recusa" && p.falhaMotivo);
    $("pend-txt").textContent = nMinhas + " bilhete(s) guardados desta conta (" + minhas.length +
      " envio(s), o mais antigo " + _pendIdade(minhas[0].ts) +
      // Recusa se repete a cada Reenviar: o banner diz o motivo e não promete o botão.
      (recusada ? "). O Sharpen recusou o envio: " + recusada.falhaMotivo
                : "; a conexão caiu). Reenvie sem raspar de novo:");
    pendEl.hidden = false;
  } else {
    pendEl.hidden = true;
  }
  // Pendência de OUTRA casa ou conta: não reenvia para cá; diz qual conectar.
  const outras = filaPend.outras;
  if (outras.length || avisoDescartadas) {
    const quais = Array.from(new Set(outras.map((p) => (p.casa || "?") + (p.parceiro ? " / " + p.parceiro : ""))));
    setMsg(avisoDescartadas + (outras.length ? outras.reduce((s, p) => s + (p.n || 0), 0) +
           " bilhete(s) guardados de " + quais.join(", ") + ": conecte essa conta para reenviar." : ""), "info");
  }
}

render();
