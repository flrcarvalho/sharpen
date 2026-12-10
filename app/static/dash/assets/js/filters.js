// Filter state
const FS={};
function gfs(p){if(!FS[p])FS[p]={df:'',dt:'',qd:0,qt:'',dayOff:0,monthOff:0};return FS[p];}

// Cache de filtro (limpo no início de cada renderPage) + debounce
let _filterCache={};
let _renderDebounceT;
let _dateDebouncT;
function _renderPageDebounced(p){clearTimeout(_renderDebounceT);_renderDebounceT=setTimeout(()=>renderPage(p),120);}
// Debounce longo para inputs de data: aguarda o usuário terminar dia+mês+ano antes de renderizar
function _renderPageDebouncedDate(p){clearTimeout(_dateDebouncT);clearTimeout(_renderDebounceT);_dateDebouncT=setTimeout(()=>renderPage(p),700);}

// Date helpers for WTD/MTD/YTD/Hoje
// SEMPRE fuso local (nunca toISOString/UTC): à noite no Brasil (UTC−3) o relógio
// UTC já virou o dia seguinte, e "Hoje" resolveria para amanhã. _ymd() formata a
// data no fuso do usuário, igual ao hojeISO() do index.html.
function _ymd(d){return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');}
function _today(){return _ymd(new Date());}
function _wtdStart(){const d=new Date(),day=d.getDay()||7;d.setDate(d.getDate()-(day-1));return _ymd(d);}
function _mtdStart(){const d=new Date();return _ymd(new Date(d.getFullYear(),d.getMonth(),1));}
function _ytdStart(){return new Date().getFullYear()+'-01-01';}

function _dayNavLabel(off){
  if(off===0)return'Hoje';
  const d=new Date();d.setDate(d.getDate()+off);
  return(d.getDate()+'').padStart(2,'0')+'/'+((d.getMonth()+1)+'').padStart(2,'0')+'/'+d.getFullYear();
}

function navDay(p,delta){
  const st=gfs(p);
  const newOff=Math.min(0,st.dayOff+delta);
  st.dayOff=newOff;st.qt='hoje';st.qd=0;
  const d=new Date();d.setDate(d.getDate()+newOff);
  const iso=_ymd(d);
  st.df=iso;st.dt=iso;
  const fEl=document.getElementById('df_f_'+p);if(fEl)fEl.value=iso;
  const tEl=document.getElementById('df_t_'+p);if(tEl)tEl.value=iso;
  rqb(p);_renderPageDebounced(p);
}

const _MESES_NAV=['Jan','Fev','Mar','Abr','Mai','Jun','Jul','Ago','Set','Out','Nov','Dez'];
function _monthNavLabel(off){
  if(off===0)return'Este mês';
  const d=new Date();d.setDate(1);d.setMonth(d.getMonth()+off);
  return _MESES_NAV[d.getMonth()]+'/'+d.getFullYear();
}

function navMonth(p,delta){
  const st=gfs(p);
  const newOff=Math.min(0,st.monthOff+delta);
  st.monthOff=newOff;st.qt='mtd';st.qd=0;
  const d=new Date();d.setDate(1);d.setMonth(d.getMonth()+newOff);
  const firstDay=_ymd(new Date(d.getFullYear(),d.getMonth(),1));
  const lastDay=newOff===0?_today():_ymd(new Date(d.getFullYear(),d.getMonth()+1,0));
  st.df=firstDay;st.dt=lastDay;
  const fEl=document.getElementById('df_f_'+p);if(fEl)fEl.value=firstDay;
  const tEl=document.getElementById('df_t_'+p);if(tEl)tEl.value=lastDay;
  rqb(p);_renderPageDebounced(p);
}

function filtrarPagina(p){
  if(_filterCache[p])return _filterCache[p];
  const st=gfs(p);
  const sp=msGet('sp_'+p),ca=msGet('ca_'+p),ti=msGet('ti_'+p),op=msGet('op_'+p);
  const lim=st.qd>0?_ymd(new Date(Date.now()-st.qd*864e5)):'';
  const res=DADOS.filter(r=>{
    if(st.df&&r.data<st.df)return false;
    if(st.dt&&r.data>st.dt)return false;
    if(lim&&r.data<lim)return false;
    if(sp.size>0&&!sp.has(r.esporte))return false;
    if(ca.size>0&&!ca.has(r.casa))return false;
    if(ti.size>0&&!ti.has(r.tipster))return false;
    if(op.size>0&&!op.has(r.operador))return false;
    return true;
  });
  _filterCache[p]=res;
  return res;
}

// Apostas abertas que passam pelos MESMOS filtros da página (data/esporte/casa/
// tipster/operador). Espelha filtrarPagina, mas sobre DADOS_ABERTAS. Sem cache:
// são poucas (planilhadas antes do encerramento) e não valem a invalidção.
function filtrarAbertas(p){
  if(!DADOS_ABERTAS.length)return [];
  const st=gfs(p);
  const sp=msGet('sp_'+p),ca=msGet('ca_'+p),ti=msGet('ti_'+p),op=msGet('op_'+p);
  const lim=st.qd>0?_ymd(new Date(Date.now()-st.qd*864e5)):'';
  return DADOS_ABERTAS.filter(r=>{
    if(st.df&&r.data<st.df)return false;
    if(st.dt&&r.data>st.dt)return false;
    if(lim&&r.data<lim)return false;
    if(sp.size>0&&!sp.has(r.esporte))return false;
    if(ca.size>0&&!ca.has(r.casa))return false;
    if(ti.size>0&&!ti.has(r.tipster))return false;
    if(op.size>0&&!op.has(r.operador))return false;
    return true;
  });
}

// Igual a filtrarPagina, mas SEM o corte por data (respeita esporte/casa/tipster/
// operador). Usado pelo ROI Mensal, que mostra todos os meses e só DESTACA o mês
// de referência — filtrar por data o reduziria a uma barra só.
function filtrarSemData(p){
  const sp=msGet('sp_'+p),ca=msGet('ca_'+p),ti=msGet('ti_'+p),op=msGet('op_'+p);
  return DADOS.filter(r=>{
    if(sp.size>0&&!sp.has(r.esporte))return false;
    if(ca.size>0&&!ca.has(r.casa))return false;
    if(ti.size>0&&!ti.has(r.tipster))return false;
    if(op.size>0&&!op.has(r.operador))return false;
    return true;
  });
}

// Chave "AAAA-MM" (mês 0-based, igual às chaves do ROI Mensal) do mês de referência
// do período selecionado: fim do intervalo (st.dt), ou hoje p/ janelas 7/30/90d,
// ou null p/ "Tudo" (sem destaque).
function _refMonthKey(p){
  const st=gfs(p);
  const ref=st.dt||(st.qd>0?_today():'');
  if(!ref)return null;
  const d=new Date(ref+'T12:00:00');
  return `${d.getFullYear()}-${String(d.getMonth()).padStart(2,'0')}`;
}

// Intervalo de datas selecionado (ISO AAAA-MM-DD) do período: {from,to} ou null p/
// "Tudo". Usado p/ o calendário contornar de azul os dias dentro do período.
function _selRange(p){
  const st=gfs(p);
  if(st.df||st.dt)return{from:st.df||'0000-01-01',to:st.dt||'9999-12-31'};
  if(st.qd>0)return{from:_ymd(new Date(Date.now()-st.qd*864e5)),to:_today()};
  return null;
}

function setDateF(p,type,val){const st=gfs(p);st.qd=0;st.qt='';st.dayOff=0;st.monthOff=0;if(type==='f')st.df=val;else st.dt=val;rqb(p);_renderPageDebouncedDate(p);}

function setQuick(p,days){
  const st=gfs(p);st.qd=days;st.qt='';st.dayOff=0;st.monthOff=0;st.df='';st.dt='';
  ['df_f_'+p,'df_t_'+p].forEach(id=>{const el=document.getElementById(id);if(el)el.value='';});
  rqb(p);_renderPageDebounced(p);
}

function setQuickType(p,qt){
  const st=gfs(p);
  st.qt=qt;st.qd=0;st.dayOff=0;st.monthOff=0;
  const today=_today();
  const f=qt==='hoje'?today:qt==='wtd'?_wtdStart():qt==='mtd'?_mtdStart():qt==='ytd'?_ytdStart():'';
  st.df=f;st.dt=today;
  const fEl=document.getElementById('df_f_'+p);if(fEl)fEl.value=f;
  const tEl=document.getElementById('df_t_'+p);if(tEl)tEl.value=today;
  rqb(p);_renderPageDebounced(p);
}

function clearDate(p){const st=gfs(p);st.qd=0;st.qt='';st.dayOff=0;st.monthOff=0;st.df='';st.dt='';['df_f_'+p,'df_t_'+p].forEach(id=>{const el=document.getElementById(id);if(el)el.value='';});rqb(p);_renderPageDebounced(p);}

function rqb(p){
  const st=gfs(p);
  document.querySelectorAll('#page-'+p+' .qbtn').forEach(b=>{
    let active=false;
    if(b.dataset.all)active=(st.qd===0&&!st.qt&&!st.df&&!st.dt);
    else if(b.dataset.days)active=(st.qd===parseInt(b.dataset.days));
    else if(b.dataset.qt)active=(st.qt===b.dataset.qt);
    b.classList.toggle('active',active);
  });
  const nav=document.getElementById('dayNav_'+p);
  if(nav){
    const isHoje=st.qt==='hoje';
    nav.style.display=isHoje?'flex':'none';
    const lbl=document.getElementById('dayNavLbl_'+p);
    if(lbl)lbl.textContent=_dayNavLabel(st.dayOff||0);
    const fwd=document.getElementById('dayNavFwd_'+p);
    if(fwd)fwd.disabled=(st.dayOff||0)>=0;
  }
  const mnav=document.getElementById('monthNav_'+p);
  if(mnav){
    const isMtd=st.qt==='mtd';
    mnav.style.display=isMtd?'flex':'none';
    const mlbl=document.getElementById('monthNavLbl_'+p);
    if(mlbl)mlbl.textContent=_monthNavLabel(st.monthOff||0);
    const mfwd=document.getElementById('monthNavFwd_'+p);
    if(mfwd)mfwd.disabled=(st.monthOff||0)>=0;
  }
  // Todo setter de período passa por aqui, então é aqui que o "Limpar tudo" aparece e
  // some. Pendurar isso em cada setter deixaria o próximo de fora, calado.
  _syncLimparTudo(p);
}

// ── Listas de opção dos filtros ─────────────────────────────────────────────
// Ordem de NOME na tela: pt-BR, insensível a caixa e a acento. O `.sort()` puro ordena
// por código UTF-16, que joga minúscula e acento para DEPOIS do Z: medido na base do
// Feca, 63 dos 76 tipsters ficavam fora do lugar — `Caçador Basquete` atrás de `Cantos`,
// `Várzea` atrás de `VoleyStars` e `deLucca`, `eSoccer LBB`, `eSports LG` e `fullpicks`
// exilados depois de `Zora`. Ninguém some, mas quem rola até onde o nome DEVERIA estar
// conclui que ele sumiu. Um comparador só para todo eixo: tipster, esporte, casa,
// operador, conta e fornecedor ordenam igual ou a tela ensina duas ordens diferentes.
function cmpNome(a,b){return String(a).localeCompare(String(b),'pt-BR',{sensitivity:'base',numeric:true});}

// Dobra de BUSCA: minúscula e sem acento. Toda busca por nome do dashboard passa por
// aqui (multiselects, busca de texto da Base Completa, autocomplete do editor, busca de
// tipster e de casa da Gestão).
// Medido na base inteira: 59 dos 334 tipsters, 10 dos 39 esportes, 45 das 474 contas e
// 3 das 98 casas têm acento — `Críquete`, `Fórmula 1`, `Hóquei`, `Cartões`, `Araújo`,
// `Caçador`, `Breno Pacheco [Órbita]`, `Betão`. Com `toLowerCase()` cru, quem digita
// `criquete` ou `araujo` recebe LISTA VAZIA, e lista vazia na tela é indistinguível de
// "não existe": o defeito não avisa, ele mente. Dobrar o acento sai de graça.
// `̀-ͯ` é o bloco de diacríticos combinantes que o NFD separa da letra.
function dobra(s){return String(s==null?'':s).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'');}

// As opções saem de DADOS **+ DADOS_ABERTAS**: uma casa (ou tipster, ou esporte) que só
// tenha aposta EM ABERTO existe de verdade e precisa aparecer no seletor da tela "Em
// Aberto" — lendo só DADOS ela ficaria invisível e infiltrável.
// Recalculado em UM lugar e guardado em `_LISTAS` porque `_grupoOperador` é chamado uma
// vez por página: varrer o feed inteiro a cada chamada custaria ~9 passadas em 40 mil
// linhas por pintura.
let _LISTAS={tipsters:[],sports:[],casas:[],operadores:[],parceiros:[]};
function recalcListasFiltro(){
  const t=DADOS.concat(DADOS_ABERTAS);
  const uniq=(f,extra)=>[...new Set(t.map(f).filter(extra||Boolean))].sort(cmpNome);
  _LISTAS={
    tipsters:uniq(r=>r.tipster),
    sports:uniq(r=>r.esporte),
    casas:uniq(r=>r.casa),
    operadores:uniq(r=>r.operador),
    // Fora da lista o '—' das linhas sem conta: ele é ausência de dado, não uma conta
    // chamada travessão.
    parceiros:uniq(r=>r.parceiro,p=>p&&p!=='—'),
  };
  return _LISTAS;
}

// Multiselect
const MSS={};
function msGet(id){return MSS[id]||new Set();}
function msInit(id){MSS[id]=new Set();}
// ⚠ Mexer na seleção INVALIDA o recorte cacheado, aqui e não em quem repinta.
// O `_filterCache` é indexado por página, mas as entradas dele (gfs + MSS) mudam por
// FORA dele. Até a s317 isso não aparecia porque o único caminho de volta era o
// `renderPage`, que zera o cache na primeira linha. A Base Completa passou a repintar
// só a si mesma (o `cb` dos multiselects), e `applyMS → renderApostas` lia o recorte
// VELHO: a barra dizia "Tipster Fatuch", o chip de filtro ativo aparecia, o contador
// dizia "336 de 336" — e a tabela seguia com todos os tipsters (s322). Nenhum erro,
// nenhum aviso; o filtro simplesmente não filtrava.
// A invalidação mora no MUTADOR do estado, não em cada chamador: quem escrever a
// próxima tela com `cb` próprio não precisa saber que existe cache.
function msToggle(id,val){_filterCache={};if(!MSS[id])MSS[id]=new Set();if(val==='__all__'){MSS[id]=new Set();return;}if(MSS[id].has(val))MSS[id].delete(val);else MSS[id].add(val);}

// Corpo do dropdown ("Todos" + uma linha por item). Extraído do `buildMS` porque o
// `msRepintar` precisa gerar exatamente o mesmo markup: duas cópias divergiriam no
// primeiro ajuste, e a lista repintada deixaria de casar com a recém-criada.
function _msCorpo(id,items,page,cb,withIcons){
  const hs=MSS[id]?.size>0;
  const optItems=items.map(it=>{
    const ico=withIcons?casaImg(it,13):'';
    const isSport=id.startsWith('sp_');
    const emo=isSport?sportEmoji(it):'';
    // safe: JS-string escaping (\ e ') + HTML-escaping (esc) — vai dentro de onclick="…'…'…"
    const safe=esc(it.replace(/\\/g,'\\\\').replace(/'/g,"\\'"));
    const safeAttr=esc(it);
    // Seleção vazia = "Todos": toda opção aparece marcada (s474, ver `toggleMS`).
    const marc=!hs||MSS[id]?.has(it);
    return`<div class="ms-opt ${marc?'sel':''}" data-val="${safeAttr}" onclick="toggleMS('${id}','${safe}','${page}','${cb||''}')"><span class="ms-chk">${marc?'✓':''}</span><span style="display:inline-flex;align-items:center;gap:2px">${ico}${emo?`<span class="sport-emoji">${emo}</span>`:''}${esc(it)}</span></div>`;
  }).join('');
  return`<div class="ms-opt ${!hs?'sel':''}" onclick="toggleMS('${id}','__all__','${page}','${cb||''}')"><span class="ms-chk">${!hs?'✓':''}</span><span>Todos</span></div>
        ${optItems}`;
}

// Refaz as opções de um multiselect JÁ pintado, preservando a seleção (`MSS`) e a busca
// digitada. Chamado por `atualizarOpcoesFiltros` (app.js) quando o feed fresco chega.
// No-op silencioso quando o seletor não existe naquela página: a lista de páginas do
// chamador é a mesma para os cinco eixos, e nem toda tela tem os cinco.
function msRepintar(id,items){
  const wrap=document.getElementById('ms-opts-'+id),btn=document.getElementById('msb_'+id);
  if(!wrap||!btn)return;
  wrap.innerHTML=_msCorpo(id,items,btn.dataset.page||'',btn.dataset.cb||'',btn.dataset.icons==='1');
  filterMSOpts(id);   // reaplica a busca escrita; sem isso a lista nova nasce inteira por baixo dela
}

function buildMS(id,items,ph,page,cb,withIcons=false){
  if(!MSS[id])MSS[id]=new Set();
  const hs=MSS[id]?.size>0;
  const selLbl=hs?(MSS[id].size===1?esc([...MSS[id]][0]):MSS[id].size+' sel.'):ph;
  return`<div class="ms-wrap" id="msw_${id}">
    <div class="ms-btn ${hs?'asel':''}" id="msb_${id}" data-ph="${ph}" data-page="${page}" data-cb="${cb||''}" data-icons="${withIcons?1:0}" onclick="openMS(event,'${id}','${page}','${cb||''}')">
      <span id="msl_${id}">${hs&&withIcons&&MSS[id].size===1?casaImg([...MSS[id]][0],13)+esc([...MSS[id]][0]):selLbl}</span>
      <svg width="10" height="6" viewBox="0 0 10 6"><path d="M1 1l4 4 4-4" stroke="currentColor" stroke-width="1.5" fill="none"/></svg>
    </div>
    <div class="ms-dd" id="msd_${id}">
      <input class="ms-search" style="margin:6px 10px 4px;font-size:11px;padding:4px 8px;background:var(--field);border:1px solid var(--line);color:var(--ink-soft);border-radius:4px;font-family:'JetBrains Mono',monospace;outline:none;flex-shrink:0" type="text" placeholder="Buscar..." oninput="filterMSOpts('${id}')" onclick="event.stopPropagation()">
      <div class="ms-opts-scroll" id="ms-opts-${id}">
        ${_msCorpo(id,items,page,cb,withIcons)}
      </div>
      <div class="ms-footer">
        <span class="ms-cl" onclick="toggleMS('${id}','__all__','${page}','${cb||''}');event.stopPropagation()">Limpar</span>
        <button class="ms-ok" onclick="applyMS('${id}','${page}','${cb||''}');event.stopPropagation()">OK</button>
      </div>
    </div>
  </div>`;
}

function filterMSOpts(id){
  const inp=document.querySelector(`#msd_${id} .ms-search`);
  if(!inp)return;
  const q=dobra(inp.value);
  const optsWrap=document.getElementById('ms-opts-'+id);
  if(!optsWrap)return;
  optsWrap.querySelectorAll('.ms-opt').forEach((o,i)=>{
    if(i===0){o.style.display='';return;}
    const v=o.querySelector('span:last-child')?.textContent||'';
    o.style.display=dobra(v).includes(q)?'':'none';
  });
}

function openMS(e,id,page,cb){
  e.stopPropagation();
  const btn=document.getElementById('msb_'+id),drop=document.getElementById('msd_'+id);
  if(!drop)return;
  const isOpen=drop.classList.contains('open');
  document.querySelectorAll('.ms-dd.open').forEach(d=>d.classList.remove('open'));
  if(!isOpen){
    const rect=btn.getBoundingClientRect();
    const dropdownHeight=300;
    const dropW=Math.max(200,btn.offsetWidth);
    // Abrir para cima se não houver espaço abaixo
    const spaceBelow=window.innerHeight-rect.bottom;
    if(spaceBelow<dropdownHeight){
      drop.style.top='auto';
      drop.style.bottom='100%';
    }else{
      drop.style.top='100%';
      drop.style.bottom='auto';
    }
    // Evitar overflow na borda direita da viewport
    drop.style.left='0';
    drop.style.right='auto';
    const rightOverflow=rect.left+dropW-window.innerWidth;
    if(rightOverflow>0){
      drop.style.left=`${-rightOverflow-8}px`;
    }
    drop.style.minWidth=dropW+'px';
    drop.classList.add('open');
    setTimeout(()=>{const s=drop.querySelector('.ms-search');if(s){s.value='';filterMSOpts(id);s.focus();}},50);
  }
}

document.addEventListener('click',(e)=>{if(!e.target.closest('.ms-dd')&&!e.target.closest('.ms-btn'))document.querySelectorAll('.ms-dd.open').forEach(d=>d.classList.remove('open'));});

// Todas as opções do dropdown (inclusive as escondidas pela busca), pelo valor cru.
function _msOpcoes(id){
  const w=document.getElementById('ms-opts-'+id);
  return w?[...w.querySelectorAll('.ms-opt[data-val]')].map(o=>o.dataset.val):[];
}

// Clique DENTRO do dropdown. Seleção vazia continua sendo "Todos" (sem filtro) para o
// resto do sistema, mas na tela ela aparece com tudo marcado — e desmarcar um item a
// partir daí significa "todos menos esse" (pedido do Gabriel, s474). Antes, clicar
// num item com "Todos" ativo selecionava SÓ ele: não havia como tirar um.
// A regra mora aqui e não no `msToggle`, porque os chips da Base Completa
// (`charts/apostas.js`) chamam o `msToggle` querendo "filtrar só este".
// Seleção que volta a cobrir todas as opções (ou fica vazia) é normalizada para "Todos":
// filtro que não filtra nada não pode acender o botão.
function toggleMS(id,val,page,cb){
  const opcoes=_msOpcoes(id);
  if(val!=='__all__'&&!(MSS[id]?.size>0)&&opcoes.length){
    _filterCache={};
    MSS[id]=new Set(opcoes.filter(v=>v!==val));
  }else msToggle(id,val);
  if(opcoes.length&&MSS[id].size>=opcoes.length&&opcoes.every(v=>MSS[id].has(v))){_filterCache={};MSS[id]=new Set();}
  refreshMS(id);
  const optsWrap=document.getElementById('ms-opts-'+id);
  if(optsWrap){
    if(!(MSS[id]?.size>0)){
      optsWrap.querySelectorAll('.ms-opt').forEach(o=>{
        o.classList.add('sel');
        const chk=o.querySelector('.ms-chk');if(chk)chk.textContent='✓';
      });
    } else {
      const todos=optsWrap.querySelector('.ms-opt:first-child');
      if(todos){todos.classList.remove('sel');const chk=todos.querySelector('.ms-chk');if(chk)chk.textContent='';}
      optsWrap.querySelectorAll('.ms-opt').forEach(o=>{
        const v=o.dataset.val;if(v===undefined)return;
        const sel=MSS[id]?.has(v);
        o.classList.toggle('sel',sel);
        const chk=o.querySelector('.ms-chk');if(chk)chk.textContent=sel?'✓':'';
      });
    }
  }
}

function applyMS(id,page,cb){
  document.querySelectorAll('.ms-dd.open').forEach(d=>d.classList.remove('open'));
  if(cb&&window[cb])window[cb](page);else _renderPageDebounced(page);
}

function clickMS(id,val,page,cb){msToggle(id,val);refreshMS(id);if(cb&&window[cb])window[cb](page);else _renderPageDebounced(page);}

function refreshMS(id){
  const hs=MSS[id]?.size>0;
  const btn=document.getElementById('msb_'+id),lbl=document.getElementById('msl_'+id),drop=document.getElementById('msd_'+id);
  const ph=btn?.dataset?.ph||'';
  const withIcons=btn?.dataset?.icons==='1';
  if(lbl){
    if(hs){
      if(withIcons&&MSS[id].size===1){lbl.innerHTML=casaImg([...MSS[id]][0],13)+esc([...MSS[id]][0]);}
      else lbl.textContent=MSS[id].size===1?[...MSS[id]][0]:MSS[id].size+' sel.';
    }else lbl.textContent=ph;
  }
  if(btn)btn.className='ms-btn'+(hs?' asel':'');
  if(drop){
    const optsWrap=document.getElementById('ms-opts-'+id);
    if(optsWrap)optsWrap.querySelectorAll('.ms-opt').forEach((o,i)=>{
      if(i===0){o.className='ms-opt'+(!hs?' sel':'');o.querySelector('.ms-chk').textContent=!hs?'✓':'';return;}
      const v=o.dataset.val??(o.querySelector('span:last-child')?.textContent||'');
      const s=!hs||MSS[id]?.has(v);
      o.className='ms-opt'+(s?' sel':'');
      o.querySelector('.ms-chk').textContent=s?'✓':'';
    });
    const cl=drop.querySelector('.ms-cl');
    if(hs&&!cl){const d=document.createElement('div');d.className='ms-cl';d.textContent='Limpar seleção';d.onclick=()=>{msToggle(id,'__all__');refreshMS(id);renderPage(id.split('_').pop());};drop.appendChild(d);}
    else if(!hs&&cl)cl.remove();
  }
  // Mesmo motivo do `rqb`: todo caminho que mexe na seleção termina aqui, inclusive o
  // das telas que repintam só a si mesmas (`cb` próprio).
  const pg=btn&&btn.dataset&&btn.dataset.page;
  if(pg)_syncLimparTudo(pg);
}

// Ícone + abertura do SharpenCal nos inputs de período (o indicador nativo some no CSS)
function _calSVG(){return '<svg width="13" height="13" viewBox="0 0 15 15" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="1.5" y="2.5" width="12" height="11" rx="2"/><path d="M1.5 6.5h12"/><path d="M4.5 1v3"/><path d="M10.5 1v3"/></svg>';}
function abrirCalFiltro(id){
  const inp=document.getElementById(id);
  if(!inp||!window.SharpenCal)return;
  SharpenCal.abrir(inp,inp.value,v=>{inp.value=v;inp.dispatchEvent(new Event('change',{bubbles:true}));},{saida:'iso'});
}
// ── Peças da barra de filtros ───────────────────────────────────────────────
// Extraídas na s317. A Base Completa monta UMA barra só (período + eixos + desfecho +
// faixas + busca) e precisava dos mesmos grupos que as outras telas usam — copiar o
// markup criaria dois períodos que divergem no primeiro ajuste. Toda página segue
// chamando `buildFilters`; ninguém redesenhou nada.
function _grupoPeriodo(p){
  const st=gfs(p);
  const isAll=st.qd===0&&!st.qt&&!st.df&&!st.dt;
  return`    <div class="filter-group">
      <div class="filter-label">Período</div>
      <div class="date-row">
        <span class="shcal-datewrap"><input type="date" id="df_f_${p}" value="${st.df}" onchange="setDateF('${p}','f',this.value)"><button type="button" class="shcal-databtn" title="Abrir calendário" aria-label="Abrir calendário" onclick="abrirCalFiltro('df_f_${p}')">${_calSVG()}</button></span>
        <span class="date-sep">→</span>
        <span class="shcal-datewrap"><input type="date" id="df_t_${p}" value="${st.dt}" onchange="setDateF('${p}','t',this.value)"><button type="button" class="shcal-databtn" title="Abrir calendário" aria-label="Abrir calendário" onclick="abrirCalFiltro('df_t_${p}')">${_calSVG()}</button></span>
      </div>
      <div class="quick-btns">
        <button class="qbtn ${st.qt==='hoje'?'active':''}" data-qt="hoje" onclick="setQuickType('${p}','hoje')">Hoje</button>
        <button class="qbtn ${st.qt==='wtd'?'active':''}" data-qt="wtd" onclick="setQuickType('${p}','wtd')">WTD</button>
        <button class="qbtn ${st.qt==='mtd'?'active':''}" data-qt="mtd" onclick="setQuickType('${p}','mtd')">MTD</button>
        <button class="qbtn ${st.qt==='ytd'?'active':''}" data-qt="ytd" onclick="setQuickType('${p}','ytd')">YTD</button>
        <button class="qbtn ${st.qd===7?'active':''}" data-days="7" onclick="setQuick('${p}',7)">7d</button>
        <button class="qbtn ${st.qd===30?'active':''}" data-days="30" onclick="setQuick('${p}',30)">30d</button>
        <button class="qbtn ${st.qd===90?'active':''}" data-days="90" onclick="setQuick('${p}',90)">90d</button>
        <button class="qbtn ${isAll?'active':''}" data-all="1" onclick="clearDate('${p}')">Tudo</button>
      </div>
      <div class="day-nav" id="dayNav_${p}" style="display:${st.qt==='hoje'?'flex':'none'}">
        <button class="day-nav-arrow" onclick="navDay('${p}',-1)" aria-label="Dia anterior">&#9664;</button>
        <span class="day-nav-label" id="dayNavLbl_${p}">${_dayNavLabel(st.dayOff||0)}</span>
        <button class="day-nav-arrow" id="dayNavFwd_${p}" onclick="navDay('${p}',1)" aria-label="Próximo dia"${(st.dayOff||0)>=0?' disabled':''}>&#9654;</button>
      </div>
      <div class="day-nav" id="monthNav_${p}" style="display:${st.qt==='mtd'?'flex':'none'}">
        <button class="day-nav-arrow" onclick="navMonth('${p}',-1)" aria-label="Mês anterior">&#9664;</button>
        <span class="day-nav-label" id="monthNavLbl_${p}">${_monthNavLabel(st.monthOff||0)}</span>
        <button class="day-nav-arrow" id="monthNavFwd_${p}" onclick="navMonth('${p}',1)" aria-label="Próximo mês"${(st.monthOff||0)>=0?' disabled':''}>&#9654;</button>
      </div>
    </div>`;
}
// Os quatro eixos de recorte da carteira. `cb` deixa a tela mandar quem repinta — a
// Base Completa repinta só a si mesma; o resto cai no renderPage debounced.
function _grupoEsporte(p,sports,cb){return`<div class="filter-group"><div class="filter-label">Esporte</div>${buildMS('sp_'+p,sports,'Todos os esportes',p,cb||'')}</div>`;}
function _grupoCasa(p,casas,cb){return`<div class="filter-group"><div class="filter-label">Casa</div>${buildMS('ca_'+p,casas,'Todas as casas',p,cb||'',true)}</div>`;}
function _grupoTipster(p,tipsters,cb){return tipsters?`<div class="filter-group"><div class="filter-label">Tipster</div>${buildMS('ti_'+p,tipsters,'Todos os tipsters',p,cb||'')}</div>`:'';}
// Operador só aparece para quem supervisiona mais de um — dono solo não tem esse eixo.
// Lê `_LISTAS.operadores` (DADOS ∪ DADOS_ABERTAS), como os outros quatro eixos: operador
// que só tem aposta em aberto existe e precisa aparecer.
// Limite conhecido: é o único eixo cuja EXISTÊNCIA do grupo depende do dado. Se no
// primeiro paint havia um operador só, o grupo não é pintado e o `msRepintar` não tem
// onde escrever — o 2º operador aparece no próximo boot, não na mesma sessão.
function _grupoOperador(p,cb){
  const ops=_LISTAS.operadores;
  return ops.length>1?`<div class="filter-group"><div class="filter-label">Operador</div>${buildMS('op_'+p,ops,'Todos os operadores',p,cb||'')}</div>`:'';
}

// ── "Limpar tudo" (s374, sugestão do tester João) ───────────────────────────
// Ele existia só na Base Completa, e quem recortava a Visão Geral por três eixos tinha
// de desfazer um por um. Aqui ele é peça da BARRA, então toda tela que monta a barra o
// ganha de uma vez: copiar o botão tela a tela criaria N botões que divergem no
// primeiro ajuste (a lição da s317).
//
// O botão só aparece com filtro LIGADO, como na Base Completa: botão morto numa tela
// limpa é ruído, e a tela já nasce sem recorte.
//
// Período PADRÃO por página. "Tudo" em quase todas; a tela de Custos nasce em MTD de
// propósito (é de fechamento mensal, e "Tudo" não fecha mês nenhum), então limpar ali é
// voltar ao MÊS, não ao vazio. Sem isto, o botão levaria a tela a um estado que ela
// nunca teve ao abrir.
const _PERIODO_PADRAO={custos_v2:'mtd'};
// Telas com filtro LOCAL (fora dos eixos da barra) registram aqui como perguntar se ele
// está ligado e como zerá-lo. Sem esse registro o botão limparia metade e ainda assim
// diria "Limpar tudo", e rótulo que mente é pior que botão que falta.
const LIMPAR_EXTRA={};
// Os eixos da página saem do próprio `MSS` (`sp_`, `ca_`, `ti_`, `op_`, `fo_`, `pa_`…).
// Lista fixa por página envelheceria calada no dia em que uma tela ganhasse um eixo.
// O prefixo de DUAS letras está no padrão de propósito: com `endsWith('_'+p)` a página
// `tipster` levaria junto o `ca_custos_tipster`, que é de outra tela. Nome de página
// aninhado em nome de página existe aqui (`custos`, `custos_tipster`, `custos_v2`).
function _eixosDaPagina(p){const re=new RegExp('^[a-z]{2}_'+p+'$');return Object.keys(MSS).filter(id=>re.test(id));}
function _periodoLigado(p){
  const st=gfs(p);
  const padrao=_PERIODO_PADRAO[p]||'';
  if(padrao)return st.qt!==padrao||st.qd>0||(st.monthOff||0)!==0;
  return !!(st.qd||st.qt||st.df||st.dt);
}
function temFiltroAtivo(p){
  if(_periodoLigado(p))return true;
  if(_eixosDaPagina(p).some(id=>MSS[id]&&MSS[id].size>0))return true;
  const ex=LIMPAR_EXTRA[p];
  return !!(ex&&ex.ativo&&ex.ativo());
}
// Mostra/esconde o botão. `hidden` sozinho não basta: o wrapper é `.filter-group`, que é
// `display:flex`, e display próprio VENCE o atributo (por isso o CSS traz o
// `[hidden]{display:none}` explícito).
function _syncLimparTudo(p){
  const el=document.getElementById('limparWrap_'+p);
  if(el)el.hidden=!temFiltroAtivo(p);
}
// UM repaint só no fim: limpar quatro eixos com repaint em cada um pintaria a tela
// quatro vezes, e a primeira (com o recorte pela metade) é a que o olho pega.
function limparFiltrosPagina(p){
  _eixosDaPagina(p).forEach(id=>{
    if(!MSS[id]||!MSS[id].size)return;
    msToggle(id,'__all__');
    refreshMS(id);
  });
  const ex=LIMPAR_EXTRA[p];
  if(ex&&ex.limpar)ex.limpar();
  const padrao=_PERIODO_PADRAO[p];
  if(padrao)setQuickType(p,padrao);else clearDate(p);   // os dois já repintam (debounced)
  _syncLimparTudo(p);
}
function _grupoLimpar(p){
  return`<div class="filter-group filters__limpar" id="limparWrap_${p}"${temFiltroAtivo(p)?'':' hidden'}>
      <button type="button" class="apf-limpar" onclick="limparFiltrosPagina('${p}')">Limpar tudo</button>
    </div>`;
}

function buildFilters(p,sports,casas,tipsters){
  return`<div class="filters">
${_grupoPeriodo(p)}
    ${_grupoEsporte(p,sports)}
    ${_grupoCasa(p,casas)}
    ${_grupoTipster(p,tipsters)}
    ${_grupoOperador(p)}
    ${_grupoLimpar(p)}
  </div>`;
}

// Barra de filtros SEM o grupo Período — usada pela tela "Em Aberto".
// Aposta em aberto aponta para o FUTURO: um recorte "últimos 30 dias" esconderia
// justamente o jogo de amanhã, que é o que a tela existe para mostrar. Como esta
// barra nunca escreve df/dt/qd, o gfs('abertas') fica zerado e o corte por data de
// filtrarAbertas() nunca dispara — a página vê sempre TODA a exposição viva.
function buildFiltersSemData(p,sports,casas,tipsters){
  return`<div class="filters">
    ${_grupoEsporte(p,sports)}
    ${_grupoCasa(p,casas)}
    ${_grupoTipster(p,tipsters)}
    ${_grupoOperador(p)}
    ${_grupoLimpar(p)}
  </div>`;
}
