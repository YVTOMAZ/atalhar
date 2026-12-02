"""Verificacao de paridade do atalho contra as referencias locais."""

import json
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .ledger import connect, data_dir, db_path, redact_nota
from .propose import pode_criar
from .scaffold import (
    SCHEMA_ATALHOS,
    SLUG_RE,
    achatar,
    escrever_contrato,
    ler_contrato,
    tipo_de,
)

ROTULO = "paridade medida contra referencias locais; nao e medicao de economia"
LIMIAR_PADRAO = 1.0
FALHAS_ATE_QUEBRAR = 3
PROXIMO_ATIVO = "use o atalho e registre com atalhar log --origem atalho ..."
PROXIMO_QUEBRADO = "atalho quebrado: continue com a IA; reparo exige nova proposta e novo sim do usuario"


def env_minimo(home):
    env = {}
    for chave in ("PATH", "HOME", "LANG", "LC_ALL", "SYSTEMROOT"):
        if chave in os.environ:
            env[chave] = os.environ[chave]
    env["ATALHAR_HOME"] = str(home)
    return env


def comparar(esperado, obtido, mostrar_valores=False):
    esperados = achatar(esperado)
    obtidos = achatar(obtido)
    divergentes = []
    iguais = 0
    for campo, valor in esperados.items():
        tipo_esperado = tipo_de(valor)
        if campo in obtidos:
            tipo_obtido = tipo_de(obtidos[campo])
            if tipo_obtido == tipo_esperado and obtidos[campo] == valor:
                iguais += 1
                continue
        else:
            tipo_obtido = "ausente"
        divergente = {"campo": campo, "esperado_tipo": tipo_esperado, "obtido_tipo": tipo_obtido}
        if mostrar_valores:
            divergente["esperado"] = valor
            divergente["obtido"] = obtidos.get(campo)
        divergentes.append(divergente)
    return {
        "campos_total": len(esperados),
        "campos_iguais": iguais,
        "divergentes": divergentes,
        "extras": sorted(set(obtidos) - set(esperados)),
    }


def _agora(agora):
    if agora is None:
        return datetime.now(timezone.utc)
    if isinstance(agora, datetime):
        return agora.astimezone(timezone.utc) if agora.tzinfo else agora.replace(tzinfo=timezone.utc)
    from .detect import parse_ts

    return parse_ts(agora) or datetime.now(timezone.utc)


def _resolver_destino(destino):
    caminho = Path(destino).expanduser()
    if caminho.exists():
        if caminho.is_symlink():
            raise ValueError("destino nao pode ser link simbolico")
        if not caminho.is_dir():
            raise ValueError("destino precisa ser um diretorio")
    return caminho.resolve()


def _resolver_limiar(limiar, contrato):
    if limiar is None:
        limiar = (contrato.get("paridade") or {}).get("limiar", LIMIAR_PADRAO)
    try:
        limiar = float(limiar)
    except (TypeError, ValueError) as erro:
        raise ValueError("limiar invalido") from erro
    if limiar < 0 or limiar > 1:
        raise ValueError("limiar deve estar entre 0 e 1")
    return limiar


def _referencias(atalho_dir, contrato):
    relativo = str((contrato.get("paridade") or {}).get("referencias") or "referencias/")
    refdir = (atalho_dir / relativo).resolve()
    if atalho_dir not in refdir.parents and refdir != atalho_dir:
        raise ValueError("pasta de referencias fora do atalho")
    arquivos = sorted(refdir.glob("ref-*.json"))
    if not arquivos:
        raise ValueError("sem referencias; adicione referencias/ref-N.json")
    lista = []
    for arquivo in arquivos:
        try:
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as erro:
            raise ValueError(f"referencia invalida: {arquivo}") from erro
        if not isinstance(dados, dict) or not isinstance(dados.get("saida"), dict):
            raise ValueError(f"referencia invalida: {arquivo}")
        entradas = dados.get("entradas") or {}
        if not isinstance(entradas, dict):
            raise ValueError(f"referencia invalida: {arquivo}")
        lista.append({"arquivo": arquivo.name, "entradas": entradas, "saida": dados["saida"]})
    return lista


def _executar(atalho_dir, entradas, timeout):
    env = env_minimo(data_dir())
    try:
        proc = subprocess.run(
            [sys.executable, "atalho.py", "--entradas", json.dumps(entradas)],
            cwd=str(atalho_dir),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return None, "timeout ao executar o atalho"
    except OSError as erro:
        return None, redact_nota(f"falha ao executar o atalho: {erro}")
    if proc.returncode != 0:
        erro = (proc.stderr or "").strip() or f"atalho saiu com codigo {proc.returncode}"
        return None, redact_nota(erro)
    try:
        saida = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None, redact_nota("saida do atalho nao e JSON")
    if not isinstance(saida, dict):
        return None, redact_nota("saida do atalho nao e um objeto JSON")
    return saida, None


def _recusa(slug, id_, agora_dt, motivo):
    return {
        "slug": slug,
        "id": id_,
        "estado": "sem_autorizacao",
        "motivo": motivo,
        "proximo_passo": f"atalhar decide {id_} sim (somente o usuario decide)",
        "verificado_em": agora_dt.isoformat(),
        "versao": __version__,
    }


def verificar(slug, *, destino="atalhos", limiar=None, timeout=30, mostrar_valores=False,
              agora=None, conn=None):
    if not SLUG_RE.match(slug or ""):
        raise ValueError("slug invalido (use [a-z0-9-], ate 48 caracteres)")

    atalho_dir = _resolver_destino(destino) / slug
    if not atalho_dir.is_dir():
        raise ValueError(f"atalho nao encontrado: {slug}")
    try:
        contrato = ler_contrato(atalho_dir / "atalho.yaml")
    except (OSError, json.JSONDecodeError) as erro:
        raise ValueError(f"contrato invalido: {slug}") from erro

    agora_dt = _agora(agora)
    pid = contrato.get("id")
    if not isinstance(pid, str) or not pid:
        raise ValueError("contrato sem id")

    caminho_db = db_path()
    if not caminho_db.exists():
        raise ValueError("livro-caixa vazio: rode atalhar init e atalhar propose")

    fechou = conn is None
    if fechou:
        conn = connect(caminho_db)
    try:
        try:
            row = conn.execute("SELECT * FROM propostas WHERE id=?", (pid,)).fetchone()
        except sqlite3.OperationalError:
            row = None
        if row is None or not pode_criar(pid, conn=conn):
            return _recusa(slug, pid, agora_dt, f"proposta {pid} sem 'sim' registrado")
        if conn.execute("SELECT 1 FROM nunca WHERE alvo=?", (row["alvo"],)).fetchone() is not None:
            return _recusa(slug, pid, agora_dt, f"alvo {row['alvo']} esta na lista nunca")

        limiar = _resolver_limiar(limiar, contrato)
        referencias = _referencias(atalho_dir, contrato)

        resultados = []
        for ref in referencias:
            total = len(achatar(ref["saida"]))
            saida, erro = _executar(atalho_dir, ref["entradas"], timeout)
            if erro is not None:
                resultados.append({
                    "arquivo": ref["arquivo"], "campos_total": total, "campos_iguais": 0,
                    "taxa": 0.0, "divergentes": [], "extras": [], "erro": erro,
                })
                continue
            comparacao = comparar(ref["saida"], saida, mostrar_valores)
            taxa = comparacao["campos_iguais"] / comparacao["campos_total"] if comparacao["campos_total"] else 0.0
            resultados.append({
                "arquivo": ref["arquivo"],
                "campos_total": comparacao["campos_total"],
                "campos_iguais": comparacao["campos_iguais"],
                "taxa": taxa,
                "divergentes": comparacao["divergentes"],
                "extras": comparacao["extras"],
                "erro": None,
            })

        taxa_global = min(item["taxa"] for item in resultados)
        if any(item["erro"] for item in resultados):
            resultado = "erro"
        elif all(item["taxa"] >= limiar for item in resultados):
            resultado = "ativo"
        else:
            resultado = "reprovado"

        linha = conn.execute("SELECT * FROM atalhos WHERE slug=?", (slug,)).fetchone()
        falhas = int(linha["falhas_seguidas"]) if linha is not None else 0
        if resultado == "ativo":
            falhas = 0
            estado = "ativo"
            proximo = PROXIMO_ATIVO
        else:
            falhas += 1
            estado = "quebrado" if falhas >= FALHAS_ATE_QUEBRAR else "reprovado"
            proximo = PROXIMO_QUEBRADO if estado == "quebrado" else "verifique a mudanca no site antes de tentar de novo"

        caminho_txt = str(atalho_dir)
        conn.executescript(SCHEMA_ATALHOS)
        conn.execute(
            """INSERT INTO atalhos
            (slug, proposta_id, impressao_digital, caminho, estado, falhas_seguidas,
             criado_em, atualizado_em)
            VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(slug) DO UPDATE SET
              caminho=excluded.caminho,
              estado=excluded.estado,
              falhas_seguidas=excluded.falhas_seguidas,
              atualizado_em=excluded.atualizado_em""",
            (
                slug, pid, contrato.get("impressao_digital") or "", caminho_txt, estado,
                falhas, contrato.get("criado_em") or agora_dt.isoformat(), agora_dt.isoformat(),
            ),
        )
        conn.execute(
            """INSERT INTO verificacoes
            (slug, verificado_em, referencias, campos_total, campos_iguais, taxa, limiar, resultado)
            VALUES (?,?,?,?,?,?,?,?)""",
            (
                slug, agora_dt.isoformat(), len(resultados),
                sum(item["campos_total"] for item in resultados),
                sum(item["campos_iguais"] for item in resultados),
                taxa_global, limiar, resultado,
            ),
        )
        contrato["estado"] = estado
        escrever_contrato(atalho_dir / "atalho.yaml", contrato)
        conn.commit()
    finally:
        if fechou:
            conn.close()

    return {
        "slug": slug,
        "id": pid,
        "estado": estado,
        "limiar": limiar,
        "taxa": taxa_global,
        "falhas_seguidas": falhas,
        "referencias": resultados,
        "rotulo": ROTULO,
        "proximo_passo": proximo,
        "verificado_em": agora_dt.isoformat(),
        "versao": __version__,
    }
