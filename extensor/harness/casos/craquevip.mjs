// Craque VIP (`craque.vip`) — ESPELHO da Oddsturbo (s481), plataforma Solutiplay, vinda do
// ENSINO: o Gabriel gravou a página de apostas com o New Bookies [Sharpenup] em 16/12/2026
// (pacote de ensino #10). Mesma API (`GET /api/conta/apostas?aba=…`, `{bilhetes, pagina,
// temMais}`), as mesmas 19 chaves do bilhete e 18 da perna das fixtures `oddsturbo.*`. Mesmo
// inject (`ot_inject.js`), mesmo formatador (`formatTicketOT`) e mesmo adaptador da Ficha (`ot`).
// A Acerta Gol (`acertagol.vip`, pacote #11) e a Jogano (`jogano.net`, #12) reusam `rodarEspelhoOT`.
//
// FIXTURES: as duas respostas REAIS da gravação, verbatim (`craquevip.aberto.json` e
// `craquevip.resolvidas.json`): 7 múltiplas de R$ 300 com 3 pernas, 4 abertas e 3 perdidas,
// `temMais:false` na 1ª página. Sem dado pessoal: o JSON da lista não tem campo de usuário.
//
// PROCEDÊNCIA DOS VALORES ESPERADOS: o DINHEIRO do próprio JSON e o PRINT que o Gabriel subiu
// no mesmo dia (as 7 linhas `Craque VIP` do banco, `codigo_ocr`, lidas em 16/12/2026): código,
// stake R$ 300 e resultado batem. A odd do print tem 2 casas (`9,72`); a da casa tem 3
// (`total_odds` "9.723"), e a esperada aqui é a da casa. A colocação e o evento são os do JSON
// em Brasília (UTC−3).
//
// O que este caso acrescenta ao `oddsturbo.mjs` (que trava a família inteira):
//   1. o caminho REAL `/api/conta/apostas`, visto pela 1ª vez (a Oddsturbo não o viu);
//   2. a tela pede a aba aberta como `aba=aberto&status=aberto&page=1`, e o replay repete essa
//      forma (`abertoComStatus` no inject); na Oddsturbo, cuja tela pede só `aba=aberto`, o
//      replay segue curto (o `oddsturbo.mjs` cobre);
//   3. o inject roda no HOST do espelho e ignora a mesma rota de outro host;
//   4. uma ganha SINTÉTICA (declarada: uma perdida real com as pernas `won` e o payout cheio),
//      porque a conta não tinha ganha e o contrato de liquidação cobra W e L de toda casa.
//
// MUTAÇÕES (s481), no inject: (a) replay sem o `status=aberto` → vermelho aqui e na Acerta Gol;
// (b) `abertoComStatus` sempre ligado → vermelho no `oddsturbo.mjs` (que ganhou a checagem do
// replay curto). INÓCUA: (c) deixar o replay também ligar o `abertoComStatus` — o replay só
// manda `status=aberto` com ele já ligado, então não tem como ligá-lo sozinho.
//
// O QUE ESTE CASO **NÃO** COBRE: ganha REAL, simples, cashout, boost, freebet e uma 2ª página
// real desta casa (a conta não tinha); o card (ninguém o leu além do print).
import { rodarInject, carregarContent, fixture, linha } from "../sandbox.mjs";

export const casa = "craquevip";

const L = /^Perdeu → L$/;
const AB = /^em aberto \(aguardando resultado — NÃO liquidar; sem resultado\)$/;

const aba = (url) => { try { return new URL(url).searchParams.get("aba"); } catch (e) { return null; } };

export async function rodarEspelhoOT({ host, prefixoFx, esperado, sintetica, perdidaSintetica = null, stake = "300,00" }) {
  const BASE = `https://${host}/api/conta/apostas`;
  const URL_TELA = BASE + "?aba=aberto&status=aberto&page=1";
  const fxA = JSON.parse(fixture(prefixoFx + ".aberto.json"));
  const fxR = JSON.parse(fixture(prefixoFx + ".resolvidas.json"));
  const total = fxA.bilhetes.length + fxR.bilhetes.length;
  const falhas = [];
  let testes = 0;

  // ── 1. a tela abre "Em aberto" no host do espelho; o replay pede as duas abas ──
  const pedidas = [];
  const { ultima } = await rodarInject({
    inject: "ot_inject.js", href: `https://${host}/minhas-apostas`, urlInicial: URL_TELA,
    pedido: "__sharpenupOTReq",
    responder: (url) => {
      if (!url.startsWith(BASE + "?")) return null;
      pedidas.push(url);
      if (aba(url) === "aberto") return JSON.stringify(fxA);
      if (aba(url) === "resolvidas") return JSON.stringify(fxR);
      return null;
    },
  });
  testes++;
  if (!ultima) return { falhas: [`o inject não emitiu nenhuma mensagem em ${host}`], testes };
  if (!ultima.hook) falhas.push("o inject não emitiu `hook:true` (autodiagnóstico cego)");
  if (!ultima.fim) falhas.push("o inject não sinalizou `fim` (o robô ficaria esperando o teto)");
  if (ultima.semUrl) falhas.push("`semUrl` ligado com a lista aprendida");
  const bilhetes = ultima.bilhetes || [];
  if (bilhetes.length !== total) falhas.push(`esperava ${total} bilhetes, vieram ${bilhetes.length}`);
  if (ultima.respostas !== 3) falhas.push(`respostas = ${ultima.respostas}, esperava 3 (a da tela + as 2 abas)`);
  const replay = pedidas.slice(1).map((u) => new URL(u).search);
  const esperadoReplay = ["?aba=aberto&status=aberto&page=1", "?aba=resolvidas&status=resolvidas&page=1"];
  if (JSON.stringify(replay) !== JSON.stringify(esperadoReplay)) {
    falhas.push(`replay ${JSON.stringify(replay)}; esperava a forma da TELA ${JSON.stringify(esperadoReplay)}`);
  }
  if ((ultima.cru || []).length !== total) falhas.push(`cru: ${(ultima.cru || []).length} para ${total} bilhetes`);

  // ── 2. formatador nos bilhetes reais ──
  const fmt = carregarContent().pegar("formatTicketOT");
  for (const [cod, e] of Object.entries(esperado)) {
    const b = bilhetes.find((x) => x.id === cod);
    if (!b) { falhas.push(`${cod}: bilhete ausente`); continue; }
    testes++;
    const txt = fmt(b);
    if (!txt.startsWith(`[Código: ${cod}]`)) falhas.push(`${cod}: marcador [Código:] ausente/errado`);
    if (linha(txt, "Stake:") !== stake) falhas.push(`${cod}: stake "${linha(txt, "Stake:")}"`);
    if (linha(txt, "Odd:") !== e.odd) falhas.push(`${cod}: odd esperada ${e.odd}, veio "${linha(txt, "Odd:")}"`);
    const st = linha(txt, "Status:");
    if (!(e.aberta ? AB : L).test(st)) falhas.push(`${cod}: status "${st}"`);
    if (linha(txt, "Tipo:") !== "Múltipla (3 seleções)") falhas.push(`${cod}: tipo "${linha(txt, "Tipo:")}"`);
    if (!linha(txt, "Data (colocação):").startsWith(e.coloc)) falhas.push(`${cod}: colocação "${linha(txt, "Data (colocação):")}", esperava ${e.coloc}`);
    if (linha(txt, "Data (evento mais recente):") !== e.evento) falhas.push(`${cod}: evento "${linha(txt, "Data (evento mais recente):")}", esperava ${e.evento}`);
    const pot = linha(txt, "Retorno potencial:");
    if (e.aberta ? pot !== e.potencial : !!pot) falhas.push(`${cod}: retorno potencial "${pot}"`);
  }

  // ── 3. ganha SINTÉTICA (declarada) ──
  {
    testes++;
    const b = bilhetes.find((x) => x.id === sintetica.codigo);
    if (!b) falhas.push(`sintética: ${sintetica.codigo} ausente`);
    else {
      const g = JSON.parse(JSON.stringify(b));
      g.status = "won"; g.retorno = sintetica.retorno;
      (g.sels || []).forEach((s) => { s.status = "won"; });
      const txt = fmt(g);
      if (!sintetica.st.test(linha(txt, "Status:"))) falhas.push(`ganha sintética: status "${linha(txt, "Status:")}"`);
      if (linha(txt, "Odd:") !== sintetica.odd) falhas.push(`ganha sintética: odd "${linha(txt, "Odd:")}"`);
    }
  }

  // ── 3b. perdida SINTÉTICA (declarada), só para a casa sem nenhuma resolvida na gravação ──
  if (perdidaSintetica) {
    testes++;
    const b = bilhetes.find((x) => x.id === perdidaSintetica.codigo);
    if (!b) falhas.push(`perdida sintética: ${perdidaSintetica.codigo} ausente`);
    else {
      const p = JSON.parse(JSON.stringify(b));
      p.status = "lost"; p.retorno = 0;
      p.sels[0].status = "lost";
      const txt = fmt(p);
      if (!L.test(linha(txt, "Status:"))) falhas.push(`perdida sintética: status "${linha(txt, "Status:")}"`);
      if (linha(txt, "Odd:") !== perdidaSintetica.odd) falhas.push(`perdida sintética: odd "${linha(txt, "Odd:")}"`);
      if (linha(txt, "Retorno potencial:")) falhas.push("perdida sintética: potencial impresso numa liquidada");
    }
  }

  // ── 4. a mesma rota em OUTRO host não conta ──
  {
    testes++;
    const outro = host === "craque.vip" ? "acertagol.vip" : "craque.vip";
    const { ultima: u4 } = await rodarInject({
      inject: "ot_inject.js", href: `https://${host}/minhas-apostas`, semRequisicaoInicial: true,
      urlsExtra: [`https://${outro}/api/conta/apostas?aba=aberto&status=aberto&page=1`],
      responder: () => JSON.stringify(fxA),
    });
    const n = u4 ? (u4.bilhetes || []).length : 0;
    if (n || (u4 && u4.respostas)) falhas.push(`outro host: ${n} bilhete(s) de ${outro} entraram na aba de ${host}`);
  }

  return { falhas, testes };
}

export async function rodar() {
  return rodarEspelhoOT({
    host: "craque.vip",
    prefixoFx: "craquevip",
    esperado: {
      // perdidas: retorno "0.00", odd = total_odds
      "35G6P544": { odd: "9,723",  coloc: "16/12/2026 13:04", evento: "16/12/2026 21:00:00" },
      "3LQ28DSD": { odd: "15,912", coloc: "16/12/2026 11:59", evento: "16/12/2026 21:30:00" },
      "WU3RVVTQ": { odd: "8,179",  coloc: "16/12/2026 11:56", evento: "16/12/2026 22:00:00" },
      // abertas: sem retorno, potencial = stake × total_odds
      "6ZURNGQF": { aberta: true, odd: "12,5",   potencial: "R$ 3750,00", coloc: "16/12/2026 12:01", evento: "16/12/2026 21:30:00" },
      "BGCP44JJ": { aberta: true, odd: "8,539",  potencial: "R$ 2561,70", coloc: "16/12/2026 11:58", evento: "16/12/2026 22:30:00" },
      "ERBQ76AH": { aberta: true, odd: "15,3",   potencial: "R$ 4590,00", coloc: "16/12/2026 11:55", evento: "16/12/2026 22:00:00" },
      "7QLEKE4U": { aberta: true, odd: "15,233", potencial: "R$ 4569,90", coloc: "16/12/2026 11:53", evento: "16/12/2026 22:30:00" },
    },
    // 3LQ28DSD com as 3 pernas ganhas: 300 × 15,912 (produto exato: 2,55 × 2,4 × 2,6) = 4.773,60
    sintetica: { codigo: "3LQ28DSD", retorno: 4773.6, odd: "15,912", st: /^Ganhou → W \(retorno R\$ 4773,60\)$/ },
  });
}
