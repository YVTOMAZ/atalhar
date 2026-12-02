"""Criacao de atalhos locais, somente com consentimento registrado."""

import json
import os
import re
import sqlite3
import string
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from . import __version__
from .ledger import SECRET_PATTERNS, connect, db_path
from .propose import pode_criar

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
MAX_REFERENCIAS = 3
MAX_REFERENCIA_BYTES = 256 * 1024
CABECALHO_YAML = (
    "# atalho.yaml gerado por atalhar scaffold. "
    "Formato: YAML 1.2 no subconjunto JSON (lido com json.loads).\n"
)

SCHEMA_ATALHOS = """
CREATE TABLE IF NOT EXISTS atalhos (
    slug TEXT PRIMARY KEY,
    proposta_id TEXT NOT NULL,
    impressao_digital TEXT NOT NULL,
    caminho TEXT NOT NULL,
    estado TEXT NOT NULL,
    falhas_seguidas INTEGER NOT NULL DEFAULT 0,
    criado_em TEXT NOT NULL,
    atualizado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS verificacoes (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL,
    verificado_em TEXT NOT NULL,
    referencias INTEGER NOT NULL,
    campos_total INTEGER NOT NULL,
    campos_iguais INTEGER NOT NULL,
    taxa REAL NOT NULL,
    limiar REAL NOT NULL,
    resultado TEXT NOT NULL
);
"""


def tipo_de(valor):
    if valor is None:
        return "null"
    if isinstance(valor, bool):
        return "bool"
    if isinstance(valor, int):
        return "int"
    if isinstance(valor, float):
        return "float"
    if isinstance(valor, str):
        return "str"
    if isinstance(valor, list):
        return "list"
    if isinstance(valor, dict):
        return "dict"
    return type(valor).__name__


def achatar(obj, prefixo=""):
    saida = {}
    if isinstance(obj, dict):
        if not obj and prefixo:
            saida[prefixo] = {}
        for chave, valor in obj.items():
            caminho = f"{prefixo}.{chave}" if prefixo else str(chave)
            saida.update(achatar(valor, caminho))
    elif isinstance(obj, list):
        if prefixo:
            saida[prefixo] = obj
        for indice, valor in enumerate(obj):
            saida.update(achatar(valor, f"{prefixo}[{indice}]"))
    else:
        saida[prefixo] = obj
    return saida


def _agora(agora):
    if agora is None:
        return datetime.now(timezone.utc)
    if isinstance(agora, datetime):
        return agora.astimezone(timezone.utc) if agora.tzinfo else agora.replace(tzinfo=timezone.utc)
    from .detect import parse_ts

    return parse_ts(agora) or datetime.now(timezone.utc)


def _slugificar(texto):
    return re.sub(r"[^a-z0-9]+", "-", str(texto or "").lower()).strip("-")


def slug_de(proposta):
    tipo = _slugificar(proposta.get("tipo") or "atalho") or "atalho"
    try:
        host = _slugificar(urlsplit(str(proposta.get("alvo") or "")).hostname or "")
    except ValueError:
        host = ""
    sufixo = _slugificar(str(proposta.get("id") or "")[2:8])
    partes = [parte for parte in (tipo[:20], host[:24], sufixo[:8]) if parte]
    slug = re.sub(r"-+", "-", "-".join(partes)).strip("-")
    if len(slug) > 48:
        slug = slug[:48].rstrip("-")
    return slug


def ler_contrato(caminho):
    texto = Path(caminho).read_text(encoding="utf-8")
    corpo = "\n".join(linha for linha in texto.splitlines() if not linha.lstrip().startswith("#"))
    dados = json.loads(corpo)
    if not isinstance(dados, dict):
        raise ValueError("contrato invalido")
    return dados


def _novo_arquivo(caminho, texto):
    try:
        fd = os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except OSError as erro:
        raise ValueError(f"falha ao escrever {caminho}: {erro}") from erro
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as arquivo:
            arquivo.write(texto)
    except Exception:
        try:
            os.unlink(caminho)
        except OSError:
            pass
        raise


def escrever_contrato(caminho, contrato, *, exclusivo=False):
    caminho = Path(caminho)
    texto = CABECALHO_YAML + json.dumps(contrato, ensure_ascii=False, indent=2) + "\n"
    if exclusivo:
        _novo_arquivo(caminho, texto)
        return caminho
    tmp = caminho.with_name(caminho.name + ".tmp")
    _novo_arquivo(tmp, texto)
    try:
        os.replace(tmp, caminho)
    except OSError as erro:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise ValueError(f"falha ao reescrever {caminho}: {erro}") from erro
    return caminho


def _template(nome):
    return (Path(__file__).resolve().parent / "templates" / nome).read_text(encoding="utf-8")


def _inferir_saida(referencias):
    campos = {}
    for ref in referencias:
        for caminho, valor in achatar(ref["saida"]).items():
            campos.setdefault(caminho, tipo_de(valor))
    return {caminho: campos[caminho] for caminho in sorted(campos)}


def _inferir_entradas(referencias):
    tipos = {}
    for ref in referencias:
        for nome, valor in ref["entradas"].items():
            tipos.setdefault(nome, tipo_de(valor))
    return [{"nome": nome, "tipo": tipos[nome]} for nome in sorted(tipos)]


def _validar_referencia(dados, origem):
    if not isinstance(dados, dict) or not isinstance(dados.get("saida"), dict):
        raise ValueError(f"referencia invalida: {origem}")
    entradas = dados.get("entradas") or {}
    if not isinstance(entradas, dict):
        raise ValueError(f"referencia invalida: {origem}")
    return entradas, dados["saida"]


def _resolver_destino(destino):
    caminho = Path(destino).expanduser()
    if caminho.exists():
        if caminho.is_symlink():
            raise ValueError("destino nao pode ser link simbolico")
        if not caminho.is_dir():
            raise ValueError("destino precisa ser um diretorio")
    return caminho.resolve()


def _ler_referencias(caminhos):
    if len(caminhos) > MAX_REFERENCIAS:
        raise ValueError(f"no maximo {MAX_REFERENCIAS} referencias")
    lista = []
    for caminho in caminhos:
        origem = Path(caminho)
        try:
            bruto = origem.read_bytes()
        except OSError as erro:
            raise ValueError(f"referencia ilegivel: {origem}: {erro}") from erro
        if len(bruto) > MAX_REFERENCIA_BYTES:
            raise ValueError(f"referencia grande demais: {origem}")
        texto = bruto.decode("utf-8", errors="replace")
        if any(padrao.search(texto) for padrao in SECRET_PATTERNS):
            raise ValueError(f"referencia parece conter segredo: {origem}")
        try:
            dados = json.loads(texto)
        except json.JSONDecodeError as erro:
            raise ValueError(f"referencia invalida: {origem}") from erro
        entradas, saida = _validar_referencia(dados, origem)
        lista.append({"entradas": entradas, "saida": saida})
    return lista


def _limpar(criados):
    for caminho in reversed(criados):
        try:
            if caminho.is_dir():
                os.rmdir(caminho)
            else:
                os.unlink(caminho)
        except OSError:
            pass


def _recusa(estado, motivo, proximo, **extra):
    res = {
        "estado": estado,
        "motivo": motivo,
        "proximo_passo": proximo,
        "versao": __version__,
    }
    res.update(extra)
    return res


def scaffold(id, *, destino="atalhos", slug=None, referencias=(), agora=None, conn=None):
    caminho_db = db_path()
    if not caminho_db.exists():
        raise ValueError("livro-caixa vazio: rode atalhar init e atalhar propose")

    agora_dt = _agora(agora)
    fechou = conn is None
    if fechou:
        conn = connect(caminho_db)
    try:
        try:
            row = conn.execute("SELECT * FROM propostas WHERE id=?", (id,)).fetchone()
        except sqlite3.OperationalError:
            row = None
        if row is None:
            raise ValueError(f"proposta nao encontrada: {id}")

        if not pode_criar(id, conn=conn):
            atual = row["estado"]
            return _recusa(
                "sem_autorizacao",
                f"proposta {id} esta {atual}; sem 'sim' registrado nada e criado",
                f"atalhar decide {id} sim (somente o usuario decide)",
                id=id,
                estado_atual=atual,
            )

        alvo = row["alvo"] or ""
        if conn.execute("SELECT 1 FROM nunca WHERE alvo=?", (alvo,)).fetchone() is not None:
            return _recusa(
                "bloqueado_nunca",
                f"alvo {alvo} esta na lista nunca",
                "continuar com a IA",
                id=id,
            )

        try:
            dados = json.loads(row["dados_json"])
        except (TypeError, json.JSONDecodeError):
            dados = {}
        if not isinstance(dados, dict):
            dados = {}

        robots = dados.get("robots") if isinstance(dados.get("robots"), dict) else {}
        permitido = robots.get("permitido")
        avisos = []
        if permitido is False:
            return _recusa(
                "robots_proibe",
                "robots.txt proibe; nenhum script foi gerado",
                "continuar com a IA",
                id=id,
            )
        if permitido is True:
            robots_contrato = True
        else:
            robots_contrato = "desconhecido"
            avisos.append(f"robots desconhecido: rode atalhar check {alvo} antes de usar")

        caminho_sugerido = dados.get("caminho") or "sem medição"
        if str(caminho_sugerido).startswith("ferramenta existente"):
            comando = str(caminho_sugerido).split(":", 1)[1].strip() if ":" in str(caminho_sugerido) else ""
            return _recusa(
                "usar_ferramenta",
                f"caminho mais barato ja existe: {caminho_sugerido}",
                f"use {comando}".strip(),
                id=id,
            )

        partes = urlsplit(alvo)
        if partes.scheme not in ("http", "https") or partes.username or partes.password or not partes.hostname:
            return _recusa(
                "alvo_nao_suportado",
                "o MVP so gera atalho para URL http(s) publica",
                "continuar com a IA",
                id=id,
            )

        if slug is None:
            slug = slug_de({"id": row["id"], "tipo": row["tipo"], "alvo": alvo})
        elif not SLUG_RE.match(slug or ""):
            raise ValueError("slug invalido (use [a-z0-9-], ate 48 caracteres)")

        destino_final = _resolver_destino(destino)
        final = destino_final / slug
        if final.parent != destino_final:
            raise ValueError("slug fora do destino")

        if os.path.lexists(final):
            return _recusa(
                "ja_existe",
                f"ja existe {final}; nada foi alterado",
                f"atalhar verify {slug}",
                id=id,
                caminho=str(final),
            )

        lista_refs = _ler_referencias(referencias)

        campos = _inferir_saida(lista_refs)
        entradas = _inferir_entradas(lista_refs)
        if not lista_refs:
            avisos.append("sem referencias; adicione referencias/ref-N.json antes do verify")

        contrato = {
            "versao_contrato": 1,
            "id": row["id"],
            "slug": slug,
            "impressao_digital": row["impressao_digital"],
            "tipo": row["tipo"],
            "alvo": alvo,
            "entradas": entradas,
            "saida_esperada": {"tipo": "object", "campos": campos},
            "limite_taxa": {"intervalo_minimo_s": 1.0},
            "robots": {"permitido": robots_contrato, "fonte": f"proposta {row['id']} (atalhar check)"},
            "user_agent": f"atalhar/{__version__} (+https://github.com/YVTOMAZ/atalhar)",
            "paridade": {"limiar": 1.0, "referencias": "referencias/"},
            "estado": "rascunho",
            "registro": (
                f"atalhar log --origem atalho --fingerprint {row['impressao_digital']} "
                f"--tipo {row['tipo']} --alvo {alvo} --tokens-entrada N --tokens-saida N"
            ),
            "criado_em": agora_dt.isoformat(),
            "versao": __version__,
        }

        atalho_py = string.Template(_template("atalho.py.tmpl")).substitute(
            slug=slug, versao=__version__
        )

        criados = []
        destino_existia = destino_final.exists()
        try:
            os.makedirs(destino_final, mode=0o700, exist_ok=True)
            if not destino_existia:
                criados.append(destino_final)
            os.mkdir(final, 0o700)
            criados.append(final)
            refdir = final / "referencias"
            os.mkdir(refdir, 0o700)
            criados.append(refdir)

            for nome, texto in (
                (".env.example", _template("env.example.tmpl")),
                ("atalho.py", atalho_py),
                ("test_atalho.py", _template("test_atalho.py.tmpl")),
            ):
                _novo_arquivo(final / nome, texto)
                criados.append(final / nome)
            escrever_contrato(final / "atalho.yaml", contrato, exclusivo=True)
            criados.append(final / "atalho.yaml")

            arquivos = [".env.example", "atalho.py", "atalho.yaml", "test_atalho.py"]
            for indice, ref in enumerate(lista_refs, 1):
                nome = f"referencias/ref-{indice}.json"
                texto = json.dumps(
                    {"entradas": ref["entradas"], "saida": ref["saida"]},
                    ensure_ascii=False, indent=2,
                ) + "\n"
                _novo_arquivo(final / nome, texto)
                criados.append(final / nome)
                arquivos.append(nome)

            conn.executescript(SCHEMA_ATALHOS)
            conn.execute(
                """INSERT INTO atalhos
                (slug, proposta_id, impressao_digital, caminho, estado, falhas_seguidas,
                 criado_em, atualizado_em)
                VALUES (?,?,?,?,?,0,?,?)
                ON CONFLICT(slug) DO UPDATE SET
                  proposta_id=excluded.proposta_id,
                  impressao_digital=excluded.impressao_digital,
                  caminho=excluded.caminho,
                  estado='rascunho',
                  falhas_seguidas=0,
                  atualizado_em=excluded.atualizado_em""",
                (
                    slug, row["id"], row["impressao_digital"], str(final), "rascunho",
                    agora_dt.isoformat(), agora_dt.isoformat(),
                ),
            )
            conn.commit()
        except Exception as erro:
            _limpar(criados)
            if isinstance(erro, ValueError):
                raise
            raise ValueError(f"falha ao criar atalho: {erro}") from erro

        if lista_refs:
            proximo = f"atalhar verify {slug}"
        else:
            proximo = f"adicione referencias/ref-N.json em {final / 'referencias'} e rode atalhar verify {slug}"

        return {
            "id": row["id"],
            "estado": "criado",
            "slug": slug,
            "caminho": str(final),
            "arquivos": sorted(arquivos),
            "referencias": len(lista_refs),
            "campos_esperados": len(campos),
            "avisos": avisos,
            "proximo_passo": proximo,
            "versao": __version__,
        }
    finally:
        if fechou:
            conn.close()
