// Atalhos de período com setas e período que acompanha a troca de tela (s488).
//
// Na virada para 2027 o "YTD" virou 1 dia e não sobrou atalho nenhum para 2026. Aqui o
// relógio é dublado e as funções são RECORTADAS do `filters.js`/`performance.js` de produção.
//
// NÃO cobre: o desenho da barra e dos popups na tela (medido no navegador) nem os KPIs que
// leem o recorte.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const JS = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'app', 'static', 'dash', 'assets', 'js');
const ler = (env, ...p) => readFileSync(process.env[env] || join(JS, ...p), 'utf8').split('\r\n').join('\n');
const FILTERS = ler('ALVO_FILTERS', 'filters.js');
const PERF = ler('ALVO_PERF', 'charts', 'performance.js');

let falhas = 0;
const eq = (a, b, msg) => { const x = JSON.stringify(a), y = JSON.stringify(b); if (x !== y) { console.error(`  ✗ ${msg}: ${x} ≠ ${y}`); falhas++; } };
const fn = (src, nome) => {
  const m = src.match(new RegExp('^function ' + nome + '\\(.*\\}$', 'm')) || src.match(new RegExp('^function ' + nome + '\\([\\s\\S]*?^\\}', 'm'));
  if (!m) throw new Error('não achei ' + nome);
  return m[0];
};
const cte = (nome) => { const m = FILTERS.match(new RegExp('^const ' + nome + '=.*$', 'm')); if (!m) throw new Error('não achei ' + nome); return m[0]; };

const FONTE = [
  ...['_MESES_NAV', '_PERIODO_PASSO', '_PERIODO_PROPRIO'].map(cte),
  ...['gfs', '_ymd', '_today', '_qdStart', '_periodoRange', '_periodoLabel', '_periodoNavHTML', '_inputsPeriodo',
      'navPeriodo', '_espalharPeriodo', 'rqb', 'setDateF', 'setQuick', 'setQuickType', 'clearDate', '_selRange',
      'msGet', 'filtrarPagina'].map(n => fn(FILTERS, n)),
  ...['_seedDrillFromPage', '_rangeDoPeriodo', '_sliceByPeriod', '_andarPeriodo'].map(n => fn(PERF, n)),
].join('\n');

function abrir(agora, linhas = []) {
  const Real = Date;
  class Falsa extends Real { constructor(...a) { if (a.length) super(...a); else super(agora); } static now() { return new Real(agora).getTime(); } }
  return new Function('Date', 'DADOS', `
    const FS = {}, MSS = {}; let _filterCache = {};
    const document = { getElementById: () => null };
    function _pintarPeriodo(){} function _renderPageDebounced(){ _filterCache = {}; } function _renderPageDebouncedDate(){ _filterCache = {}; }
    ${FONTE}
    return { gfs, navPeriodo, setDateF, setQuick, setQuickType, clearDate, _selRange, _periodoRange, _periodoLabel, _periodoNavHTML,
             filtrarPagina, _seedDrillFromPage, _rangeDoPeriodo, _sliceByPeriod, _andarPeriodo };
  `)(Falsa, linhas);
}
const r = (df, dt) => ({ df, dt });

{ // o caso que originou: 01/01/2027
  const A = abrir('2027-01-01T10:00:00');
  eq(A._periodoRange('ytd', 0), r('2027-01-01', '2027-01-01'), 'ano corrente termina hoje');
  eq(A._periodoRange('ytd', -1), r('2026-01-01', '2026-12-31'), 'ano anterior é 2026 inteiro');
  eq(A._periodoRange('mtd', -1), r('2026-12-01', '2026-12-31'), 'mês anterior cruza o ano');
  eq(A._periodoRange('wtd', 0), r('2026-12-28', '2027-01-01'), 'a semana corrente cruza o ano');
  eq(A._periodoRange('wtd', -1), r('2026-12-21', '2026-12-27'), 'semana anterior fechada, seg a dom');
  eq(A._periodoRange('hoje', -1), r('2026-12-31', '2026-12-31'), 'ontem');
  eq([A._periodoLabel('ytd', 0), A._periodoLabel('ytd', -1), A._periodoLabel('mtd', -1), A._periodoLabel('wtd', -1), A._periodoLabel('hoje', -1)],
     ['2027', '2026', 'Dez/2026', '21/12 → 27/12/2026', '31/12/2026'], 'rótulos');
  A.setQuickType('overview', 'ytd'); A.navPeriodo('overview', -1);
  eq([A.gfs('overview').df, A.gfs('overview').dt], ['2026-01-01', '2026-12-31'], 'Ano + seta = 2026');
  A.navPeriodo('overview', 1); A.navPeriodo('overview', 1);
  eq(A.gfs('overview').off, 0, 'a seta não entra no futuro');
}
{ // fim de mês e domingo
  const A = abrir('2027-03-31T23:30:00');
  eq(A._periodoRange('mtd', -1), r('2027-02-01', '2027-02-28'), 'dia 31 não pula fevereiro');
  eq(abrir('2027-01-03T12:00:00')._periodoRange('wtd', 0), r('2026-12-28', '2027-01-03'), 'domingo fecha a semana de segunda');
}
{ // 7d são 7 datas, na barra, no custo e no popup
  const linhas = ['2026-12-25', '2026-12-26', '2027-01-01'].map(data => ({ data }));
  const A = abrir('2027-01-01T10:00:00', linhas);
  A.setQuick('overview', 7);
  eq(A.filtrarPagina('overview').map(x => x.data), ['2026-12-26', '2027-01-01'], '7d: de 26/12 a 01/01');
  eq(A._selRange('overview'), { from: '2026-12-26', to: '2027-01-01' }, 'o custo lê a mesma janela');
  eq(A._rangeDoPeriodo(A._seedDrillFromPage('overview')).df, '2026-12-26', 'e o popup também');
}
{ // o período acompanha a tela
  const A = abrir('2027-01-01T10:00:00');
  ['overview', 'tipsters', 'apostas', 'custos_v2', 'abertas'].forEach(A.gfs);
  A.setQuickType('custos_v2', 'mtd');
  eq(A.gfs('overview').qt, '', 'mexer em Custos não muda as outras');
  A.setQuickType('overview', 'ytd'); A.navPeriodo('overview', -1);
  eq(A.gfs('tipsters'), A.gfs('overview'), 'Tipsters recebe 2026');
  eq(A.gfs('custos_v2').qt, 'mtd', 'Custos segue no mês');
  eq(A.gfs('abertas').df, '', 'Em Aberto nunca recebe corte');
  A.setDateF('tipsters', 'f', '2026-05-01');
  eq(A.gfs('apostas').df, '2026-05-01', 'data digitada também acompanha');
  A.clearDate('apostas');
  eq([A.gfs('overview').df, A.gfs('overview').qt], ['', ''], 'Tudo também');
}
{ // popup herda o atalho deslocado e anda a partir dele
  const linhas = ['2025-06-01', '2026-06-01', '2027-01-01'].map(data => ({ data }));
  const A = abrir('2027-01-01T10:00:00', linhas);
  A.setQuickType('tipsters', 'ytd'); A.navPeriodo('tipsters', -1);
  let st = A._seedDrillFromPage('tipsters');
  eq(A._sliceByPeriod(linhas, st).map(x => x.data), ['2026-06-01'], 'popup abre em 2026');
  st = A._andarPeriodo(st, -1);
  eq(A._sliceByPeriod(linhas, st).map(x => x.data), ['2025-06-01'], 'seta do popup vai a 2025');
  eq(A._andarPeriodo({ qt: 'ytd', off: 0 }, 1).off, 0, 'popup não entra no futuro');
  const h = A._periodoNavHTML({ qt: 'ytd', off: 0 }, d => `x(${d})`);
  eq([(h.match(/ disabled/g) || []).length, h.includes('x(-1)'), h.includes('Ano anterior')], [1, true, true], 'no corrente só a seta da frente trava');
  eq(A._periodoNavHTML({ qt: '', off: 0 }, String), '', 'sem atalho não há seta');
}
if (falhas) process.exit(1);
