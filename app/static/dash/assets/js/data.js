// FONTE DE DADOS: servido pelo próprio Planilhador (mesma origem) → lê o Postgres,
// filtrado pelo login. Substitui o Apps Script/planilha (que segue vivo como backup
// congelado no GitHub Pages). Mesmo contrato {ok,data,builtAt,count} do Code.gs.
const APPS_SCRIPT_URL="/dashboard/data";
const BASE_BANK=100000;
// ── Escape HTML — segurança contra stored-XSS ────────────────────────────────
// Todo dado textual vindo do feed/usuário (descrição, aposta, tipster, parceiro,
// conta, fornecedor, casa, esporte, mercado, operador, nome…) DEVE passar por esc()
// antes de entrar num template que vira innerHTML ou dentro de um atributo HTML.
// Converte para string e escapa os 5 caracteres perigosos (& primeiro, senão duplica).
// null/undefined viram string vazia. Números/markup estático NÃO precisam.
function esc(v){
  if(v==null)return'';
  return String(v)
    .replace(/&/g,'&amp;')
    .replace(/</g,'&lt;')
    .replace(/>/g,'&gt;')
    .replace(/"/g,'&quot;')
    .replace(/'/g,'&#39;');
}
// Mapa de ícones das casas (favicon via Google S2)
const CASA_ICONS={
  '7K':'https://www.google.com/s2/favicons?sz=128&domain=7k.bet.br',
  'Bateu':'https://www.google.com/s2/favicons?sz=128&domain=bateu.bet.br',
  // Domínios confirmados pelo Feca (as três que faltavam em TODOS os mapas).
  'Aposta1':'https://www.google.com/s2/favicons?sz=128&domain=aposta1.bet.br',
  'Bet do Milhão':'https://www.google.com/s2/favicons?sz=128&domain=milhao.bet.br',
  'Bingoplus':'https://www.google.com/s2/favicons?sz=128&domain=bingoplus.bet.br',
  'Bet365':'https://www.google.com/s2/favicons?sz=128&domain=bet365.com',
  'Betano':'https://www.google.com/s2/favicons?sz=128&domain=betano.com',
  'Betao':'https://www.google.com/s2/favicons?sz=128&domain=betao.bet.br',
  'Betão':'https://www.google.com/s2/favicons?sz=128&domain=betao.bet.br',
  // Motor Rogue (s335), irma do Betao e da 7Games (que ja estavam aqui). Sem esta
  // linha o favicon da R7 caia no globo generico.
  'R7':'https://www.google.com/s2/favicons?sz=128&domain=r7.bet.br',
  'Betboom':'https://www.google.com/s2/favicons?sz=128&domain=betboom.bet.br',
  // 3a casa BetBy (s336). Ja havia 86 bilhetes em `Blaze` na base, capturados por
  // print — sem esta linha o favicon deles caia no globo generico.
  'Blaze':'https://www.google.com/s2/favicons?sz=128&domain=blaze.bet.br',
  // 4a casa BetBy (s391).
  'Betpanda':'https://www.google.com/s2/favicons?sz=128&domain=betpandacasino.io',
  // 5a e 6a casas BetBy (s393).
  'Betfury':'https://www.google.com/s2/favicons?sz=128&domain=betfury.com',
  'Duel':'https://www.google.com/s2/favicons?sz=128&domain=duel.com',
  // 7a casa BetBy (s395).
  'Betcoin':'https://www.google.com/s2/favicons?sz=128&domain=betcoin.ag',
  // 8a casa BetBy (s470).
  'Roobet':'https://www.google.com/s2/favicons?sz=128&domain=roobet.com',
  // 6a casa Altenar (s395).
  'Betrebels':'https://www.google.com/s2/favicons?sz=128&domain=betrebels.gr',
  // 7a casa Altenar (s402).
  'BetMartini':'https://www.google.com/s2/favicons?sz=128&domain=betmartini.com',
  // 8a casa Altenar (s403).
  'Vavada':'https://www.google.com/s2/favicons?sz=128&domain=vavada.com',
  // 9a casa Altenar (s404). Dominio canonico, nao o espelho numerado.
  'Kikobet':'https://www.google.com/s2/favicons?sz=128&domain=kikobet.com',
  'Tornadobet':'https://www.google.com/s2/favicons?sz=128&domain=tornadobet.com',
  'Sportaza':'https://www.google.com/s2/favicons?sz=128&domain=sportaza.com',
  // Plataforma propria (s391).
  'DEX Sport':'https://www.google.com/s2/favicons?sz=128&domain=dexsport.io',
  'Shuffle':'https://www.google.com/s2/favicons?sz=128&domain=shuffle.com',
  '1win':'https://www.google.com/s2/favicons?sz=128&domain=1win.io',
  'Vave':'https://www.google.com/s2/favicons?sz=128&domain=vave.com',
  '20bet':'https://www.google.com/s2/favicons?sz=128&domain=20bet.com',
  'Ivibet':'https://www.google.com/s2/favicons?sz=128&domain=ivibet.com',   // s487, ensino #14 e #15
  'Sportsbet.io':'https://www.google.com/s2/favicons?sz=128&domain=sportsbet.io',
  'Stake.com':'https://www.google.com/s2/favicons?sz=128&domain=stake.com',
  'Thunderpick':'https://www.google.com/s2/favicons?sz=128&domain=thunderpick.io',
  '3et':'https://www.google.com/s2/favicons?sz=128&domain=3et.com',
  'Cloudbet':'https://www.google.com/s2/favicons?sz=128&domain=cloudbet.com',
  // Soh Props - Nômade (26/10/2026). A 99play não publica favicon que o Google leia e cai no
  // globo até publicar. A CopaWin estava em `copawnbr.com`, sem favicon; o recon da s451
  // (12/11/2026) a mediu em `wncopa.com`.
  'Win.Bet':'https://www.google.com/s2/favicons?sz=128&domain=win.bet',
  'CopaWin':'https://www.google.com/s2/favicons?sz=128&domain=wncopa.com',
  'Oddsturbo':'https://www.google.com/s2/favicons?sz=128&domain=oddsturbo.com',   // s473
  'Chute da Sorte':'https://www.google.com/s2/favicons?sz=128&domain=br-chutedasorte.com',   // s473, veio pelo ensino
  'Superscore':'https://www.google.com/s2/favicons?sz=128&domain=superscore.pro',   // s474, espelho da Chute da Sorte (ensino)
  'Superbeteiros':'https://www.google.com/s2/favicons?sz=128&domain=superbeteiros.com',   // s474, plataforma OddsIQ (ensino)
  'Deu Sorte':'https://www.google.com/s2/favicons?sz=128&domain=deusorte.bet',   // s475, plataforma própria (ensino #6)
  'GiroCerto':'https://www.google.com/s2/favicons?sz=128&domain=girocerto.fun',   // s455
  'Betako':'https://www.google.com/s2/favicons?sz=128&domain=betako.space',   // s492, ensino #16
  'Epicbet':'https://www.google.com/s2/favicons?sz=128&domain=epicbet.com',   // s462
  'Vem com Sorte':'https://www.google.com/s2/favicons?sz=128&domain=vemcomsorte.com',   // s467
  '99play':'https://www.google.com/s2/favicons?sz=128&domain=99play.io',
  'Velvetspin':'https://www.google.com/s2/favicons?sz=128&domain=velvetspin.io',   // s473, veio pelo ensino
  'Betbluff':'https://www.google.com/s2/favicons?sz=128&domain=betbluff10.io',   // s474, veio pelo ensino
  'Betaro Bet':'https://www.google.com/s2/favicons?sz=128&domain=betarobet.com',   // s480, veio pelo ensino
  'Craque VIP':'https://www.google.com/s2/favicons?sz=128&domain=craque.vip',   // s481, ensino #10
  'Acerta Gol':'https://www.google.com/s2/favicons?sz=128&domain=acertagol.vip',   // s481, ensino #11
  'Jogano':'https://www.google.com/s2/favicons?sz=128&domain=jogano.net',   // s484, ensino #12
  'Weiss':'https://www.google.com/s2/favicons?sz=128&domain=weiss.bet',   // s486, ensino #13
  'Faz1bet':'https://www.google.com/s2/favicons?sz=128&domain=faz1.bet.br',
  'MyStake':'https://www.google.com/s2/favicons?sz=128&domain=mystake.bet',
  'Jack':'https://www.google.com/s2/favicons?sz=128&domain=jack.com',
  'GoldenBet':'https://www.google.com/s2/favicons?sz=128&domain=goldenbet.com',
  'Locasbet':'https://www.google.com/s2/favicons?sz=128&domain=locas.bet',
  'DonBet':'https://www.google.com/s2/favicons?sz=128&domain=donbet.com',
  'Polymarket':'https://www.google.com/s2/favicons?sz=128&domain=polymarket.com',
  'Kalshi':'https://www.google.com/s2/favicons?sz=128&domain=kalshi.com',
  // s372: `betboo.com` → `betboo.bet.br` (operação regulada), ao entrar na captura. Os dois
  // devolvem o MESMO ícone (sha256 idêntico, 791 bytes) — o visual não muda.
  'Betboo':'https://www.google.com/s2/favicons?sz=128&domain=betboo.bet.br',
  'Betbra':'https://www.google.com/s2/favicons?sz=128&domain=betbra.bet.br',
  'BETesporte':'https://www.google.com/s2/favicons?sz=128&domain=betesporte.bet.br',
  'Betfair':'https://www.google.com/s2/favicons?sz=128&domain=betfair.com',
  'Betfast':'https://www.google.com/s2/favicons?sz=128&domain=betfast.bet.br',
  'Betfusion':'https://www.google.com/s2/favicons?sz=128&domain=betfusion.bet.br',
  'BetMGM':'https://www.google.com/s2/favicons?sz=128&domain=betmgm.bet.br',
  'Betnacional':'https://www.google.com/s2/favicons?sz=128&domain=betnacional.com',
  'Betpontobet':'https://www.google.com/s2/favicons?sz=128&domain=bet.com.br',
  // Casa nova da base do Grego Tips - VIP (s325). Domínio MEDIDO no link que ele
  // postou no canal (`www.betsson.bet.br`), não deduzido do nome.
  'Betsson':'https://www.google.com/s2/favicons?sz=128&domain=betsson.bet.br',
  'Bolsa de Aposta':'https://www.google.com/s2/favicons?sz=128&domain=bolsadeaposta.bet.br',
  'Casa de Apostas':'https://www.google.com/s2/favicons?sz=128&domain=casadeapostas.com',
  'Donald Bet':'https://www.google.com/s2/favicons?sz=128&domain=donald.bet.br',
  'Esportes da Sorte':'https://www.google.com/s2/favicons?sz=128&domain=esportesdasorte.com',
  'Esportiva':'https://www.google.com/s2/favicons?sz=128&domain=esportiva.bet.br',
  'Estrela Bet':'https://www.google.com/s2/favicons?sz=128&domain=estrelabet.com',
  'Fulltbet':'https://www.google.com/s2/favicons?sz=128&domain=fulltbet.bet.br',
  'KTO':'https://www.google.com/s2/favicons?sz=128&domain=kto.com',
  'Lance de Sorte':'https://www.google.com/s2/favicons?sz=128&domain=lancedesorte.bet.br',
  'Liderbet':'https://www.google.com/s2/favicons?sz=128&domain=lider.bet.br',
  'MatchBook':'https://www.google.com/s2/favicons?sz=128&domain=matchbook.com',
  'MultiBet':'https://www.google.com/s2/favicons?sz=128&domain=multi.bet.br',
  'Novibet':'https://www.google.com/s2/favicons?sz=128&domain=novibet.com',
  '1xBet':'https://www.google.com/s2/favicons?sz=128&domain=1xbet.com',
  // Espelhos da 1xBet (s391).
  'SapphireBet':'https://www.google.com/s2/favicons?sz=128&domain=sbethub2365.com',
  'PariPesa':'https://www.google.com/s2/favicons?sz=128&domain=paripesa.com',
  'Megapari':'https://www.google.com/s2/favicons?sz=128&domain=megapari.com',
  '1xBit':'https://www.google.com/s2/favicons?sz=128&domain=1xbit.com',
  'MelBet':'https://www.google.com/s2/favicons?sz=128&domain=melbet.com',
  // Faltavam SÓ aqui (os outros dois mapas já tinham) — o dash caía no fallback.
  'Aposta Ganha':'https://www.google.com/s2/favicons?sz=128&domain=apostaganha.bet.br',
  'Pagol':'https://www.google.com/s2/favicons?sz=128&domain=pagol.bet.br',
  'Pinnacle':'https://www.google.com/s2/favicons?sz=128&domain=pinnacle.com',
  'PixBet':'https://www.google.com/s2/favicons?sz=128&domain=pix.bet.br',
  // Antiga "Rei do Pitaco" — grafia unificada no banco na s270.
  'Pitaco':'https://www.google.com/s2/favicons?sz=128&domain=pitaco.bet.br',
  'SportingBet':'https://www.google.com/s2/favicons?sz=128&domain=sportingbet.bet.br',
  'Stake':'https://www.google.com/s2/favicons?sz=128&domain=stake.bet.br',
  // Casas novas da base do PassaTips VIP (s272) — caixa conferida no site de cada uma.
  'Betvip':'https://www.google.com/s2/favicons?sz=128&domain=betvip.bet.br',
  'Suprema Bet':'https://www.google.com/s2/favicons?sz=128&domain=suprema.bet.br',
  'Superbet':'https://www.google.com/s2/favicons?sz=128&domain=superbet.com',
  'Tivo':'https://www.google.com/s2/favicons?sz=128&domain=tivo.bet.br',
  'VaideBet':'https://www.google.com/s2/favicons?sz=128&domain=vaidebet.bet.br',
  'Jonbet':'https://www.google.com/s2/favicons?sz=128&domain=jonbet.bet.br',
  // Casas só do Planilhador (antes faltavam aqui → favicon quebrado no dashboard):
  'Vitória Bet':'https://www.google.com/s2/favicons?sz=128&domain=vitoriabet.bet',
  'KingPanda':'https://www.google.com/s2/favicons?sz=128&domain=kingpanda.bet.br',
  'Lottu':'https://www.google.com/s2/favicons?sz=128&domain=lottu.bet.br',
  'Jogo de Ouro':'https://www.google.com/s2/favicons?sz=128&domain=jogodeouro.bet.br',
  // ⚠ Betpix365 ≠ PixBet (casas diferentes, domínios diferentes)
  'Betpix365':'https://www.google.com/s2/favicons?sz=128&domain=betpix365.bet.br',
  // Casas da base do Soh Props - Vip (s316). Domínio MEDIDO, não deduzido: o
  // `.bet.br` trunca o nome uma hora sim (`SeguroBet`→`seguro`, `BravoBet`→`bravo`,
  // `VeraBet`→`vera`, `Br4bet`→`br4`) e outra não (`betgo`, `goldebet`, `bandbet`).
  // Cada um respondeu 200 e o S2 devolveu ícone de MARCA — conferido contra o hash
  // do globo genérico e a olho. `4Play`, `Apostou`, `BRBet` e `Mcgames` já existiam
  // no banco de outras bases e nunca tinham entrado aqui: vinham caindo no globo.
  // ⚠ `Outra` fica DE FORA de propósito — é a casa fictícia das linhas sem casa,
  //   e ela deve cair na inicial mesmo, senão finge ser uma casa de verdade.
  '4Play':'https://www.google.com/s2/favicons?sz=128&domain=4play.bet.br',
  '7Games':'https://www.google.com/s2/favicons?sz=128&domain=7games.bet.br',
  'ApostaMax':'https://www.google.com/s2/favicons?sz=128&domain=apostamax.bet.br',
  'Apostou':'https://www.google.com/s2/favicons?sz=128&domain=apostou.bet.br',
  'BandBet':'https://www.google.com/s2/favicons?sz=128&domain=bandbet.bet.br',
  'BetGo':'https://www.google.com/s2/favicons?sz=128&domain=betgo.bet.br',
  'Br4bet':'https://www.google.com/s2/favicons?sz=128&domain=br4.bet.br',
  'BRBet':'https://www.google.com/s2/favicons?sz=128&domain=brbet.bet.br',
  'BravoBet':'https://www.google.com/s2/favicons?sz=128&domain=bravo.bet.br',
  'F12':'https://www.google.com/s2/favicons?sz=128&domain=f12.bet.br',
  'GoldeBet':'https://www.google.com/s2/favicons?sz=128&domain=goldebet.bet.br',
  'Lotogreen':'https://www.google.com/s2/favicons?sz=128&domain=lotogreen.bet.br',
  'Mcgames':'https://www.google.com/s2/favicons?sz=128&domain=mcgames.bet.br',
  'SeguroBet':'https://www.google.com/s2/favicons?sz=128&domain=seguro.bet.br',
  'Sortenabet':'https://www.google.com/s2/favicons?sz=128&domain=sortenabet.bet.br',
  'VBet':'https://www.google.com/s2/favicons?sz=128&domain=vbet.bet.br',
  'VeraBet':'https://www.google.com/s2/favicons?sz=128&domain=vera.bet.br',
  'Versus':'https://www.google.com/s2/favicons?sz=128&domain=versus.bet.br',
  'Vupi':'https://www.google.com/s2/favicons?sz=128&domain=vupi.bet.br',
};
// Mapa de domínios para chips de casa (favicon via favicon())
// Para produção offline/nítida: substituir favicon() por assets/casas/NOME.png
const HOUSE_DOMAIN={
  '7K':'7k.bet.br',
  'Bateu':'bateu.bet.br',
  'Aposta1':'aposta1.bet.br','Bet do Milhão':'milhao.bet.br','Bingoplus':'bingoplus.bet.br',
  'Bet365':'bet365.com',
  'Betano':'betano.com',
  'Betao':'betao.bet.br',
  'Betão':'betao.bet.br',
  'R7':'r7.bet.br',
  'Betboom':'betboom.bet.br',
  'Blaze':'blaze.bet.br',
  'Betpanda':'betpandacasino.io',
  'Betfury':'betfury.com',
  'Duel':'duel.com',
  'Betcoin':'betcoin.ag',
  'Roobet':'roobet.com',
  'Betrebels':'betrebels.gr',
  'BetMartini':'betmartini.com',
  'Vavada':'vavada.com',
  'Kikobet':'kikobet.com',
  'Tornadobet':'tornadobet.com',
  'Sportaza':'sportaza.com',
  'DEX Sport':'dexsport.io',
  'Shuffle':'shuffle.com',
  '1win':'1win.io',
  'Vave':'vave.com',
  '20bet':'20bet.com',
  'Ivibet':'ivibet.com',   // s487, espelho da Vave
  'Sportsbet.io':'sportsbet.io',
  'Stake.com':'stake.com',
  'Thunderpick':'thunderpick.io',
  '3et':'3et.com',
  'Cloudbet':'cloudbet.com',
  'Win.Bet':'win.bet',         // Soh Props - Nômade (26/10/2026)
  'CopaWin':'wncopa.com',
  'GiroCerto':'girocerto.fun',   // s455, domínio medido no recon
  'Betako':'betako.space',   // s492, espelho da GiroCerto
  'Oddsturbo':'oddsturbo.com',   // s473, domínio do recon
  'Chute da Sorte':'br-chutedasorte.com',   // s473, domínio da gravação de ensino
  'Superscore':'superscore.pro',   // s474, domínio da gravação de ensino #3
  'Superbeteiros':'superbeteiros.com',   // s474, domínio da gravação de ensino #4
  'Deu Sorte':'deusorte.bet',   // s475, domínio da gravação de ensino #6
  'Epicbet':'epicbet.com',       // s462, domínio medido no recon
  'Vem com Sorte':'vemcomsorte.com',   // s467, domínio medido no recon
  '99play':'99play.io',
  'Velvetspin':'velvetspin.io',   // s473, domínio da gravação de ensino
  'Betbluff':'betbluff10.io',   // s474, domínio da gravação de ensino (espelho numerado)
  'Betaro Bet':'betarobet.com',   // s480, domínio da gravação de ensino (pacote #9)
  'Craque VIP':'craque.vip',   // s481, domínio da gravação de ensino (pacote #10)
  'Acerta Gol':'acertagol.vip',   // s481, domínio da gravação de ensino (pacote #11)
  'Jogano':'jogano.net',   // s484, domínio da gravação de ensino (pacote #12)
  'Weiss':'weiss.bet',   // s486, domínio da gravação de ensino (pacote #13)
  'Faz1bet':'faz1.bet.br',   // grafia unificada no banco (s284); a s204 elegera 'Faz1Bet',
                             // mas imports posteriores viraram a maioria e a marca escreve minúsculo
  'MyStake':'mystake.bet',     // 4ª casa BetConstruct (s392)
  'Jack':'jack.com',           // 5ª casa BetConstruct, espelho da MyStake (s424)
  'GoldenBet':'goldenbet.com', // 6ª casa BetConstruct, espelho da MyStake (s436)
  'DonBet':'donbet.com',       // 8ª casa BetConstruct, espelho da MyStake (s476, ensino #7)
  'Locasbet':'locas.bet',      // 7ª casa BetConstruct, espelho da MyStake (s437); o fixo da marca
  'Polymarket':'polymarket.com',
  'Kalshi':'kalshi.com',       // s435: casa por API, irmã da Polymarket
  'Betboo':'betboo.bet.br',   // s372 — regulada, ao entrar na captura (era betboo.com)
  'Betbra':'betbra.bet.br',
  'BETesporte':'betesporte.bet.br',
  'Betfair':'betfair.com',
  'Betfast':'betfast.bet.br',
  'Betfusion':'betfusion.bet.br',
  'BetMGM':'betmgm.bet.br',
  'Betnacional':'betnacional.com',
  'Betpontobet':'betpontobet.bet.br',
  'Betsson':'betsson.bet.br',          // s325 — ver CASA_ICONS acima
  'Bolsa de Aposta':'bolsadeaposta.bet.br',
  'Casa de Apostas':'casadeapostas.com',
  'Donald Bet':'donald.bet.br',
  'Esportes da Sorte':'esportesdasorte.com',
  'Esportiva':'esportiva.bet.br',
  'Estrela Bet':'estrelabet.com',
  'Fulltbet':'fulltbet.bet.br',
  'KTO':'kto.com',
  'Lance de Sorte':'lancedesorte.bet.br',
  'Liderbet':'lider.bet.br',
  'MatchBook':'matchbook.com',
  'MultiBet':'multi.bet.br',
  'Novibet':'novibet.com',
  '1xBet':'1xbet.com',
  'SapphireBet':'sbethub2365.com',
  'PariPesa':'paripesa.com',
  'Megapari':'megapari.com',
  '1xBit':'1xbit.com',
  'MelBet':'melbet.com',
  'Aposta Ganha':'apostaganha.bet.br','Pagol':'pagol.bet.br',   // faltavam só aqui
  'Pinnacle':'pinnacle.com',
  'PixBet':'pix.bet.br',
  'Pitaco':'pitaco.bet.br',
  'SportingBet':'sportingbet.bet.br',
  'Stake':'stake.bet.br',
  // Casas novas da base do PassaTips VIP (s272).
  'Betvip':'betvip.bet.br','Suprema Bet':'suprema.bet.br',
  'Superbet':'superbet.com',
  'Tivo':'tivo.bet.br',
  'VaideBet':'vaidebet.bet.br',
  'Jonbet':'jonbet.bet.br',
  // Casas só do Planilhador (antes faltavam aqui → casaDomain() devolvia '' → favicon quebrado):
  'Vitória Bet':'vitoriabet.bet',
  'KingPanda':'kingpanda.bet.br',
  'Lottu':'lottu.bet.br',
  'Jogo de Ouro':'jogodeouro.bet.br',
  'Betpix365':'betpix365.bet.br',
  // Casas da base do Soh Props - Vip (s316). Domínio MEDIDO, não deduzido: o
  // `.bet.br` trunca o nome uma hora sim (`SeguroBet`→`seguro`, `BravoBet`→`bravo`,
  // `VeraBet`→`vera`, `Br4bet`→`br4`) e outra não (`betgo`, `goldebet`, `bandbet`).
  // Cada um respondeu 200 e o S2 devolveu ícone de MARCA — conferido contra o hash
  // do globo genérico e a olho. `4Play`, `Apostou`, `BRBet` e `Mcgames` já existiam
  // no banco de outras bases e nunca tinham entrado aqui: vinham caindo no globo.
  // ⚠ `Outra` fica DE FORA de propósito — é a casa fictícia das linhas sem casa,
  //   e ela deve cair na inicial mesmo, senão finge ser uma casa de verdade.
  '4Play':'4play.bet.br',
  '7Games':'7games.bet.br',
  'ApostaMax':'apostamax.bet.br',
  'Apostou':'apostou.bet.br',
  'BandBet':'bandbet.bet.br',
  'BetGo':'betgo.bet.br',
  'Br4bet':'br4.bet.br',
  'BRBet':'brbet.bet.br',
  'BravoBet':'bravo.bet.br',
  'F12':'f12.bet.br',
  'GoldeBet':'goldebet.bet.br',
  'Lotogreen':'lotogreen.bet.br',
  'Mcgames':'mcgames.bet.br',
  'SeguroBet':'seguro.bet.br',
  'Sortenabet':'sortenabet.bet.br',
  'VBet':'vbet.bet.br',
  'VeraBet':'vera.bet.br',
  'Versus':'versus.bet.br',
  'Vupi':'vupi.bet.br',
};
const MESES=['Janeiro','Fevereiro','Março','Abril','Maio','Junho','Julho','Agosto','Setembro','Outubro','Novembro','Dezembro'];
const MESES_CURTOS=['Jan','Fev','Mar','Abr','Mai','Jun','Jul','Ago','Set','Out','Nov','Dez'];
const TC_COLORS=['#2BC07E','#2E8BFF','#E0A21A','#7FB2FF','#E5524B','#4FC79A','#D6A45A','#4DA3FF','#5E6775','#AEB7C2','#95A1B0','#1E7CF0','#D6A45A','#2BC07E','#2E8BFF'];

// Mapa de emojis por chave de esporte — fallback universal: 🏅
const SPORT_EMOJI={
  futebol:'⚽', basquete:'🏀', tenis:'🎾', mma:'🥊', f1:'🏎️',
  nfl:'🏈', nhl:'🏒', baseball:'⚾', volei:'🏐', handbol:'🤾',
  dardos:'🎯', esports:'🎮', multiplos:'🔗', peixe:'🐟',
  snooker:'🎱', golf:'⛳', rugby:'🏉', badminton:'🏸',
};
// Sport SVG icons — minimal line style
const SPORT_SVG={
  futebol:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="8" cy="8" r="6.2"/><polygon points="8,4.5 9.8,6.2 9.2,8.4 6.8,8.4 6.2,6.2" stroke-width="1.2"/><line x1="8" y1="1.8" x2="8" y2="4.5"/><line x1="13.4" y1="5.2" x2="9.8" y2="6.2"/><line x1="11.6" y1="12.5" x2="9.2" y2="8.4"/><line x1="4.8" y1="12.5" x2="6.8" y2="8.4"/><line x1="2.6" y1="5.2" x2="6.2" y2="6.2"/></svg>`,
  basquete:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><circle cx="8" cy="8" r="6.2"/><path d="M8 1.8 Q11.5 8 8 14.2"/><path d="M8 1.8 Q4.5 8 8 14.2"/><line x1="1.8" y1="8" x2="14.2" y2="8"/></svg>`,
  tenis:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="8" cy="8" r="6.2"/><path d="M3.2 11.8 Q8 6 12.8 11.8"/><path d="M3.2 4.2 Q8 10 12.8 4.2"/></svg>`,
  mma:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12 L4 8 Q4 5 7 5 L9 5 Q11 5 12 7 L13 9"/><path d="M4 8 L7 8"/><circle cx="11" cy="4.5" r="1.5"/></svg>`,
  f1:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M1.5 10 L3 9 L5 9.5 L8 8 L12 8.5 L14.5 7.5"/><path d="M5 9.5 L5 11.5 Q5 12 5.5 12 L10.5 12 Q11 12 11 11.5 L11 10 L8 8"/><circle cx="5.5" cy="12.5" r="1" fill="currentColor" stroke="none"/><circle cx="10.5" cy="12.5" r="1" fill="currentColor" stroke="none"/></svg>`,
  nfl:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><ellipse cx="8" cy="8" rx="6" ry="4"/><line x1="8" y1="4" x2="8" y2="12"/><line x1="5.5" y1="5.5" x2="5.5" y2="10.5"/><line x1="10.5" y1="5.5" x2="10.5" y2="10.5"/></svg>`,
  nhl:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M3 5 L5 5 L8 11 L11 5 L13 5"/><line x1="3" y1="5" x2="13" y2="5"/><ellipse cx="8" cy="13" rx="4" ry="1.2"/></svg>`,
  baseball:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><circle cx="8" cy="8" r="6.2"/><path d="M5.5 2.5 Q6.5 8 5.5 13.5"/><path d="M10.5 2.5 Q9.5 8 10.5 13.5"/></svg>`,
  volei:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><circle cx="8" cy="8" r="6.2"/><path d="M1.8 8 Q5 5 8 8 Q11 11 14.2 8"/><path d="M4.5 3.2 Q6 8 4.5 12.8"/><path d="M11.5 3.2 Q10 8 11.5 12.8"/></svg>`,
  handbol:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="7" cy="4.5" r="1.8"/><path d="M7 6.3 L7 10 L5 13"/><path d="M7 10 L9 13"/><path d="M5 8 L9 8"/></svg>`,
  dardos:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><circle cx="8" cy="8" r="6.2"/><circle cx="8" cy="8" r="3.5"/><circle cx="8" cy="8" r="1.2"/><line x1="8" y1="1.8" x2="8" y2="4.6"/><line x1="8" y1="11.4" x2="8" y2="14.2"/></svg>`,
  esports:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="5" width="12" height="7" rx="2"/><line x1="8" y1="7" x2="8" y2="10"/><line x1="6.5" y1="8.5" x2="9.5" y2="8.5"/><circle cx="11" cy="8.5" r=".8" fill="currentColor" stroke="none"/></svg>`,
  multiplos:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="2" width="5.5" height="5.5" rx="1"/><rect x="8.5" y="2" width="5.5" height="5.5" rx="1"/><rect x="2" y="8.5" width="5.5" height="5.5" rx="1"/><rect x="8.5" y="8.5" width="5.5" height="5.5" rx="1"/></svg>`,
  peixe:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M9 8 Q13 4 15 8 Q13 12 9 8Z"/><path d="M9 8 Q5 6 2 8 Q5 10 9 8"/><path d="M2 6 L1 8 L2 10"/><circle cx="12.5" cy="7" r=".6" fill="currentColor" stroke="none"/></svg>`,
  snooker:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><circle cx="8" cy="8" r="6.2"/><circle cx="8" cy="7" r="2.2"/><line x1="8" y1="9.2" x2="8" y2="13"/></svg>`,
  golf:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><line x1="8" y1="2" x2="8" y2="12"/><path d="M8 2 L13 4.5 L8 7Z"/><ellipse cx="8" cy="13.5" rx="4" ry="1.2"/></svg>`,
  rugby:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><ellipse cx="8" cy="8" rx="5.5" ry="3.5"/><line x1="8" y1="4.5" x2="8" y2="11.5"/><line x1="5.2" y1="6.5" x2="10.8" y2="6.5"/><line x1="5.2" y1="9.5" x2="10.8" y2="9.5"/></svg>`,
  badminton:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="8" cy="12.4" r="1.7"/><path d="M6.6 11.1 L4.2 4.2"/><path d="M8 10.7 L8 3.2"/><path d="M9.4 11.1 L11.8 4.2"/><path d="M4.2 4.2 Q8 2 11.8 4.2"/></svg>`,
  outro:`<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><circle cx="8" cy="8" r="6.2"/><line x1="8" y1="5" x2="8" y2="8.5"/><circle cx="8" cy="11" r=".8" fill="currentColor" stroke="none"/></svg>`,
};
// Alias map: sport name → svg key
const SPORT_KEY={
  'Futebol':'futebol','Fútbol':'futebol','Soccer':'futebol',
  'eSoccer':'futebol','ESoccer':'futebol','Esoccer':'futebol','Futebol Virtual':'futebol',
  'NBA':'basquete','Basquete':'basquete','Basquetebol':'basquete','Basketball':'basquete','Nba':'basquete',
  'eBasket':'basquete','EBasket':'basquete','eBasketball':'basquete','Basquete Virtual':'basquete',
  'Tênis':'tenis','Tenis':'tenis','Tennis':'tenis','Tênis de Mesa':'tenis','Ping Pong':'tenis',
  'Badminton':'badminton','Badmington':'badminton',
  'MMA':'mma','UFC':'mma','Boxe':'mma','Boxing':'mma','Luta':'mma',
  'F1':'f1','Formula 1':'f1','Fórmula 1':'f1','Formula1':'f1',
  'NFL':'nfl','Futebol Americano':'nfl',
  'NHL':'nhl','Hóquei':'nhl','Hockey':'nhl',
  'MLB':'baseball','Baseball':'baseball','Beisebol':'baseball',
  'Vôlei':'volei','Volei':'volei','Volleyball':'volei',
  'Handeball':'handbol','Handebol':'handbol','Handball':'handbol',
  'Dardos':'dardos','Darts':'dardos',
  'CS':'esports','CS:GO':'esports','Counter-Strike':'esports','E-Sports':'esports','Esports':'esports','eSports':'esports',
  'Multiplos':'multiplos','Múltiplos':'multiplos','Multiple':'multiplos',
  'Peixe':'peixe','Fish':'peixe',
  'Snooker':'snooker',
  'Golf':'golf','Golfe':'golf',
  'Rugby':'rugby','Cricket':'rugby',
  'Outro':'outro','Other':'outro','Outros':'outro',
};
function sportSvg(nome,size=14){
  if(!nome)return'';
  let key=SPORT_KEY[nome];
  if(!key){const k=Object.keys(SPORT_KEY).find(k=>k.toLowerCase()===nome.toLowerCase());key=k?SPORT_KEY[k]:'outro';}
  const svg=SPORT_SVG[key]||SPORT_SVG.outro;
  return`<span style="display:inline-flex;align-items:center;justify-content:center;width:${size}px;height:${size}px;flex-shrink:0;opacity:.75">${svg}</span>`;
}
function sportEmoji(nome){
  if(!nome)return'🏅';
  let key=SPORT_KEY[nome];
  if(!key){const k=Object.keys(SPORT_KEY).find(k=>k.toLowerCase()===nome.toLowerCase());key=k?SPORT_KEY[k]:null;}
  return SPORT_EMOJI[key]||'🏅';
}
function sportCell(nome){
  let key=SPORT_KEY[nome];
  if(!key){const k=Object.keys(SPORT_KEY).find(k=>k.toLowerCase()===nome?.toLowerCase());key=k?SPORT_KEY[k]:null;}
  const emoji=SPORT_EMOJI[key]||'🏅';
  return`<span style="display:inline-flex;align-items:center;gap:6px"><span class="sp-chip">${emoji}</span>${nome?esc(nome):'—'}</span>`;
}

let DADOS=[], charts={};
// Apostas AINDA ABERTAS (sem resultado — planilhadas antes do encerramento).
// Ficam FORA de DADOS de propósito: o dashboard é de apostas encerradas, então
// elas não entram em nenhuma métrica/gráfico; aparecem só na lista de Apostas,
// marcadas como "Aberta". Preenchido por aplicarFeed() junto com DADOS.
let DADOS_ABERTAS=[];

// Theme

