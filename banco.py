"""
Banco de dados SQLite (vagas.db) com TODAS as vagas classificadas, de qualquer área.

Guarda só dados estruturados da vaga (cargo, empresa, área, cidade/UF, modalidade, contrato, salário...).
NÃO guarda imagens, o texto original da postagem nem telefones/e-mails: o prompt proíbe contatos nos campos.

Uso na linha de comando:
    python banco.py resumo                       # panorama do banco
    python banco.py exportar vagas.csv           # exporta tudo para CSV (abre no Excel)
    python banco.py exportar ti.csv --area tecnologia --desde 2026-11-01
"""
import argparse
import csv
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

import core

ARQUIVO_BANCO = core.DATA_DIR / "vagas.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS vagas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    postagem_hash TEXT NOT NULL,          -- identifica a postagem de origem (evita duplicatas)
    indice INTEGER NOT NULL DEFAULT 0,    -- posição da vaga dentro da postagem (álbuns têm várias)
    grupo_origem INTEGER,
    msg_id INTEGER,
    postada_em TEXT NOT NULL,             -- data/hora da postagem, UTC (ISO 8601)
    capturada_em TEXT NOT NULL,           -- quando entrou no banco, UTC
    cargo TEXT,
    empresa TEXT,
    area TEXT,                            -- lista fixa (ex.: tecnologia, saude, comercial_vendas)
    subarea TEXT,                         -- texto curto livre (ex.: redes, caixa)
    relevancia TEXT,                      -- encaixe no critério do projeto: direta | adjacente | nenhuma
    modalidade TEXT,
    tipo_contrato TEXT,
    senioridade TEXT,
    escolaridade TEXT,
    cidade TEXT,
    uf TEXT,
    local_texto TEXT,
    salario_min REAL,                     -- mensal, em reais
    salario_max REAL,
    beneficios TEXT,
    canal_candidatura TEXT,               -- só o tipo (email, whatsapp, link...), nunca o contato
    resumo TEXT,
    enviada_em TEXT,                      -- quando foi enviada ao grupo (NULL = não enviada)
    modelo TEXT,
    versao_prompt TEXT,
    UNIQUE (postagem_hash, indice)
);
CREATE INDEX IF NOT EXISTS idx_vagas_postada ON vagas (postada_em);
CREATE INDEX IF NOT EXISTS idx_vagas_area ON vagas (area, postada_em);
CREATE INDEX IF NOT EXISTS idx_vagas_local ON vagas (uf, cidade);
CREATE INDEX IF NOT EXISTS idx_vagas_relevancia ON vagas (relevancia);
"""

_VAZIOS = {"", "null", "none", "n/a", "na", "nao_informado", "não informado", "nao informado",
           "não especificado", "nao especificado", "não informada", "nao informada"}

COLUNAS_EXPORTACAO = (
    "postada_em", "cargo", "empresa", "area", "subarea", "relevancia", "modalidade", "tipo_contrato",
    "senioridade", "escolaridade", "cidade", "uf", "salario_min", "salario_max", "beneficios",
    "canal_candidatura", "resumo",
)


def conectar() -> sqlite3.Connection:
    con = sqlite3.connect(ARQUIVO_BANCO, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")  # leitura e escrita ao mesmo tempo (listener + consultas)
    con.executescript(SCHEMA)
    return con


def _txt(v, maximo: int = 600) -> str | None:
    if v is None:
        return None
    t = " ".join(str(v).split())
    return None if t.lower() in _VAZIOS else t[:maximo]


def _enum(v) -> str | None:
    t = _txt(v, 60)
    return t.lower().replace(" ", "_") if t else None


def _num(v) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if v > 0 else None
    t = str(v).lower().replace("r$", "").strip()
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        n = float(t)
    except ValueError:
        return None
    return n if n > 0 else None


def _uf(v) -> str | None:
    t = _txt(v, 4)
    return t.upper() if t and len(t) == 2 else None


_UPSERT = """
INSERT INTO vagas (
    postagem_hash, indice, grupo_origem, msg_id, postada_em, capturada_em, cargo, empresa, area, subarea,
    relevancia, modalidade, tipo_contrato, senioridade, escolaridade, cidade, uf, local_texto,
    salario_min, salario_max, beneficios, canal_candidatura, resumo, modelo, versao_prompt
) VALUES (
    :postagem_hash, :indice, :grupo_origem, :msg_id, :postada_em, :capturada_em, :cargo, :empresa, :area, :subarea,
    :relevancia, :modalidade, :tipo_contrato, :senioridade, :escolaridade, :cidade, :uf, :local_texto,
    :salario_min, :salario_max, :beneficios, :canal_candidatura, :resumo, :modelo, :versao_prompt
)
ON CONFLICT (postagem_hash, indice) DO UPDATE SET
    cargo = excluded.cargo, empresa = excluded.empresa, area = excluded.area, subarea = excluded.subarea,
    relevancia = excluded.relevancia, modalidade = excluded.modalidade,
    tipo_contrato = excluded.tipo_contrato, senioridade = excluded.senioridade,
    escolaridade = excluded.escolaridade, cidade = excluded.cidade, uf = excluded.uf,
    local_texto = excluded.local_texto, salario_min = excluded.salario_min,
    salario_max = excluded.salario_max, beneficios = excluded.beneficios,
    canal_candidatura = excluded.canal_candidatura, resumo = excluded.resumo,
    modelo = excluded.modelo, versao_prompt = excluded.versao_prompt
"""  # na reclassificação atualiza os dados, mas preserva capturada_em e enviada_em


def salvar_vagas(postagem: dict, postagem_hash: str, resultados: list[dict]) -> int:
    """Grava (ou atualiza) cada vaga encontrada na postagem. Retorna quantas foram gravadas."""
    agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    postada = postagem["data"].astimezone(timezone.utc).isoformat(timespec="seconds")
    gravadas = 0
    with closing(conectar()) as con, con:
        for i, r in enumerate(resultados):
            if r.get("is_job") is not True:
                continue
            con.execute(_UPSERT, {
                "postagem_hash": postagem_hash, "indice": i,
                "grupo_origem": core.GRUPO_VAGAS, "msg_id": postagem["id"],
                "postada_em": postada, "capturada_em": agora,
                "cargo": _txt(r.get("cargo"), 200), "empresa": _txt(r.get("empresa"), 200),
                "area": _enum(r.get("area")), "subarea": _txt(r.get("categoria"), 100),
                "relevancia": _enum(r.get("relevancia")), "modalidade": _enum(r.get("modalidade")),
                "tipo_contrato": _enum(r.get("tipo_contrato")), "senioridade": _enum(r.get("senioridade")),
                "escolaridade": _enum(r.get("escolaridade")),
                "cidade": _txt(r.get("cidade"), 100), "uf": _uf(r.get("uf")),
                "local_texto": _txt(r.get("local"), 200),
                "salario_min": _num(r.get("salario_min")), "salario_max": _num(r.get("salario_max")),
                "beneficios": _txt(r.get("beneficios"), 300),
                "canal_candidatura": _enum(r.get("canal_candidatura")),
                "resumo": _txt(r.get("resumo"), 800),
                "modelo": core.GEMINI_MODEL, "versao_prompt": core.VERSAO_PROMPT,
            })
            gravadas += 1
    return gravadas


def marcar_enviadas(postagem_hash: str, indices: list[int]) -> None:
    """Registra que as vagas foram enviadas ao grupo."""
    if not indices:
        return
    agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    marcas = ",".join("?" for _ in indices)
    with closing(conectar()) as con, con:
        con.execute(
            f"UPDATE vagas SET enviada_em = ? WHERE postagem_hash = ? AND indice IN ({marcas})",
            [agora, postagem_hash, *indices],
        )


# ---------------------------------------------------------------- linha de comando
def _tabela(con, titulo: str, sql: str, params=()) -> None:
    print(f"\n{titulo}")
    for linha in con.execute(sql, params):
        print(f"  {str(linha[0] if linha[0] is not None else '(vazio)'):<32} {linha[1]:>6}")


def resumo() -> None:
    with closing(conectar()) as con:
        total = con.execute("SELECT count(*) FROM vagas").fetchone()[0]
        if not total:
            print("O banco ainda está vazio.")
            return
        ini, fim = con.execute("SELECT min(postada_em), max(postada_em) FROM vagas").fetchone()
        com_salario = con.execute("SELECT count(*) FROM vagas WHERE salario_min IS NOT NULL").fetchone()[0]
        print(f"Vagas no banco: {total}  |  de {ini[:10]} a {fim[:10]}")
        print(f"Com salário informado: {com_salario} ({com_salario / total * 100:.0f}%)")
        _tabela(con, "Por área:", "SELECT area, count(*) n FROM vagas GROUP BY area ORDER BY n DESC")
        _tabela(con, "Relevância para o critério do projeto:",
                "SELECT relevancia, count(*) n FROM vagas GROUP BY relevancia ORDER BY n DESC")
        _tabela(con, "Tipo de contrato:",
                "SELECT tipo_contrato, count(*) n FROM vagas GROUP BY tipo_contrato ORDER BY n DESC")
        _tabela(con, "Modalidade:", "SELECT modalidade, count(*) n FROM vagas GROUP BY modalidade ORDER BY n DESC")
        _tabela(con, "Top 10 cidades:",
                "SELECT cidade || '/' || coalesce(uf, '?'), count(*) n FROM vagas "
                "WHERE cidade IS NOT NULL GROUP BY 1 ORDER BY n DESC LIMIT 10")
        _tabela(con, "Top 10 cargos:",
                "SELECT lower(cargo), count(*) n FROM vagas WHERE cargo IS NOT NULL "
                "GROUP BY 1 ORDER BY n DESC LIMIT 10")


def exportar(caminho: str, desde: str | None, area: str | None) -> None:
    sql, params = f"SELECT {', '.join(COLUNAS_EXPORTACAO)} FROM vagas WHERE 1=1", []
    if desde:
        sql += " AND postada_em >= ?"
        params.append(desde)
    if area:
        sql += " AND area = ?"
        params.append(area)
    sql += " ORDER BY postada_em"
    with closing(conectar()) as con:
        linhas = con.execute(sql, params).fetchall()
    # utf-8 com BOM: o Excel abre os acentos corretamente
    with open(caminho, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(COLUNAS_EXPORTACAO)
        w.writerows([tuple(l) for l in linhas])
    print(f"{len(linhas)} vagas exportadas para {caminho}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Consulta e exporta o banco de vagas")
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("resumo", help="mostra um panorama do banco")
    e = sub.add_parser("exportar", help="exporta para CSV")
    e.add_argument("arquivo")
    e.add_argument("--desde", help="data inicial no formato AAAA-MM-DD")
    e.add_argument("--area", help="filtra por área (ex.: tecnologia)")
    args = parser.parse_args()
    if args.comando == "resumo":
        resumo()
    else:
        exportar(args.arquivo, args.desde, args.area)
