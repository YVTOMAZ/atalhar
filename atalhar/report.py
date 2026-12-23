"""Relatorio de economia medida no livro-caixa (somente leitura, funcao pura)."""

import json
import sqlite3
from datetime import datetime, timezone

from . import __version__
from .detect import parse_ts

SEM_DADOS = "sem dados"
ROTULO = ("medido no livro-caixa local; estimativas so aparecem "
          "no campo erro_estimativa")


def _tokens(e, incluir_cache=False):
    t = int(e["tokens_entrada"] or 0) + int(e["tokens_saida"] or 0)
    if incluir_cache:
        t += int(e["tokens_cache"] or 0)
    return t


def _num(v, casas=0):
    if v is None:
        return SEM_DADOS
    return round(v, casas) if casas else int(round(v))


def carregar(conn, desde=None, ate=None):
    """Le as tabelas do livro-caixa; tabela faltante = vazia (sem dados)."""
    desde_ts = parse_ts(desde) if desde else None
    ate_ts = parse_ts(ate) if ate else None

    def _tabela(nome):
        try:
            rows = conn.execute(f"SELECT * FROM {nome}").fetchall()
            return [dict(r) for r in rows]
        except sqlite3.OperationalError:
            return []

    execucoes = []
    for e in _tabela("execucoes"):
        ts = parse_ts(e.get("ts"))
        if ts is None:
            continue
        if desde_ts is not None and ts < desde_ts:
            continue
        if ate_ts is not None and ts > ate_ts:
            continue
        execucoes.append(e)

    return {
        "execucoes": execucoes,
        "propostas": {p["id"]: p for p in _tabela("propostas")},
        "decisoes": _tabela("decisoes"),
        "atalhos": _tabela("atalhos"),
        "verificacoes": _tabela("verificacoes"),
    }


def _ultima_decisao(decisoes, proposta_id):
    ult = [d for d in decisoes if d.get("proposta_id") == proposta_id]
    if not ult:
        return None
    ult.sort(key=lambda d: d.get("seq") or 0)
    return ult[-1].get("decisao")


def _custo_proprio(execucoes, incluir_cache=False):
    vals = [e for e in execucoes if e.get("origem") == "atalhar"]
    if not vals:
        return None
    return sum(_tokens(e, incluir_cache) for e in vals)


def calcular(dados, incluir_cache=False, agora=None, desde=None):
    """Calcula o relatorio (pura; nada de disco ou rede)."""
    execucoes = dados["execucoes"]
    propostas = dados["propostas"]
    decisoes = dados["decisoes"]
    verificacoes = dados["verificacoes"]

    por_fp = {}
    for e in execucoes:
        por_fp.setdefault(e.get("impressao_digital"), []).append(e)

    linhas = []
    for atalho in dados["atalhos"]:
        slug = atalho["slug"]
        execs = por_fp.get(atalho.get("impressao_digital"), [])
        ia = [_tokens(e, incluir_cache) for e in execs if e.get("origem") == "ia"]
        at = [e for e in execs if e.get("origem") == "atalho"]
        rep = [_tokens(e, incluir_cache) for e in execs if e.get("origem") == "reparo"]
        criacao = [_tokens(e, incluir_cache) for e in execs if e.get("origem") == "criacao"]
        n_ia, n_atalho = len(ia), len(at)

        verif = [v for v in verificacoes if v.get("slug") == slug]
        verif.sort(key=lambda v: v.get("seq") or 0)
        taxa = verif[-1].get("taxa") if verif else None

        proposta = propostas.get(atalho.get("proposta_id"), {})
        try:
            dados_p = json.loads(proposta.get("dados_json") or "{}")
        except (TypeError, ValueError):
            dados_p = {}
        estimado = dados_p.get("economia_semana_tokens", SEM_DADOS)

        avisos = []
        if 0 < n_ia < 3 or 0 < n_atalho < 3:
            avisos.append("amostra pequena")

        antes = _media(ia) if n_ia else None
        depois = None
        dias = None
        if n_atalho:
            depois = (sum(_tokens(e, incluir_cache) for e in at) + sum(rep)) / n_atalho
            tss = sorted(parse_ts(e.get("ts")) for e in at)
            dias = max(1, (tss[-1] - tss[0]).days + 1)

        econ_exec = econ_bruta = saldo = semana = None
        if antes is not None and depois is not None:
            econ_exec = antes - depois
            econ_bruta = econ_exec * n_atalho
            saldo = econ_bruta - sum(criacao)
            semana = econ_bruta / dias * 7
        erro = erro_pct = None
        if semana is not None and isinstance(estimado, (int, float)):
            erro = estimado - semana
            if estimado != 0:
                erro_pct = erro / estimado

        tem_dados = bool(n_ia or n_atalho or criacao)
        linhas.append({
            "slug": slug,
            "proposta_id": atalho.get("proposta_id"),
            "estado": atalho.get("estado"),
            "n_ia": n_ia,
            "n_atalho": n_atalho,
            "dias": dias,
            "antes_medio": _num(antes),
            "depois_medio": _num(depois),
            "economia_exec_medida": _num(econ_exec),
            "economia_bruta_medida": _num(econ_bruta),
            "criacao_medida": _num(sum(criacao)) if tem_dados else SEM_DADOS,
            "saldo_atalho": _num(saldo),
            "economia_semana_medida": _num(semana),
            "estimado_semana": estimado,
            "erro_estimativa": _num(erro),
            "erro_pct": _num(erro_pct, 4),
            "paridade": _num(taxa, 4) if taxa is not None else SEM_DADOS,
            "verificacoes_total": len(verif),
            "falhas_atalho": sum(1 for e in at if not e.get("ok", True)),
            "falhas_seguidas": atalho.get("falhas_seguidas") or 0,
            "avisos": avisos,
        })

    linhas.sort(key=lambda l: l["slug"])
    com_dados = [l for l in linhas if l["economia_bruta_medida"] != SEM_DADOS]
    total_atalhos = len(linhas)

    taxa_quebra = round(
        sum(1 for l in linhas if l["estado"] == "quebrado") / total_atalhos, 4) \
        if total_atalhos else SEM_DADOS

    com_decisao = {p_id for p_id in propostas if _ultima_decisao(decisoes, p_id)}
    taxa_sim = round(
        sum(1 for p in com_decisao if _ultima_decisao(decisoes, p) == "sim")
        / len(com_decisao), 4) if com_decisao else SEM_DADOS

    custo_proprio = _custo_proprio(execucoes, incluir_cache)
    soma_saldo = sum(l["saldo_atalho"] for l in com_dados) if com_dados else None
    if custo_proprio is not None and soma_saldo is not None:
        saldo_liquido = int(round(soma_saldo - custo_proprio))
        sucesso = saldo_liquido > 0
    else:
        saldo_liquido = SEM_DADOS
        sucesso = SEM_DADOS

    gerado_em = agora if isinstance(agora, str) else datetime.now(timezone.utc).isoformat(timespec="seconds")
    if not isinstance(gerado_em, str):
        gerado_em = gerado_em.isoformat(timespec="seconds")
    return {
        "versao": __version__,
        "gerado_em": gerado_em,
        "janela": {"desde": desde if isinstance(desde, str) else None,
                   "ate": agora if isinstance(agora, str) else None},
        "parametros": {"incluir_cache": bool(incluir_cache)},
        "atalhos": linhas,
        "totais": {
            "atalhos_total": total_atalhos,
            "atalhos_com_dados": len(com_dados),
            "economia_bruta_medida": int(round(sum(l["economia_bruta_medida"] for l in com_dados))) if com_dados else SEM_DADOS,
            "saldo_atalho": int(round(soma_saldo)) if soma_saldo is not None else SEM_DADOS,
            "taxa_quebra": taxa_quebra,
            "taxa_sim": taxa_sim,
            "custo_proprio_tokens": _num(custo_proprio) if custo_proprio is not None else SEM_DADOS,
            "saldo_liquido": saldo_liquido,
            "sucesso": sucesso,
        },
        "rotulo": ROTULO,
    }


def _media(vals):
    return sum(vals) / len(vals) if vals else None


def para_md(res, sem_nomes=False):
    """Tabela markdown somente com numeros medidos (sem estimativa/alvo/segredo)."""
    linhas = res["atalhos"]
    if not linhas:
        return "nenhum atalho no livro-caixa\n"
    out = ["| Atalho | Execuções IA | Execuções atalho | Antes (tokens/exec) | "
           "Depois (tokens/exec) | Economia medida (tokens) | Paridade |",
           "|---|---|---|---|---|---|---|"]
    t = res["totais"]
    for i, l in enumerate(linhas, 1):
        nome = l["slug"] if not sem_nomes else f"atalho-{i}"
        out.append(
            f"| {nome} | {l['n_ia']} | {l['n_atalho']} | {l['antes_medio']} | "
            f"{l['depois_medio']} | {l['economia_bruta_medida']} | {l['paridade']} |")
    out.append("")
    out.append(f"Taxa de quebra: {t['taxa_quebra']}")
    out.append(f"Taxa de 'sim': {t['taxa_sim']}")
    out.append(f"Custo proprio (tokens): {t['custo_proprio_tokens']}")
    out.append(f"Saldo liquido (tokens): {t['saldo_liquido']}")
    out.append("")
    out.append("Números medidos pelo `atalhar report` no livro-caixa local")
    return "\n".join(out) + "\n"


def para_texto(res):
    """Tabela de texto no estilo do detect."""
    linhas = res["atalhos"]
    if not linhas:
        return "nenhum atalho no livro-caixa\n"
    out = [f"{'slug':24}  {'n_ia':>5}  {'n_atalho':>8}  {'antes':>10}  "
           f"{'depois':>10}  {'economia':>10}  {'paridade':>8}"]
    for l in linhas:
        out.append(f"{str(l['slug'])[:24]:24}  {l['n_ia']:>5}  {l['n_atalho']:>8}  "
                   f"{str(l['antes_medio']):>10}  {str(l['depois_medio']):>10}  "
                   f"{str(l['economia_exec_medida']):>10}  {str(l['paridade']):>8}")
    t = res["totais"]
    out.append(f"totais: atalhos_com_dados={t['atalhos_com_dados']}/{t['atalhos_total']}"
               f" taxa_quebra={t['taxa_quebra']} taxa_sim={t['taxa_sim']}"
               f" custo_proprio={t['custo_proprio_tokens']} saldo_liquido={t['saldo_liquido']}"
               f" sucesso={t['sucesso']}")
    return "\n".join(out) + "\n"
