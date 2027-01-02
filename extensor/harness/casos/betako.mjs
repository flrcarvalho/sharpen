// Betako (`betako.space`) — ESPELHO da GiroCerto (s492), vinda do ENSINO (pacote #16, 31/12/2026).
// O caso inteiro da família (anulada, meias, múltiplas, POST, lixo, 2ª rodada) está no
// `girocerto.mjs`; aqui mudam o host, a fixture e os valores.
//
// FIXTURE: a resposta REAL de `GET /api/esportes/bets`, verbatim (`betako.bets.json`): 4 simples,
// 2 ganhas, 1 perdida e 1 aberta. Sem dado pessoal: o JSON da lista não tem campo de usuário.
//
// PROCEDÊNCIA DOS VALORES: o dinheiro do próprio JSON (`creditedCents`, `stakeCents`) e as datas
// convertidas para Brasília. Ninguém leu o card.
//
// O QUE ESTE CASO **NÃO** COBRE: múltipla, anulada, meia, cashout e freebet REAIS desta casa, e a
// janela de 50 da GiroCerto (a conta da amostra tem 4 apostas).
import fs from "node:fs";
import { rodarInject, carregarContent, fixture, linha } from "../sandbox.mjs";

export const casa = "BETAKO";

const AB = "em aberto (aguardando resultado — NÃO liquidar; sem resultado)";
const ESPERADO = {
  "47AC4L34TH": { st: "Ganhou → W (retorno R$ 309,00)", odd: "2,06", stake: "150,00", evento: "30/12/2026 11:30:00" },
  "9V22NRAGMS": { st: "Ganhou → W (retorno R$ 256,50)", odd: "1,71", stake: "150,00", evento: "30/12/2026 14:00:00" },
  "ZYWQWM4D2S": { st: "Perdeu → L", odd: "1,94", stake: "150,00", evento: "30/12/2026 14:30:00" },
  // `pending`: a gravação pegou a aposta nos 5 s de confirmação; o detalhe dela, logo depois, já
  // dizia `accepted`. Os dois são "em aberto".
  "YX6LWWACGF": { st: AB, odd: "3,4", stake: "10,00", evento: "31/12/2026 08:00:00", potencial: "R$ 34,00" },
};

export async function rodar() {
  const fx = JSON.parse(fixture("betako.bets.json"));
  const pedidas = [];
  const { ultima } = await rodarInject({
    inject: "gc_inject.js",
    href: "https://betako.space/esportes?aba=apostas",
    semRequisicaoInicial: true,
    pedido: "__sharpenupGCReq",
    responder: (url, opts) => {
      if (!/\/api\/esportes\/bets(?:[?#]|$)/.test(url)) return null;
      pedidas.push(((opts && opts.method) || "GET").toUpperCase() + " " + url);
      return JSON.stringify(fx);
    },
  });
  const falhas = [];
  let testes = 0;
  const ok = (cond, msg) => { testes++; if (!cond) falhas.push(msg); };
  if (!ultima) return { falhas: ["o inject não emitiu nenhuma mensagem"], testes: 0 };
  ok(ultima.hook === true && ultima.fim === true && ultima.respostas === 1, "hook/fim/respostas do autodiagnóstico errados");
  // POST nesta URL FAZ APOSTA: um GET só, no domínio da casa.
  ok(JSON.stringify(pedidas) === '["GET https://betako.space/api/esportes/bets"]', `pedidos: ${JSON.stringify(pedidas)}`);
  const bs = ultima.bilhetes || [];
  ok(bs.length === 4, `esperava 4 bilhetes, vieram ${bs.length}`);
  ok((ultima.cru || []).length === 4, "o inject não mandou o cru de cada bilhete");

  // Registro: sem o host no manifest o inject nem entra na página, e sem o popup a casa não conecta.
  // O `audit_sharpenup` não reprova nenhum dos dois (provado por mutação, 02/01/2027).
  const ler = (arq) => fs.readFileSync(new URL("../../" + arq, import.meta.url), "utf8");
  const entrada = JSON.parse(ler("manifest.json")).content_scripts.find((c) => (c.js || []).includes("gc_inject.js"));
  ok(!!entrada && ["*://*.betako.space/*", "*://betako.space/*"].every((m) => entrada.matches.includes(m)),
     "o manifest não injeta o gc_inject em betako.space");
  ok(/"Betako":\s*\["betako\.space"\]/.test(ler("popup.js")), "popup.js: a Betako não está em CASA_HOSTS");
  ok(/casa === "Betako" \? "gc_inject\.js"/.test(ler("popup.js")), "popup.js: a Betako não escolhe o gc_inject");

  const fmt = carregarContent().pegar("formatTicketGC");
  for (const [cod, e] of Object.entries(ESPERADO)) {
    const b = bs.find((x) => x.id === cod);
    ok(!!b, `${cod}: bilhete ausente`);
    if (!b) continue;
    const t = fmt(b);
    ok(t.startsWith(`[Código: ${cod}]`), `${cod}: marcador errado`);
    ok(linha(t, "Status:") === e.st, `${cod}: status "${linha(t, "Status:")}"`);
    ok(linha(t, "Odd:") === e.odd, `${cod}: odd "${linha(t, "Odd:")}"`);
    ok(linha(t, "Stake:") === e.stake, `${cod}: stake "${linha(t, "Stake:")}"`);
    ok(linha(t, "Data (evento mais recente):") === e.evento, `${cod}: evento "${linha(t, "Data (evento mais recente):")}"`);
    ok((linha(t, "Retorno potencial:") || "") === (e.potencial || ""), `${cod}: potencial "${linha(t, "Retorno potencial:")}"`);
  }
  return { falhas, testes };
}
