// "Sugerir tipsters" automático no fim do processamento (s488).
// Roda o trecho RECORTADO do index.html (`_sugDecidir` até `_pintarSugAuto`) com fetch dublado.
// NÃO cobre: o SQL (tests/test_sugerir_auto_db.py), a qualidade do matcher e a aparência.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const ALVO = process.env.ALVO_INDEX || join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'app', 'static', 'index.html');
const HTML = readFileSync(ALVO, 'utf8').split('\r\n').join('\n');
const ini = HTML.indexOf('async function _sugDecidir('), fim = HTML.indexOf('function _pintarSugAuto(');
if (ini < 0 || fim < ini) throw new Error('trecho sumiu do index.html');
let falhas = 0;
const ok = (c, m) => { if (!c) { console.error('  ✗ ' + m); falhas++; } };

async function rodar({ pend, servidor, perfis = [], naTela = 7, gravarOk = true, n = null }) {
  const log = { gravar: null, recargas: 0, lotes: [] };
  const fetch = async (url, o) => {
    if (url.startsWith('/tipsters/auto/pendentes')) return { ok: !!pend, status: 500, json: async () => pend };
    if (url === '/tipsters/auto/gravar') {
      log.gravar = JSON.parse(o.body);
      return { ok: gravarOk, status: 500, json: async () => ({ gravadas: n ?? Object.keys(log.gravar.sugestoes).length }) };
    }
    throw new Error('rota inesperada ' + url);
  };
  const f = new Function('fetch', 'log', 'servidor', 'perfis', 'parceiroSelecionado', `
    let tipsterProfiles = perfis, bilhetes = [];
    const console = { error() {} };
    async function _sugPeloServidor(l) { log.lotes.push(l.length); return servidor(l); }
    async function carregarPerfisTipster() {} async function carregarCasasDedicadas() {}
    function _buildSugIndex() { return {}; }
    function _sugParaBilhete(b) { return b.local || null; }
    function setExpStatus() {} function salvarTipsterVal() {} function carregarTipsters() {} function atualizarIncompletos() {}
    function _recarregarGradeDeFora() { log.recargas++; }
    ${HTML.slice(ini, fim)}
    return _sugerirAutoDaConta;`)(fetch, log, servidor, perfis, { id: naTela });
  log.txt = await f({ id: 7 });
  return log;
}
const bs = (...x) => x.map((e, i) => ({ id: i + 1, ...e }));
const evid = (sug, extra = {}) => () => ({ fonte: 'evidencia', sugestoes: sug, novatos: [], ...extra });

{
  const l = await rodar({ pend: { ligado: true, bilhetes: bs({}, {}, {}) }, servidor: evid({ 1: 'Ana', 3: 'Bia' }) });
  ok(JSON.stringify(l.gravar) === '{"tentados":[1,2,3],"sugestoes":{"1":"Ana","3":"Bia"}}', 'grava as sugeridas e marca TODAS como tentadas');
  ok(l.txt === 'tipster: 2 sugeridos, 1 sem tipster', 'resumo: ' + l.txt);
  ok(l.recargas === 1, 'recarrega a lista da conta na tela');
}
{
  const l = await rodar({ pend: { ligado: true, bilhetes: bs({}) }, servidor: evid({ 1: 'Ana' }), naTela: 99 });
  ok(l.gravar && l.recargas === 0, 'com outra conta na tela, grava e não mexe na lista');
  ok(l.txt === 'tipster: 1 sugerido', 'singular: ' + l.txt);
}
{
  const l = await rodar({ pend: { ligado: false, bilhetes: [] }, servidor: evid({}) });
  ok(l.txt === '' && !l.gravar && !l.lotes.length, 'desligado não faz nada');
}
{
  const l = await rodar({ pend: { ligado: true, bilhetes: bs({ local: 'Ana' }) }, servidor: () => null, perfis: [{}] });
  ok(!l.gravar && /não rodou/.test(l.txt), 'matcher fora do ar: nada é marcado e a tela avisa');
}
{
  const l = await rodar({ pend: { ligado: true, bilhetes: bs({}) }, servidor: () => ({ fonte: 'declarativo' }) });
  ok(!l.gravar && l.txt === '', 'sem perfil cadastrado, não queima a tentativa');
}
{
  const l = await rodar({ pend: { ligado: true, bilhetes: bs({ local: 'Ana' }, {}) }, servidor: () => ({ fonte: 'declarativo' }), perfis: [{}] });
  ok(l.gravar && l.gravar.sugestoes[1] === 'Ana' && l.gravar.tentados.length === 2, 'dono sem histórico usa o perfil declarado');
}
{
  const l = await rodar({ pend: { ligado: true, bilhetes: bs({ local: 'Novo' }, { local: 'Velho' }) }, servidor: evid({}, { novatos: ['Novo'] }), perfis: [{}] });
  ok(JSON.stringify(l.gravar.sugestoes) === '{"1":"Novo"}', '2ª passada só fala de novato');
}
{
  const muitos = bs(...Array.from({ length: 450 }, () => ({})));
  const l = await rodar({ pend: { ligado: true, bilhetes: muitos }, servidor: evid({ 450: 'Ana' }) });
  ok(l.lotes.join() === '200,200,50' && l.gravar.sugestoes[450] === 'Ana', 'conta grande vai em lotes, até o fim');
}
{
  const l = await rodar({ pend: { ligado: true, bilhetes: bs({}) }, servidor: evid({ 1: 'Ana' }), gravarOk: false });
  ok(/não rodou/.test(l.txt), 'falha ao gravar aparece');
}
if (falhas) process.exit(1);
