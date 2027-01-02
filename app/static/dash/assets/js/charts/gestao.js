// ── gestao.js — Custos, Parceiros, Métricas, Custo Tipster ──────────────────────

// Parceiros / Fornecedores
function normForn(f){return(!f||f==='—')?'Eu':f;}

// Persistent cost store — ESCOPADO POR DONO (isolamento entre usuários).
// A chave inclui o dono: os custos de um usuário nunca aparecem para outro.
// window.__dono vem do feed /dashboard/data (app.js). Fallback '_' = namespace
// vazio → nunca cai no store de outro dono.
function costKey(){return 'dash_custos_v2::'+(window.__dono||'_');}
// O `CUSTO_SEED` MORREU AQUI (s369). Eram 11 pares de custo cravados no código,
// aplicados em memória só para `window.__dono==='Feca'` quando o navegador estava
// vazio. Ele existia como rede para um dono cujo custo vivia fora do servidor, e o
// preço foi alto: **ele mascarou por meses uma base sem custo nenhum**, porque a tela
// renderizava um número plausível e nada denunciava a ausência. Foi também o que fez
// duas sessões medirem totais diferentes para o mesmo dono.
// → [o caso](../../../../../docs/CASOS.md#dois-numeros-certos-e-um-colchete-que-apagou-o-custo-de-13-bilhetes--s364-s366-s369)
//
// Saiu quando o dono passou a ter os 14 pares dele em `custo_store`: medido, o fetch
// enche o `custoData` antes de qualquer fallback, então a remoção é no-op. Com o
// servidor fora do ar a tela agora mostra R$ 0, que é a verdade daquele instante.
//
// **Valor de exemplo cravado em código não volta.** Dado que ninguém digitou não pode
// ocupar o lugar de dado que ninguém tem — a ausência tem de aparecer como ausência.
let custoData={};
let _custoServerBacked=false; // true quando o servidor já tem custo por-conta deste dono
let _custoHadLegacy=false;    // true quando havia custo por-conta legado no localStorage no load
function _custoMirror(){try{localStorage.setItem(costKey(),JSON.stringify(custoData));}catch(e){}}
// `semear` = 1º envio deste navegador para um servidor que ainda não tinha custo deste
// dono; ali o servidor UNE em vez de substituir, porque o mesmo dono pode ter conjuntos
// diferentes em máquinas diferentes e a primeira a escrever não pode encolher a outra.
// `_custoBase` (s459): o que esta aba sabe que o servidor tem; o servidor aplica só a
// diferença, e duas abas param de apagar o custo uma da outra. Ver `_ctBase` (app.js).
let _custoBase=null;
function _custoPush(semear){try{const corpo={custo_conta:custoData,semear:!!semear};if(!semear&&_custoBase)corpo.base=_custoBase;const enviado=JSON.parse(JSON.stringify(custoData));fetch('/custos/conta',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(corpo)}).then(r=>{if(r&&r.ok)_custoBase=enviado;}).catch(()=>{});}catch(e){}}

// Carga do custo por-conta: fonte de verdade = Postgres (/custos/conta, por dono); o
// localStorage dash_custos_v2::<dono> virou cache/paint. Chamado no feed (app.js) com o
// dono conhecido. Prefixo síncrono carrega o cache (o render usa isso); o servidor corrige
// em seguida e re-pinta o card de custo da visão geral. Mesma fragilidade cross-device do
// CT/CG (ver [[custo_tipster_incidente_jonathan]]) — por isso a trava anti-semeadura-parcial.
async function loadCusto(){
  const k=costKey();
  // migração única do store legado (sem dono) → namespace do Feca, só na 1ª vez (cache).
  try{
    const legacy=localStorage.getItem('dash_custos_v2');
    if(legacy&&window.__dono==='Feca'&&!localStorage.getItem(k))localStorage.setItem(k,legacy);
  }catch(e){}
  let cache={};try{cache=JSON.parse(localStorage.getItem(k)||'null')||{};}catch(e){cache={};}
  _custoHadLegacy=!!Object.keys(cache).length;
  custoData=cache;
  try{
    const r=await fetch('/custos/conta');
    if(r.ok){
      const d=await r.json();
      if(d.existe){custoData=d.custo_conta||{};_custoBase=JSON.parse(JSON.stringify(custoData));_custoServerBacked=true;_custoMirror();}
      else{_custoServerBacked=false;} // servidor ainda sem custo por-conta deste dono
    }
  }catch(e){/* offline: fica no cache já carregado */}
}
function saveCusto(forn,casa,val){
  const k=forn+'||'+casa;
  // `parseNum`, nunca parser caseiro (regra do CLAUDE.md): o caseiro apagava todo ponto e
  // lia "179.90" como 17.990 (s459, achado na auditoria de 17/11).
  const n=parseNum(val);
  if(!isNaN(n)&&n>0)custoData[k]=n; else delete custoData[k];
  _custoMirror();
  // SOBE SEMPRE. A trava anti-semeadura-parcial que morava aqui não subia no caso
  // "servidor vazio + legado no navegador", e nesse caso o valor digitado ficava só na
  // máquina, sem erro e sem aviso — que é exatamente o que a regra do `CLAUDE.md`
  // proíbe. O risco que ela cobria (a máquina com menos chaves virar a verdade) passou
  // a ser resolvido no servidor, pela UNIÃO na semeadura, que nunca encolhe o conjunto.
  const semear=!_custoServerBacked;
  _custoServerBacked=true;
  _custoPush(semear);
  recalcCustos();
  renderCostPies();
  const{allForns,allCasas,contaCount}=_costState;
  if(allForns&&allForns.length)renderCustoCards(allForns,allCasas,contaCount);
}

// ── "Meu custo está só neste navegador" (s360) ───────────────────────────────
// Quem preencheu custo antes do multiusuário (s165) e nunca mais editou ficou com o
// dado só no localStorage, sem aviso nenhum, e um navegador limpo apaga em silêncio.
// Medido em 2026-09-15: 16 donos, 480 contas cadastradas, zero linha em `custo_store`.
// A trava que causava isso caiu na s368 — hoje todo save sobe —, então esta faixa cobre
// o ACERVO de quem ainda não abriu a tela, e não o que se digita de agora em diante.
//
// A leitura sai do CACHE e do `_custoHadLegacy` (medido no load), NUNCA do `custoData`:
// os dois divergem sempre que algo enche a memória sem passar pelo navegador — era o
// `CUSTO_SEED` até a s369, e hoje é o espelho do preço por fornecedor (`_c2precos`).
// Oferecer isso como "custo deste navegador" ofereceria o que ninguém digitou ali.
function custoContaPendente(){
  if(_custoServerBacked||!_custoHadLegacy)return null;
  let cache={};try{cache=JSON.parse(localStorage.getItem(costKey())||'null')||{};}catch(e){return null;}
  const pares=Object.keys(cache).filter(k=>Number(cache[k])>0);
  if(!pares.length)return null;
  return{pares:pares.length,total:pares.reduce((s,k)=>s+Number(cache[k]),0)};
}
// Sobe e ESPERA a resposta, ao contrário do `_custoPush`, que é dispara-e-esquece.
// Quem aperta um botão precisa saber se deu certo; a faixa mente se assumir sucesso.
async function custoContaSubir(){
  if(!custoContaPendente())return false;
  const r=await fetch('/custos/conta',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({custo_conta:custoData,semear:true})});
  if(!r.ok)throw new Error('HTTP '+r.status);
  _custoServerBacked=true;
  _custoMirror();
  return true;
}
let _costState={allForns:[],allCasas:[],contaCount:{}};
// ── Preço do fornecedor, com vigência (s348, Fatia 1) ────────────────────────
// Mora AQUI, e não na tela de Custos, porque o custo de conta deriva dele e o KPI
// da Visão Geral usa a mesma derivação. Régua duplicada diverge no primeiro caso
// de borda — já aconteceu duas vezes nesta frente.
//
// A régua é a mesma do servidor (`repository._preco_vigente_em`): o último degrau
// que já começou. `null` quando nenhum começou — e null é diferente de zero, que
// seria uma conta de graça.
let _precosForn=null;   // [{id,fornecedor,casa,valor,vigente_desde}] — null = não carregado
async function precosFornLoad(forcar){
  if(_precosForn&&!forcar)return _precosForn;
  if(window.MODO_PUBLICO){_precosForn=[];return _precosForn;}   // rota autenticada
  try{
    const r=await fetch('/custos/fornecedor');
    const d=r.ok?await r.json():{};
    _precosForn=d.precos||[];
  }catch(e){_precosForn=[];}   // offline: cai no preço sem data do custoData
  return _precosForn;
}
function _degrausPreco(forn,casa){
  return (_precosForn||[]).filter(p=>p.fornecedor===forn&&p.casa===casa)
    .sort((a,b)=>b.vigente_desde.localeCompare(a.vigente_desde));
}
function _precoVigenteEm(degraus,quando){
  const validos=degraus.filter(p=>p.vigente_desde<=quando);
  if(!validos.length)return null;
  return validos.reduce((a,b)=>a.vigente_desde>=b.vigente_desde?a:b);
}

// ── Custo EFETIVO de uma conta (s348, Fatia 2) ───────────────────────────────
// Três camadas, e a ORDEM é a regra:
//   1) o custo PRÓPRIO da conta — a exceção que o dono digitou nela ("você pode
//      comprar 10 contas a um valor x, e duas você acabou colocando outro preço");
//   2) o preço do fornecedor VIGENTE na data em que ela foi comprada — preço novo
//      não é retroativo, quem comprou antes mantém o que custou;
//   3) o preço do par de HOJE (`custoData`) — o herdado, que é o que existia antes
//      de o preço ter data. É esta camada que faz o total NÃO se mover na migração.
// Sem nenhuma das três: 0, e a conta aparece como "sem preço" em vez de sumir.
//
// A data que escolhe o DEGRAU é a da COMPRA (`adq`, ou o início da janela quando não há
// cadastro) — não a do pagamento. São perguntas diferentes: o degrau responde "que preço
// valia quando comprei", e `_dataPagamento` responde "em que mês esse dinheiro saiu".
// Está numa função só porque a tela de Custos precisa exibir o MESMO degrau que entrou
// no número; derivá-lo de novo lá faria rótulo e valor divergirem no 1º caso de borda
// (a lição da Fatia 1).
function _dataDoPreco(v){
  return (v&&(v.adq||v.ini))||'';
}
function _custoDaConta(forn,casa,conta){
  if(!_contaVida)_buildContaVida();
  const k=forn+'||'+casa;
  const v=(_contaVida[k]||{})[conta||'__default__'];
  // Custo PRÓPRIO digitado vence tudo, e ZERO também é custo (s381, decisão do Feca:
  // "zero é preço"). Conta que veio de brinde, com o fornecedor tendo tabela na casa,
  // é zerada no card e NÃO herda a tabela. `null` = nada digitado = herda.
  if(v&&v.custo!=null)return v.custo;
  const quando=_dataDoPreco(v);
  if(quando){
    const p=_precoVigenteEm(_degrausPreco(forn,casa),quando);
    if(p&&p.valor>0)return p.valor;
  }
  return (typeof custoData!=='undefined'&&custoData[k])||0;
}

// ── A conta TEM PREÇO? (s381, decisão do Feca) ─────────────────────────────
// Pergunta diferente de "quanto custou", e as duas não se fundem: `_custoDaConta` devolve
// 0 tanto para a conta que custou ZERO quanto para a que ninguém lançou. Regra do Feca:
// "zero é preço; sem custo lançado é sem preço". Nas contas, as duas ENTRAM no P/L e no
// ROI (a sem preço com custo zero, mesmo que infle), e a tela avisa quantas são SEM PREÇO
// e marca cada uma — o aviso é o que impede o ROI otimista de passar por medido.
// Mesmas três camadas do `_custoDaConta`, na mesma ordem.
function _temPrecoConta(forn,casa,conta){
  if(!_contaVida)_buildContaVida();
  const k=forn+'||'+casa;
  const v=(_contaVida[k]||{})[conta||'__default__'];
  if(v&&v.custo!=null)return true;
  const quando=_dataDoPreco(v);
  if(quando){
    const p=_precoVigenteEm(_degrausPreco(forn,casa),quando);
    if(p&&p.valor>0)return true;
  }
  return ((typeof custoData!=='undefined'&&custoData[k])||0)>0;
}

// ── Janela de vida da conta (s322) ────────────────────────────────────────────
// _contaVida["Fornecedor||Casa"]["Conta"] = {ini, fim, op}
//
// O custo de aquisição é um valor ÚNICO, pago na compra, e ele EXISTE enquanto a conta
// existe: todo período filtrado que cruzar [ini, fim] cobra o custo cheio dela. Até aqui a
// Visão Geral lançava o custo num único DIA — o da primeira aposta liquidada —, então
// filtrar qualquer outro dia dava R$ 0 com as contas todas em uso (vídeo do tester Jaao26:
// *"ele mostra que o meu custo de conta é zero, mas ele não necessariamente é zero porque
// eu ainda estou usando essas contas"*).
//
//   ini = a MENOR entre `adquirida_em` (cadastro) e a 1ª aposta. O cadastro sozinho não
//         basta: 130 contas do Feca só existem em bilhete. A 1ª aposta sozinha também não:
//         conta comprada e ainda sem aposta ficava invisível no KPI e presente na aba
//         Custos — os dois números discordavam por construção.
//   fim = a MAIOR entre a ÚLTIMA aposta e `arquivada_em`. Arquivar é ato explícito e
//         encerra a janela; sem carimbo, o fim é a última aposta (conta limitada ou caída
//         em desuso). Conta cadastrada, ATIVA e ainda sem aposta nenhuma vale até HOJE —
//         ela está comprada e esperando, e é assim que ela aparece.
//
// Consequência aceita (decisão do Feca): a régua NÃO é aditiva. Filtrar um dia mostra o
// custo cheio de todas as contas vivas naquele dia, e somar os dias do mês dá muito mais
// que o custo do mês. É o preço de "o custo está lá enquanto a conta está viva".
//
// As datas viajam em ISO (AAAA-MM-DD), então toda comparação aqui é de STRING de propósito
// — nada de `new Date`, que reintroduz o fuso que o `_ymd` existe para evitar.
let _contaVida=null;
let _contasVida=null;   // cadastro COM datas, arquivadas incluídas (contasLoad)
function _buildContaVida(){
  _contaVida={};
  const hoje=(typeof _ymd==='function')?_ymd(new Date()):'';
  const ontem=(typeof _ymd==='function')?_ymd(new Date(Date.now()-864e5)):'';
  const _slot=(forn,casa,conta)=>{
    const k=normForn(forn)+'||'+casa;
    if(!_contaVida[k])_contaVida[k]={};
    const c=conta||'__default__';
    if(!_contaVida[k][c])_contaVida[k][c]={ini:'',fim:'',op:'',id:null,custo:null,adq:'',pa:'',ren:[]};
    return _contaVida[k][c];
  };
  // 1) bilhetes — LIQUIDADOS e ABERTOS. Só `DADOS` deixaria de fora a conta que tem
  //    aposta viva e nenhuma encerrada: ela leria como morta (mesmo ponto cego da s239).
  const bilhetes=[].concat(
    (typeof DADOS!=='undefined'&&DADOS)?DADOS:[],
    (typeof DADOS_ABERTAS!=='undefined'&&DADOS_ABERTAS)?DADOS_ABERTAS:[]);
  bilhetes.forEach(r=>{
    if(!r.data)return;
    const v=_slot(r.fornecedor,r.casa,r.conta);
    if(!v.ini||r.data<v.ini)v.ini=r.data;
    if(!v.pa||r.data<v.pa)v.pa=r.data;   // 1ª aposta PURA (sem o cadastro) — data do pagamento
    if(!v.fim||r.data>v.fim)v.fim=r.data;
    if(!v.op&&r.operador)v.op=r.operador;
  });
  // 2) cadastro — antecipa o início e fecha (ou abre) o fim.
  (_contasVida||[]).forEach(p=>{
    if(!p.casa||!p.conta)return;
    const v=_slot(p.fornecedor,p.casa,p.conta);
    if(p.id)v.id=p.id;
    if(p.custo!=null)v.custo=p.custo;  // exceção da conta, ZERO incluído; null = herda (s381)
    if(p.ren&&p.ren.length)v.ren=p.ren; // renovações pagas (s381), cada uma com a sua data
    if(p.adquirida_em)v.adq=p.adquirida_em;
    if(p.adquirida_em&&(!v.ini||p.adquirida_em<v.ini))v.ini=p.adquirida_em;
    if(p.arquivada_em){if(!v.fim||p.arquivada_em>v.fim)v.fim=p.arquivada_em;}
    // Arquivada SEM carimbo (arquivada antes de a coluna existir): não se sabe quando ela
    // fechou, só que ela não está aberta HOJE — então a janela fecha ontem. Sem isto ela
    // ficava viva pelo `fim` da última aposta, e `bilhetes.data` é a data do EVENTO: quatro
    // contas arquivadas do Jonathan e do realtrial tinham aposta em dezembro e apareciam
    // entre as contas em operação de hoje (s358).
    else if(p.arquivado){if(!v.fim||v.fim>ontem)v.fim=ontem;}
    // Conta cadastrada e ATIVA está viva até HOJE, tenha apostado ou não (s358). Até aqui
    // o `hoje` só valia para quem nunca apostou, e o fim das demais era a última aposta —
    // uma heurística de "caiu em desuso" que fazia sentido quando este número era o custo
    // do P/L. Hoje ele responde "o que está EM OPERAÇÃO", que é o que o dono TEM: conta
    // que não aposta há três dias continua comprada. Medido: o germano via 1 conta de 6 com a
    // régua antiga em [hoje,hoje]. Quem declara o fim é o botão de arquivar; conta sem
    // cadastro (só bilhete) segue com o fim na última aposta, que é tudo o que se sabe dela.
    else if(!p.arquivado)v.fim=hoje;
    if(!v.op)v.op=window.__dono||'';
  });
}

// ── Data do PAGAMENTO da conta (s358) ────────────────────────────────────────
// "Não posso pagar uma conta duas vezes. Se paguei em agosto, ela pertence a agosto"
// (Feca). O custo de aquisição saiu do dinheiro no dia da compra, e é nesse dia que
// ele entra no P/L. Qual dia é esse, na ordem que o Feca decidiu:
//   1) `adquirida_em` DIGITADA, quando é anterior à 1ª aposta — é o dono declarando
//      a compra, e ele sabe mais que a base;
//   2) senão, a 1ª aposta (`pa`) — piso medido: a conta existia pelo menos ali. É o
//      caso das contas migradas, cujo `adquirida_em` foi deduzido pelo backfill do
//      `database.py` e portanto não declara nada que a 1ª aposta já não diga;
//   3) conta cadastrada que nunca apostou: sobra o `adquirida_em` (= cadastro).
// Sem nenhuma das três não há como datar o pagamento, e a conta não cobra em mês
// nenhum. Ela segue existindo para as contas em operação (`modo:'vivo'`), que é ESTOQUE.
function _dataPagamento(v){
  if(!v)return'';
  if(v.adq&&(!v.pa||v.adq<v.pa))return v.adq;
  return v.pa||v.adq||'';
}

// ── Renovações da conta (s381) ───────────────────────────────────────────────
// O fornecedor vende X dias de uso e, em vez de devolver, o dono paga de novo. É
// dinheiro que saiu noutro DIA, então cada renovação tem a sua data e cobra no mês
// dela — a mesma regra do pagamento da compra, e por isso a régua 'pago' continua
// somando (12 meses = o ano). Nas contas em operação (estoque) a conta vale a compra
// MAIS o que já se pagou para mantê-la (decisão do Feca). Sem prazo nem vencimento.
//
// O valor vem do servidor como número; o `parseNum` só entra por segurança, para
// nunca haver um segundo parser de dinheiro no Dashboard.
function _renovacoesDoCadastro(lista){
  const num=(typeof parseNum==='function')?parseNum:(x=>parseFloat(x)||0);
  return (Array.isArray(lista)?lista:[])
    .map(r=>({id:String((r&&r.id)||''),data:String((r&&r.data)||''),
              valor:(typeof(r&&r.valor)==='number')?r.valor:num(r&&r.valor)}))
    .filter(r=>r.data&&r.valor>0);
}
// Renovações PAGAS em [de, ate] (ISO; comparação de string, como toda data aqui).
function _renovacoesNaJanela(v,de,ate){
  let total=0,n=0;
  ((v&&v.ren)||[]).forEach(r=>{if(r.data>=de&&r.data<=ate){total+=r.valor;n++;}});
  return{total,n};
}

// Custo das contas no intervalo [de, ate] (ISO), já somado. `casasSel`/`opsSel` são
// Sets vazios = "todas". Puro sobre `custoData` + `_contaVida`.
//
// `modo` decide a PERGUNTA, e as duas convivem de propósito (s358):
//   'pago' (default) → "quanto saiu do bolso no recorte". É a régua do P/L: cobra a
//        conta UMA vez, no mês do pagamento, e por isso SOMA (12 meses = o ano).
//   'vivo'           → "quanto vale o que está rodando": cobra toda conta
//        viva no recorte, e NÃO soma (a mesma conta aparece em todo mês em que viveu).
//        Número de estoque, nunca de gasto — fora do P/L, senão cobra duas vezes.
//
// A régua 'vivo' foi a única até a s358, inclusive no P/L: o Jonathan via 10 contas
// cobrando em setembro tendo comprado uma ("ele só esse mês está puxando com o custo
// contando 12 e foi uma só", em áudio). Medido na base dele: R$ 39.800 somando os
// meses contra R$ 28.400 realmente pagos. Ver CLAUDE.md "Custo pertence ao dia em que
// o dinheiro saiu".
// `contasOk` (Set de "fornecedor||casa||conta") recorta a lista de contas; null = todas.
// Existe para o filtro de TIPSTER das contas em operação, que não é um eixo da conta e
// por isso não cabe nos `Set`s de casa/operador.
function _custoNaJanela(de,ate,casasSel,opsSel,soCasa,modo,contasOk){
  if(!_contaVida)_buildContaVida();
  const vivo=(modo==='vivo');
  let total=0,nContas=0;
  // Percorre CONTAS, não pares com preço (s348, Fatia 2): o custo agora pode ser da
  // conta, e uma conta com valor próprio num par sem preço de tabela existe. Com
  // ninguém tendo valor próprio nem histórico, `_custoDaConta` cai no preço do par e
  // o resultado é idêntico ao de antes — é o que mantém o total parado na migração.
  Object.entries(_contaVida).forEach(([k,contas])=>{
    const i=k.indexOf('||');
    const forn=k.slice(0,i),casa=k.slice(i+2);
    if(soCasa&&casa!==soCasa)return;
    if(casasSel&&casasSel.size&&!casasSel.has(casa))return;
    Object.entries(contas).forEach(([nome,v])=>{
      if(opsSel&&opsSel.size&&v.op&&!opsSel.has(v.op))return;
      if(contasOk&&!contasOk.has(forn+'||'+casa+'||'+nome))return;
      let c=0;
      if(vivo){
        if(!v.ini||!v.fim)return;
        if(v.fim<de||v.ini>ate)return;   // janelas disjuntas → conta não vivia no período
        // Estoque: a compra mais TUDO o que já se pagou para mantê-la até o fim do recorte.
        c=_custoDaConta(forn,casa,nome)+_renovacoesNaJanela(v,'0000-01-01',ate).total;
      }else{
        // A compra cobra no mês do pagamento; cada renovação, no mês DELA. As duas são
        // independentes: conta comprada em julho e renovada em setembro cobra nos dois.
        const pago=_dataPagamento(v);
        if(pago&&pago>=de&&pago<=ate)c=_custoDaConta(forn,casa,nome);
        c+=_renovacoesNaJanela(v,de,ate).total;
      }
      if(!(c>0))return;
      total+=c;nContas++;
    });
  });
  return{total,nContas};
}

// ── Contas que o TIPSTER filtrado USOU (s406) ────────────────────────────────
// O vínculo conta↔tipster não existe no cadastro, só no bilhete — liquidado OU aberto,
// pela mesma razão do `_buildContaVida`. Devolve o Set de "fornecedor||casa||conta" que
// o `_custoNaJanela` recebe em `contasOk`; `null` (sem tipster no filtro) = todas.
// Não olha o período: a conta é do tipster que a usou, tenha ele apostado no mês ou não.
// Um lugar só para as três réguas (P/L, drill de casa e contas em operação): duas
// derivações do mesmo recorte divergem no primeiro caso de borda.
function _contasDoTipster(pag){
  const tipsSel=(typeof msGet==='function')?msGet('ti_'+pag):null;
  if(!tipsSel||!tipsSel.size)return null;
  const ok=new Set();
  [].concat(
    (typeof DADOS!=='undefined'&&DADOS)?DADOS:[],
    (typeof DADOS_ABERTAS!=='undefined'&&DADOS_ABERTAS)?DADOS_ABERTAS:[]
  ).forEach(r=>{if(r.tipster&&tipsSel.has(r.tipster))
    ok.add(normForn(r.fornecedor)+'||'+r.casa+'||'+(r.conta||'__default__'));});
  return ok;
}

// Custo de contas PAGO no período selecionado da página `p` (default 'overview'). É o
// número que desce no P/L Líquido, então é `modo:'pago'`: cada conta cobra uma vez só.
//
// A janela vem do PERÍODO escolhido (`_selRange`), não do intervalo das linhas que
// sobraram (s322): recorte sem aposta nenhuma tinha custo 0 mesmo com o período na tela.
// E o escopo vem do FILTRO, não das linhas: Casa e Operador descrevem a CONTA e recortam;
// Esporte não recorta — a conta Bet365 custou R$ 900 quer você olhe tênis ou futebol
// (decisão do Feca, s322). **TIPSTER recorta pelas contas que ele USOU** (decisão do Feca,
// s406: "filtrei 1 tipster e o custo de contas e o P/L líquido não foram filtrados"). Era
// P/L bruto de UM tipster contra o custo da operação inteira: −R$ 6.854 de bruto virava
// −R$ 76.254 de líquido. Conta usada por vários tipsters entra CHEIA no recorte de cada
// um (96% das contas do Feca são compartilhadas): os recortes de tipsters diferentes
// NÃO somam, e ratear inventaria um número que ninguém pagou.
function calcCostFiltered(p){
  const pag=p||'overview';
  const range=(typeof _selRange==='function')?_selRange(pag):null;
  const casasSel=(typeof msGet==='function')?msGet('ca_'+pag):null;
  const opsSel=(typeof msGet==='function')?msGet('op_'+pag):null;
  const{total,nContas}=_custoNaJanela(
    range?range.from:'0000-01-01', range?range.to:'9999-12-31', casasSel, opsSel, '', 'pago',
    _contasDoTipster(pag));
  return{costConta:total,nContas};
}

// ── Custo de TIPSTER do período (s358, etapa 3) ──────────────────────────────
// Pedido do tester Germano: *"quando a gente filtrar só um tipster ficar os custos só
// dele"*. Até aqui o `renderKPI` somava `ctData` INTEIRO — com 20 tipsters lançados,
// filtrar o Badminton mostrava os R$ 3.798 de todos em vez dos R$ 2.000 dele.
//
// Duas coisas mudam junto, e a segunda é a que ninguém via:
//   · o TIPSTER recorta. Aqui ele recorta de verdade, ao contrário do custo de conta:
//     `ctData` é chaveado pelo NOME do tipster, que é a mesma chave do filtro. Casa,
//     esporte e operador continuam sem recortar — a assinatura não é de casa nenhuma.
//   · a janela vem do PERÍODO, não das linhas. O `_ymMin`/`_ymMax` antigo saía das
//     apostas que sobraram no recorte, então mês pago SEM aposta nenhuma valia R$ 0, e
//     um filtro de esporte encolhia a janela do custo de todo mundo.
//
// Mensal: o mês entra INTEIRO se qualquer dia dele estiver no recorte. Meia mensalidade
// não existe, e ratear inventaria um número que ninguém pagou.
//
// O valor vem do `parseNum` (app.js), nunca de um `replace(',','.')` caseiro: há valor
// gravado como `179.90`, que a régua do projeto lê como 179,90 (um separador só, com
// menos de 3 dígitos depois, é DECIMAL) e um parser que apaga o ponto lê como 17.990.
function calcCustoTipsterFiltrado(p){
  const pag=p||'overview';
  const range=(typeof _selRange==='function')?_selRange(pag):null;
  const deM=range?range.from.slice(0,7):'0000-00';
  const ateM=range?range.to.slice(0,7):'9999-99';
  const tipsSel=(typeof msGet==='function')?msGet('ti_'+pag):null;
  const num=(typeof parseNum==='function')?parseNum:(v=>parseFloat(v)||0);
  let total=0,nTips=0;
  Object.entries((typeof ctData!=='undefined'&&ctData)||{}).forEach(([nome,meses])=>{
    if(tipsSel&&tipsSel.size&&!tipsSel.has(nome))return;
    let t=0;
    Object.entries(meses||{}).forEach(([m,v])=>{if(m>=deM&&m<=ateM)t+=num(v);});
    if(t>0){total+=t;nTips++;}
  });
  return{total,nTips};
}

// ── Custos GERAIS do período (s358, etapa 4) ─────────────────────────────────
// VPN, ferramentas, taxas: `cgData` é `[{id, tipo, values:{"AAAA-MM": valor}}]`, uma
// linha livre por categoria. Até aqui esse dinheiro era lançado e **não descia no P/L
// Líquido** — o Jonathan tem R$ 987 em maio, R$ 1.468 em junho e R$ 1.321 em julho que
// nunca entraram na conta dele. Lançado e invisível é a família de "cobrado e
// ineditável" ao contrário, e as duas erram o resultado final.
//
// Mesma régua do custo de tipster, e de propósito: mensal, o mês entra INTEIRO se
// qualquer dia dele estiver no recorte, e o valor vem do `parseNum`. Filtro nenhum
// recorta — VPN não é de casa, de esporte nem de tipster; é da operação inteira.
function calcCustoGeralFiltrado(p){
  const pag=p||'overview';
  const range=(typeof _selRange==='function')?_selRange(pag):null;
  const deM=range?range.from.slice(0,7):'0000-00';
  const ateM=range?range.to.slice(0,7):'9999-99';
  const num=(typeof parseNum==='function')?parseNum:(v=>parseFloat(v)||0);
  let total=0,nLinhas=0;
  ((typeof cgData!=='undefined'&&cgData)||[]).forEach(linha=>{
    let t=0;
    Object.entries((linha&&linha.values)||{}).forEach(([m,v])=>{if(m>=deM&&m<=ateM)t+=num(v);});
    if(t>0){total+=t;nLinhas++;}
  });
  return{total,nLinhas};
}

// ── CÂMBIO do período (s398, passo 6 do PLANO_MOEDA_POR_CONTA) ───────────────
// Decisão do Feca com o Gabriel (06/10/2026): o câmbio só vira resultado na VENDA por real
// (declarada na corretora), e a taxa de transferência é custo. Os dois entram no P/L
// Líquido no DIA em que aconteceram, como o custo: a régua soma e o mês fechado não muda.
// O câmbio "no papel" é ESTOQUE (muda todo dia) e fica FORA do P/L do período: ele mora
// no card de Câmbio do Painel de Contas. Filtro nenhum recorta: o câmbio é da moeda do
// dono, não de casa, esporte nem tipster, igual ao custo geral.
// A conta inteira é do servidor (`app/bolso.py`); aqui só se soma o que caiu no recorte.
let cbData=null,_cbPromessa=null,_cbRepintou=false;
function cbLoad(){
  if(window.MODO_PUBLICO||cbData||_cbPromessa)return;
  _cbPromessa=fetch('/cambio/visao',{cache:'no-store'})
    .then(r=>r.ok?r.json():null)
    .then(j=>{cbData=j||{bolsos:{}};})
    .catch(()=>{cbData={bolsos:{}};})
    .finally(()=>{
      _cbPromessa=null;
      // Chega DEPOIS do 1º render, como o custo (`_ctRepintou`): sem repintar, o P/L
      // Líquido abriria sem o câmbio até alguém mexer num filtro. UMA vez: o flag é o que
      // impede o laço `renderKPI` → `cbLoad` → `renderKPI`.
      if(_cbRepintou)return;
      _cbRepintou=true;
      try{
        if(typeof renderKPI==='function'&&typeof filtrarPagina==='function'&&document.getElementById('kpiGrid'))
          renderKPI(filtrarPagina('overview'));
      }catch(e){}
    });
}
function calcCambioFiltrado(p){
  const range=(typeof _selRange==='function')?_selRange(p||'overview'):null;
  const de=range?range.from:'0000-00-00',ate=range?range.to:'9999-99-99';
  let realizado=0,taxas=0,nVendas=0,nTaxas=0;
  Object.values((cbData&&cbData.bolsos)||{}).forEach(b=>{
    (b.realizados||[]).forEach(x=>{if(x.data>=de&&x.data<=ate){realizado+=Number(x.brl)||0;nVendas++;}});
    (b.taxas||[]).forEach(x=>{if(x.data>=de&&x.data<=ate){taxas+=Number(x.brl)||0;nTaxas++;}});
  });
  return{realizado,taxas,total:realizado-taxas,nVendas,nTaxas,n:nVendas+nTaxas};
}

// ── CONTAS EM OPERAÇÃO (s358) ────────────────────────────────────────────────
// "O que está rodando AGORA e quanto já custou" — a pergunta do vídeo do Jaao26, e a
// única que a janela de vida sempre respondeu bem. **Não entra no P/L**: esse dinheiro
// foi descontado no mês em que saiu (`calcCostFiltered`), e somá-lo de novo cobraria a
// conta duas vezes.
//
// **Sempre HOJE, nunca o período da tela.** É estoque, e estoque é do instante em que se
// olha; segui-lo pelo filtro o faria variar como se fosse gasto, que é a confusão que a
// régua de caixa desfez. Navegar para um mês fechado não muda este número.
//
// Casa e Operador recortam porque descrevem a CONTA. **Tipster também recorta**, e aqui
// isso quer dizer "as contas que ELE usou" — o vínculo não existe no cadastro, existe no
// bilhete. Medido na base: 96% das contas do Feca são usadas por mais de um tipster, então
// a mesma conta aparece no recorte de vários; os rodapés de tipsters diferentes **não
// somam**. É por isso que o rótulo muda junto com o número (`Contas deste tipster`): sem
// a troca, o número cai sem explicação.
function calcContasEmOperacao(p){
  const pag=p||'overview';
  const hoje=(typeof _ymd==='function')?_ymd(new Date()):'9999-12-31';
  const casasSel=(typeof msGet==='function')?msGet('ca_'+pag):null;
  const opsSel=(typeof msGet==='function')?msGet('op_'+pag):null;
  return _custoNaJanela(hoje,hoje,casasSel,opsSel,'','vivo',_contasDoTipster(pag));
}

// Custo de UMA casa no intervalo — popup drill-down de Bookies. Mesma régua do KPI da
// Visão Geral: duas contas de custo na mesma tela não podem medir coisas diferentes.
// `pag` (s406) traz os filtros da página que descrevem a CONTA: Operador e Tipster (pelas
// contas que ele usou), os mesmos do `calcCostFiltered`. Sem `pag`, a casa inteira. Até a
// s406 o drill ignorava os dois, e a lista de Bookies logo atrás respeitava o Operador.
function calcCasaCost(nomeCasa,de,ate,pag){
  const opsSel=(pag&&typeof msGet==='function')?msGet('op_'+pag):null;
  return _custoNaJanela(de||'0000-01-01',ate||'9999-12-31',null,opsSel,nomeCasa,'pago',
    pag?_contasDoTipster(pag):null);
}

// ── Cadastro de contas (tabela `parceiros`) ───────────────────────────────────
// O custo de aquisição é conhecido na COMPRA da conta — antes da primeira aposta.
// Por isso o estado de custo nasce do CADASTRO, não dos bilhetes. Derivar só de
// bilhetes escondia toda conta ainda sem aposta LIQUIDADA, e no limite deixava a
// aba inteira em branco: `DADOS` só contém encerradas (app.js `aplicarFeed`), então
// quem tinha apenas apostas em aberto via "Aguardando carregamento dos dados…" para
// sempre (s239 — Diogo, 16 contas cadastradas e 12 bilhetes, todos em aberto).
let _contasCadastro=null;   // [{casa,conta,fornecedor}] — null = ainda não carregado
const _PARCEIRO_RE=/^(.+?)\s*\[(.+?)\]$/;   // "Conta [Fornecedor]" — espelha repository.py
function _splitParceiro(nome){
  const s=(nome||'').trim();const m=_PARCEIRO_RE.exec(s);
  return m?{conta:m[1].trim(),fornecedor:m[2].trim()}:{conta:s,fornecedor:''};
}
// Carga do cadastro (uma vez por sessão). /parceiros já vem escopado pelo dono.
//
// Pede `?arquivados=1` e separa em duas listas de propósito (s322):
//   · `_contasCadastro` — só as ATIVAS, que é o universo da TABELA de custos (conta
//     arquivada não entra lá; se tiver bilhete, segue contando pelo lado dos bilhetes);
//   · `_contasVida` — TODAS, com `adquirida_em`/`arquivada_em`. A janela de vida precisa
//     das arquivadas: o custo delas valeu enquanto elas viveram, e é justamente o carimbo
//     de arquivamento que faz esse custo parar nos períodos seguintes.
async function contasLoad(){
  if(_contasCadastro)return _contasCadastro;
  try{
    const r=await fetch('/parceiros?arquivados=1');
    const d=r.ok?await r.json():{};
    const todas=(d.parceiros||[])
      .map(p=>({id:p.id,casa:(p.casa||'').trim(),arquivado:!!p.arquivado,
                adquirida_em:p.adquirida_em||'',arquivada_em:p.arquivada_em||'',
                custo:(p.custo==null||p.custo===''?null:Number(p.custo)),   // null ≠ 0 (s381)
                ren:_renovacoesDoCadastro(p.renovacoes),
                ..._splitParceiro(p.nome)}))
      .filter(p=>p.casa&&p.conta);
    _contasVida=todas;
    _contasCadastro=todas.filter(p=>!p.arquivado).map(p=>({casa:p.casa,conta:p.conta,fornecedor:p.fornecedor}));
  }catch(e){_contasCadastro=[];_contasVida=[];}   // offline: só bilhetes, como antes
  // O cadastro chega DEPOIS do primeiro render (é um fetch): reconstrói o estado de
  // custo para quem o lê depois (a aba Custos de Contas e o `_custoDaConta`).
  try{
    if(typeof DADOS!=='undefined')buildCostState(DADOS);
  }catch(e){}
  return _contasCadastro;
}

function buildCostState(rows){
  // A janela de vida se refaz aqui: é o ponto por onde passam as duas chegadas tardias —
  // o feed (app.js) e o cadastro (contasLoad, que é fetch e chega depois do 1º render).
  _buildContaVida();
  const normRows=(rows||[]).map(r=>({...r,fornecedor:normForn(r.fornecedor)}));
  // União CADASTRO ∪ BILHETES: o cadastro traz a conta comprada que ainda não
  // apostou; os bilhetes trazem a conta antiga que nunca foi cadastrada (na base do
  // Feca são 130 — a união preserva as duas pontas). Medido na s239: nenhum dono
  // tem colisão de grafia de casa nem fornecedor divergente entre as duas fontes,
  // então a mesma conta nunca é contada duas vezes.
  const cadastro=(_contasCadastro||[]).map(p=>({casa:p.casa,conta:p.conta,fornecedor:normForn(p.fornecedor)}));
  const universo=normRows.concat(cadastro);
  const allForns=[...new Set(universo.map(r=>r.fornecedor))].sort();
  const allCasasRaw=[...new Set(universo.map(r=>r.casa).filter(Boolean))];
  const contaMap={};
  universo.forEach(r=>{const k=r.casa+'||'+r.fornecedor;if(!contaMap[k])contaMap[k]=new Set();contaMap[k].add(r.conta);});
  const contaCount={};
  allForns.forEach(f=>allCasasRaw.forEach(c=>{const s=contaMap[c+'||'+f];contaCount[f+'||'+c]=s?s.size:0;}));
  const casaTotal={};allCasasRaw.forEach(c=>{casaTotal[c]=allForns.reduce((a,f)=>a+(contaCount[f+'||'+c]||0),0);});
  const allCasas=allCasasRaw.slice().sort((a,b)=>(casaTotal[b]||0)-(casaTotal[a]||0));
  _costState={allForns,allCasas,contaCount};
  return _costState;
}

function recalcCustos(){
  const{allForns,allCasas,contaCount}=_costState;
  let grandTot=0;
  const fornTotals={};allForns.forEach(f=>fornTotals[f]=0);
  document.querySelectorAll('#costTbody tr[data-casa]').forEach(tr=>{
    const casa=tr.dataset.casa;
    let rowTot=0;
    allForns.forEach(f=>{
      const k=f+'||'+casa;
      const custo=custoData[k]||0;
      const nContas=contaCount[k]||0;
      const tot=custo*nContas;
      rowTot+=tot;
      fornTotals[f]+=tot;
      const totEl=tr.querySelector('[data-tot-forn="'+f+'"]');
      if(totEl)totEl.textContent=tot>0?'R$ '+fmt(tot,0):'—';
    });
    grandTot+=rowTot;
    const rowTotEl=tr.querySelector('.cost-row-total');
    if(rowTotEl)rowTotEl.textContent=rowTot>0?'R$ '+fmt(rowTot,0):'—';
  });
  allForns.forEach(f=>{
    const el=document.getElementById('cost-col-tot-'+CSS.escape(f));
    if(el)el.textContent=fornTotals[f]>0?'R$ '+fmt(fornTotals[f],0):'—';
  });
  const gt=document.getElementById('cost-grand-total');
  if(gt)gt.textContent=grandTot>0?'R$ '+fmt(grandTot,0):'—';
  _renderCustosKpi();
}

function _renderCustosKpi(){
  const el=document.getElementById('custosKpi');
  if(!el)return;
  const{allForns,allCasas,contaCount}=_costState;
  if(!allForns||!allForns.length){el.innerHTML='';return;}
  const fornTots={};
  allForns.forEach(f=>{fornTots[f]=allCasas.reduce((a,c)=>{const k=f+'||'+c;return a+(custoData[k]||0)*(contaCount[k]||0);},0);});
  const grandCost=Object.values(fornTots).reduce((a,v)=>a+v,0);
  const totalContas=allForns.reduce((a,f)=>a+allCasas.reduce((b,c)=>b+(contaCount[f+'||'+c]||0),0),0);
  const contasComPreco=allForns.reduce((a,f)=>a+allCasas.reduce((b,c)=>{const k=f+'||'+c;return b+((custoData[k]||0)>0?(contaCount[k]||0):0);},0),0);
  const avgCost=contasComPreco>0?grandCost/contasComPreco:0;
  const fornsAtivos=allForns.filter(f=>fornTots[f]>0).length;
  const mkK=(l,v,c,s)=>`<div class="kpi"><div class="kpi-label"><span class="kpi-pipe"></span> ${l}</div><div class="kpi-val ${c}">${v}</div><div class="kpi-sub">${s}</div></div>`;
  el.innerHTML=`<div class="kpi-grid" style="margin-bottom:1.25rem">
    ${mkK('Total de Custos',grandCost>0?'R$ '+fmt(grandCost,0):'—','neu',contasComPreco+' contas com custo')}
    ${mkK('Custo Médio/Conta',avgCost>0?'R$ '+fmt(avgCost,0):'—','neu','entre contas com custo')}
    ${mkK('Contas Ativas',totalContas||'—','neu',contasComPreco+' com preço definido')}
    ${mkK('Fornecedores',fornsAtivos||'—','neu',allForns.length+' no total')}
  </div>`;
}

function renderCostPies(){
  const{allForns,allCasas,contaCount}=_costState;
  if(!document.getElementById('chartCostForn'))return;
  const fornTots={};
  allForns.forEach(f=>{fornTots[f]=allCasas.reduce((a,c)=>{const k=f+'||'+c;return a+(custoData[k]||0)*(contaCount[k]||0);},0);});
  const fEnts=Object.entries(fornTots).filter(e=>e[1]>0).sort((a,b)=>b[1]-a[1]);
  const casaTots={};
  allCasas.forEach(c=>{casaTots[c]=allForns.reduce((a,f)=>{const k=f+'||'+c;return a+(custoData[k]||0)*(contaCount[k]||0);},0);});
  const cEnts=Object.entries(casaTots).filter(e=>e[1]>0).sort((a,b)=>b[1]-a[1]);
  const PIE_COLORS=['#2BC07E','#2E8BFF','#E0A21A','#7FB2FF','#95A1B0','#E5524B','#4FC79A','#D6A45A','#4DA3FF','#AEB7C2','#5E6775','#E0A21A','#1E7CF0','#AEB7C2','#4DA3FF'];
  if(!fEnts.length){destroyChart('chartCostForn');destroyChart('chartCostCasa');return;}
  const txtColor=isDark()?'#eeedf0':'#0f0f18';
  const pieOpts=(totalVal)=>({responsive:true,maintainAspectRatio:false,cutout:'62%',plugins:{
    legend:{display:true,position:'bottom',align:'center',labels:{
      color:txtColor,
      font:{size:11,family:"'Manrope',sans-serif"},
      boxWidth:10,boxHeight:10,padding:10,borderRadius:3,useBorderRadius:true,
      generateLabels(chart){const ds=chart.data.datasets[0];return chart.data.labels.map((lbl,i)=>{
        const v=ds.data[i];const pct=totalVal>0?fmtPct(v/totalVal*100,1,false):'0%';
        const shortLbl=lbl.length>14?lbl.slice(0,13)+'…':lbl;
        return{text:`${shortLbl}  ${pct}  ·  R$${fmt(v,0)}`,fillStyle:ds.backgroundColor[i],strokeStyle:'transparent',hidden:false,index:i};
      });}}},
    tooltip:{callbacks:{label:ctx=>{const pct=totalVal>0?fmtPct(ctx.raw/totalVal*100,1,false):'0%';return`${ctx.label}: R$ ${fmt(ctx.raw,0)} (${pct})`}}}}});
  const fTotal=fEnts.reduce((a,e)=>a+e[1],0);
  mkChart('chartCostForn',{type:'doughnut',data:{labels:fEnts.map(e=>e[0]),datasets:[{data:fEnts.map(e=>parseFloat(e[1].toFixed(2))),backgroundColor:PIE_COLORS.slice(0,fEnts.length),borderWidth:3,borderColor:isDark()?'#0A0D12':'#fff',hoverOffset:8}]},options:pieOpts(fTotal)});
  const cTotal=cEnts.reduce((a,e)=>a+e[1],0);
  mkChart('chartCostCasa',{type:'doughnut',data:{labels:cEnts.map(e=>e[0]),datasets:[{data:cEnts.map(e=>parseFloat(e[1].toFixed(2))),backgroundColor:PIE_COLORS.slice(0,cEnts.length),borderWidth:3,borderColor:isDark()?'#0A0D12':'#fff',hoverOffset:8}]},options:pieOpts(cTotal)});
}

function buildCostTable(allForns,allCasas,contaCount){
  _costState={allForns,allCasas,contaCount};
  // ── header ──
  const nCols=allForns.map(f=>`<th style="text-align:center;min-width:70px">${esc(f)}<br><span style="font-size:9px;color:var(--accent);font-weight:400;font-family:'JetBrains Mono',monospace">Contas</span></th>`).join('');
  const cCols=allForns.map(f=>`<th style="text-align:center;min-width:100px">${esc(f)}<br><span style="font-size:9px;color:var(--warn);font-weight:400;font-family:'JetBrains Mono',monospace">Custo/conta</span></th>`).join('');
  const tCols=allForns.map(f=>`<th style="text-align:center;min-width:90px">${esc(f)}<br><span style="font-size:9px;color:var(--pos);font-weight:400;font-family:'JetBrains Mono',monospace">Total</span></th>`).join('');
  const header=`<tr><th style="text-align:left;position:sticky;left:0;background:var(--field);z-index:2;min-width:140px">Casa</th>${nCols}${cCols}${tCols}<th style="text-align:center;border-left:1px solid var(--line);min-width:100px">Total Geral</th></tr>`;

  // ── total row (topo) ──
  const grandTot=allCasas.reduce((a,c)=>a+allForns.reduce((b,f)=>{const k=f+'||'+c;return b+(custoData[k]||0)*(contaCount[k]||0);},0),0);
  const totNcols=allForns.map(f=>{const n=allCasas.reduce((a,c)=>a+(contaCount[f+'||'+c]||0),0);return`<td style="text-align:center;font-weight:700;font-family:'JetBrains Mono',monospace;font-size:11px">${n||'—'}</td>`;}).join('');
  const totEmptyCols=allForns.map(()=>`<td></td>`).join('');
  const totFornCols=allForns.map(f=>{const tot=allCasas.reduce((a,c)=>{const k=f+'||'+c;return a+(custoData[k]||0)*(contaCount[k]||0);},0);return`<td id="cost-col-tot-${esc(f)}" style="text-align:center;font-weight:700;font-family:'JetBrains Mono',monospace;font-size:11px">${tot>0?'R$ '+fmt(tot,0):'—'}</td>`;}).join('');
  const totalRow=`<tr class="total-row" style="border-bottom:2px solid var(--line)"><td style="position:sticky;left:0;background:var(--field);z-index:1;font-weight:700">Total</td>${totNcols}${totEmptyCols}${totFornCols}<td id="cost-grand-total" style="text-align:center;font-weight:700;border-left:1px solid var(--line);font-family:'JetBrains Mono',monospace;font-size:11px;color:var(--warn)">${grandTot>0?'R$ '+fmt(grandTot,0):'—'}</td></tr>`;

  // ── body rows ──
  const bodyRows=allCasas.map(c=>{
    const nCells=allForns.map(f=>{const n=contaCount[f+'||'+c]||0;return`<td style="text-align:center;font-weight:600;color:${n>0?'var(--ink)':'var(--ink-mute)'};font-family:'JetBrains Mono',monospace;font-size:11px">${n||'—'}</td>`;}).join('');
    const inputCells=allForns.map(f=>{
      const k=f+'||'+c;const saved=custoData[k]?custoData[k].toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2}):'';const n=contaCount[k]||0;
      // safe_*: JS-string escaping (\ e ') + HTML-escaping (esc) — entram em onclick/onblur="…'…'…"
      const safe_f=esc(f.replace(/\\/g,'\\\\').replace(/'/g,"\\'"));const safe_c=esc(c.replace(/\\/g,'\\\\').replace(/'/g,"\\'"));
      return`<td style="text-align:center;padding:3px 5px">${n>0?`<input type="text" value="${esc(saved)}" placeholder="0,00" style="width:84px;text-align:right;padding:3px 7px;background:var(--elevated);border:1px solid var(--line);color:var(--ink);border-radius:4px;font-family:'JetBrains Mono',monospace;font-size:11px;outline:none" onfocus="this.style.borderColor='var(--pos)'" onblur="this.style.borderColor='var(--line)';saveCusto('${safe_f}','${safe_c}',this.value)" onkeydown="if(event.key==='Enter')this.blur()">`:'<span style="color:var(--ink-mute);font-size:11px">—</span>'}</td>`;
    }).join('');
    const totalCells=allForns.map(f=>{const k=f+'||'+c;const n=contaCount[k]||0;const custo=custoData[k]||0;const tot=custo*n;return`<td data-tot-forn="${esc(f)}" style="text-align:center;font-family:'JetBrains Mono',monospace;font-size:11px;color:var(--ink-soft)">${tot>0?'R$ '+fmt(tot,0):'—'}</td>`;}).join('');
    const rowTot=allForns.reduce((a,f)=>{const k=f+'||'+c;return a+(custoData[k]||0)*(contaCount[k]||0);},0);
    return`<tr data-casa="${esc(c)}"><td style="font-weight:600;color:var(--ink);position:sticky;left:0;background:var(--surface-2);z-index:1;padding:4px 8px">${casaCell(c)}</td>${nCells}${inputCells}${totalCells}<td class="cost-row-total" style="text-align:center;font-weight:700;border-left:1px solid var(--line);font-family:'JetBrains Mono',monospace;font-size:11px;color:var(--ink)">${rowTot>0?'R$ '+fmt(rowTot,0):'—'}</td></tr>`;
  }).join('');

  document.getElementById('costTableWrap').innerHTML=`
    <p style="font-size:11px;color:var(--ink-mute);margin-bottom:.75rem;font-family:var(--font-sans)">💡 Insira o custo de cada conta comprada por fornecedor/casa. O total é calculado pelo nº de contas ativas — as cadastradas no Painel de Contas mais as que já têm aposta. Valores salvos automaticamente.</p>
    <div class="tbl-wrap"><table class="tbl" id="tblCost"><thead>${header}</thead><tbody id="costTbody">${totalRow}${bodyRows}</tbody></table></div>`;
  setTimeout(()=>makeSortable('tblCost',[]),100);
  renderCostPies();
}

function renderParceiros(rows){
  const normRows=rows.map(r=>({...r,fornecedor:normForn(r.fornecedor)}));
  // ── Resumo por fornecedor ──
  const byForn={};
  normRows.forEach(r=>{const f=r.fornecedor;if(!byForn[f])byForn[f]={l:0,s:0,n:0,contas:new Set()};byForn[f].l+=r.lucro;if(r.resultado!=='V')byForn[f].s+=r.stake;byForn[f].n++;byForn[f].contas.add(r.conta);});
  const fornEnts=Object.entries(byForn).sort((a,b)=>b[1].l-a[1].l);
  const parcKpiEl=document.getElementById('parcKpiGrid');
  if(parcKpiEl)parcKpiEl.innerHTML=mkKpiGrid(normRows,{plLabel:'P/L dos Parceiros',contextLabel:'Fornecedores',contextVal:fornEnts.length,contextSub:fornEnts.map(e=>e[0]).join(' · ')});
  const fornNames=fornEnts.map(e=>e[0]);const fornVals=fornEnts.map(e=>parseFloat(e[1].l.toFixed(2)));
  mkChart('chartForn',{type:'bar',data:{labels:fornNames,datasets:[{data:fornVals,backgroundColor:fornVals.map(v=>v>=0?'rgba(0,214,143,.65)':'rgba(240,80,110,.65)'),borderRadius:4}]},options:{indexAxis:'y',responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false},tooltip:{callbacks:{label:ctx=>'R$ '+fmt(ctx.raw)}}},scales:{x:{ticks:{color:tc(),font:{size:10},callback:v=>'R$'+fmt(v,0)},grid:{color:gc()},border:{display:false}},y:{ticks:{color:tc(),font:{size:11}},grid:{display:false},border:{display:false}}}}});
  const{allForns,allCasas,contaCount}=buildCostState(rows);
  const casaTotal={};allCasas.forEach(c=>{casaTotal[c]=allForns.reduce((a,f)=>a+(contaCount[f+'||'+c]||0),0);});

  // Resumo com custo integrado
  const fornRows=fornEnts.map(([f,d])=>{
    const roi=d.s>0?(d.l/d.s*100):0;
    const custo=allCasas.reduce((a,c)=>{const k=f+'||'+c;return a+(custoData[k]||0)*(contaCount[k]||0);},0);
    const lc=d.l>=0?'color:var(--pos)':'color:var(--neg)';
    const rc=roi>=0?'color:var(--pos)':'color:var(--neg)';
    const cc=custo>0?'color:var(--warn)':'color:var(--ink-mute)';
    return`<tr><td style="font-weight:700;color:var(--ink)">${esc(f)}</td><td>${d.contas.size}</td><td>${d.n}</td><td>${fmtR(d.s)}</td><td style="${lc}">${fmtPL(d.l)}</td><td style="${rc}">${fmtPct(roi,2)}</td><td style="${cc}">${custo>0?'R$ '+fmt(custo,0):'—'}</td></tr>`;
  }).join('');
  const totFornPL=fornEnts.reduce((a,[,d])=>a+d.l,0);
  const totFornS=fornEnts.reduce((a,[,d])=>a+d.s,0);
  const totFornN=fornEnts.reduce((a,[,d])=>a+d.n,0);
  const totFornContas=fornEnts.reduce((a,[,d])=>a+d.contas.size,0);
  const totFornCusto=fornEnts.reduce((a,[f])=>a+allCasas.reduce((b,c)=>{const k=f+'||'+c;return b+(custoData[k]||0)*(contaCount[k]||0);},0),0);
  const totFornROI=totFornS>0?(totFornPL/totFornS*100):0;
  const totFornLC=totFornPL>=0?'color:var(--pos)':'color:var(--neg)';
  const totFornRC=totFornROI>=0?'color:var(--pos)':'color:var(--neg)';
  const fornTotalRow=`<tr class="total-row"><td style="font-weight:700">Total</td><td>${totFornContas}</td><td>${totFornN}</td><td>${fmtR(totFornS)}</td><td style="${totFornLC}">${fmtPL(totFornPL)}</td><td style="${totFornRC}">${fmtPct(totFornROI,2)}</td><td style="color:var(--warn)">${totFornCusto>0?'R$ '+fmt(totFornCusto,0):'—'}</td></tr>`;
  document.getElementById('fornTable').innerHTML=`<table class="tbl" id="tblForn"><thead><tr><th>Fornecedor<span class="sort-icon"></span></th><th>Contas<span class="sort-icon"></span></th><th>Apostas<span class="sort-icon"></span></th><th>Turnover<span class="sort-icon"></span></th><th>Lucro<span class="sort-icon"></span></th><th>ROI<span class="sort-icon"></span></th><th>Custo<span class="sort-icon"></span></th></tr></thead><tbody>${fornTotalRow}${fornRows}</tbody></table>`;
  setTimeout(()=>makeSortable('tblForn',[1,2,3,4,5,6]),100);
  const grandTotal=allCasas.reduce((a,c)=>a+(casaTotal[c]||0),0);
  const totRowCross=`<tr class="total-row" style="border-bottom:2px solid var(--line)"><td style="position:sticky;left:0;background:var(--field);z-index:1;font-weight:700">Total</td>${allForns.map(f=>{const n=allCasas.reduce((a,c)=>a+(contaCount[f+'||'+c]||0),0);return`<td style="text-align:center;font-weight:700">${n||'—'}</td>`;}).join('')}<td style="text-align:center;font-weight:700;border-left:1px solid var(--line)">${grandTotal}</td></tr>`;
  const crossHeader=`<tr><th style="text-align:left;position:sticky;left:0;background:var(--field);z-index:2">Casa</th>${allForns.map(f=>`<th style="text-align:center">${esc(f)}<span class="sort-icon"></span></th>`).join('')}<th style="text-align:center;border-left:1px solid var(--line)">Total<span class="sort-icon"></span></th></tr>`;
  const crossRows=allCasas.map(c=>{const cells=allForns.map(f=>{const n=contaCount[f+'||'+c]||0;return`<td style="text-align:center;color:${n>0?'var(--ink)':'var(--ink-mute)'}">${n||'—'}</td>`;}).join('');const tot=casaTotal[c];return`<tr><td style="font-weight:600;color:var(--ink);position:sticky;left:0;background:var(--surface-2);z-index:1;padding:4px 8px">${casaCell(c)}</td>${cells}<td style="text-align:center;font-weight:700;border-left:1px solid var(--line)">${tot||'—'}</td></tr>`;}).join('');
  document.getElementById('crossTable').innerHTML=`<div class="tbl-wrap"><table class="tbl" id="tblCross"><thead>${crossHeader}</thead><tbody>${totRowCross}${crossRows}</tbody></table></div>`;
  setTimeout(()=>{makeSortable('tblCross',[...Array(allForns.length+1).keys()].slice(1));},100);

  // ── Cards de custo por fornecedor (lê custoData salvo) ──
  renderCustoCards(allForns,allCasas,contaCount);


  // ── Contas Individuais ──
  const map={};
  normRows.forEach(r=>{const key=r.fornecedor+'||'+r.conta+'||'+r.casa;if(!map[key])map[key]={conta:r.conta,forn:r.fornecedor,casa:r.casa,n:0,s:0,l:0,datas:[]};map[key].n++;if(r.resultado!=='V')map[key].s+=r.stake;map[key].l+=r.lucro;map[key].datas.push(r.data);});
  // As duas colunas de data saem em dd/mm/aa, que ordenado como TEXTO ordena pelo dia do
  // mês. Quem manda no sort é o `data-sort` em ISO (o `sortTable` lê o dataset antes do
  // textContent); a Casa também leva o seu porque o chip de inicial injeta uma letra a
  // mais no textContent das casas sem favicon. (s300)
  const accRows=Object.values(map).sort((a,b)=>b.l-a.l).map(e=>{const roi=e.s>0?(e.l/e.s*100):0;const lc=e.l>=0?'color:var(--pos)':'color:var(--neg)';const rc=roi>=0?'color:var(--pos)':'color:var(--neg)';const sorted=e.datas.slice().sort();const iso1=sorted[0].slice(0,10),iso2=sorted[sorted.length-1].slice(0,10);const d1=iso1.split('-'),d2=iso2.split('-');const dias=Math.round((new Date(sorted[sorted.length-1])-new Date(sorted[0]))/864e5);return`<tr><td style="font-weight:700;color:var(--ink)">${esc(e.forn)}</td><td>${esc(e.conta)}</td><td data-sort="${esc(e.casa||'')}">${casaCell(e.casa)}</td><td>${e.n}</td><td>${fmtR(e.s)}</td><td style="${lc}">${fmtPL(e.l)}</td><td style="${rc}">${fmtPct(roi,1)}</td><td data-sort="${iso1}">${d1[2]}/${d1[1]}/${d1[0].slice(2)}</td><td data-sort="${iso2}">${d2[2]}/${d2[1]}/${d2[0].slice(2)}</td><td>${dias}d</td></tr>`;}).join('');
  document.getElementById('parcTable').innerHTML=`<table class="tbl" id="tblParc"><thead><tr><th>Fornecedor<span class="sort-icon"></span></th><th>Conta<span class="sort-icon"></span></th><th>Casa<span class="sort-icon"></span></th><th>Bets<span class="sort-icon"></span></th><th>Turnover<span class="sort-icon"></span></th><th>Profit<span class="sort-icon"></span></th><th>ROI<span class="sort-icon"></span></th><th>1ª Aposta<span class="sort-icon"></span></th><th>Última<span class="sort-icon"></span></th><th>Período<span class="sort-icon"></span></th></tr></thead><tbody>${accRows}</tbody></table>`;
  setTimeout(()=>makeSortable('tblParc',[3,4,5,6,9]),100);
}

// ── Custo cards na aba Fornecedores ──
function renderCustoCards(allForns,allCasas,contaCount){
  const el=document.getElementById('fornCustoCards');
  if(!el)return;
  const PIE_COLORS=['#2BC07E','#2E8BFF','#E0A21A','#7FB2FF','#95A1B0','#E5524B','#4FC79A','#D6A45A','#4DA3FF','#AEB7C2','#5E6775'];
  const fornTots={};
  allForns.forEach(f=>{fornTots[f]=allCasas.reduce((a,c)=>{const k=f+'||'+c;return a+(custoData[k]||0)*(contaCount[k]||0);},0);});
  const grandCost=Object.values(fornTots).reduce((a,v)=>a+v,0);

  if(!grandCost){
    el.innerHTML=`<div style="text-align:center;padding:2rem;font-size:12px;color:var(--ink-mute);font-family:var(--font-sans)">
      💡 Preencha os custos de contas na aba <strong style="color:var(--warn)">Custos de Contas</strong> para ver o resumo aqui.
    </div>`;
    return;
  }

  const totalContas=allForns.reduce((a,f)=>a+allCasas.reduce((b,c)=>b+(contaCount[f+'||'+c]||0),0),0);
  const contasComPreco=allForns.reduce((a,f)=>a+allCasas.reduce((b,c)=>{const k=f+'||'+c;return b+((custoData[k]||0)>0?(contaCount[k]||0):0);},0),0);
  const avgCostPago=contasComPreco>0?grandCost/contasComPreco:0;

  // Card total consolidado
  const totalCard=`<div style="background:var(--surface);border:1px solid var(--line);border-radius:var(--r-lg);padding:20px 22px;min-width:200px;flex-shrink:0;display:flex;flex-direction:column;justify-content:center">
    <div style="font-size:10px;font-weight:700;color:var(--ink-soft);text-transform:uppercase;letter-spacing:.08em;margin-bottom:.5rem;font-family:'JetBrains Mono',monospace">Total</div>
    <div style="font-size:26px;font-weight:700;color:var(--warn);font-family:'JetBrains Mono',monospace;letter-spacing:-.02em">R$ ${fmt(grandCost,0)}</div>
    <div style="font-size:11px;color:var(--ink-soft);font-family:'JetBrains Mono',monospace;margin-top:4px">${contasComPreco} contas · R$${fmt(avgCostPago,0)}/conta</div>
    <div style="font-size:10px;color:var(--ink-mute);font-family:'JetBrains Mono',monospace;margin-top:2px">${allForns.filter(f=>fornTots[f]>0).length} fornecedores</div>
  </div>`;

  // Apenas os cards por fornecedor
  const fornCards=allForns.filter(f=>fornTots[f]>0).sort((a,b)=>fornTots[b]-fornTots[a]).map((f,i)=>{
    const tot=fornTots[f];
    const pct=grandCost>0?(tot/grandCost*100).toFixed(1):0;
    const nContas=allCasas.reduce((a,c)=>a+(contaCount[f+'||'+c]||0),0);
    const nPago=allCasas.reduce((a,c)=>{const k=f+'||'+c;return a+((custoData[k]||0)>0?(contaCount[k]||0):0);},0);
    const avgF=nPago>0?tot/nPago:0;
    const color=PIE_COLORS[i%PIE_COLORS.length];
    const casasComCusto=allCasas.filter(c=>{const k=f+'||'+c;return (custoData[k]||0)>0&&(contaCount[k]||0)>0;});
    const casasF=casasComCusto.sort((a,b)=>{const ka=f+'||'+a,kb=f+'||'+b;return (custoData[kb]||0)*(contaCount[kb]||0)-(custoData[ka]||0)*(contaCount[ka]||0);}).slice(0,5);
    const casaRows=casasF.map(c=>{
      const k=f+'||'+c;const custo=custoData[k]||0;const n=contaCount[k]||0;const subtot=custo*n;
      return`<div style="display:flex;align-items:center;justify-content:space-between;padding:4px 0;border-bottom:1px solid var(--line-2)">
        <div style="display:flex;align-items:center;gap:6px;font-size:11px;color:var(--ink-soft)">${casaCell(c)}</div>
        <div style="text-align:right;font-size:11px;font-family:'JetBrains Mono',monospace">
          <span style="color:var(--ink-mute)">${n}×R$${fmt(custo,0)}</span>
          <span style="color:var(--ink);font-weight:600;margin-left:8px">R$${fmt(subtot,0)}</span>
        </div>
      </div>`;
    }).join('');
    const moreCount=casasComCusto.length-5;
    return`<div style="background:var(--surface);border:1px solid var(--line);border-top:2px solid ${color};border-radius:var(--r-lg);padding:20px 22px;flex:1;min-width:220px;max-width:340px">
      <div style="display:flex;align-items:center;gap:8px;margin-bottom:.5rem">
        <div style="width:8px;height:8px;border-radius:50%;background:${color};flex-shrink:0"></div>
        <div style="font-size:13px;font-weight:700;color:var(--ink)">${esc(f)}</div>
        <div style="margin-left:auto;font-size:10px;font-family:'JetBrains Mono',monospace;color:var(--ink-mute)">${pct}% do total</div>
      </div>
      <div style="font-size:24px;font-weight:700;color:var(--warn);font-family:'JetBrains Mono',monospace;letter-spacing:-.02em;margin-bottom:2px">R$ ${fmt(tot,0)}</div>
      <div style="font-size:10px;color:var(--ink-mute);font-family:'JetBrains Mono',monospace;margin-bottom:.75rem">${nContas} contas · média R$${fmt(avgF,0)}/conta</div>
      <div>${casaRows}</div>
      ${moreCount>0?`<div style="font-size:10px;color:var(--ink-mute);font-family:'JetBrains Mono',monospace;margin-top:5px;text-align:center">+ ${moreCount} casas</div>`:''}
    </div>`;
  }).join('');

  el.innerHTML=`<div style="display:flex;flex-wrap:wrap;gap:.75rem">${totalCard}${fornCards}</div>`;
}

// ── Aba Custos de Contas ──
function renderCustos(rows){
  // rows vem do filtrarPagina — sempre disponível após o fetch
  const fonte=rows&&rows.length?rows:DADOS;
  // Sempre usa DADOS completo para o estado (custos devem refletir todas as contas, não
  // filtradas) — somado ao cadastro dentro de buildCostState. NÃO desistir com DADOS
  // vazio: quem só tem aposta em aberto tem cadastro e precisa preencher o custo.
  buildCostState(DADOS.length?DADOS:fonte);
  const{allForns,allCasas,contaCount}=_costState;
  if(!allCasas.length){
    const wrap=document.getElementById('costTableWrap');
    if(wrap)wrap.innerHTML=`<div style="text-align:center;padding:2rem;color:var(--ink-mute);font-family:var(--font-sans);font-size:12px">Nenhuma conta cadastrada ainda. Cadastre suas contas no <strong style="color:var(--warn)">Painel de Contas</strong> para lançar os custos aqui.</div>`;
    const kpi=document.getElementById('custosKpi');
    if(kpi)kpi.innerHTML='';
    return;
  }
  buildCostTable(allForns,allCasas,contaCount);
  _renderCustosKpi();
}

// Metrics knowledge base — preenche a faixa de KPIs de resumo e o badge de valor
// ao vivo (#mv_*) de cada card. Todos os cálculos vêm das funções canônicas de app.js.
// Contador de render: só a resposta do Monte Carlo do render MAIS RECENTE pinta a tela.
let _metricsReq=0;
function renderMetrics(rows){
  // Fundamentais
  const pl=rows.reduce((a,r)=>a+(r.lucro||0),0);
  const roi=calcROI(rows),wr=calcWR(rows),avgOdd=calcAvgOdd(rows);
  const turn=calcTurnover(rows);
  const settled=rows.filter(r=>r.resultado!=='V').length;
  const avgStake=settled>0?turn/settled:0;
  // Risco & Drawdown
  const dr=calcDrawdownReal(rows),mddR=dr.mddReais,mddPct=dr.mddPct;
  const rf=calcRecoveryFactor(rows);

  // Preenche um badge: só o texto se cls===undefined (mantém a classe semântica do markup);
  // troca a classe quando o sinal/limiar é dinâmico (ROI, P/L, RF, Profit/DD, P-Value, Solidez).
  const setLive=(id,txt,cls)=>{const el=document.getElementById(id);if(!el)return;el.textContent=txt;if(cls!==undefined)el.className='metric-live'+(cls?' '+cls:'');};
  // Esqueleto: troca SÓ o conteúdo. Mexer na className apagaria a classe semântica que
  // vem do markup (mv_xmdd/mv_p95/mv_p99 nascem `d-proj`) — e aí o valor voltaria com a
  // cor errada, porque `setLive` sem o 3º argumento justamente PRESERVA essa classe.
  const setLiveHTML=(id,html)=>{const el=document.getElementById(id);if(!el)return;el.innerHTML=html;};
  const plTxt=(pl>=0?'+R$ ':'−R$ ')+fmt(pl,0);

  setLive('mv_roi',fmtPct(roi,2,true),roi>=0?'pos':'neg');
  setLive('mv_turnover','R$ '+fmt(turn,0));
  setLive('mv_wr',fmtPct(wr,1,false));
  setLive('mv_odd',fmtOdd(avgOdd));
  setLive('mv_stake','R$ '+fmt(avgStake,0));
  setLive('mv_pl',plTxt,pl>=0?'pos':'neg');

  setLive('mv_mdd_r','R$ '+fmt(mddR,0));
  setLive('mv_mdd_p',fmtPct(mddPct,2,false));
  setLive('mv_rf',rf===null?'—':fmtOdd(rf)+'×',rf===null?'neu':rf>=2?'d-pos':rf>=1?'d-info':'d-neg');

  // ── Bootstrap (Monte Carlo) — ASSÍNCRONO, no Web Worker ────────────────────
  // Média = drawdown típico, p95 = cauda de risco, p99 = cauda extrema; mais o
  // p-value e a Solidez, que dependem dos dois. São ~300 milhões de iterações com a
  // base cheia: rodando aqui na thread principal, a tela congelava por dezenas de
  // segundos (s217 — 40 s medidos na base do Feca, com o Chrome oferecendo "aguardar
  // ou fechar a aba"). Agora o cálculo sai para o worker e estes 6 valores chegam
  // depois, marcados com o selo "calculando…". `_metricsReq` descarta a resposta de
  // um render antigo: trocar de filtro no meio do cálculo não pinta número da janela
  // anterior. Os demais KPIs (P/L, ROI, WR, MDD real) já estão na tela desde agora.
  const spin=mcSpinner();
  ['mv_xmdd','mv_p95','mv_p99','mv_pdd','mv_pval','mv_solidez'].forEach(id=>setLiveHTML(id,spin));

  const kpiEl=document.getElementById('metricsKPI');
  const kpiFixos=[
    // "P/L Bruto", não Líquido (s358): aqui é Σ lucro das apostas, sem custo nenhum. O
    // card de mesmo nome na Visão Geral desconta contas, tipsters e gerais — mesmo nome
    // com números diferentes em telas vizinhas é defeito de leitura, ainda que os dois
    // números estejam certos. O número NÃO mudou; mudou o nome.
    {l:'P/L Bruto',v:plTxt,c:pl>=0?'pos':'neg'},
    {l:'ROI',v:fmtPct(roi,2,true),c:roi>=0?'pos':'neg'},
    {l:'Win Rate',v:fmtPct(wr,1,false),c:'neu'},
    {l:'MDD Real',v:'R$ '+fmt(mddR,0),c:mddPct<15?'pos':mddPct<30?'neu':'neg'},
  ].map(k=>`<div class="kpi"><div class="kpi-label">${k.l}</div><div class="kpi-val ${k.c}">${k.v}</div></div>`).join('');
  if(kpiEl)kpiEl.innerHTML=kpiFixos+
    `<div class="kpi"><div class="kpi-label">Drawdown Médio</div><div class="kpi-val neu" id="mk_xmdd">${spin}</div></div>`+
    `<div class="kpi"><div class="kpi-label">Nível de Solidez</div><div class="kpi-val neu" id="mk_sol">${spin}</div></div>`;

  const req=++_metricsReq;
  mcComputeAsync(rows,10000).then(({mc:_mc,pv:pval})=>{
    if(req!==_metricsReq||!document.getElementById('mv_xmdd'))return;   // render mais novo assumiu
    const xmdd=_mc.xmdd,ddP95=_mc.p95,ddP99=_mc.p99;
    const profDdRaw=xmdd>0?pl/xmdd:null;
    const sol=calcSolidez({pValue:pval,profitXmdd:profDdRaw!==null?profDdRaw:0,nApostas:rows.length,oddMedia:avgOdd});

    // sem 3º argumento: mantém a classe `d-proj` do markup (valor projetado, não real)
    setLive('mv_xmdd','R$ '+fmt(xmdd,0));
    setLive('mv_p95','R$ '+fmt(ddP95,0));
    setLive('mv_p99','R$ '+fmt(ddP99,0));
    setLive('mv_pdd',profDdRaw===null?'—':fmtOdd(profDdRaw)+'×',profDdRaw===null?'neu':profDdRaw>=2?'d-pos':profDdRaw>=1?'d-info':'d-neg');
    setLive('mv_pval',pval<0.001?'< 0,001':fmt(pval,3),pval<0.05?'d-pos':pval<0.15?'d-info':'neu');
    setLive('mv_solidez',sol.faixa,sol.score>=0.65?'d-pos':sol.score>=0.45?'d-info':sol.score>=0.25?'d-proj':'d-neg');

    const elX=document.getElementById('mk_xmdd');
    if(elX){elX.textContent='R$ '+fmt(xmdd,0);elX.className='kpi-val neu';}
    const elS=document.getElementById('mk_sol');
    if(elS){elS.textContent=sol.faixa;elS.className='kpi-val '+(sol.score>=0.65?'pos':sol.score>=0.45?'neu':'neg');}
  });
}

// ── Cadastro de tipsters (tabela `tipsters`) ──────────────────────────────────
// Mesma razão do cadastro de contas acima: a EXISTÊNCIA do tipster não vem da aposta
// liquidada. `/tipsters/cadastro` sem `?arquivados=1` traz só os ATIVOS — tipster que
// o dono parou de seguir sai da tabela, mas volta sozinho se tiver aposta ou custo
// lançado (as outras três fontes de `_ctTipsters`).
// Mora aqui, mas NÃO é só da aba de custos: o autocomplete do editor de apostas
// (`charts/apostas.js`) lê o mesmo cache — daí o nome neutro.
let _tipsCadastro=null;   // [nome] — null = ainda não carregado
async function tipstersCadastroLoad(){
  if(_tipsCadastro)return _tipsCadastro;
  if(window.MODO_PUBLICO){_tipsCadastro=[];return _tipsCadastro;}  // rota autenticada: daria 401
  try{
    const r=await fetch('/tipsters/cadastro?arquivados=0');
    const d=r.ok?await r.json():{};
    _tipsCadastro=(d.tipsters||[]).map(t=>(t.nome||'').trim()).filter(Boolean);
  }catch(e){_tipsCadastro=[];}   // offline: cai no comportamento antigo (só bilhetes)
  return _tipsCadastro;
}

// Quem aparece na tabela de custo — UNIÃO de quatro fontes, e as quatro são load-bearing:
//   1. CADASTRO — tipster assinado antes da primeira aposta (o custo já corre). Lendo só
//      `DADOS` ele só nascia na tela quando a primeira aposta LIQUIDAVA.
//   2. DADOS — as liquidadas, o comportamento antigo.
//   3. DADOS_ABERTAS — `aplicarFeed` (app.js) manda a aberta para cá, então o tipster com
//      apostas só em aberto sumia da aba inteira (feedback do João Henrique, 14/08/2026 —
//      mesma família da aba Custos de Contas na s239).
//   4. chaves de `ctData` com valor — INVARIANTE: custo lançado SEMPRE tem linha na tela.
//      O KPI da Visão Geral (`calcCustoTipsterFiltrado`) soma `ctData` sem olhar esta
//      lista; sem a união o valor continuava batendo lá com a linha para editá-lo fora
//      da tela — cobrado e ineditável.
// localeCompare pt-BR porque `.sort()` é ASCII e jogava nome acentuado para o fim.
function _ctTipsters(){
  const s=new Set();
  (_tipsCadastro||[]).forEach(n=>s.add(n));
  const _liq=(typeof DADOS!=='undefined'&&DADOS)?DADOS:[];
  const _ab=(typeof DADOS_ABERTAS!=='undefined'&&DADOS_ABERTAS)?DADOS_ABERTAS:[];
  _liq.concat(_ab).forEach(r=>{if(r.tipster)s.add(r.tipster);});
  Object.keys(ctData||{}).forEach(t=>{
    if(Object.values(ctData[t]||{}).some(v=>(parseFloat((v||'').toString().replace(',','.'))||0)>0))s.add(t);
  });
  return [...s].sort((a,b)=>a.localeCompare(b,'pt-BR'));
}

// ── Cobrança do tipster (s348, Fatia 3) ──────────────────────────────────────
// O TIPO decide se o valor do mês anterior se arrasta. A regra mora aqui, junto do
// `_ctTipsters`, porque a tela antiga e a nova leem a mesma coisa — duas cópias
// divergiriam no primeiro caso de borda, que é o defeito que esta frente já
// cometeu três vezes.
//
//   mensalidade  → arrasta: é o mesmo valor todo mês, e aceitar é um clique
//   staking      → NÃO arrasta: o valor muda todo mês ("o usuário apenas imputa")
//   temporada    → pago de uma vez; os meses seguintes ficam COBERTOS até `ate`
//   sem_cobranca → resolve o mês sem valor
//   '' (vazio)   → "a definir": ausência de resposta, que é diferente de sem_cobranca
function _ctCobranca(nome){
  const m=(typeof ctMeta!=='undefined'&&ctMeta&&ctMeta[nome])||null;
  return (m&&m.cobranca)||'';
}
function _ctParametro(nome){
  const m=(typeof ctMeta!=='undefined'&&ctMeta&&ctMeta[nome])||null;
  return (m&&m.parametro)||'';
}
function _ctTemporadaAte(nome){
  const m=(typeof ctMeta!=='undefined'&&ctMeta&&ctMeta[nome])||null;
  return (m&&m.ate)||'';
}
function _ctValor(nome,ym){
  const v=((typeof ctData!=='undefined'&&ctData[nome])||{})[ym];
  const n=parseFloat((v==null?'':v).toString().replace(/\./g,'').replace(',','.'));
  return isNaN(n)?0:n;
}

// ── A regra do ARRASTO, escrita UMA vez (s348, Fatia 4) ──────────────────────
// Vale para tipster e para custo geral. Dois `if` com a mesma regra divergem no dia
// em que um terceiro tipo aparecer, e ninguém descobre pelo erro: descobre pelo
// número preenchido sozinho.
//
// Arrasta só o que é o MESMO valor todo mês. O resto nasce vazio, e nascer vazio é
// a informação (o valor mudou, ou já foi pago, ou não existe).
const _ARRASTA={mensalidade:true,mensal:true};
function _arrasta(tipo){return !!_ARRASTA[tipo];}

// O que o mês HERDA do anterior, no custo de tipster.
function _ctSugestao(nome,ym,ymAnterior){
  return _arrasta(_ctCobranca(nome)) ? _ctValor(nome,ymAnterior) : 0;
}

// Situação da linha no mês: 'confirmado' | 'coberto' | 'sem_custo' | 'pendente'.
// `coberto` é da temporada: já foi paga antes e ainda vale, então a linha não pede
// nada — e não somar de novo é o ponto, senão a temporada viraria mensalidade.
function _ctSituacao(nome,ym){
  if(_ctValor(nome,ym)>0)return 'confirmado';
  const tipo=_ctCobranca(nome);
  if(tipo==='sem_cobranca')return 'sem_custo';
  if(tipo==='temporada'){
    const ate=_ctTemporadaAte(nome);
    if(!ate||ym<=ate){
      const meses=Object.keys((typeof ctData!=='undefined'&&ctData[nome])||{});
      if(meses.some(m=>m<ym&&_ctValor(nome,m)>0))return 'coberto';
    }
  }
  return 'pendente';
}

// Quantos pendentes do mês ACEITARIAM o valor do mês anterior num clique. Só os de
// mensalidade: oferecer "repetir" para staking seria repetir um número que mudou.
function _ctRepetiveis(nomes,ym,ymAnterior){
  return (nomes||[]).filter(n=>_ctSituacao(n,ym)==='pendente'&&_ctSugestao(n,ym,ymAnterior)>0);
}

// ── Custo geral: categoria e recorrência (s348, Fatia 4) ─────────────────────
// `cgData` é [{id, tipo, categoria, recorrencia, values:{"AAAA-MM":valor}}]. Linha
// antiga não tem `categoria` nem `recorrencia` — lê como "a definir", e a definir
// NÃO arrasta: ausência de resposta não pode se comportar como resposta.
//
// As três categorias de fábrica cobrem o que a operação sempre tem; as outras
// nascem de o dono digitar um nome. Uma categoria EXISTE porque alguma linha a usa,
// então não há lista para manter nem categoria órfã para limpar.
const CG_CATEGORIAS_BASE=['Infra','Ferramenta','Taxa'];

function _cgLinha(i){return (typeof cgData!=='undefined'&&cgData&&cgData[i])||null;}
function _cgCategoria(i){const r=_cgLinha(i);return ((r&&r.categoria)||'').trim();}
function _cgRecorrencia(i){const r=_cgLinha(i);return ((r&&r.recorrencia)||'').trim();}
function _cgValor(i,ym){
  const r=_cgLinha(i);
  const v=((r&&r.values)||{})[ym];
  const n=parseFloat((v==null?'':v).toString().replace(/\./g,'').replace(',','.'));
  return isNaN(n)?0:n;
}
function _cgSugestao(i,ym,ymAnterior){
  return _arrasta(_cgRecorrencia(i)) ? _cgValor(i,ymAnterior) : 0;
}
// 'confirmado' | 'pendente'. O custo geral não tem "coberto" nem "sem custo": a
// linha só existe porque alguém a criou para lançar alguma coisa.
function _cgSituacao(i,ym){
  return _cgValor(i,ym)>0 ? 'confirmado' : 'pendente';
}
// União das de fábrica com as que as linhas usam. Ordem: fábrica primeiro, na ordem
// em que foram escritas; depois as do dono, em ordem alfabética pt-BR.
function _cgCategorias(){
  const usadas=new Set();
  (typeof cgData!=='undefined'&&cgData?cgData:[]).forEach(r=>{
    const c=((r&&r.categoria)||'').trim();
    if(c)usadas.add(c);
  });
  const proprias=[...usadas].filter(c=>!CG_CATEGORIAS_BASE.includes(c))
    .sort((a,b)=>a.localeCompare(b,'pt-BR'));
  return CG_CATEGORIAS_BASE.concat(proprias);
}
function _cgEhDeFabrica(c){return CG_CATEGORIAS_BASE.includes((c||'').trim());}

// Build HTML
function renderCustoTipster(){
  // Carga (cache local + servidor, fonte de verdade) é feita por ctLoad() no
  // dispatcher da aba (app.js) ANTES de pintar, junto com tipstersCadastroLoad();
  // aqui só renderiza o estado atual. Os handlers de edição (saveCT/saveCG) chamam este
  // render após mutar em memória — por isso ele segue SÍNCRONO e lê o cache.
  const cont=document.getElementById('custoTipsterContent');
  if(!cont)return;
  const tipsters=_ctTipsters();
  const months=ctGetMonths();

  // ── CUSTOS GERAIS ──
  function buildCGRows(){
    return cgData.map((row,idx)=>{
      const totalRow=months.reduce((a,m)=>a+(parseFloat((row.values[m]||'').toString().replace(',','.'))||0),0);
      const vals=months.map(m=>{
        const v=row.values[m]||'';
        return`<td style="padding:3px 5px;text-align:center"><input type="text" value="${esc(v)}" placeholder="0,00" data-cgidx="${idx}" data-cgm="${esc(m)}" style="width:74px;text-align:right;padding:3px 7px;background:var(--elevated);border:1px solid var(--line);color:var(--ink);border-radius:4px;font-family:'JetBrains Mono',monospace;font-size:11px;outline:none" onfocus="this.style.borderColor='var(--pos)'" onblur="this.style.borderColor='var(--line)';saveCG(this)" onkeydown="if(event.key==='Enter')this.blur()"></td>`;
      }).join('');
      const tc2=totalRow>0?'color:var(--warn)':'color:var(--ink-mute)';
      return`<tr>
        <td style="padding:4px 8px"><input type="text" value="${esc(row.tipo||'')}" placeholder="Descrição do custo" data-cgidx="${idx}" data-cgtipo="1" style="width:160px;padding:3px 7px;background:var(--elevated);border:1px solid var(--line);color:var(--ink);border-radius:4px;font-family:var(--font-sans);font-size:12px;outline:none;font-weight:600" onfocus="this.style.borderColor='var(--pos)'" onblur="this.style.borderColor='var(--line)';saveCGTipo(this)" onkeydown="if(event.key==='Enter')this.blur()"></td>
        ${vals}
        <td style="text-align:center;font-weight:700;font-family:'JetBrains Mono',monospace;font-size:11px;border-left:1px solid var(--line);padding:0 8px;${tc2}">${totalRow>0?'R$ '+fmt(totalRow,0):'—'}</td>
        <td style="text-align:center;padding:0 6px"><button onclick="deleteCG(${idx})" style="background:none;border:none;cursor:pointer;color:var(--ink-mute);font-size:13px;line-height:1;padding:2px 4px;border-radius:3px" onmouseover="this.style.color='var(--neg)'" onmouseout="this.style.color='var(--ink-mute)'">✕</button></td>
      </tr>`;
    }).join('');
  }

  function buildCGTotal(){
    return months.map(m=>{
      const tot=cgData.reduce((a,r)=>a+(parseFloat((r.values[m]||'').toString().replace(',','.'))||0),0);
      return`<td style="text-align:center;font-weight:700;font-family:'JetBrains Mono',monospace;font-size:11px;color:var(--warn)">${tot>0?'R$ '+fmt(tot,0):'—'}</td>`;
    }).join('');
  }

  // ── CUSTO TIPSTERS ──
  function buildCTRows(){
    return tipsters.map(t=>{
      if(!ctData[t])ctData[t]={};
      const totalT=months.reduce((a,m)=>a+(parseFloat((ctData[t][m]||'').toString().replace(',','.'))||0),0);
      const vals=months.map(m=>{
        const v=ctData[t][m]||'';
        return`<td style="padding:3px 5px;text-align:center"><input type="text" value="${esc(v)}" placeholder="0,00" data-ct="${esc(t)}" data-ctm="${esc(m)}" style="width:74px;text-align:right;padding:3px 7px;background:var(--elevated);border:1px solid var(--line);color:var(--ink);border-radius:4px;font-family:'JetBrains Mono',monospace;font-size:11px;outline:none" onfocus="this.style.borderColor='var(--pos)'" onblur="this.style.borderColor='var(--line)';saveCT(this)" onkeydown="if(event.key==='Enter')this.blur()"></td>`;
      }).join('');
      const tc2=totalT>0?'color:var(--warn)':'color:var(--ink-mute)';
      return`<tr><td style="font-weight:700;color:var(--ink);padding:4px 8px">${esc(t)}</td>${vals}<td style="text-align:center;font-weight:700;font-family:'JetBrains Mono',monospace;font-size:11px;border-left:1px solid var(--line);padding:0 8px;${tc2}">${totalT>0?'R$ '+fmt(totalT,0):'—'}</td></tr>`;
    }).join('');
  }

  function buildCTTotal(){
    return months.map(m=>{
      const tot=tipsters.reduce((a,t)=>a+(parseFloat(((ctData[t]||{})[m]||'').toString().replace(',','.'))||0),0);
      return`<td style="text-align:center;font-weight:700;font-family:'JetBrains Mono',monospace;font-size:11px;color:var(--warn)">${tot>0?'R$ '+fmt(tot,0):'—'}</td>`;
    }).join('');
  }

  const monthHdrs=months.map(m=>`<th style="text-align:center;min-width:90px">${ctFmtMonth(m)}</th>`).join('');

  const _ctTotal=Object.values(ctData).reduce((a,m)=>a+Object.values(m).reduce((b,v)=>b+(parseFloat((v||'').toString().replace(',','.'))||0),0),0);
  const _cgTotal=cgData.reduce((a,r)=>a+Object.values(r.values||{}).reduce((b,v)=>b+(parseFloat((v||'').toString().replace(',','.'))||0),0),0);
  const _ctGrand=_ctTotal+_cgTotal;
  const _tipsCom=Object.keys(ctData).filter(t=>Object.values(ctData[t]||{}).some(v=>(parseFloat((v||'').toString().replace(',','.'))||0)>0)).length;
  const _mkKt=(l,v,c,s)=>`<div class="kpi"><div class="kpi-label"><span class="kpi-pipe"></span> ${l}</div><div class="kpi-val ${c}">${v}</div><div class="kpi-sub">${s}</div></div>`;
  const _ctKpiHTML=`<div class="kpi-grid" style="margin-bottom:1.25rem">
    ${_mkKt('Total Geral',_ctGrand>0?'R$ '+fmt(_ctGrand,0):'—','neu','tipsters + gerais')}
    ${_mkKt('Custo Tipsters',_ctTotal>0?'R$ '+fmt(_ctTotal,0):'—','neu',_tipsCom+' tipster(s) com custo')}
    ${_mkKt('Custos Gerais',_cgTotal>0?'R$ '+fmt(_cgTotal,0):'—','neu',cgData.length+' categori'+(cgData.length===1?'a':'as'))}
    ${_mkKt('Tipsters com Custo',_tipsCom||'—','neu',tipsters.length+' tipsters no total')}
  </div>`;

  cont.innerHTML=_ctKpiHTML+`
    <div style="margin-bottom:1rem">
      ${mkCard('cg_table','Custos Gerais',`
        <p style="font-size:11px;color:var(--ink-mute);margin-bottom:.75rem">💡 Adicione qualquer custo fixo ou variável: VPN, ferramentas, taxas, etc. Preencha mensalmente. Valores salvos no navegador.</p>
        <div class="tbl-wrap"><table class="tbl" id="tblCG">
          <thead><tr><th style="text-align:left;min-width:180px">Tipo / Descrição</th>${monthHdrs}<th style="text-align:center;border-left:1px solid var(--line)">Total</th><th></th></tr></thead>
          <tbody id="cgTbody">
            <tr class="total-row"><td style="font-weight:700">Total</td>${buildCGTotal()}<td style="border-left:1px solid var(--line)"></td><td></td></tr>
            ${buildCGRows()}
          </tbody>
        </table></div>
        <button onclick="addCG()" style="margin-top:.75rem;padding:5px 14px;background:transparent;border:1px solid var(--line);color:var(--ink-soft);border-radius:5px;cursor:pointer;font-size:11px;font-family:var(--font-sans);display:flex;align-items:center;gap:5px" onmouseover="this.style.borderColor='var(--pos)';this.style.color='var(--pos)'" onmouseout="this.style.borderColor='var(--line)';this.style.color='var(--ink-soft)'">+ Adicionar linha</button>
      `)}
    </div>
    <div>
      ${mkCard('ct_table','Custo por Tipster',`
        <p style="font-size:11px;color:var(--ink-mute);margin-bottom:.75rem">💡 Preencha mensalmente o custo de assinatura/serviço de cada tipster ativo. Valores salvos permanentemente no navegador.</p>
        <div class="tbl-wrap"><table class="tbl" id="tblCT">
          <thead><tr><th style="text-align:left;min-width:130px">Tipster</th>${monthHdrs}<th style="text-align:center;border-left:1px solid var(--line)">Total</th></tr></thead>
          <tbody>
            <tr class="total-row"><td style="font-weight:700">Total</td>${buildCTTotal()}<td style="border-left:1px solid var(--line)"></td></tr>
            ${buildCTRows()}
          </tbody>
        </table></div>
      `)}
    </div>`;
}

// ── Aba "Tipster / Método" (Gestão) — v2: lista de tipsters em BOXES (accordion). Cada box
// abre em 2 colunas — ESQUERDA você preenche (casas/mercados/obs/escada), DIREITA o
// "Sharpen sugere" analisa as apostas do tipster na base e dá casas/mercados/stake típica
// em chips que você tica. O drill (extrato) é só-leitura. Endpoints já no ar:
// /tipsters/cadastro · /tipsters/{id}/info · /tipsters/unidades.
let _tmCadastro=null;   // nome -> {id, casas, mercados, obs, completo, ...}
let _tmOpen=null;       // tipster com o box expandido (accordion: 1 aberto por vez)
let _tmAgg=null;        // nome -> agregado das apostas da base (casas/mercados/stakes)
let _tmQ='';            // termo da busca

const _tmIV='background:var(--surface-2);border:1px solid var(--line);border-radius:8px;padding:8px 10px;color:var(--ink);font-size:13px;font-family:var(--font-sans);outline:none;width:100%;box-sizing:border-box';
const _tmLB='font-family:var(--font-mono);font-size:9px;letter-spacing:.14em;text-transform:uppercase;color:var(--ink-soft);margin-bottom:5px;display:block';
const _tmBT='background:var(--accent);color:#fff;border:0;border-radius:8px;padding:8px 14px;font-size:12px;font-weight:600;font-family:var(--font-sans);cursor:pointer;flex-shrink:0';
const _tmBTG='background:none;border:1px solid var(--accent);color:var(--accent);border-radius:8px;padding:8px 14px;font-size:12px;font-weight:600;font-family:var(--font-sans);cursor:pointer;flex-shrink:0';
const _tmBX='background:none;border:1px solid var(--line);color:var(--neg);border-radius:6px;padding:4px 9px;cursor:pointer;font-size:11px;flex-shrink:0';

function _tmVal(id){const e=document.getElementById(id);return e?e.value:'';}
function _tmIsoBR(iso){const m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(iso||'');return m?m[3]+'/'+m[2]+'/'+m[1]:(iso||'');}
// Valor unitário → .money 2 casas (UI_REFERENCE §5.1: stake/valor unitário). width:auto
// para NÃO herdar o width:100%/space-between do .money de tabela (senão estica no inline).
function _tmMoney(v){return`<span class="money" style="width:auto"><span class="money-sign">R$</span><span class="money-val">${fmt(Number(v)||0,2)}</span></span>`;}
// nome dentro de onclick="…('…')" — escapa \ e '
function _tmJs(s){return String(s).replace(/\\/g,'\\\\').replace(/'/g,"\\'");}

let _tmSelCasas=[],_tmSelMkts=[],_tmSelEsp=[];   // seleção do editor aberto
let _tmAllCasas=[],_tmAllMkts=[],_tmAllEsp=[];   // universo da base (p/ os menus)
let _tmMktOwners={},_tmEspOwners={};             // key -> nº de tipsters DISTINTOS que usam
let _tmTaxo=null;                                // taxonomia canônica dos MASTERs (/taxonomia)
// Esportes e categorias VÁLIDOS, do MASTER_ESPORTES §7 e do MASTER_APOSTAS §3. Cacheado
// por sessão. Offline/erro → objeto vazio: o menu cai no comportamento antigo (só a base),
// nunca quebra. Ver o docstring da rota /taxonomia para por que a tela usa a UNIÃO.
async function _tmTaxoLoad(){
  if(_tmTaxo)return _tmTaxo;
  try{
    const r=await fetch('/taxonomia');
    const d=r.ok?await r.json():{};
    _tmTaxo={esportes:d.esportes||[],categorias:d.categorias||[]};
  }catch(e){_tmTaxo={esportes:[],categorias:[]};}
  return _tmTaxo;
}
// Agrega as apostas da base por tipster (1 passada): contagem por casa, mercado (r.aposta),
// esporte e valor de stake (exclui Void) — fonte do "Sharpen sugere". Na mesma passada monta
// o universo de casas/mercados/esportes (os menus do editor) e a contagem de tipsters
// DISTINTOS por mercado/esporte (exclusividade: 1 tipster = sinal forte; vários = cuidado).
//
// Três uniões, pelo mesmo motivo da aba Custos de Contas (s239) e do seletor de filtros
// (app.js buildHTML): a EXISTÊNCIA de uma opção não vem da aposta liquidada.
//   1. DADOS ∪ DADOS_ABERTAS — aposta em aberto é aposta. Lendo só DADOS, o tipster que
//      ainda não teve nenhuma resolvida ficava invisível para o "Sharpen sugere".
//   2. universo de casas ∪ CADASTRO (`_contasCadastro`) — conta comprada existe antes da 1ª
//      aposta. Sem isso, dono novo abria o editor com o menu "+ adicionar casa" VAZIO e o
//      painel da direita mandando "preencha à mão" sem nada para escolher (s241 — Diogo, 20
//      contas em 16 casas e nenhum bilhete: o menu vinha com ZERO opções).
//   3. esportes/mercados ∪ TAXONOMIA canônica (`_tmTaxo`, dos MASTERs) — o tipster que ele
//      segue pode apostar num esporte que ele ainda não apostou. A base sozinha só oferece
//      o passado. A união nos dois sentidos importa: o canônico traz o que falta, a base
//      preserva a grafia herdada de import (`Fórmula 1`, `Esoccer`) que o canônico não tem
//      e que os bilhetes dele usam — e é ela que o matcher compara.
// Medido na s241, em todos os donos: nenhuma grafia de casa diverge entre cadastro e
// bilhete (`Bet365` × `BET365`), então a união nunca duplica linha no menu.
// O `pl` do agregado continua somando só o que vem no feed (aberta não tem lucro) e não é
// exibido nesta página — a união não cria lucro fantasma.
function _tmBuildAgg(){
  const agg={},casaSet=new Set(),mktSet=new Set(),espSet=new Set(),mo={},eo={};
  (_contasCadastro||[]).forEach(p=>{if(p.casa)casaSet.add(p.casa);});
  ((_tmTaxo||{}).esportes||[]).forEach(e=>espSet.add(e));
  ((_tmTaxo||{}).categorias||[]).forEach(m=>mktSet.add(m));
  const _liq=(typeof DADOS!=='undefined'&&DADOS)?DADOS:[];
  const _ab=(typeof DADOS_ABERTAS!=='undefined'&&DADOS_ABERTAS)?DADOS_ABERTAS:[];
  _liq.concat(_ab).forEach(r=>{
    if(r.casa)casaSet.add(r.casa);
    if(r.aposta)mktSet.add(r.aposta);
    if(r.esporte)espSet.add(r.esporte);
    if(!r.tipster)return;
    if(r.aposta)(mo[r.aposta]||(mo[r.aposta]=new Set())).add(r.tipster);
    if(r.esporte)(eo[r.esporte]||(eo[r.esporte]=new Set())).add(r.tipster);
    const a=agg[r.tipster]||(agg[r.tipster]={n:0,pl:0,casas:{},mkts:{},esp:{},stakes:{}});
    a.n++;a.pl+=(r.lucro||0);
    if(r.casa)a.casas[r.casa]=(a.casas[r.casa]||0)+1;
    if(r.aposta)a.mkts[r.aposta]=(a.mkts[r.aposta]||0)+1;
    if(r.esporte)a.esp[r.esporte]=(a.esp[r.esporte]||0)+1;
    if(r.resultado!=='V'&&stakeCheio(r)>0)a.stakes[stakeCheio(r)]=(a.stakes[stakeCheio(r)]||0)+1;
  });
  _tmAllCasas=[...casaSet].sort((a,b)=>a.localeCompare(b,'pt-BR'));
  _tmAllMkts=[...mktSet].sort((a,b)=>a.localeCompare(b,'pt-BR'));
  _tmAllEsp=[...espSet].sort((a,b)=>a.localeCompare(b,'pt-BR'));
  _tmMktOwners={};Object.keys(mo).forEach(m=>{_tmMktOwners[m]=mo[m].size;});
  _tmEspOwners={};Object.keys(eo).forEach(e=>{_tmEspOwners[e]=eo[e].size;});
  return agg;
}
// lista "a, b, c" -> array único e limpo (e volta com join(', '))
function _tmSplit(s){return [...new Set(String(s||'').split(',').map(x=>x.trim()).filter(Boolean))];}
// Tag de exclusividade: quantos tipsters DISTINTOS usam essa chave (mercado/esporte).
function _tmOwnerTag(map,key){
  const o=(map||{})[key]||0;
  if(o===1)return`<span style="font-family:var(--font-mono);font-size:9px;color:var(--pos);background:rgba(var(--pos-rgb),.12);border-radius:999px;padding:1px 6px;margin-left:2px">exclusivo</span>`;
  if(o>1)return`<span style="font-family:var(--font-mono);font-size:9px;color:var(--warn);background:rgba(var(--warn-rgb),.12);border-radius:999px;padding:1px 6px;margin-left:2px">${o} tipsters</span>`;
  return'';
}
function _tmMktTag(m){return _tmOwnerTag(_tmMktOwners,m);}
function _tmEspTag(e){return _tmOwnerTag(_tmEspOwners,e);}
function _tmTop(obj,lim){return Object.entries(obj||{}).map(([k,c])=>({k,c})).sort((a,b)=>b.c-a.c).slice(0,lim||99);}
// Stake típica HONESTA: top-3 valores de stake com share. `dominante` = o mais comum
// cobre ≥50% (aí vale mostrar um número só); senão é "stake variada" (mostra a lista).
function _tmStakeTipica(stakes){
  const ent=Object.entries(stakes||{});
  if(!ent.length)return null;
  const tot=ent.reduce((a,[,c])=>a+c,0);
  ent.sort((a,b)=>b[1]-a[1]);
  const top=ent.slice(0,3).map(([v,c])=>({valor:Number(v),share:c/tot}));
  return {top:top,dominante:top[0].share>=0.5,n:tot};
}

// Universo da tela: cadastro de tipsters + contas + taxonomia + agregado da base. Virou
// função própria na s293 porque passou a ter DOIS chamadores — a Atribuição por casa saiu
// daqui e foi para a tela Bookies, e lá pode ser a PRIMEIRA tela aberta. Sem esta carga o
// multi-select de tipster da atribuição nasceria vazio, em silêncio.
async function _tmCadastroCarregar(){
  let lista=[];
  try{const r=await fetch('/tipsters/cadastro?arquivados=1');const d=await r.json();lista=d.tipsters||[];}catch(e){lista=[];}
  _tmCadastro={};lista.forEach(t=>{_tmCadastro[t.nome]=t;});
  // Cadastro de contas (menu de casas) e taxonomia (menus de esporte/mercado) alimentam o
  // universo — ver _tmBuildAgg. Garante que os dois chegaram antes de montar os menus; as
  // duas cargas são idempotentes (cacheiam por sessão) e vão juntas, em paralelo.
  try{await Promise.all([typeof contasLoad==='function'?contasLoad():null,_tmTaxoLoad()]);}catch(e){}
  _tmAgg=_tmBuildAgg();
  return lista;
}

// Entrada da "Atribuição por casa" na tela Bookies (s293). O guard do pane vem ANTES da
// carga: na vitrine pública o bloco é podado do DOM e não se gasta fetch nenhum.
async function renderCasasAtribuicao(){
  if(!document.getElementById('paneCasas'))return;
  await _tmCadastroCarregar();
  return renderCasasFeudo();
}
window.renderCasasAtribuicao=renderCasasAtribuicao;

async function renderTipsterMetodo(){
  const cont=document.getElementById('tipsterMetodoContent');
  if(!cont)return;
  const lista=await _tmCadastroCarregar();
  const nomes=_tmNomes();
  // "Sem info" conta os dois casos que precisam da mesma ação: o cadastrado que nunca foi
  // preenchido e o que sequer tem linha no cadastro (só existe em bilhete).
  const _semLinha=nomes.filter(n=>!(_tmCadastro||{})[n]).length;
  const nInc=lista.filter(t=>!t.completo&&!t.arquivado).length+_semLinha;
  // O contador conta o que está NA TELA. Ler `lista` aqui e a união abaixo faria o
  // cabeçalho discordar da lista logo embaixo dele.
  const nAtivos=nomes.length;
  const _sSvg=`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4-4"/></svg>`;

  const intro=`<div class="intro">Cada tipster tem um box abaixo. Clique para abrir e preencher <b>casas, mercados e a escada de unidade</b> — ou deixe o <b>Sharpen sugerir</b> a partir das apostas dele na base. Prepara o terreno para o Sharpen atribuir o tipster sozinho na extração <span class="em">em construção</span>.</div>`;
  const toolbar=`<div class="toolbar"><div class="search">${_sSvg}<input id="tmBusca" value="${esc(_tmQ)}" oninput="tmBusca(this.value)" placeholder="Buscar tipster…"></div>${nInc?`<span class="pill-warn">${nInc} sem info</span>`:''}</div>`;

  let corpo;
  if(!nomes.length){
    corpo=`<div style="color:var(--ink-mute);font-size:12px;padding:20px">Nenhum tipster cadastrado ainda. Eles aparecem aqui automaticamente quando você atribui um nome na extração.</div>`;
  }else{
    // `dobra` (filters.js): busca sem acento. `Araújo` tem de aparecer para quem digita `araujo`.
    const filtro=dobra(_tmQ).trim();
    const vis=nomes.filter(n=>!filtro||dobra(n).includes(filtro));
    corpo=_tmListaHTML(vis,!!filtro);
  }
  // Contagem no `.meta` do cabeçalho, e não numa pill acima do painel: a tabbar saiu junto
  // com a aba "Casas" (s293) e o topo da página passou a ser só o título. Mesmo lugar em
  // que o painel de Atribuição já mostra o dele (_casaMetaTxt).
  const meta=`<span class="meta"><b>${nAtivos}</b> tipsters${nInc?` · <span class="w">${nInc} sem info</span>`:''}</span>`;
  const paneTP=`<section class="pane" id="paneTP"><div class="panel"><div class="panel__head"><span class="tick"></span><h2>Tipsters &amp; Métodos</h2>${meta}</div>${intro}${toolbar}<div id="tmLista" style="padding:6px 14px 14px">${corpo}</div></div></section>`;
  cont.innerHTML=`<div class="tm-wrap">${paneTP}</div>`;
  if(_tmOpen&&_tmCadastro[_tmOpen])tmRenderEditor(_tmOpen);
}
window.renderTipsterMetodo=renderTipsterMetodo;

// ── Casas · aba "Atribuição por casa" (pack Tipster/Método do Feca) ────────────
// Tabela em grade (Casa · Volume/dono · Atribuição · Tipster dedicado · Origem). O dono
// declara casa→tipster(s): 'dedicada' (1-2) ou 'compartilhada'. Multi-select com busca;
// tag Origem (Sharpen=sugerido / Personalizado=editado). Persiste em /casas/config (com
// origem). Classes do pack em tipster-metodo.css. Liga no atribuidor (matcher) quando dedicada.
let _casasVisao=[];        // [{casa,total,n_tipsters,top,top_share,sugestao_modo,sugestao_tipsters,modo,tipsters,origem}]
let _casasEdit={};         // casa -> {modo, tipsters:[...]}  (estado de trabalho da tela)
let _casasQ='';            // termo da busca
const _CK='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6L9 17l-5-5"/></svg>';
const _CHV='<svg class="chv" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M6 9l6 6 6-6"/></svg>';
const _SPARK='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l1.6 4.2L18 9l-4.4 1.8L12 15l-1.6-4.2L6 9l4.4-1.8L12 3Z"/></svg>';
const _PEN='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.05 2.05 0 0 1 2.9 2.9L7 19l-4 1 1-4z"/></svg>';

function _casaAtivos(){
  return Object.values(_tmCadastro||{}).filter(t=>!t.arquivado).map(t=>t.nome).sort((a,b)=>a.localeCompare(b,'pt-BR'));
}
// Tipsters ativos + contagem de apostas (p/ o multi-select), da base agregada _tmAgg.
function _casaAtivosDetalhe(){
  return _casaAtivos().map(n=>{const a=(_tmAgg||{})[n];return {n,bets:a&&a.n?a.n.toLocaleString('pt-BR'):''};});
}
// Estado REAL de uma casa: o que está salvo em casa_config, e nada mais. `modo:null` = ainda
// não curada — e a tela precisa MOSTRAR isso.
//
// ⚠️ Até a s288 esta função semeava o estado com a SUGESTÃO do backend quando não havia config
// salva. A linha aparecia com o toggle "Dedicada" aceso e o tipster no multi-select, idêntica a
// uma casa curada — só que `casa_config` estava VAZIO e o matcher (que lê `modo==='dedicada'`)
// nunca via nada. Medido na s288: 0 linhas em casa_config para o dono Feca, com a tela mostrando
// Stake→Arrudex e VaideBet→Peixe. Estado declarado na tela ≠ estado medido no banco.
// A sugestão continua existindo — como sugestão, ao lado, e só vira curadoria por gesto do Feca.
function _casaState(c){
  if(_casasEdit[c.casa])return _casasEdit[c.casa];
  const st=c.modo?{modo:c.modo,tipsters:_tmSplit(c.tipsters)}:{modo:null,tipsters:[]};
  _casasEdit[c.casa]=st;return st;
}
// Sugestão do backend para esta casa (só existe enquanto ela não foi curada).
function _casaSug(c){
  if(c.modo||!c.sugestao_modo)return null;
  return {modo:c.sugestao_modo,tipsters:(c.sugestao_tipsters||[]).slice(0,2)};
}

async function renderCasasFeudo(){
  const pane=document.getElementById('paneCasas');
  if(!pane)return;
  try{const r=await fetch('/casas/config');const d=await r.json();_casasVisao=d.casas||[];}
  catch(e){_casasVisao=[];}
  _casasEdit={};
  const pend=_casasVisao.filter(c=>!c.modo&&c.sugestao_modo).length;
  const nDed=_casasVisao.filter(c=>c.modo==='dedicada').length;
  const nComp=_casasVisao.filter(c=>c.modo==='multi').length;
  const nSem=_casasVisao.length-nDed-nComp;   // ainda não curadas — não valem no matcher
  const nVenc=_casasVisao.filter(c=>c.curadoria_vencida).length;
  const sSvg='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4-4"/></svg>';
  const intro='<div class="intro">Casa de nicho costuma ser de <b>um tipster só</b> — na BETesporte é sempre o mesmo, independente do valor. Marque cada casa como <b>Dedicada</b> (1-2 tipsters) ou <b>Compartilhada</b>. As sugestões vêm da sua própria base. <span class="em">só vale no atribuidor depois que você curar</span></div>';
  const toolbar='<div class="toolbar"><div class="search">'+sSvg+'<input id="casaSearch" value="'+esc(_casasQ)+'" oninput="casasBusca(this.value)" placeholder="Buscar casa…"></div>'
    +(pend?'<button class="btn btn--primary" id="applySug" onclick="casasAplicarSugestoes()">Aplicar '+pend+' sugestões</button>':'')+'</div>';
  const chead='<div class="chead"><div>Casa</div><div>Volume · dono na base</div><div>Atribuição</div><div>Tipster dedicado</div><div class="r">Origem</div></div>';
  pane.innerHTML='<div class="panel"><div class="panel__head"><span class="tick"></span><h2>Atribuição por casa</h2>'
    +'<span class="meta">'+_casaMetaTxt(nDed,nComp,nSem,nVenc)+'</span></div>'+intro+toolbar+chead+'<div id="casasList"></div></div>';
  renderCasasLista();
}
window.renderCasasFeudo=renderCasasFeudo;

function casasBusca(v){_casasQ=v;renderCasasLista();}

// Feudos (dedicada, curada ou sugerida) primeiro por pureza; o resto por volume.
function _casaEhFeudo(c){return c.modo==='dedicada'||(!c.modo&&c.sugestao_modo==='dedicada');}
function renderCasasLista(){
  const box=document.getElementById('casasList');if(!box)return;
  const q=dobra(_casasQ).trim();
  // Curadoria VENCIDA sobe ao topo, antes de qualquer outro critério. O contador no cabeçalho
  // diz quantas são; sem a linha ao lado dele, contar vira caça manual numa lista de 40 casas.
  const vis=_casasVisao.filter(c=>!q||dobra(c.casa||'').includes(q)).slice().sort((a,b)=>{
    const va=a.curadoria_vencida?0:1,vb=b.curadoria_vencida?0:1;
    if(va!==vb)return va-vb;
    const fa=_casaEhFeudo(a)?0:1,fb=_casaEhFeudo(b)?0:1;
    return fa!==fb?fa-fb:(fa===0?(b.top_share-a.top_share):(b.total-a.total));
  });
  box.innerHTML=vis.length?vis.map(_casaRowGrid).join('')
    :`<div style="padding:22px 20px;color:var(--ink-mute);font-size:12px">Nenhuma casa encontrada.</div>`;
}

// Rótulo do multi-select: "—", "Nome" ou "Nome +N".
function _mselLbl(tips){
  if(!tips||!tips.length)return '<span class="ph">— selecionar tipster —</span>';
  if(tips.length===1)return '<span>'+esc(tips[0])+'</span>';
  return '<span>'+esc(tips[0])+'</span><span class="cnt">+'+(tips.length-1)+'</span>';
}
// Tag Origem — 3 estados, e o terceiro é o que faltava: "A definir" = NÃO curada, não vale no
// matcher. Antes a casa não curada mostrava "Sharpen", indistinguível de uma sugestão já
// aplicada (s288). Sharpen = curada aplicando a sugestão; Personalizado = curada à mão.
function _orgTag(c){
  if(!c.modo)return '<span class="org org--pend">A definir</span>';
  if(c.origem==='custom')return '<span class="org org--custom">'+_PEN+'Personalizado</span>';
  if(c.origem==='sharpen')return '<span class="org org--sharpen">'+_SPARK+'Sharpen</span>';
  return '';
}
// Meta do cabeçalho. "a definir" só aparece quando existe — casa não curada é pendência, e
// pendência escondida é a que nunca é resolvida.
// Total à frente: era o pill `N casas` do topo do Tipster / Método, que saiu na s293.
// `nVenc` = curadorias que a evidência não sustenta mais. Só aparece quando existe, e as linhas
// dela sobem ao topo da lista (`renderCasasLista`) — contador sem ponte para a linha vira caça
// manual, e é justamente esse aviso que precisa ser encontrado.
function _casaMetaTxt(nDed,nComp,nSem,nVenc){
  return '<b>'+(nDed+nComp+nSem)+'</b> casas · <b>'+nDed+'</b> dedicadas · <b>'+nComp+'</b> compartilhadas'+(nSem?(' · <b>'+nSem+'</b> a definir'):'')
    +(nVenc?(' · <span class="w">'+nVenc+' a revisar</span>'):'');   // `.w` = warn do meta, já existente
}
function _casaRowGrid(c){
  const st=_casaState(c),cj=_tmJs(c.casa),isD=st.modo==='dedicada',sug=_casaSug(c);
  const dom=(typeof _houseDomain==='function')?_houseDomain(c.casa):'';
  const ic=dom?('<img src="'+favicon(dom)+'" alt="">'):esc((c.casa||'?').slice(0,2).toUpperCase());
  const cstats='<b>'+fmt(c.total,0)+'</b> apostas · '+esc(c.top||'—')+' '+fmtPct(c.top_share,0,false)+' · '+c.n_tipsters+' tipsters';
  // Aviso de curadoria VENCIDA — vai na célula da EVIDÊNCIA, que é justamente o que mudou.
  // Nomeia o custo em apostas (o que a curadoria salva deixa de fora) em vez de falar em
  // "pureza": é o número que decide se vale mexer. Ver `casas_visao` para a regra.
  const alerta=c.curadoria_vencida
    ? '<div class="cwarn" title="A evidência da sua base não sustenta mais esta curadoria. Enquanto ela existir, casa dedicada crava antes do atribuidor e os outros tipsters não concorrem.">'
      +'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 8v5"/><path d="M12 17h.01"/><circle cx="12" cy="12" r="9"/></svg>'
      +'evidência mudou · <b>'+fmt(c.fora_do_pool,0)+'</b> de <b>'+fmt(c.total,0)+'</b> apostas são de fora — hoje seria compartilhada</div>'
    : '';
  // Não curada = NENHUM botão aceso. O toggle mostra o que está salvo, nunca o que o Sharpen acha.
  const attr='<div class="attr"><button data-attr="dedicated" class="'+(isD?'on':'')+'" onclick="casaModo(\''+cj+'\',\'dedicada\')">Dedicada</button>'
    +'<button data-attr="shared" class="'+(st.modo==='multi'?'on':'')+'" onclick="casaModo(\''+cj+'\',\'multi\')">Compartilhada</button></div>';
  let ded;
  if(isD){
    ded='<div class="msel"><button class="msel__btn" onclick="casaMselToggle(\''+cj+'\',event)">'+_mselLbl(st.tipsters)+_CHV+'</button></div>';
  }else if(st.modo==='multi'){
    ded='<span class="dedmut">— não aplicável —</span>';
  }else if(sug&&sug.modo==='dedicada'&&sug.tipsters.length){
    // Sugestão APARECE, mas como sugestão: clicar em "Dedicada" é o gesto que a torna real.
    ded='<div class="dedsug"><span class="lbl">sugere</span><span class="nm">'+esc(sug.tipsters.join(', '))+'</span></div>';
  }else{
    ded='<span class="dedmut">— a definir —</span>';
  }
  return '<div class="crow'+(isD?' dedic':'')+(c.curadoria_vencida?' vencida':'')+'" data-name="'+esc((c.casa||'').toLowerCase())+'">'
    +'<div class="casa"><span class="ic">'+ic+'</span><span class="nm" title="'+esc(c.casa)+'">'+esc(c.casa)+'</span></div>'
    +'<div class="cstats">'+cstats+alerta+'</div>'
    +'<div>'+attr+'</div>'
    +'<div>'+ded+'</div>'
    +'<div class="r">'+_orgTag(c)+'</div>'
  +'</div>';
}

// ── Multi-select "Tipster dedicado" (busca + checkboxes, cap 2, in-place) ──────
function casaMselToggle(casa,ev){
  ev.stopPropagation();
  const msel=ev.target.closest('.msel');if(!msel)return;
  const wasOpen=msel.classList.contains('open');
  document.querySelectorAll('.tm-wrap .msel.open').forEach(x=>x.classList.remove('open'));
  if(wasOpen)return;
  _casaMselBuild(msel,casa);
  msel.classList.add('open');
  const s=msel.querySelector('.msel__pop .srch input');if(s)s.focus();
}
function _casaMselBuild(msel,casa){
  const c=_casasVisao.find(x=>x.casa===casa);if(!c)return;
  const st=_casaState(c),cap=st.tipsters.length>=2;
  const rows=_casaAtivosDetalhe().map(t=>{
    const on=st.tipsters.indexOf(t.n)>-1,dim=(!on&&cap);
    // Único dono marcado: clique travado (não some com a dedicação), mas SEM esmaecer — ele é o
    // dono da casa, não um item desabilitado. O hint acima diz por onde tirar (s288).
    const trava=on&&st.tipsters.length===1;
    return '<div class="msopt'+(on?' on':'')+'" data-name="'+esc(t.n)+'"'+(dim?' style="opacity:.4;pointer-events:none"':(trava?' style="pointer-events:none"':''))
      +' onclick="casaMselPick(\''+_tmJs(casa)+'\',\''+_tmJs(t.n)+'\',event)"><span class="box">'+_CK+'</span><span class="n">'+esc(t.n)+'</span><span class="vol">'+esc(t.bets)+'</span></div>';
  }).join('');
  let pop=msel.querySelector('.msel__pop');
  if(!pop){pop=document.createElement('div');pop.className='msel__pop';msel.appendChild(pop);}
  const hint=cap
    ?'<div style="font-family:var(--font-mono);font-size:10px;color:var(--ink-mute);padding:2px 4px 6px">máx. 2 — desmarque um para trocar</div>'
    :(st.tipsters.length===1?'<div style="font-family:var(--font-mono);font-size:10px;color:var(--ink-mute);padding:2px 4px 6px">para tirar a dedicação use "Compartilhada"</div>':'');
  pop.innerHTML='<div class="srch"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4-4"/></svg>'
    +'<input placeholder="buscar tipster…" oninput="_casaMselFilter(this)" onclick="event.stopPropagation()"></div>'+hint+'<div class="msel__list">'+rows+'</div>';
}
function _casaMselFilter(inp){
  const q=dobra(inp.value);
  inp.closest('.msel__pop').querySelectorAll('.msopt').forEach(o=>{o.style.display=dobra(o.dataset.name).indexOf(q)>-1?'':'none';});
}
function casaMselPick(casa,nome,ev){
  ev.stopPropagation();
  const opt=ev.target.closest('.msopt');if(!opt)return;
  const c=_casasVisao.find(x=>x.casa===casa);if(!c)return;
  const st=_casaState(c),p=st.tipsters.indexOf(nome);
  // Desmarcar o ÚLTIMO tipster deixaria a casa dedicada sem dono: `casaSalvar` recusa (o backend
  // exige 1-2), a tela esvaziaria e o banco ficaria com o dono antigo — a mesma mentira que esta
  // sessão veio consertar. Para tirar a dedicação existe "Compartilhada" (s288).
  if(p>-1){ if(st.tipsters.length<=1)return; st.tipsters.splice(p,1);opt.classList.remove('on'); }
  else{ if(st.tipsters.length>=2)return; st.tipsters.push(nome);opt.classList.add('on'); }
  const msel=opt.closest('.msel'); if(msel){const btn=msel.querySelector('.msel__btn');if(btn)btn.innerHTML=_mselLbl(st.tipsters)+_CHV;}
  const row=opt.closest('.crow'); if(row){const rc=row.querySelector('.r');if(rc){c.origem='custom';rc.innerHTML=_orgTag(c);}}
  casaSalvar(casa,'custom');
}
document.addEventListener('click',function(){document.querySelectorAll('.tm-wrap .msel.open').forEach(x=>x.classList.remove('open'));});

// Atribuição (Dedicada/Compartilhada). Toggle marca a casa como Personalizado e re-renderiza
// (a forma da linha muda: some/entra o multi-select). Dedicada nasce semeada da sugestão.
function casaModo(casa,modo){
  const c=_casasVisao.find(x=>x.casa===casa);if(!c)return;
  const st=_casaState(c);
  if(st.modo===modo)return;
  const eraSug=!st.modo&&c.sugestao_modo===modo;   // curou clicando exatamente no que o Sharpen sugeriu
  st.modo=modo;
  if(modo==='multi')st.tipsters=[];
  else if(!st.tipsters.length){st.tipsters=(c.sugestao_tipsters||[]).slice(0,2).filter(n=>_casaAtivos().includes(n));}
  const org=eraSug?'sharpen':'custom';
  c.origem=org;
  if(modo==='multi'||st.tipsters.length)casaSalvar(casa,org);
  renderCasasLista(); _casaUpdMeta();
}
// Persiste a casa (com origem). NÃO re-renderiza (o multi-select atualiza in-place). Dedicada
// sem tipster ainda → não salva (aguarda a escolha). Retorna bool.
async function casaSalvar(casa,origem){
  const st=_casasEdit[casa];if(!st)return false;
  const tips=st.modo==='dedicada'?st.tipsters.filter(Boolean):[];
  if(st.modo==='dedicada'&&!tips.length)return false;
  try{
    const r=await fetch('/casas/config',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({casa:casa,modo:st.modo,tipsters:tips.join(','),origem:origem||'custom'})});
    if(!r.ok)throw 0;
    const c=_casasVisao.find(x=>x.casa===casa);if(c){c.modo=st.modo;c.tipsters=tips.join(',');c.origem=origem||'custom';}
    return true;
  }catch(e){alert('Erro ao salvar a casa.');return false;}
}
// Aplica todas as sugestões pendentes (origem = Sharpen, não Personalizado).
async function casasAplicarSugestoes(){
  const pend=_casasVisao.filter(c=>!c.modo&&c.sugestao_modo);
  for(const c of pend){
    const st=_casaState(c);
    st.modo=c.sugestao_modo;
    st.tipsters=(c.sugestao_modo==='dedicada')?(c.sugestao_tipsters||[]).slice(0,2):[];
    await casaSalvar(c.casa,'sharpen');
  }
  renderCasasFeudo();
}
// Atualiza o contador do cabeçalho (dedicadas · compartilhadas) sem re-render completo.
function _casaUpdMeta(){
  const nDed=_casasVisao.filter(c=>c.modo==='dedicada').length;
  const nComp=_casasVisao.filter(c=>c.modo==='multi').length;
  const m=document.querySelector('#paneCasas .panel__head .meta');
  if(m)m.innerHTML=_casaMetaTxt(nDed,nComp,_casasVisao.length-nDed-nComp);
}

// Ordem DENTRO de cada grupo: alfabética (localeCompare pt-BR — `.sort()` cru é ASCII e
// joga nome acentuado para o fim). Ativo × inativo não entra mais na ordenação: quem
// separa os dois é o grupo (ver _tmListaHTML).
function _tmSortNomes(nomes){
  return nomes.slice().sort((a,b)=>a.localeCompare(b,'pt-BR'));
}
// Quem EXISTE para esta tela: cadastro ∪ base. Espelha o `_ctTipsters` do Custo de
// Tipsters de propósito — as duas telas listam a mesma entidade e divergir é o defeito.
//
// Por que a divergência existia: `garantir_tipster` (repository.py) cria o perfil sozinha
// quando o tipster é atribuído EDITANDO um bilhete, mas ela não roda no `/salvar`, que é
// por onde entram a extração por IA, o bot de tipster e os imports. Então um tipster que
// chegasse pelo bot dava para COBRAR (Custo de Tipsters, que usa a união) e não dava para
// CONFIGURAR (esta tela, que lia só o cadastro), sem erro nenhum.
// Medido em 14/09/2026: zero casos em toda a base, em todos os donos. Isto é blindagem
// para o próximo tipster que entrar por bot, não conserto de um estrago em curso.
//
// O oposto — o `/salvar` cadastrar sozinho — foi recusado: nome que a IA leu errado
// viraria perfil permanente. A união é só de LEITURA; a linha nasce no `tmToggle`, quando
// alguém abre o box para configurar.
function _tmNomes(){
  const s=new Set(Object.keys(_tmCadastro||{}));
  const _liq=(typeof DADOS!=='undefined'&&DADOS)?DADOS:[];
  const _ab=(typeof DADOS_ABERTAS!=='undefined'&&DADOS_ABERTAS)?DADOS_ABERTAS:[];
  _liq.concat(_ab).forEach(r=>{if(r.tipster)s.add(r.tipster);});
  return _tmSortNomes([...s]);
}
// Box do accordion. Colapsado: nome + tick "inativo" + sinal de completude + volume/P/L.
// Expandido (_tmOpen===nome): injeta o editor 2-colunas em #tmEditor (via tmRenderEditor).
function _tmBox(nome){
  const t=_tmCadastro[nome]||{};
  const ag=(_tmAgg||{})[nome];
  const aberto=_tmOpen===nome;
  const arq=!!t.arquivado;
  const badge=arq
    ?`<span style="font-family:var(--font-mono);font-size:9.5px;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-soft);background:var(--elevated);border:1px solid var(--line);border-radius:999px;padding:2px 8px">inativo</span>`
    :(!t.completo
      ?`<span style="font-family:var(--font-mono);font-size:9px;letter-spacing:.06em;text-transform:uppercase;color:var(--accent);background:rgba(var(--accent-rgb),.12);border-radius:999px;padding:2px 8px">falta info</span>`
      :`<span style="font-family:var(--font-mono);font-size:9px;letter-spacing:.06em;text-transform:uppercase;color:var(--pos);background:rgba(var(--pos-rgb),.12);border-radius:999px;padding:2px 8px">completo</span>`);
  // Só a quantidade de apostas importa nesta página (P/L removido, pedido do Feca). Largura
  // fixa + nowrap + right → a contagem e o tick de inativo alinham milimetricamente entre linhas.
  const vol=`<span style="font-family:var(--font-mono);font-size:11px;color:var(--ink-mute);white-space:nowrap;min-width:104px;text-align:right">${ag?ag.n.toLocaleString('pt-BR')+' apostas':''}</span>`;
  // O badge segue a MESMA régua: encostado no nome ele mudava de x a cada linha (o nome é
  // que manda na largura), então vira coluna própria no bloco da direita.
  const badgeCol=`<span style="min-width:92px;text-align:right;white-space:nowrap">${badge}</span>`;
  const caret=`<span style="color:var(--ink-mute);font-size:12px;display:inline-block;transform:rotate(${aberto?'90':'0'}deg)">▸</span>`;
  // tick "inativo" — para de expandir o box (stopPropagation) e arquiva/reativa o tipster.
  const tick=`<label onclick="event.stopPropagation()" title="Marcar como inativo (não sigo mais)" style="display:inline-flex;align-items:center;gap:5px;font-family:var(--font-mono);font-size:10px;text-transform:uppercase;letter-spacing:.06em;color:var(--ink-mute);cursor:pointer"><input type="checkbox" ${arq?'checked':''} onchange="tmSetInativo(${t.id},this.checked,'${_tmJs(nome)}')" style="accent-color:var(--accent);cursor:pointer">inativo</label>`;
  const header=`<div onclick="tmToggle('${_tmJs(nome)}')" style="display:flex;align-items:center;gap:12px;padding:12px 14px;cursor:pointer;user-select:none">`
    +caret+`<span style="font-weight:700;color:var(--ink);font-size:14px">${esc(nome)}</span>`
    +`<span style="margin-left:auto;display:flex;align-items:center;gap:20px">${badgeCol}${vol}${tick}</span></div>`;
  const body=aberto?`<div id="tmEditor" style="padding:0 14px 16px;border-top:1px solid var(--line-2)"></div>`:'';
  return`<div style="background:var(--surface-2);border:1px solid var(--line);border-radius:12px;margin-bottom:8px;overflow:hidden;opacity:${arq?'.5':'1'}">${header}${body}</div>`;
}

// ── Grupos Ativos / Inativos ─────────────────────────────────────────────────
// A lista é partida em dois grupos minimizáveis. O estado mora em módulo porque TUDO
// aqui re-renderiza pela tmBusca (busca, toggle do box, tick de inativo) — guardar no
// DOM perderia o aberto/fechado a cada tecla. Default pedido pelo Feca: Ativos aberto,
// Inativos fechado.
let _tmGrpOpen={ativos:true,inativos:false};

// Monta o corpo de #tmLista. `buscando` = há filtro digitado: aí os dois grupos vão
// ABERTOS e o cabeçalho para de ser clicável (classe --locked, caret escondido). Sem
// isso o nome de um inativo casaria o filtro dentro do grupo fechado e a tela ficaria
// vazia — pareceria bug de busca.
function _tmListaHTML(vis,buscando){
  if(!vis.length)return`<div style="color:var(--ink-mute);font-size:12px;padding:1rem 0">Nenhum tipster encontrado.</div>`;
  const grupo=(chave,rotulo,nomes)=>{
    if(!nomes.length)return'';   // grupo vazio não desenha cabeçalho (mesma régua da pill "sem info")
    const aberto=buscando||_tmGrpOpen[chave];
    // --open só existe para o CSS: fechado, o box é a faixa do cabeçalho sozinha e não pode
    // desenhar a linha de baixo (viraria um risco solto embaixo da caixa).
    const cls=`tm-grp tm-grp--${chave}`+(aberto?' tm-grp--open':'')+(buscando?' tm-grp--locked':'');
    return`<div class="${cls}">`
      +`<div class="tm-grp__head" onclick="tmGrpToggle('${chave}')">`
        +`<span class="tm-grp__caret" style="transform:rotate(${aberto?'90':'0'}deg)">▸</span>`
        +`<span class="tm-grp__tick"></span>`
        +`<span class="tm-grp__lbl">${rotulo}</span>`
        +`<span class="tm-grp__sep">·</span>`
        +`<span class="tm-grp__n">${nomes.length.toLocaleString('pt-BR')}</span>`
      +`</div>`
      +(aberto?`<div class="tm-grp__body">${nomes.map(_tmBox).join('')}</div>`:'')
    +`</div>`;
  };
  return grupo('ativos','Ativos',vis.filter(n=>!(_tmCadastro[n]||{}).arquivado))
    +grupo('inativos','Inativos',vis.filter(n=>(_tmCadastro[n]||{}).arquivado));
}

// Minimiza/maximiza um grupo. Durante a busca é no-op de propósito (ver _tmListaHTML).
function tmGrpToggle(chave){
  if(_tmQ.trim())return;
  _tmGrpOpen[chave]=!_tmGrpOpen[chave];
  tmBusca(_tmQ);
}
window.tmGrpToggle=tmGrpToggle;

// Busca: re-renderiza SÓ a lista (#tmLista); o input de busca fica fora → não perde foco.
function tmBusca(v){
  _tmQ=v;
  const lista=document.getElementById('tmLista');
  if(!lista)return;
  const filtro=dobra(v).trim();
  const nomes=_tmNomes();
  const vis=nomes.filter(n=>!filtro||dobra(n).includes(filtro));
  lista.innerHTML=_tmListaHTML(vis,!!filtro);
  if(_tmOpen&&vis.includes(_tmOpen))tmRenderEditor(_tmOpen);
}
window.tmBusca=tmBusca;

// Abrir o box é a declaração de intenção de configurar, e é aí que a linha nasce para
// quem só existia em bilhete — o editor precisa de um `id` (ele salva por
// `PATCH /tipsters/{id}/info`), e sem a linha a tela dizia "Tipster não encontrado no
// cadastro", que é um beco sem saída. `POST /tipsters/cadastro` é UPSERT por (dono,nome),
// então clicar duas vezes não duplica nem ressuscita arquivado por engano.
async function tmToggle(nome){
  const fechando=(_tmOpen===nome);
  if(!fechando&&!(_tmCadastro||{})[nome]){
    try{
      const r=await fetch('/tipsters/cadastro',{method:'POST',headers:{'Content-Type':'application/json'},
                                                body:JSON.stringify({nome:nome})});
      if(!r.ok)throw 0;
      _tmCadastro=null;                       // força a recarga: o box precisa do id novo
      if(typeof _tipCadastro!=='undefined')_tipCadastro=null;
      _tmOpen=nome;
      await renderTipsterMetodo();
      return;
    }catch(e){alert('Não foi possível abrir o perfil deste tipster.');return;}
  }
  _tmOpen=fechando?null:nome;
  tmBusca(_tmQ);
}
window.tmToggle=tmToggle;

// Tick "inativo": arquiva (não sigo mais) ou reativa o tipster e reordena a lista (inativos
// no fim). Atualiza o flag local e re-renderiza — sem refetch (mais rápido, mantém o agg).
//
// Tipster que só existe nos bilhetes (a união do _tmNomes) chega aqui SEM id: o pedido ia
// para /tipsters/undefined/arquivar e o servidor recusava (Deano, base herdada do Lava,
// s463). Sem cadastro, cria primeiro pela mesma rota do tmToggle e arquiva o id devolvido.
async function tmSetInativo(id,inativo,nome){
  try{
    if(id==null){
      const c=await fetch('/tipsters/cadastro',{method:'POST',headers:{'Content-Type':'application/json'},
                                              body:JSON.stringify({nome:nome})});
      if(!c.ok)throw 0;
      const novo=await c.json();
      id=novo.id;
      _tmCadastro[nome]=Object.assign({},_tmCadastro[nome]||{},novo);
      if(typeof _tipCadastro!=='undefined')_tipCadastro=null;
    }
    const url='/tipsters/'+id+'/'+(inativo?'arquivar':'reativar');
    const r=await fetch(url,{method:'POST'});
    if(!r.ok)throw 0;
    if(_tmCadastro[nome])_tmCadastro[nome].arquivado=inativo;
    if(inativo&&_tmOpen===nome)_tmOpen=null;   // fecha o editor se arquivou o aberto
    tmBusca(_tmQ);
  }catch(e){alert('Não foi possível atualizar o status do tipster.');}
}
window.tmSetInativo=tmSetInativo;

// ── Renomear tipster (propaga ao histórico inteiro) ──────────────────────────
// O tipster é referenciado por NOME em seis lugares (bilhetes, escada de unidade,
// atribuição por casa, custo mensal, posições da Polymarket e o cadastro em si) — a
// lista e o porquê estão em `_TIPSTER_REFS_TEXTO`, no repository. Quem ficasse para
// trás não daria erro: viraria órfão silencioso, com a casa dedicada apontando para um
// nome que não existe e o custo cobrado no KPI sem linha na tela onde se lança.
//
// A contagem exibida vem de `/tipsters/{id}/resumo`, que conta na MESMA cláusula que o
// UPDATE vai usar — não do feed (`_tmAgg`), que é cacheado e, em conta com planilha
// viva, atrasa dezenas de minutos. Uma tela que promete "isto será atualizado" não pode
// prometer com um número de outra fonte. Mesma régua do modal de excluir conta.
async function tmRenomear(id,nome){
  if(window.MODO_PUBLICO)return;   // vitrine pública: nunca escreve (nem via console)
  let res=null;
  try{const r=await fetch('/tipsters/'+id+'/resumo');if(r.ok)res=await r.json();}catch(e){}
  const nfmt=v=>Number(v||0).toLocaleString('pt-BR');
  // Sem o resumo, o modal abre SEM número e dizendo que não conseguiu contar. Cair no
  // `_tmAgg` daria um número de outra fonte com cara de conferido — pior que não ter.
  const placar=res
    ?`<span class="sh-cfm__alvo-n"><span class="n">${nfmt(res.n_bilhetes)}</span><span class="l">apostas</span></span>`
    :'';
  const extras=[];
  if(res&&res.n_unidades)extras.push(`<b>${nfmt(res.n_unidades)}</b> ${res.n_unidades===1?'degrau':'degraus'} da escada de unidade`);
  if(res&&res.n_casas_config)extras.push(`<b>${nfmt(res.n_casas_config)}</b> ${res.n_casas_config===1?'casa dedicada':'casas dedicadas'}`);
  if(res&&res.n_polymarket)extras.push(`<b>${nfmt(res.n_polymarket)}</b> ${res.n_polymarket===1?'posição ativa':'posições ativas'} da Polymarket`);
  if(res&&res.tem_custo)extras.push('o <b>custo mensal</b> lançado para ele');
  const corpo=
    `<div class="sh-cfm__aviso"><span class="sh-cfm__aviso-ico">⚠️</span>`
      +`<span class="sh-cfm__aviso-txt">O nome novo é gravado em <b>todas as apostas</b> deste tipster, de uma vez.`
      +(extras.length?` Junto vão ${extras.join(' · ')}.`:'')
      +` Para voltar atrás é renomear de novo — não há desfazer.</span></div>`
    +`<div class="sh-cfm__alvo"><span class="sh-cfm__alvo-nome">${esc(nome)}</span>${placar}</div>`
    +(res?'':`<div class="sh-cfm__aviso sh-cfm__aviso--perigo"><span class="sh-cfm__aviso-ico">⚠️</span>`
      +`<span class="sh-cfm__aviso-txt">Não consegui contar as apostas agora. O rename atualiza todas mesmo assim, mas você segue sem o número na tela.</span></div>`)
    +`<div class="sh-cfm__campo"><label class="sh-cfm__label" for="tmRenNome">Novo nome</label>`
      +`<input class="sh-cfm__inp" id="tmRenNome" type="text" spellcheck="false" autocomplete="off" placeholder="Como ele passa a aparecer em toda a base"></div>`;
  await shConfirm({
    eyebrow:'RENOMEAR TIPSTER', titulo:nome, corpo:corpo,
    acao:'Renomear', rodando:'Renomeando…', focar:'#tmRenNome',
    // Espelha a recusa do servidor (UNIQUE dono+nome), sem endurecer: quem decide é ele.
    validar:el=>{
      const inp=el.querySelector('#tmRenNome');
      const v=((inp&&inp.value)||'').trim();
      if(!v)return 'vazio';
      if(v===nome)return 'igual ao atual';
      if(Object.prototype.hasOwnProperty.call(_tmCadastro||{},v))return 'já existe';
      return '';
    },
    aoConfirmar:async el=>{
      const novo=el.querySelector('#tmRenNome').value.trim();
      const r=await fetch('/tipsters/'+id+'/renomear',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({nome:novo})});
      const d=await r.json().catch(()=>({}));
      if(!r.ok)throw new Error(d.detail||'Não foi possível renomear.');
      // Todo cache chaveado por NOME tem de cair junto, senão a tela segue mostrando o
      // nome velho em algum canto e o próximo save regrava o órfão de volta.
      if(_tmOpen===nome)_tmOpen=novo;
      _tmCadastro=null;_tmAgg=null;
      if(typeof _tipCadastro!=='undefined')_tipCadastro=null;
      if(typeof _tipEscadas!=='undefined')_tipEscadas=null;
      _casasVisao=[];_casasEdit={};                       // casa_config mudou de CSV
      if(typeof ctLoad==='function')await ctLoad();       // o custo é chaveado por nome
      // Os bilhetes mudaram de tipster: sem recarregar o feed, toda a análise (KPIs,
      // relatórios, matcher da Extração) segue somando sob o nome antigo.
      if(typeof loadData==='function')await loadData(false);
      else renderTipsterMetodo();
      return novo;
    },
  });
}
window.tmRenomear=tmRenomear;

function tmRenderEditor(nome){
  const box=document.getElementById('tmEditor');
  if(!box)return;
  const t=(_tmCadastro||{})[nome]||null;
  if(!t){box.innerHTML=`<div style="color:var(--ink-mute);font-size:12px;padding:12px 0">Tipster não encontrado no cadastro.</div>`;return;}
  const iv=_tmIV,lb=_tmLB,bt=_tmBT;
  const secTit='font-family:var(--font-mono);font-size:10px;letter-spacing:.1em;text-transform:uppercase;margin:14px 0 12px';
  // ESQUERDA — você preenche. A escada mora em #tmEscada (container próprio): adicionar/
  // remover degrau re-renderiza SÓ ela, sem apagar os inputs não salvos (bug do Feca).
  _tmSelCasas=_tmSplit(t.casas);_tmSelMkts=_tmSplit(t.mercados);_tmSelEsp=_tmSplit(t.esportes);
  const dlMkts=`<datalist id="tmMktDL">${_tmAllMkts.map(m=>`<option value="${esc(m)}">`).join('')}</datalist>`;
  // O nome vive AQUI, e não como um ✎ na faixa do accordion, por duas razões do item 8
  // do checklist de UI: o nome é a primeira "informação" do perfil (mesma superfície dos
  // outros campos, sem inventar um segundo lugar de editar tipster), e a faixa já tem o
  // bloco da direita alinhado ao milímetro (badge 92px · volume 104px · tick).
  // O campo é só LEITURA de propósito: quem digita é o modal. Um input aqui seria salvo
  // pelo "Salvar info" logo abaixo — que não renomeia nada — e o nome novo sumiria sem
  // erro nenhum no próximo render.
  const esquerda=`<div>`
    +`<div style="${secTit};color:var(--ink-soft)">Suas informações</div>`
    +`<div style="margin-bottom:12px"><label style="${lb}">Nome do tipster</label>`
      +`<div style="display:flex;align-items:center;gap:8px">`
        +`<span style="flex:1;min-width:0;font-family:var(--font-mono);font-size:13px;color:var(--ink);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(nome)}</span>`
        +`<button style="${_tmBTG};padding:6px 12px" onclick="tmRenomear(${t.id},'${_tmJs(nome)}')" title="Trocar o nome e atualizar o histórico inteiro">Renomear</button>`
      +`</div></div>`
    +`<div style="margin-bottom:12px"><label style="${lb}">Casas principais</label><div id="tmCasasBox"></div></div>`
    +`<div style="margin-bottom:12px"><label style="${lb}">Esportes</label><div id="tmEspBox"></div></div>`
    +`<div style="margin-bottom:12px"><label style="${lb}">Mercados</label><div id="tmMktBox"></div>${dlMkts}</div>`
    +`<div style="margin-bottom:12px"><label style="${lb}" for="tmPernas">Pernas</label><select id="tmPernas" style="${iv}">${[['','Qualquer quantidade'],['1','1 perna (simples)'],['2','2 pernas (dupla)'],['3+','3 pernas ou mais']].map(([v,l])=>`<option value="${v}"${(t.pernas||'')===v?' selected':''}>${l}</option>`).join('')}</select>`
      +`<div style="font-size:12px;color:var(--ink-soft);margin-top:6px">O Sharpen só sugere este tipster em apostas com essa quantidade de pernas.</div></div>`
    +`<div style="margin-bottom:12px"><label style="${lb}">Dica de stake</label><input id="tmDica" style="${iv}" value="${esc(t.dica_stake||'')}" placeholder="Ex.: unidade 500, mas passo 501 (ou 500,01) pra facilitar a leitura"></div>`
    +`<div style="margin-bottom:12px"><label style="${lb}">Observações gerais</label><input id="tmObs" style="${iv}" value="${esc(t.obs||'')}" placeholder="Método, gestão, contato…"></div>`
    +`<div style="display:flex;justify-content:flex-end;margin-bottom:16px"><button style="${bt}" onclick="tmSaveInfo(${t.id})">Salvar info</button></div>`
    +`</div>`;
  // DIREITA — Sharpen sugere (analisa a base)
  const direita=`<div>`
    +`<div style="${secTit};color:var(--accent)">Sharpen sugere <span style="color:var(--ink-mute);text-transform:none;letter-spacing:0">— das apostas na base</span></div>`
    +_tmSugestoes(nome)
    +`</div>`;
  box.innerHTML=`<div style="display:grid;grid-template-columns:1fr 1fr;gap:24px;align-items:start">${esquerda}${direita}</div><div id="tmEscada" style="margin-top:22px"></div>`;
  _tmRenderCasas();_tmRenderEsp();_tmRenderMkts();
  tmRenderEscada(nome);
}

// Chip de item já selecionado (com ✕). grp: 'casa' | 'mkt'. tag: HTML extra (exclusividade).
function _tmSelChip(grp,val,tag){
  const del={casa:'tmCasaDel',mkt:'tmMktDel',esp:'tmEspDel'}[grp];
  return`<span style="display:inline-flex;align-items:center;gap:6px;background:var(--surface);border:1px solid var(--line);border-radius:999px;padding:4px 6px 4px 10px;font-size:12px;color:var(--ink)">${esc(val)}${tag||''}<button onclick="${del}('${_tmJs(val)}')" title="Remover" style="background:none;border:0;color:var(--ink-mute);cursor:pointer;font-size:13px;line-height:1;padding:0 2px">✕</button></span>`;
}
// Casas principais = chips selecionados + menu suspenso das casas da base (sem digitar).
function _tmRenderCasas(){
  const el=document.getElementById('tmCasasBox');if(!el)return;
  const chips=_tmSelCasas.map(c=>_tmSelChip('casa',c,'')).join('');
  const opts=_tmAllCasas.filter(c=>!_tmSelCasas.includes(c)).map(c=>`<option value="${esc(c)}">${esc(c)}</option>`).join('');
  el.innerHTML=`<div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center">${chips}`
    +`<select onchange="tmCasaAdd(this.value);this.selectedIndex=0" style="${_tmIV};width:auto;max-width:200px"><option value="">+ adicionar casa</option>${opts}</select></div>`;
}
// Mercados = chips (com tag de exclusividade) + input inteligente (autocomplete via datalist).
function _tmRenderMkts(){
  const el=document.getElementById('tmMktBox');if(!el)return;
  const chips=_tmSelMkts.map(m=>_tmSelChip('mkt',m,_tmMktTag(m))).join('');
  el.innerHTML=(chips?`<div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:6px">${chips}</div>`:'')
    +`<div style="display:flex;gap:6px;align-items:center"><input id="tmMktInp" list="tmMktDL" placeholder="Digite um mercado…" onkeydown="if(event.key==='Enter'){event.preventDefault();tmMktAdd();}" style="${_tmIV};max-width:220px"><button onclick="tmMktAdd()" style="${_tmBTG};padding:6px 12px">+ adicionar</button></div>`;
}
function tmCasaAdd(v){v=(v||'').trim();if(v&&!_tmSelCasas.includes(v)){_tmSelCasas.push(v);_tmRenderCasas();}}
function tmCasaDel(v){_tmSelCasas=_tmSelCasas.filter(x=>x!==v);_tmRenderCasas();}
function tmMktAdd(){const i=document.getElementById('tmMktInp');if(!i)return;const v=(i.value||'').trim();if(v&&!_tmSelMkts.includes(v))_tmSelMkts.push(v);_tmRenderMkts();const n=document.getElementById('tmMktInp');if(n)n.focus();}
function tmMktDel(v){_tmSelMkts=_tmSelMkts.filter(x=>x!==v);_tmRenderMkts();}
window.tmCasaAdd=tmCasaAdd;window.tmCasaDel=tmCasaDel;window.tmMktAdd=tmMktAdd;window.tmMktDel=tmMktDel;
// Esportes = chips (com tag de exclusividade) + menu suspenso dos esportes da base.
function _tmRenderEsp(){
  const el=document.getElementById('tmEspBox');if(!el)return;
  const chips=_tmSelEsp.map(e=>_tmSelChip('esp',e,_tmEspTag(e))).join('');
  const opts=_tmAllEsp.filter(e=>!_tmSelEsp.includes(e)).map(e=>`<option value="${esc(e)}">${esc(e)}</option>`).join('');
  el.innerHTML=`<div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center">${chips}`
    +`<select onchange="tmEspAdd(this.value);this.selectedIndex=0" style="${_tmIV};width:auto;max-width:200px"><option value="">+ adicionar esporte</option>${opts}</select></div>`;
}
function tmEspAdd(v){v=(v||'').trim();if(v&&!_tmSelEsp.includes(v)){_tmSelEsp.push(v);_tmRenderEsp();}}
function tmEspDel(v){_tmSelEsp=_tmSelEsp.filter(x=>x!==v);_tmRenderEsp();}
window.tmEspAdd=tmEspAdd;window.tmEspDel=tmEspDel;

// Painel "Sharpen sugere": stake típica (moda das stakes) + chips TICKÁVEIS das casas e
// mercados mais usados pelo tipster. "Usar selecionados" copia os ticados p/ os inputs.
function _tmSugestoes(nome){
  const ag=(_tmAgg||{})[nome];
  const lb=_tmLB;
  if(!ag||!ag.n)return`<div style="color:var(--ink-mute);font-size:12px">Sem apostas deste tipster na base ainda — preencha à mão.</div>`;
  const st=_tmStakeTipica(ag.stakes);
  const stakeBox='background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin-bottom:14px';
  let stakeCard='';
  if(st&&st.dominante){
    const t0=st.top[0];
    stakeCard=`<div style="${stakeBox}"><div style="${lb}">Stake típica</div>`
      +`<div style="display:flex;align-items:baseline;gap:10px"><div style="font-size:18px">${_tmMoney(t0.valor)}</div><div style="font-family:var(--font-mono);font-size:11px;color:var(--ink-mute)">${fmtPct(t0.share*100,0,false)} das apostas</div></div>`
      +`<div style="font-size:11px;color:var(--ink-soft);margin-top:4px">É o valor de aposta mais comum — bom ponto de partida para a unidade (1u) na escada ao lado.</div></div>`;
  }else if(st){
    const lista=st.top.map(x=>`<span style="display:inline-flex;align-items:baseline;gap:5px">${_tmMoney(x.valor)}<span style="font-family:var(--font-mono);font-size:10px;color:var(--ink-mute)">${fmtPct(x.share*100,0,false)}</span></span>`).join('<span style="color:var(--ink-mute)"> · </span>');
    stakeCard=`<div style="${stakeBox}"><div style="${lb}">Stake variada</div>`
      +`<div style="display:flex;flex-wrap:wrap;gap:6px 4px;align-items:baseline;margin-top:2px">${lista}</div>`
      +`<div style="font-size:11px;color:var(--ink-soft);margin-top:4px">Não há um valor dominante. A escada de unidade (ao lado) resolve: defina 1u por período e o resultado sai em u mesmo com stake variável.</div></div>`;
  }
  const chip=(grp,k,c,tag)=>`<label style="display:inline-flex;align-items:center;gap:6px;background:var(--surface);border:1px solid var(--line);border-radius:999px;padding:4px 10px;margin:0 6px 6px 0;cursor:pointer;font-size:12px;color:var(--ink)"><input type="checkbox" data-tmchip="${grp}" value="${esc(k)}" checked style="accent-color:var(--accent);cursor:pointer">${esc(k)} <span style="font-family:var(--font-mono);font-size:10px;color:var(--ink-mute)">${c}</span>${tag||''}</label>`;
  const dash='<span style="color:var(--ink-mute);font-size:12px">—</span>';
  const casasChips=_tmTop(ag.casas,8).map(x=>chip('casa',x.k,x.c)).join('')||dash;
  const espChips=_tmTop(ag.esp,8).map(x=>chip('esp',x.k,x.c,_tmEspTag(x.k))).join('')||dash;
  const mktsChips=_tmTop(ag.mkts,10).map(x=>chip('mkt',x.k,x.c,_tmMktTag(x.k))).join('')||dash;
  const legenda=`<div style="font-size:11px;color:var(--ink-mute);margin-top:4px;display:flex;gap:16px;flex-wrap:wrap"><span><span style="color:var(--pos);font-weight:600">exclusivo</span> = só um tipster nessa categoria, fácil identificar</span><span><span style="color:var(--warn);font-weight:600">N tipsters</span> = compartilhado, mais cuidado</span></div>`;
  return stakeCard
    +`<div style="margin-bottom:12px"><div style="${lb}">Casas mais usadas</div><div>${casasChips}</div></div>`
    +`<div style="margin-bottom:12px"><div style="${lb}">Esportes mais apostados</div><div>${espChips}</div></div>`
    +`<div style="margin-bottom:8px"><div style="${lb}">Mercados mais usados</div><div>${mktsChips}</div>${legenda}</div>`
    +`<button style="${_tmBTG};margin-top:12px" onclick="tmUsarSugestoes()">Usar selecionados →</button>`
    +`<div style="font-size:11px;color:var(--ink-mute);margin-top:8px">Tique os que fazem sentido e clique — casas, esportes e mercados entram na esquerda. Depois é só “Salvar info”.</div>`;
}
// Copia os chips ticados para a seleção da esquerda (MERGE — não apaga o que já estava).
function tmUsarSugestoes(){
  const sel=g=>[...document.querySelectorAll('[data-tmchip="'+g+'"]:checked')].map(c=>c.value);
  _tmSelCasas=[...new Set([..._tmSelCasas,...sel('casa')])];
  _tmSelEsp=[...new Set([..._tmSelEsp,...sel('esp')])];
  _tmSelMkts=[...new Set([..._tmSelMkts,...sel('mkt')])];
  _tmRenderCasas();_tmRenderEsp();_tmRenderMkts();
}
window.tmUsarSugestoes=tmUsarSugestoes;

// Escada de unidade — form à esquerda + LINHA DO TEMPO horizontal (mais novo à esquerda).
// Classes do pack (.ladder/.tl-node). Valor em R$ 2 casas via fmt (mesmo formatador do .money);
// R$ menor via .tl-val .cur; delta ▲/▼ entre períodos. Reusa tmAddSeg/tmDelSeg (persistência).
async function tmRenderEscada(nome){
  const el=document.getElementById('tmEscada');
  if(!el)return;
  let segs=[];
  try{const r=await fetch('/tipsters/unidades?tipster='+encodeURIComponent(nome));const d=await r.json();segs=d.escada||[];}catch(e){}
  segs=segs.slice().sort((a,b)=>(b.vigente_desde||'').localeCompare(a.vigente_desde||''));   // mais novo primeiro
  const brl=v=>fmt(Number(v)||0,2);
  const X='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M5 5l14 14M19 5L5 19"/></svg>';
  const note=segs.length
    ? `Unidade atual: <b>R$ ${brl(segs[0].valor)}</b> desde <b>${esc(_tmIsoBR(segs[0].vigente_desde))}</b>. Adicione um novo valor sempre que a unidade mudar.`
    : `Sem escada — o resultado em unidades usa a stake média até você definir o valor da unidade.`;
  let tl;
  if(!segs.length){
    tl=`<div class="tl-empty">Nenhuma alteração registrada ainda.<br>O primeiro valor que você adicionar vira a unidade atual.</div>`;
  }else{
    const nodes=segs.map((s,i)=>{
      const older=segs[i+1];let delta='';
      if(older){const dd=(Number(s.valor)||0)-(Number(older.valor)||0);if(dd!==0)delta=`<div class="tl-delta ${dd>0?'up':'down'}">${dd>0?'▲':'▼'} R$ ${brl(Math.abs(dd))}</div>`;}
      return `<div class="tl-node${i===0?' cur':''}"><span class="tl-dot"></span><div class="tl-b"><div class="tl-top"><span class="tl-date">desde ${esc(_tmIsoBR(s.vigente_desde))}</span>${i===0?'<span class="tl-badge">atual</span>':''}</div><div class="tl-val"><span class="cur">R$</span> ${brl(s.valor)}</div>${delta}</div><button class="tl-rm" title="Remover" onclick="tmDelSeg(${s.id})">${X}</button></div>`;
    }).join('');
    tl=`<div class="tl-hd">Histórico</div><div class="tl-list">${nodes}</div>`;
  }
  el.innerHTML=`<div class="ladder"><div class="ladder__hd"><span class="eye">Escada de unidade — quanto vale 1u em R$ no tempo</span></div>`
    +`<div class="ladder__bd"><div class="ladder__form"><p class="ladder__note">${note}</p>`
      +`<div class="ladder__row"><span class="shcal-datewrap"><input id="tmData" class="inp" type="date" style="color-scheme:dark" title="Dia em que a unidade passa a valer — abra o calendário ou digite"><button type="button" class="shcal-databtn" title="Abrir calendário" aria-label="Abrir calendário" onclick="tmAbrirCal()"><svg width="13" height="13" viewBox="0 0 15 15" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="1.5" y="2.5" width="12" height="11" rx="2"/><path d="M1.5 6.5h12"/><path d="M4.5 1v3"/><path d="M10.5 1v3"/></svg></button></span><input id="tmValor" class="inp" placeholder="R$ por unidade"><button class="btn btn--primary" onclick="tmAddSeg()">Adicionar</button></div>`
    +`</div><div class="ladder__tl">${tl}</div></div></div>`;
}
window.tmRenderEscada=tmRenderEscada;
// Botão de calendário da escada: SharpenCal grava ISO no input (digitar continua valendo)
function tmAbrirCal(){
  const inp=document.getElementById('tmData');
  if(!inp||!window.SharpenCal)return;
  SharpenCal.abrir(inp,inp.value,v=>{inp.value=v;},{saida:'iso'});
}
window.tmAbrirCal=tmAbrirCal;

async function tmSaveInfo(id){
  const body={casas:_tmSelCasas.join(', '),mercados:_tmSelMkts.join(', '),esportes:_tmSelEsp.join(', '),obs:_tmVal('tmObs'),dica_stake:_tmVal('tmDica'),pernas:_tmVal('tmPernas')};
  try{const r=await fetch('/tipsters/'+id+'/info',{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(!r.ok)throw 0;_tmCadastro=null;if(typeof _tipCadastro!=='undefined')_tipCadastro=null;renderTipsterMetodo();}catch(e){alert('Erro ao salvar as informações.');}
}
window.tmSaveInfo=tmSaveInfo;
async function tmAddSeg(){
  const nome=_tmOpen,data=_tmVal('tmData'),valor=_tmVal('tmValor');
  if(!data||!valor){alert('Informe a data e o valor da unidade.');return;}
  try{const r=await fetch('/tipsters/unidades',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({tipster:nome,vigente_desde:data,valor:valor})});const d=await r.json().catch(()=>({}));if(!r.ok){alert(d.detail||'Não foi possível salvar.');return;}if(typeof _tipEscadas!=='undefined')_tipEscadas=null;tmRenderEscada(nome);}catch(e){alert('Erro ao adicionar o degrau.');}
}
window.tmAddSeg=tmAddSeg;
async function tmDelSeg(id){
  const nome=_tmOpen;
  try{const r=await fetch('/tipsters/unidades/'+id,{method:'DELETE'});if(!r.ok)throw 0;if(typeof _tipEscadas!=='undefined')_tipEscadas=null;tmRenderEscada(nome);}catch(e){alert('Erro ao remover o degrau.');}
}
window.tmDelSeg=tmDelSeg;
