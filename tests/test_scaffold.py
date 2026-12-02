import hashlib
import json
import os
import re
import socket
import sqlite3
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from atalhar.ledger import SECRET_PATTERNS, init_db
from atalhar.propose import decidir, propor
from atalhar.scaffold import achatar, ler_contrato, scaffold, slug_de

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "scaffold"
AGORA = "2026-12-02T13:00:00Z"


def _cand():
    return {
        "impressao_digital": "fp1",
        "tipo": "consultar",
        "alvo": "https://api.exemplo.test/itens",
        "ocorrencias": 5,
        "dias_distintos": 5,
        "primeira": "2026-11-20T10:00:00Z",
        "ultima": "2026-11-25T10:00:00Z",
        "tokens_entrada_medio": 1200,
        "tokens_saida_medio": 40,
        "tokens_cache_medio": 0,
    }


def _preparar(tmp_path, monkeypatch, decisao="sim", check=None):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("ATALHAR_HOME", str(home))
    monkeypatch.chdir(tmp_path)
    init_db(home / "atalhar.db")
    from atalhar.estimate import estimar

    est = estimar(_cand(), dias=14, tokens_atalho=150)
    res = propor(_cand(), estimativa=est, check=check, agora=AGORA)
    pid = res["id"]
    if decisao:
        decidir(pid, decisao, agora=AGORA)
    return pid, home


def _ref(tmp_path, nome="ref.json"):
    p = tmp_path / nome
    p.write_text((FIX / "ref-ok.json").read_text(encoding="utf-8"), encoding="utf-8")
    return p


def _snapshot(raiz):
    out = {}
    raiz = Path(raiz)
    for p in sorted(raiz.rglob("*")):
        rel = str(p.relative_to(raiz))
        if p.is_dir():
            out[rel + "/"] = "dir"
        else:
            out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def _hashes(diretorio):
    return {
        str(p.relative_to(diretorio)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(Path(diretorio).rglob("*"))
        if p.is_file()
    }


@pytest.mark.parametrize("decisao", ["pendente", "nao", "depois", "nunca"])
def test_sem_sim_nada_criado(tmp_path, monkeypatch, decisao):
    pid, _ = _preparar(tmp_path, monkeypatch, decisao=None if decisao == "pendente" else decisao)
    antes = _snapshot(tmp_path)
    res = scaffold(pid, agora=AGORA)
    depois = _snapshot(tmp_path)
    assert res["estado"] == "sem_autorizacao"
    assert antes == depois
    assert not (tmp_path / "atalhos").exists()


def test_sem_banco(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("ATALHAR_HOME", str(home))
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="livro-caixa vazio"):
        scaffold("p-000000000000")
    assert not (home / "atalhar.db").exists()


def test_id_inexistente(tmp_path, monkeypatch):
    _preparar(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="nao encontrada"):
        scaffold("p-000000000000")


def test_com_sim_cria_arquivos(tmp_path, monkeypatch):
    pid, _ = _preparar(tmp_path, monkeypatch)
    res = scaffold(pid, referencias=[str(_ref(tmp_path))], agora=AGORA)
    assert res["estado"] == "criado"
    assert res["arquivos"] == [
        ".env.example",
        "atalho.py",
        "atalho.yaml",
        "referencias/ref-1.json",
        "test_atalho.py",
    ]
    assert res["referencias"] == 1 and res["campos_esperados"] == 2
    d = Path(res["caminho"])
    contrato = ler_contrato(d / "atalho.yaml")
    assert contrato["id"] == pid
    assert contrato["slug"] == res["slug"]
    assert contrato["estado"] == "rascunho"
    assert contrato["versao_contrato"] == 1
    assert contrato["saida_esperada"]["campos"] == {"nome": "str", "preco": "float"}
    assert contrato["robots"]["permitido"] == "desconhecido"
    assert contrato["paridade"] == {"limiar": 1.0, "referencias": "referencias/"}
    assert res["avisos"]
    assert (d / "referencias" / "ref-1.json").is_file()
    assert "atalhar verify" in res["proximo_passo"]
    assert res["versao"]


def test_slug_deterministico():
    prop = {"id": "p-3f9a1c2b7d4e", "tipo": "consultar", "alvo": "https://api.exemplo.test/itens"}
    s = slug_de(prop)
    assert s == slug_de(prop) == "consultar-api-exemplo-test-3f9a1c"
    assert re.match(r"^[a-z0-9][a-z0-9-]{0,47}$", s)


def test_achatar_caminhos():
    assert achatar({"a": 1, "b": {"c": 2.0}, "itens": [{"preco": 3}]}) == {
        "a": 1,
        "b.c": 2.0,
        "itens": [{"preco": 3}],
        "itens[0].preco": 3,
    }


def test_nunca_sobrescreve(tmp_path, monkeypatch):
    pid, _ = _preparar(tmp_path, monkeypatch)
    ref = _ref(tmp_path)
    r1 = scaffold(pid, referencias=[str(ref)], agora=AGORA)
    h1 = _hashes(r1["caminho"])
    r2 = scaffold(pid, referencias=[str(ref)], agora=AGORA)
    assert r2["estado"] == "ja_existe" and r2["caminho"] == r1["caminho"]
    assert _hashes(r1["caminho"]) == h1
    assert "atalhar verify" in r2["proximo_passo"]


def test_arquivo_com_nome_do_slug(tmp_path, monkeypatch):
    pid, _ = _preparar(tmp_path, monkeypatch)
    slug = slug_de({"id": pid, "tipo": "consultar", "alvo": "https://api.exemplo.test/itens"})
    (tmp_path / "atalhos").mkdir()
    (tmp_path / "atalhos" / slug).write_text("intacto", encoding="utf-8")
    res = scaffold(pid, agora=AGORA)
    assert res["estado"] == "ja_existe"
    assert (tmp_path / "atalhos" / slug).read_text(encoding="utf-8") == "intacto"


def test_slug_e_destino_invalidos(tmp_path, monkeypatch):
    pid, _ = _preparar(tmp_path, monkeypatch)
    for slug in ["../x", "x/y", "", "X", "a" * 49]:
        with pytest.raises(ValueError):
            scaffold(pid, slug=slug, agora=AGORA)
    assert not (tmp_path / "atalhos").exists()
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    with pytest.raises(ValueError, match="link"):
        scaffold(pid, destino=str(link), agora=AGORA)
    assert list(real.iterdir()) == []
    arquivo = tmp_path / "arquivo"
    arquivo.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="diretorio"):
        scaffold(pid, destino=str(arquivo), agora=AGORA)


@pytest.mark.skipif(os.name != "posix", reason="permissao so existe no POSIX")
def test_permissoes(tmp_path, monkeypatch):
    pid, _ = _preparar(tmp_path, monkeypatch)
    res = scaffold(pid, referencias=[str(_ref(tmp_path))], agora=AGORA)
    d = Path(res["caminho"])
    assert stat.S_IMODE(d.stat().st_mode) == 0o700
    assert stat.S_IMODE((d / "referencias").stat().st_mode) == 0o700
    for p in d.rglob("*"):
        if p.is_file():
            assert stat.S_IMODE(p.stat().st_mode) == 0o600, p


def test_nenhum_segredo_nos_arquivos(tmp_path, monkeypatch):
    pid, _ = _preparar(tmp_path, monkeypatch)
    res = scaffold(pid, referencias=[str(_ref(tmp_path))], agora=AGORA)
    for p in Path(res["caminho"]).rglob("*"):
        if p.is_file():
            texto = p.read_text(encoding="utf-8", errors="replace")
            for pat in SECRET_PATTERNS:
                assert not pat.search(texto), f"segredo em {p.name}"
    env = (Path(res["caminho"]) / ".env.example").read_text(encoding="utf-8")
    for linha in env.splitlines():
        linha = linha.strip()
        assert not linha or linha.startswith("#") or linha.endswith("=")


def test_referencia_com_segredo(tmp_path, monkeypatch):
    pid, _ = _preparar(tmp_path, monkeypatch)
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"entradas": {"nota": "api_key=xxxxxxxx"}, "saida": {"nome": "A"}}),
                   encoding="utf-8")
    with pytest.raises(ValueError, match="segredo"):
        scaffold(pid, referencias=[str(ref)], agora=AGORA)
    assert not (tmp_path / "atalhos").exists()


def test_referencia_invalida(tmp_path, monkeypatch):
    pid, _ = _preparar(tmp_path, monkeypatch)
    ruim = tmp_path / "ruim.json"
    ruim.write_text("não e json", encoding="utf-8")
    with pytest.raises(ValueError):
        scaffold(pid, referencias=[str(ruim)], agora=AGORA)
    sem_saida = tmp_path / "sem.json"
    sem_saida.write_text('{"entradas": {}}', encoding="utf-8")
    with pytest.raises(ValueError):
        scaffold(pid, referencias=[str(sem_saida)], agora=AGORA)
    assert not (tmp_path / "atalhos").exists()


def test_bloqueado_nunca(tmp_path, monkeypatch):
    pid, home = _preparar(tmp_path, monkeypatch)
    conn = sqlite3.connect(str(home / "atalhar.db"))
    conn.execute("INSERT INTO nunca (alvo, proposta_id, decidido_em) VALUES (?,?,?)",
                 ("https://api.exemplo.test/itens", pid, AGORA))
    conn.commit()
    conn.close()
    assert scaffold(pid, agora=AGORA)["estado"] == "bloqueado_nunca"
    assert not (tmp_path / "atalhos").exists()


def test_robots_proibe(tmp_path, monkeypatch):
    check = {"degrau": "gerar_script", "robots": {"permitido": True}}
    pid, home = _preparar(tmp_path, monkeypatch, check=check)
    conn = sqlite3.connect(str(home / "atalhar.db"))
    dados = json.loads(conn.execute("SELECT dados_json FROM propostas WHERE id=?", (pid,)).fetchone()[0])
    dados["robots"] = {"permitido": False}
    conn.execute("UPDATE propostas SET dados_json=? WHERE id=?", (json.dumps(dados), pid))
    conn.commit()
    conn.close()
    assert scaffold(pid, agora=AGORA)["estado"] == "robots_proibe"


def test_usar_ferramenta(tmp_path, monkeypatch):
    check = {"degrau": "ferramenta", "ferramenta": {"comando": "gh"}, "robots": {"permitido": True}}
    pid, _ = _preparar(tmp_path, monkeypatch, check=check)
    res = scaffold(pid, agora=AGORA)
    assert res["estado"] == "usar_ferramenta"
    assert "gh" in res["motivo"]


def test_alvo_nao_suportado(tmp_path, monkeypatch):
    pid, home = _preparar(tmp_path, monkeypatch)
    conn = sqlite3.connect(str(home / "atalhar.db"))
    conn.execute("UPDATE propostas SET alvo=? WHERE id=?", ("ftp://exemplo.test/x", pid))
    conn.commit()
    conn.close()
    assert scaffold(pid, agora=AGORA)["estado"] == "alvo_nao_suportado"


def test_scaffold_sem_rede(tmp_path, monkeypatch):
    pid, _ = _preparar(tmp_path, monkeypatch)

    def boom(*a, **k):
        raise RuntimeError("sem rede")

    monkeypatch.setattr(socket, "socket", boom)
    assert scaffold(pid, referencias=[str(_ref(tmp_path))], agora=AGORA)["estado"] == "criado"


def test_teste_gerado_passa_offline(tmp_path, monkeypatch):
    pid, _ = _preparar(tmp_path, monkeypatch)
    res = scaffold(pid, referencias=[str(_ref(tmp_path))], agora=AGORA)
    d = Path(res["caminho"])
    texto = (d / "test_atalho.py").read_text(encoding="utf-8")
    assert "buscar(" not in texto
    assert "executar(" not in texto
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(d / "test_atalho.py")],
        cwd=str(d), capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_cli_codigos_e_json(tmp_path, monkeypatch):
    pid, home = _preparar(tmp_path, monkeypatch, decisao=None)
    env = {**os.environ, "ATALHAR_HOME": str(home)}
    help_ = subprocess.run([sys.executable, "-m", "atalhar", "scaffold", "--help"],
                           capture_output=True, text=True, env=env)
    assert help_.returncode == 0

    sem = subprocess.run([sys.executable, "-m", "atalhar", "scaffold", pid, "--json"],
                         cwd=str(tmp_path), capture_output=True, text=True, env=env)
    assert sem.returncode == 1
    assert json.loads(sem.stdout)["estado"] == "sem_autorizacao"

    decidir(pid, "sim", agora=AGORA)
    ref = _ref(tmp_path)
    ok = subprocess.run([sys.executable, "-m", "atalhar", "scaffold", pid,
                         "--referencia", str(ref), "--json"],
                        cwd=str(tmp_path), capture_output=True, text=True, env=env)
    assert ok.returncode == 0, ok.stderr
    obj = json.loads(ok.stdout)
    assert {"id", "estado", "slug", "caminho", "arquivos", "referencias",
            "campos_esperados", "avisos", "proximo_passo", "versao"} <= set(obj)

    denovo = subprocess.run([sys.executable, "-m", "atalhar", "scaffold", pid, "--json"],
                            cwd=str(tmp_path), capture_output=True, text=True, env=env)
    assert denovo.returncode == 1
    assert json.loads(denovo.stdout)["estado"] == "ja_existe"

    inexistente = subprocess.run([sys.executable, "-m", "atalhar", "scaffold", "p-000000000000"],
                                 cwd=str(tmp_path), capture_output=True, text=True, env=env)
    assert inexistente.returncode == 2
    assert inexistente.stderr.startswith("erro:")
