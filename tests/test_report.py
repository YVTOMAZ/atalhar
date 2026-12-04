"""Testes do atalhar report (T9): economia medida, sem dados inventados."""

import hashlib
import json
import socket
import sqlite3
import subprocess
import sys
import os


from atalhar.ledger import init_db, insert_execucao
from atalhar.propose import SCHEMA_PROPOSTAS
from atalhar.scaffold import SCHEMA_ATALHOS

TS_INICIO = "2026-11-20T00:00:00Z"
FP_A = "fp-a"


def _fixture_a(tmp_path):
    """Livro-caixa sintetico A (secao 8 da espec)."""
    db = tmp_path / "atalhar.db"
    init_db(db)
    conn = sqlite3.connect(str(db))
    conn.executescript(SCHEMA_PROPOSTAS)
    conn.executescript(SCHEMA_ATALHOS)
    conn.execute(
        "INSERT INTO propostas (id, impressao_digital, tipo, alvo, estado, criado_em, atualizado_em, dados_json)"
        " VALUES (?,?,?,?,?,?,?,?)",
        ("p-a", FP_A, "consultar", "https://exemplo.test", "aprovada",
         TS_INICIO, TS_INICIO,
         json.dumps({"economia_semana_tokens": 7000, "tokens_criacao": 4000})),
    )
    conn.execute(
        "INSERT INTO propostas (id, impressao_digital, tipo, alvo, estado, criado_em, atualizado_em, dados_json)"
        " VALUES (?,?,?,?,?,?,?,?)",
        ("p-b", "fp-b", "raspar", "https://outro.test", "recusada",
         TS_INICIO, TS_INICIO, json.dumps({})),
    )
    conn.execute(
        "INSERT INTO decisoes (proposta_id, decisao, decidido_em, nota) VALUES (?,?,?,?)",
        ("p-a", "sim", TS_INICIO, ""),
    )
    conn.execute(
        "INSERT INTO decisoes (proposta_id, decisao, decidido_em, nota) VALUES (?,?,?,?)",
        ("p-b", "nao", TS_INICIO, ""),
    )
    conn.execute(
        "INSERT INTO atalhos (slug, proposta_id, impressao_digital, caminho, estado,"
        " falhas_seguidas, criado_em, atualizado_em) VALUES (?,?,?,?,?,?,?,?)",
        ("consultar-exemplo-test", "p-a", FP_A, "atalhos/consultar-exemplo-test",
         "ativo", 0, TS_INICIO, TS_INICIO),
    )
    conn.execute(
        "INSERT INTO verificacoes (slug, verificado_em, referencias, campos_total,"
        " campos_iguais, taxa, limiar, resultado) VALUES (?,?,?,?,?,?,?,?)",
        ("consultar-exemplo-test", "2026-12-02T00:00:00Z", 2, 10, 10, 1.0, 1.0, "ativo"),
    )
    for i, ts in enumerate(["2026-11-24T10:00:00Z", "2026-11-25T10:00:00Z",
                            "2026-11-26T10:00:00Z", "2026-11-27T10:00:00Z"]):
        insert_execucao(conn, {"tipo": "consultar", "alvo": "https://exemplo.test",
                               "impressao_digital": FP_A, "tokens_entrada": 1000,
                               "tokens_saida": 200, "ts": ts, "origem": "ia"})
    for ts in ["2026-12-01T10:00:00Z", "2026-12-02T10:00:00Z", "2026-12-03T10:00:00Z",
               "2026-12-05T10:00:00Z", "2026-12-07T10:00:00Z"]:
        insert_execucao(conn, {"tipo": "consultar", "alvo": "https://exemplo.test",
                               "impressao_digital": FP_A, "tokens_entrada": 100,
                               "tokens_saida": 20, "ts": ts, "origem": "atalho"})
    insert_execucao(conn, {"tipo": "consultar", "alvo": "https://exemplo.test",
                           "impressao_digital": FP_A, "tokens_entrada": 300,
                           "tokens_saida": 0, "ts": "2026-12-03T11:00:00Z",
                           "origem": "reparo", "ok": False})
    insert_execucao(conn, {"tipo": "consultar", "alvo": "https://exemplo.test",
                           "impressao_digital": FP_A, "tokens_entrada": 4000,
                           "tokens_saida": 0, "ts": "2026-11-28T10:00:00Z",
                           "origem": "criacao"})
    insert_execucao(conn, {"tipo": "consultar", "alvo": "https://exemplo.test",
                           "impressao_digital": FP_A, "tokens_entrada": 500,
                           "tokens_saida": 0, "ts": "2026-11-30T10:00:00Z",
                           "origem": "atalhar"})
    conn.commit()
    conn.close()
    return db


def _fixture_b(tmp_path):
    """Atalho sem nenhuma execucao origem=atalho."""
    db = _fixture_a(tmp_path)
    conn = sqlite3.connect(str(db))
    conn.execute(
        "INSERT INTO atalhos (slug, proposta_id, impressao_digital, caminho, estado,"
        " falhas_seguidas, criado_em, atualizado_em) VALUES (?,?,?,?,?,?,?,?)",
        ("raspar-outro-test", "p-b", "fp-b", "atalhos/raspar-outro-test",
         "ativo", 0, TS_INICIO, TS_INICIO),
    )
    conn.commit()
    conn.close()
    return db


def _abrir_ro(db):
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _carregar_calcular(db, incluir_cache=False, desde=None, ate=None):
    from atalhar.report import calcular, carregar

    conn = _abrir_ro(db)
    try:
        dados = carregar(conn, desde=desde, ate=ate)
    finally:
        conn.close()
    return calcular(dados, incluir_cache=incluir_cache, agora=ate)


def _linha_a(res):
    for a in res["atalhos"]:
        if a["slug"] == "consultar-exemplo-test":
            return a
    return None


def test_a_valores_exatos(tmp_path):
    db = _fixture_a(tmp_path)
    res = _carregar_calcular(db, ate="2026-12-08T00:00:00Z")
    a = _linha_a(res)
    assert a["n_ia"] == 4
    assert a["n_atalho"] == 5
    assert a["antes_medio"] == 1200
    assert a["depois_medio"] == 180
    assert a["economia_exec_medida"] == 1020
    assert a["economia_bruta_medida"] == 5100
    assert a["criacao_medida"] == 4000
    assert a["saldo_atalho"] == 1100
    assert a["dias"] == 7
    assert a["economia_semana_medida"] == 5100
    assert a["estimado_semana"] == 7000
    assert a["erro_estimativa"] == 1900
    assert a["erro_pct"] == 0.2714
    assert a["paridade"] == 1.0
    assert a["falhas_atalho"] == 0  # falha de reparo nao conta como falha do atalho
    t = res["totais"]
    assert t["atalhos_total"] == 1
    assert t["atalhos_com_dados"] == 1
    assert t["custo_proprio_tokens"] == 500
    assert t["saldo_liquido"] == 600
    assert t["sucesso"] is True
    assert t["taxa_sim"] == 0.5
    assert t["taxa_quebra"] == 0.0
    assert res["rotulo"] == ("medido no livro-caixa local; estimativas so aparecem "
                             "no campo erro_estimativa")


def test_b_sem_dados_nunca_zero(tmp_path):
    db = _fixture_b(tmp_path)
    res = _carregar_calcular(db)
    b = next(a for a in res["atalhos"] if a["slug"] == "raspar-outro-test")
    assert b["n_ia"] == 0
    assert b["n_atalho"] == 0
    assert b["antes_medio"] == "sem dados"
    assert b["depois_medio"] == "sem dados"
    assert b["economia_exec_medida"] == "sem dados"
    assert b["economia_bruta_medida"] == "sem dados"
    assert b["economia_semana_medida"] == "sem dados"
    assert b["erro_estimativa"] == "sem dados"
    t = res["totais"]
    assert t["atalhos_total"] == 2
    assert t["atalhos_com_dados"] == 1
    assert t["taxa_quebra"] == 0.0


def test_incluir_cache_soma_cache(tmp_path):
    db = tmp_path / "cache.db"
    init_db(db)
    conn = sqlite3.connect(str(db))
    conn.executescript(SCHEMA_PROPOSTAS)
    conn.executescript(SCHEMA_ATALHOS)
    conn.execute(
        "INSERT INTO atalhos (slug, proposta_id, impressao_digital, caminho, estado,"
        " falhas_seguidas, criado_em, atualizado_em) VALUES (?,?,?,?,?,?,?,?)",
        ("consultar-exemplo-test", "p-c", "fp-c", "atalhos/x", "ativo", 0,
         TS_INICIO, TS_INICIO),
    )
    for ts in ["2026-12-01T10:00:00Z", "2026-12-02T10:00:00Z"]:  # n=2 < 3
        insert_execucao(conn, {"tipo": "consultar", "alvo": "https://exemplo.test",
                               "impressao_digital": "fp-c", "tokens_entrada": 100,
                               "tokens_saida": 100, "tokens_cache": 50,
                               "ts": ts, "origem": "ia"})
    insert_execucao(conn, {"tipo": "consultar", "alvo": "https://exemplo.test",
                           "impressao_digital": "fp-c", "tokens_entrada": 10,
                           "tokens_saida": 0, "tokens_cache": 5,
                           "ts": "2026-12-01T11:00:00Z", "origem": "atalhar"})
    conn.commit()
    conn.close()
    res = _carregar_calcular(db)
    a = res["atalhos"][0]
    assert a["antes_medio"] == 200
    assert res["totais"]["custo_proprio_tokens"] == 10
    res2 = _carregar_calcular(db, incluir_cache=True)
    a2 = res2["atalhos"][0]
    assert a2["antes_medio"] == 250
    assert res2["totais"]["custo_proprio_tokens"] == 15
    assert a2["avisos"] == ["amostra pequena"]


def test_janela_desde_ate(tmp_path):
    db = _fixture_a(tmp_path)
    res = _carregar_calcular(db, desde="2026-12-01T00:00:00Z",
                             ate="2026-12-08T00:00:00Z")
    a = _linha_a(res)
    # sem execucoes ia na janela
    assert a["n_ia"] == 0
    assert a["antes_medio"] == "sem dados"
    assert res["totais"]["custo_proprio_tokens"] == "sem dados"
    assert res["totais"]["saldo_liquido"] == "sem dados"
    assert res["totais"]["sucesso"] == "sem dados"


def test_slug_inexistente_codigo_2(tmp_path):
    db = _fixture_a(tmp_path)
    env = dict(os.environ, ATALHAR_HOME=str(tmp_path))
    r = subprocess.run([sys.executable, "-m", "atalhar", "report", "--slug", "nada",
                        "--ate", "2026-12-08T00:00:00Z"],
                       capture_output=True, text=True, env=env,
                       cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert r.returncode == 2
    assert "erro: atalho nao encontrado: nada" in r.stderr


def test_sem_banco_codigo_2_nada_criado(tmp_path):
    env = dict(os.environ, ATALHAR_HOME=str(tmp_path))
    r = subprocess.run([sys.executable, "-m", "atalhar", "report"],
                       capture_output=True, text=True, env=env,
                       cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert r.returncode == 2
    assert "erro: livro-caixa vazio: rode atalhar import ou atalhar log" in r.stderr
    assert not (tmp_path / "atalhar.db").exists()


def test_banco_sem_tabelas_codigo_0(tmp_path):
    db = tmp_path / "atalhar.db"
    init_db(db)
    env = dict(os.environ, ATALHAR_HOME=str(tmp_path))
    r = subprocess.run([sys.executable, "-m", "atalhar", "report", "--json"],
                       capture_output=True, text=True, env=env,
                       cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert r.returncode == 0
    res = json.loads(r.stdout)
    assert res["atalhos"] == []


def test_json_e_md_mutuamente_exclusivos(tmp_path):
    db = _fixture_a(tmp_path)
    env = dict(os.environ, ATALHAR_HOME=str(tmp_path))
    r = subprocess.run([sys.executable, "-m", "atalhar", "report", "--json", "--md"],
                       capture_output=True, text=True, env=env,
                       cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert r.returncode == 2


def test_ate_invalido_codigo_2(tmp_path):
    db = _fixture_a(tmp_path)
    env = dict(os.environ, ATALHAR_HOME=str(tmp_path))
    r = subprocess.run([sys.executable, "-m", "atalhar", "report",
                        "--ate", "amanha"],
                       capture_output=True, text=True, env=env,
                       cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert r.returncode == 2
    assert "erro: --ate invalido (use ISO 8601)" in r.stderr


def test_md_somente_medido_e_sem_nomes(tmp_path):
    from atalhar.report import para_md

    db = _fixture_b(tmp_path)
    res = _carregar_calcular(db, ate="2026-12-08T00:00:00Z")
    md = para_md(res, sem_nomes=True)
    assert "7000" not in md  # estimativa fora
    assert "4000" not in md  # tokens_criacao/criacao fora
    assert "1900" not in md  # erro da estimativa fora
    assert "| 5100 |" in md  # economia medida total
    assert "exemplo.test" not in md  # alvo fora
    assert "atalho-1" in md and "atalho-2" in md
    assert "sem dados" in md
    assert "Números medidos pelo `atalhar report` no livro-caixa local" in md
    # sem nomes: slug nao aparece
    assert "consultar-exemplo-test" not in md


def test_determinismo_byte_a_byte(tmp_path):
    db = _fixture_a(tmp_path)
    env = dict(os.environ, ATALHAR_HOME=str(tmp_path))
    cwd = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    args = [sys.executable, "-m", "atalhar", "report",
            "--ate", "2026-12-08T00:00:00Z"]
    outs = []
    for fmt in (["--json"], ["--md"]):
        r1 = subprocess.run(args + fmt, capture_output=True, text=True, env=env, cwd=cwd)
        r2 = subprocess.run(args + fmt, capture_output=True, text=True, env=env, cwd=cwd)
        assert r1.returncode == 0 and r2.returncode == 0
        assert r1.stdout == r2.stdout
        outs.append(r1.stdout)
    assert "gerado_em" in outs[0] and "2026-12-08T00:00:00" in outs[0]


def test_sem_rede(tmp_path, monkeypatch):
    def _proibido(*a, **k):
        raise AssertionError("rede nao permitida no report")

    monkeypatch.setattr(socket, "socket", _proibido)
    db = _fixture_a(tmp_path)
    res = _carregar_calcular(db, ate="2026-12-08T00:00:00Z")
    assert _linha_a(res)["economia_exec_medida"] == 1020


def test_banco_inalterado_sha256(tmp_path):
    db = _fixture_a(tmp_path)
    antes = hashlib.sha256(db.read_bytes()).hexdigest()
    env = dict(os.environ, ATALHAR_HOME=str(tmp_path))
    r = subprocess.run([sys.executable, "-m", "atalhar", "report", "--json",
                        "--ate", "2026-12-08T00:00:00Z"],
                       capture_output=True, text=True, env=env,
                       cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert r.returncode == 0
    depois = hashlib.sha256(db.read_bytes()).hexdigest()
    assert antes == depois
