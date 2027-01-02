// O gravador do ensino de casa (`tools/recon_casa.js`): esboco(), exportar(), contagem().
//
// Roda o ARQUIVO REAL numa VM do Node, com `window.fetch` dublado devolvendo uma resposta de
// histórico (3 bilhetes: Won, Lost, Open) e uma de ruído (analytics). Confere o que a IA guia
// recebe (a forma, com os valores DISTINTOS de status) e o que vai no pacote (credencial e
// identidade apagadas).
//
// Depois, a resposta em TEXTO (pacote #17): mesmos dados falsos em RSC, HTML e formulário.
//
// Não cobre: nome e saldo em elemento sem marca de conta, nem CPF/telefone só com dígitos (passam
// de propósito, são id de bilhete em várias casas); XHR (o hook é o mesmo de sempre, coberto pela medição da s298 na 1xBet), corpo
// binário, nem o popup (`newbookies/popup.js`), que fala com `chrome.*`.
//
// Uso: node tests/js/ensino_esboco.mjs [caminho-alternativo-do-recon]  (o 2º é para mutação)
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const raiz = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const arq = process.argv[2] || path.join(raiz, "tools", "recon_casa.js");
const fonte = fs.readFileSync(arq, "utf8");

const HIST = {
  total: 3, page: 1,
  apostas: [
    { id: "A1", status: "Won", stake: 10, odd: 2.1, retorno: 21, cpf: "123.456.789-00" },
    { id: "A2", status: "Lost", stake: 5, odd: 1.8, retorno: 0, cpf: "123.456.789-00" },
    { id: "A3", status: "Open", stake: 7, odd: 3.4, retorno: null, cpf: "123.456.789-00",
      selecoes: [{ evento: "Time A x Time B" }, { evento: "Time C x Time D" }] },
  ],
};

function resposta(obj) {
  return new Response(JSON.stringify(obj), { headers: { "content-type": "application/json" } });
}

class XHR { open() {} send() {} setRequestHeader() {} addEventListener() {} }

const ctx = {
  console: { log() {}, table() {} },
  URL, Intl, btoa, setTimeout, Blob, Response,
  location: new URL("https://casa.exemplo/minhas-apostas"),
  navigator: { userAgent: "teste" },
  document: {},
  XMLHttpRequest: XHR,
  fetch: async (u) => (String(u).includes("googletagmanager") ? resposta({ x: 1 })
    : String(u).includes("/carteira") ? resposta([{ Balance: 0, UserProfileId: 55554444, authToken: "TOKEN-CORPO-888" }])
    : resposta(HIST)),
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(fonte, ctx);

const W = ctx.window;
await W.fetch("https://casa.exemplo/api/conta/apostas?aba=resolvidas&page=1",
              { headers: { Authorization: "Bearer SEGREDO-123" } });
// Pacote #8 (Jack, 13/12/2026): token em PARÂMETRO de URL sem prefixo `x-`, e id de usuário.
await W.fetch("https://casa.exemplo/api/carteira?authToken=TOKEN-URL-999");
await W.fetch("https://www.googletagmanager.com/gtm.js");
await W.fetch("https://casa.exemplo/api/versao");   // resposta comum: grava, mas não é de aposta
await new Promise((r) => setTimeout(r, 20));

let falhas = 0;
const ok = (cond, msg) => { if (!cond) { falhas++; console.error("FALHOU:", msg); } };

const R = W.SharpenUpRecon;
ok(typeof R.esboco === "function" && typeof R.exportar === "function"
   && typeof R.contagem === "function", "API do ensino ausente");

const c = R.contagem();
ok(c.capturas === 3, "contagem errada (o ruído entra? a resposta comum some?): " + c.capturas);
ok(c.aposta === 1, "a rota de apostas não foi marcada como suspeita");
ok(c.ativo === true, "contagem não diz que está ativo");

const esb = R.esboco();
ok(esb.length === 3 && esb[0].aposta === true && esb[1].aposta === false,
   "esboço sem o histórico em 1º");
ok(esb[0].caminho === "/api/conta/apostas", "caminho errado: " + esb[0].caminho);
ok(JSON.stringify(esb[0].params) === JSON.stringify(["aba", "page"]), "params devem ser só os NOMES");
const lista = esb[0].forma && esb[0].forma.apostas;
ok(lista && lista._n === 3, "a lista não diz quantos itens tem");
const st = (lista && lista._valores && lista._valores.status) || [];
ok(["Won", "Lost", "Open"].every((s) => st.includes(s)),
   "os valores distintos de status não chegaram à IA: " + JSON.stringify(st));
ok(lista && lista._item && lista._item.id === "A1", "o 1º item não foi esboçado");
const txtEsb = JSON.stringify(esb);
ok(!txtEsb.includes("123.456.789-00"), "CPF vazou no esboço");
ok(!txtEsb.includes("SEGREDO-123"), "token vazou no esboço");
ok(JSON.stringify(R.esboco(200)).length <= 200, "o teto do esboço não foi respeitado");

const pac = R.exportar();
const txtPac = JSON.stringify(pac);
ok(pac.capturas.length === 3 && pac.meta.host === "casa.exemplo", "pacote sem a captura certa");
ok(!txtPac.includes("TOKEN-URL-999"), "authToken da URL vazou no pacote (pacote #8, Jack)");
ok(!txtPac.includes("TOKEN-CORPO-888"), "authToken do corpo vazou no pacote");
ok(!txtPac.includes("55554444"), "UserProfileId vazou no pacote (pacote #8, Jack)");
ok(!txtPac.includes("SEGREDO-123"), "token vazou no pacote");
ok(!txtPac.includes("123.456.789-00"), "CPF vazou no pacote");
ok(txtPac.includes("\"Won\"") && txtPac.includes("\"Lost\""), "o pacote perdeu o histórico");

R.parar();
ok(R.contagem().ativo === false, "parar() não desligou");

// ── Pacote #17 (Betako, 02/01/2027): resposta em TEXTO era gravada crua. Dados FALSOS abaixo.
const falsos = ["fulano.teste@exemplo.com", "Fulano Falso", "987,65", "111.222.333-44",
  "(11) 91234-5678", "eyJhbGciOiJI.eyJzdWIiOiIx.assinatura", "TOKEN-TXT-777", "Beltrano Escapado",
  "Ciclano Html", "432,10", "SENHA-FORM-555", "sicrano@exemplo.com", "76,54"];
ctx.fetch = null;
const textos = {
  "/perfil/apostas": '9:["$","strong",null,{"data-user-name":true,"children":"Fulano Falso"}],'
    + '["$","span",null,{"data-user-email":true,"children":"fulano.teste@exemplo.com"}],'
    + '["$","span",null,{"data-user-balance":true,"children":"987,65"}],'
    + '["$","span",null,{"className":"small muted","id":"withdrawable","children":["R$ ","76,54"]}],'
    + '["$","p",null,{"children":"CPF 111.222.333-44 fone (11) 91234-5678"}],'
    + '{"authToken":"TOKEN-TXT-777","jwtSolto":"eyJhbGciOiJI.eyJzdWIiOiIx.assinatura"},'
    + '["$","li",null,{"className":"bet-row","children":"Time A x Time B"}],'
    + '{"status":"Won","stake":10,"codigo":"1097406414"}',
  "/historico-html": '<b class="x" data-user-name="1">Ciclano Html</b><i class="hd balance-hero__value">432,10</i>'
    + '<td class="odd">2,15</td><script>p("{\\"username\\":\\"Beltrano Escapado\\",\\"odd\\":\\"3,40\\"}")</script>',
  "/api/solto": JSON.stringify({ texto: "contato sicrano@exemplo.com", evento: "Time E x Time F" }),
};
// O gravador guardou o fetch da página ao ligar: um contexto novo, com a página que fala texto.
const ctx2 = { ...ctx, fetch: async (u) => new Response(textos[new URL(u).pathname]) };
ctx2.window = ctx2;
delete ctx2.SharpenUpRecon;
vm.createContext(ctx2);
vm.runInContext(fonte, ctx2);
await ctx2.window.fetch("https://casa.exemplo/perfil/apostas");
await ctx2.window.fetch("https://casa.exemplo/historico-html");
await ctx2.window.fetch("https://casa.exemplo/api/solto",
  { method: "POST", body: "login=fulano&senha=SENHA-FORM-555&pagina=2" });
await new Promise((r) => setTimeout(r, 20));
const pac2 = ctx2.window.SharpenUpRecon.exportar();
const bruto = pac2.capturas.map((x) => (typeof x.resposta === "string" ? x.resposta : JSON.stringify(x.resposta)) + x.corpo).join("\n");
ok(pac2.capturas.length === 3, "as três respostas em texto deviam entrar: " + pac2.capturas.length);
for (const f of falsos) ok(!bruto.includes(f), "vazou em resposta/corpo de texto: " + f);
for (const fica of ["Time A x Time B", '"status":"Won"', '"stake":10', "1097406414", "2,15", "3,40",
                    "Time E x Time F", "pagina=2", "data-user-balance"])
  ok(bruto.includes(fica), "a limpeza comeu o dado da aposta: " + fica);

// Não pode travar a aba do usuário: 4 MB de texto sem quebra, o pior caso dos crivos.
const t0 = Date.now();
ctx2.grande = "a1.".repeat(700000) + '{"data-user-x":1,'.repeat(40000) + '"className":"'.repeat(60000);
textos["/grande"] = ctx2.grande;
await ctx2.window.fetch("https://casa.exemplo/grande");
await new Promise((r) => setTimeout(r, 20));
const ms = Date.now() - t0;
ok(ms < 5000, "limpeza lenta demais em texto grande: " + ms + " ms");
console.log("texto grande:", ms, "ms");

if (falhas) { console.error(falhas + " falha(s)"); process.exit(1); }
console.log("OK ensino_esboco");
