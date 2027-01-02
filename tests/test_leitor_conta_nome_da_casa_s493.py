"""A conta que se chama como a casa (s493, relato do tester JH, 02/01/2027).

O caso: conta "Thunderpick" na casa Thunderpick. O leitor (`repository.conferir_linha`, s417)
trata a casa no campo do Parceiro como coluna trocada, e com esse nome de conta a linha CERTA
era recusada: 18 de 18 leituras da IA desde 30/12 avisaram aposta não lida, e a tela dizia
"Nenhuma linha válida encontrada no TSV". Só entrava o que a Ficha resolve sem IA.

A regra: Parceiro = casa vale quando a CONTA da captura tem esse nome; em qualquer outra conta
continua recusa.

Mutações (s493), cada uma derrubou ao menos um teste daqui:
  P1. sem a exceção da conta                     → test_a_linha_certa…
  P2. a exceção vale para qualquer conta         → test_em_outra_conta…
  P3. o `_leitor` não repassa a conta            → test_o_leitor_do_extrair…
  P4. um dos dois caminhos não passa a conta     → test_os_dois_caminhos…
  P5. o `/extrair` não passa a conta aos streams → test_os_dois_caminhos…

O que NÃO está coberto: a resposta real da IA (as linhas abaixo são escritas à mão sobre
bilhetes reais do relato).
"""
import asyncio
import re
from pathlib import Path

import repository as R
import taxonomia

RAIZ = Path(__file__).resolve().parent.parent
MASTER = frozenset(taxonomia.categorias_canonicas())
KW = {"casa": "Thunderpick", "categorias": MASTER, "exige_codigo": True, "exige_odd": True}
LINHAS = [
    "31/12/2026\tHóquei\t\tThunderpick\tThunderpick\tDNB\tDNB San Jose Barracuda "
    "[Ontario Reign v San Jose Barracuda]\t45,66\t2,41\tW\tS11182637",
    "30/12/2026\tFutebol\t\tThunderpick\tThunderpick\tHandicap\tWaterhouse -1.0 1º Tempo "
    "[Waterhouse v Chapelton Maroons]\t11,55\t2,36\tW\tS11174988",
]
TEXTO = ("[Código: S11182637]\nStake: 45,66\nOdd: 2,41\n\n"
         "[Código: S11174988]\nStake: 11,55\nOdd: 2,36\n")


def test_a_linha_certa_da_conta_com_nome_da_casa_passa():
    for ln in LINHAS:
        assert R.conferir_linha(ln.split("\t"), **KW, conta="Thunderpick") == []
        assert R.conferir_linha(ln.split("\t"), **KW, conta="thunder pick") == []   # grafia


def test_em_outra_conta_a_casa_no_parceiro_continua_recusa():
    for conta in ("Feca [Eu]", "", None):
        assert R.conferir_linha(LINHAS[0].split("\t"), **KW, conta=conta) == ["parceiro"]


def _deslocadas_que_passam(conta):
    """Tira uma coluna e soma uma vazia em toda posição; devolve os casos em que um VALOR saiu
    do campo dele (Tipster, Casa e Parceiro o `/salvar` regrava com os da conta) e o total aceito."""
    fora, aceitas = set(), 0
    for n, ln in enumerate(LINHAS):
        p = ln.split("\t")
        p[4] = conta
        for i in range(11):
            for j in range(11):
                if i == j:
                    continue
                q = p[:i] + p[i + 1:]
                q = q[:j] + [""] + q[j:]
                linha, _, _ = R.alinhar_linha(q, **KW, conta=conta)
                if linha is None:
                    continue
                aceitas += 1
                if any(a != b and not (k in (2, 3, 4) and a == "")
                       for k, (a, b) in enumerate(zip(linha, p))):
                    fora.add((n, i, j))
    return fora, aceitas


def test_coluna_trocada_nessa_conta_nao_passa_mais_que_numa_conta_comum():
    """Um caso passa nas DUAS contas, e é anterior: Resultado vazio com o `W` no Código
    (`_CODIGO_RE` aceita qualquer texto sem espaço). Quem o trata é o `_corrigir_codigos_fantasma`."""
    comum, n1 = _deslocadas_que_passam("Feca [Eu]")
    igual, n2 = _deslocadas_que_passam("Thunderpick")
    assert igual == comum == {(0, 10, 9), (1, 10, 9)}
    assert 0 < n1 < 220 and 0 < n2 < 220


def test_o_leitor_do_extrair_deixa_passar_so_com_a_conta(monkeypatch):
    import main

    async def cats(dono):
        return MASTER
    monkeypatch.setattr(main, "categorias_do_dono", cats)
    for final in (False, True):
        for conta, recusa in (("Thunderpick", 0), ("Outra", 2)):
            out, st = asyncio.run(main._leitor("\n".join(LINHAS), TEXTO, "TDono", "Thunderpick",
                                               "teste", final=final, parceiro=conta))
            assert st["recusadas"] == recusa, (final, conta)
            assert len(R.parse_tsv(out)) == 2 - recusa


def test_os_dois_caminhos_recebem_e_repassam_a_conta():
    src = (RAIZ / "app" / "main.py").read_text(encoding="utf-8")
    chamadas = re.findall(r"await _leitor\((.*?)\)\n", src, re.S)
    assert len(chamadas) == 4 and all("parceiro=parceiro" in c for c in chamadas)
    for nome in ("_stream_sequential", "_stream_parallel"):
        uso = re.findall(r"return " + nome + r"\((.*?)\)\n", src, re.S)
        assert len(uso) == 1 and "parceiro=parceiro" in uso[0], nome
