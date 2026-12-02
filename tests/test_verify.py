import json
import os
import sqlite3
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from atalhar.ledger import init_db
from atalhar.propose import decidir, propor
from atalhar.scaffold import ler_contrato, scaffold
from atalhar.verify import env_minimo, verificar

AGORA = "2026-12-02T13:00:00Z"
SAIDA = {"nome": "Item A", "preco": 10.5}


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.contador += 1
        corpo = json.dumps(self.server.corpo).encode("utf-8")
        self.send_response(self.server.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *args):
        pass


@pytest.fixture
def servidor():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    srv.corpo = dict(SAIDA)
    srv.status = 200
    srv.contador = 0
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield srv
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=5)


def _preparar(tmp_path, monkeypatch, servidor, saida_ref=None, decisao="sim", fazer_scaffold=True):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("ATALHAR_HOME", str(home))
    monkeypatch.chdir(tmp_path)
    init_db(home / "atalhar.db")
    alvo = f"http://127.0.0.1:{servidor.server_port}/itens"
    cand = {
        "impressao_digital": "fpv",
        "tipo": "consultar",
        "alvo": alvo,
        "ocorrencias": 5,
        "dias_distintos": 5,
        "primeira": "2026-11-20T10:00:00Z",
        "ultima": "2026-11-25T10:00:00Z",
        "tokens_entrada_medio": 1200,
        "tokens_saida_medio": 40,
        "tokens_cache_medio": 0,
    }
    from atalhar.estimate import estimar

    est = estimar(cand, dias=14, tokens_atalho=150)
    pid = propor(cand, estimativa=est, agora=AGORA)["id"]
    if decisao:
        decidir(pid, decisao, agora=AGORA)
    if not fazer_scaffold:
        return pid, None, home
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"entradas": {}, "saida": saida_ref or dict(servidor.corpo)}),
                   encoding="utf-8")
    res = scaffold(pid, referencias=[str(ref)], agora=AGORA)
    return pid, res, home


def _contar(home, tabela):
    conn = sqlite3.connect(str(home / "atalhar.db"))
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]
    finally:
        conn.close()


def _schemas(home):
    conn = sqlite3.connect(str(home / "atalhar.db"))
    try:
        return {
            row[0]: row[1]
            for row in conn.execute(
                "SELECT name, sql FROM sqlite_master WHERE type='table' "
                "AND name IN ('execucoes','propostas','decisoes','nunca')"
            )
        }
    finally:
        conn.close()


def test_paridade_ativo(tmp_path, monkeypatch, servidor):
    pid, res, home = _preparar(tmp_path, monkeypatch, servidor)
    r = verificar(res["slug"], agora=AGORA)
    assert r["estado"] == "ativo"
    assert r["taxa"] == 1.0
    assert r["falhas_seguidas"] == 0
    assert r["referencias"][0]["campos_total"] == 2
    assert r["referencias"][0]["campos_iguais"] == 2
    assert r["referencias"][0]["divergentes"] == []
    assert "nao e medicao de economia" in r["rotulo"]
    assert ler_contrato(Path(res["caminho"]) / "atalho.yaml")["estado"] == "ativo"
    assert _contar(home, "verificacoes") == 1
    assert servidor.contador == 1


def test_reprova_campo_sem_mostrar_valor(tmp_path, monkeypatch, servidor):
    _, res, _ = _preparar(tmp_path, monkeypatch, servidor)
    servidor.corpo = {"nome": "Item A", "preco": 11.0}
    r = verificar(res["slug"], agora=AGORA)
    assert r["estado"] == "reprovado"
    assert r["taxa"] == 0.5
    divergente = r["referencias"][0]["divergentes"][0]
    assert divergente == {"campo": "preco", "esperado_tipo": "float", "obtido_tipo": "float"}


def test_mostrar_valores(tmp_path, monkeypatch, servidor):
    _, res, _ = _preparar(tmp_path, monkeypatch, servidor)
    servidor.corpo = {"nome": "Item A", "preco": 11.0}
    r = verificar(res["slug"], mostrar_valores=True, agora=AGORA)
    divergente = r["referencias"][0]["divergentes"][0]
    assert divergente["esperado"] == 10.5 and divergente["obtido"] == 11.0


def test_tipos_estritos(tmp_path, monkeypatch, servidor):
    _, res, _ = _preparar(tmp_path, monkeypatch, servidor)
    servidor.corpo = {"nome": "Item A", "preco": "10.5"}
    r = verificar(res["slug"], agora=AGORA)
    assert r["estado"] == "reprovado"
    assert r["referencias"][0]["divergentes"][0]["obtido_tipo"] == "str"


def test_limiar_aceita_taxa_parcial(tmp_path, monkeypatch, servidor):
    _, res, _ = _preparar(tmp_path, monkeypatch, servidor)
    servidor.corpo = {"nome": "Item A", "preco": 11.0}
    assert verificar(res["slug"], limiar=0.5, agora=AGORA)["estado"] == "ativo"
    with pytest.raises(ValueError):
        verificar(res["slug"], limiar=1.5, agora=AGORA)


def test_tres_falhas_marcam_quebrado(tmp_path, monkeypatch, servidor):
    _, res, _ = _preparar(tmp_path, monkeypatch, servidor)
    servidor.corpo = {"nome": "Item A", "preco": 11.0}
    for _ in range(2):
        assert verificar(res["slug"], agora=AGORA)["estado"] == "reprovado"
    r = verificar(res["slug"], agora=AGORA)
    assert r["estado"] == "quebrado"
    assert r["falhas_seguidas"] == 3
    assert "reparo" in r["proximo_passo"]
    servidor.corpo = dict(SAIDA)
    r2 = verificar(res["slug"], agora=AGORA)
    assert r2["estado"] == "ativo" and r2["falhas_seguidas"] == 0


def test_erro_do_atalho_conta_falha(tmp_path, monkeypatch, servidor):
    _, res, _ = _preparar(tmp_path, monkeypatch, servidor)
    servidor.status = 500
    r = verificar(res["slug"], agora=AGORA)
    assert r["estado"] == "reprovado"
    assert r["referencias"][0]["taxa"] == 0.0
    assert r["referencias"][0]["erro"]
    assert "500" in r["referencias"][0]["erro"]


def test_stderr_redigido(tmp_path, monkeypatch, servidor):
    _, res, home = _preparar(tmp_path, monkeypatch, servidor)
    segredo = "api_key=" + "x" * 8
    (Path(res["caminho"]) / "atalho.py").write_text(
        "import sys\nprint(%r, file=sys.stderr)\nsys.exit(1)\n" % segredo,
        encoding="utf-8",
    )
    r = verificar(res["slug"], agora=AGORA)
    erro = r["referencias"][0]["erro"]
    assert "api_key" not in erro and "xxxxxxxx" not in erro
    assert len(erro) <= 200


def test_sem_autorizacao_nao_executa(tmp_path, monkeypatch, servidor):
    pid, res, _ = _preparar(tmp_path, monkeypatch, servidor)
    decidir(pid, "nao", agora=AGORA)
    r = verificar(res["slug"], agora=AGORA)
    assert r["estado"] == "sem_autorizacao"
    assert servidor.contador == 0


def test_sem_referencias(tmp_path, monkeypatch, servidor):
    _, res, _ = _preparar(tmp_path, monkeypatch, servidor)
    refdir = Path(res["caminho"]) / "referencias"
    for p in refdir.glob("ref-*.json"):
        p.unlink()
    with pytest.raises(ValueError, match="sem referencias"):
        verificar(res["slug"], agora=AGORA)


def test_atalho_inexistente(tmp_path, monkeypatch, servidor):
    _preparar(tmp_path, monkeypatch, servidor)
    with pytest.raises(ValueError):
        verificar("nao-existe", agora=AGORA)


def test_env_minimo(monkeypatch):
    monkeypatch.setenv("TOKEN_FALSO_TESTE", "abc")
    env = env_minimo("/tmp/atalhar-home")
    assert "TOKEN_FALSO_TESTE" not in env
    assert env["ATALHAR_HOME"] == "/tmp/atalhar-home"


def test_esquemas_preservados(tmp_path, monkeypatch, servidor):
    pid, _, home = _preparar(tmp_path, monkeypatch, servidor, decisao=None, fazer_scaffold=False)
    antes = _schemas(home)
    decidir(pid, "sim", agora=AGORA)
    ref = tmp_path / "outra.json"
    ref.write_text(json.dumps({"entradas": {}, "saida": dict(SAIDA)}), encoding="utf-8")
    res = scaffold(pid, referencias=[str(ref)], slug="atalho-esquema", agora=AGORA)
    verificar(res["slug"], agora=AGORA)
    assert _schemas(home) == antes
    assert _contar(home, "execucoes") == 0
    for tabela in ("atalhos", "verificacoes"):
        assert _contar(home, tabela) >= 1


def test_cli_verify(tmp_path, monkeypatch, servidor):
    _, res, home = _preparar(tmp_path, monkeypatch, servidor)
    env = {**os.environ, "ATALHAR_HOME": str(home)}
    help_ = subprocess.run([sys.executable, "-m", "atalhar", "verify", "--help"],
                           capture_output=True, text=True, env=env)
    assert help_.returncode == 0
    ok = subprocess.run([sys.executable, "-m", "atalhar", "verify", res["slug"], "--json"],
                        cwd=str(tmp_path), capture_output=True, text=True, env=env)
    assert ok.returncode == 0, ok.stderr
    obj = json.loads(ok.stdout)
    assert {"slug", "id", "estado", "limiar", "taxa", "falhas_seguidas",
            "referencias", "rotulo", "proximo_passo", "verificado_em", "versao"} <= set(obj)
    servidor.corpo = {"nome": "Item A", "preco": 11.0}
    ruim = subprocess.run([sys.executable, "-m", "atalhar", "verify", res["slug"], "--json"],
                          cwd=str(tmp_path), capture_output=True, text=True, env=env)
    assert ruim.returncode == 1
    assert json.loads(ruim.stdout)["estado"] == "reprovado"
