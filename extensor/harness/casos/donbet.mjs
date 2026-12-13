// DonBet (donbet.com) — 8ª casa BetConstruct, ESPELHO da MyStake (s476).
//
// Veio pelo ENSINO (pacote #7, arrudex, 13/12/2026). O que foi MEDIDO, pelo pacote (logado):
//   • `POST donbet.com/api/game/p/messagetosport` responde 200 com a sessão, ao lado das rotas
//     irmãs da rede (`getWalletsWithBonusInfo`, `getFreeSpinPopupWithGameImages`);
//   • a tela "My Bets" é a da família: Status/ID/Date/Type "Express"/Stake/Odds/Win Amount,
//     "Cash Out", "Rebet" e o "+3%"/"+4%" do `RiskBonusPercent` (CASA_MYSTAKE §6).
// O que NÃO foi medido: o `gethistory` em si. O gravador do New Bookies só escuta a janela de
// topo e o pedido do histórico não entrou no pacote (BACKLOG, item da DonBet).
//
// POR ISSO A FIXTURE É EMPRESTADA: é a da MyStake (9 bilhetes reais, conferidos no card),
// servida no endereço da DonBet. Este caso trava a LIGAÇÃO (o inject roda em donbet.com e o
// formatador sai byte a byte igual ao da MyStake), NÃO os dados da casa.
// O que este caso NÃO cobre: que o `manifest.json` liste o host (quem confere é o
// `audit_sharpenup`); o sandbox roda o inject em qualquer href.
//
// Quando a 1ª captura real chegar: salvar o payload como `fixtures/donbet.gethistory.json`,
// conferir no card (o 315606856 é a dupla Express de R$ 90 @ 11,18) e trocar a fixture.
import { rodarInject, carregarContent, fixture } from "../sandbox.mjs";

export const casa = "DonBet";

const HOSTS = {
  donbet:  { href: "https://donbet.com/en/sportsbook/mybets", api: "https://donbet.com/api/game/p/messagetosport" },
  mystake: { href: "https://mystake.bet/br/sportsbook/mybets", api: "https://mystake.bet/api/game/p/messagetosport" },
};

async function capturar(corpo, h) {
  return rodarInject({
    inject: "tv_inject.js",
    href: h.href,
    urlInicial: h.api,
    pedido: "__sharpenupTVReq",
    responder: (url) => (url.includes("messagetosport") ? corpo : null),
  });
}

export async function rodar() {
  const corpo = fixture("mystake.gethistory.json");
  const falhas = [];
  let testes = 0;

  const fmt = carregarContent().pegar("formatTicketTV");
  const ms = await capturar(corpo, HOSTS.mystake);
  const m = new Map((((ms.ultima || {}).tickets) || []).map((t) => [String(t.id), t]));

  const h = HOSTS.donbet;
  const host = new URL(h.href).host;
  const { ultima } = await capturar(corpo, h);
  testes++;
  if (!ultima) { falhas.push(`o inject não emitiu nenhuma mensagem em ${host}`); return { falhas, testes }; }

  // ── 1. O inject roda a partir do host da DonBet ──────────────────────────────────────
  testes++;
  if (!ultima.hook) falhas.push(`o inject não sinalizou \`hook\` rodando em ${host}`);
  testes++;
  if (!ultima.fim) falhas.push(`${host}: o inject não sinalizou \`fim\` (o robô ficaria esperando o teto)`);
  const tickets = ultima.tickets || [];
  testes++;
  if (tickets.length !== 9) falhas.push(`${host}: esperava os 9 bilhetes da fixture, vieram ${tickets.length}`);

  // ── 2. O bloco da DonBet é IDÊNTICO ao da MyStake — é isso que "espelho" quer dizer ──
  const porId = new Map(tickets.map((t) => [String(t.id), t]));
  testes++;
  const diferentes = [...porId].filter(([id, t]) => !m.get(id) || fmt(m.get(id)) !== fmt(t)).map(([id]) => id);
  if (m.size !== porId.size || diferentes.length) {
    falhas.push(`espelho: ${diferentes.length} bloco(s) diferem entre ${host} e mystake.bet (${diferentes.slice(0, 3).join(", ")})`);
  }

  // ── 3. Um bloco conferido por inteiro: marcador, odd completa e a freebet ────────────
  testes++;
  const fb = porId.get("306558902");
  const txt = fb ? fmt(fb) : "";
  if (!txt.startsWith("[Código: 306558902]")) falhas.push(`${host} 306558902: marcador [Código:] ausente/errado`);
  if (!txt.includes("29,7667")) falhas.push(`${host} 306558902: odd sem a precisão completa (29,7667)`);
  if (!txt.includes("Freebet incluído: 45,00")) falhas.push(`${host} 306558902: a freebet (TicketType 3) não subiu`);

  return { falhas, testes };
}
