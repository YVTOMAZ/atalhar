"""T10: testa a regra para agentes (skills/atalhar/SKILL.md) e docs/agentes.md.

So biblioteca padrao + pytest. Offline e deterministico: --help nao cria
atalhar.db e nenhum teste executa comandos que toquem no livro-caixa.
"""

import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SKILL = REPO / "skills" / "atalhar" / "SKILL.md"
AGENTES = REPO / "docs" / "agentes.md"

# report so existe no PR #19; e citado apenas na frase condicional (secao
# '## Opcional' na SKILL.md; docs/agentes.md nao tem secao condicional)
SUBCOMANDOS = {"init", "log", "import", "detect", "estimate", "route",
               "check", "propose", "scaffold", "verify", "decide"}

CONDICIONAL = re.compile(r"atalhar\s+report\b", re.IGNORECASE)
SEGREDO = re.compile(r"sk-[A-Za-z0-9]|ghp_[A-Za-z0-9]|AKIA[A-Z0-9]|"
                     r"password\s*=\s*\S|token\s*=\s*\S")


def _linhas(texto):
    return texto.splitlines()


def _excede(texto, maximo):
    return len(_linhas(texto)) > maximo


def _cited_comandos(texto):
    achados = []
    for m in re.finditer(r"atalhar\s+([a-z][a-z0-9_-]*)", texto):
        sub = m.group(1)
        if sub in SUBCOMANDOS:
            achados.append(sub)
    return achados


def _fora_condicional(texto):
    # 'atalhar report' so e permitido na secao '## Opcional' ate a proxima
    # secao (ou fim); fora dela, o comando ainda nao existe no main (crit. 3)
    return re.sub(r"## Opcional.*?(?=^## |\Z)", "", texto,
                  flags=re.DOTALL | re.MULTILINE)


def test_tamanho_maximo():
    assert not _excede(SKILL.read_text(encoding="utf-8"), 60)
    assert not _excede("\n".join("l" for _ in range(60)), 60)
    assert _excede("\n".join("l" for _ in range(61)), 60)


def test_frontmatter():
    texto = SKILL.read_text(encoding="utf-8")
    assert texto.startswith("---\n")
    bloco = texto.split("---", 2)[1]
    assert re.search(r"^name:\s*atalhar\s*$", bloco, re.MULTILINE)
    m = re.search(r"^description:\s*(.+)$", bloco, re.MULTILINE)
    assert m and 1 <= len(m.group(1).strip()) <= 1024


def test_comandos_existem():
    for caminho in (SKILL, AGENTES):
        texto = caminho.read_text(encoding="utf-8")
        assert not CONDICIONAL.search(_fora_condicional(texto)), (
            f"{caminho.name}: 'atalhar report' fora da frase condicional "
            "(so e garantido quando existir no main)")
        for sub in _cited_comandos(texto):
            help_txt = subprocess.run(
                [sys.executable, "-m", "atalhar", sub, "--help"],
                capture_output=True, text=True, cwd=REPO)
            assert help_txt.returncode == 0, f"{sub}: help falhou"


def test_flags_existem():
    pares = {
        SKILL.read_text(encoding="utf-8"): SKILL,
        AGENTES.read_text(encoding="utf-8"): AGENTES,
    }
    for texto, caminho in pares.items():
        # flags citadas na continuacao (linha quebrada) do comando
        # pertencem a ele: o trecho entre uma mencao 'atalhar <sub>' e a
        # proxima mencao e conferido contra o help de <sub>
        mencoes = list(re.finditer(r"atalhar\s+([a-z][a-z0-9_-]*)", texto))
        for i, m in enumerate(mencoes):
            sub = m.group(1)
            if sub not in SUBCOMANDOS:
                continue
            fim = mencoes[i + 1].start() if i + 1 < len(mencoes) else len(texto)
            for flag in re.findall(r"--[\w-]+", texto[m.end():fim]):
                help_txt = subprocess.run(
                    [sys.executable, "-m", "atalhar", sub, "--help"],
                    capture_output=True, text=True, cwd=REPO)
                assert help_txt.returncode == 0, f"{sub}: help falhou"
                assert flag in help_txt.stdout, (
                    f"{caminho.name}: flag {flag} nao existe em {sub}")


def test_regra_de_ouro():
    texto = SKILL.read_text(encoding="utf-8").lower()
    for palavra in ("pergunt", "sim", "economia estimada", "check",
                    "log", "decide", "nunca contornar"):
        assert palavra in texto, f"falta palavra-chave: {palavra}"
    for limite in ("captcha", "paywall", "robots"):
        assert limite in texto, f"falta limite: {limite}"


def test_links_e_segredos():
    for caminho in (SKILL, AGENTES):
        texto = caminho.read_text(encoding="utf-8")
        for m in re.finditer(r"\]\(([^)#h][^)]*)\)", texto):
            alvo = REPO / "skills" / "atalhar" / m.group(1).strip()
            if not alvo.exists():
                alvo = REPO / "docs" / m.group(1).strip()
            assert alvo.exists(), f"link quebrado: {m.group(1)}"
        assert not SEGREDO.search(texto), f"possivel segredo em {caminho.name}"
