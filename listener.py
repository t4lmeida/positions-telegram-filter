"""
Listener contínuo do grupo de vagas.

Fica rodando e, a cada nova postagem no grupo de origem, classifica com o Gemini e envia as vagas
relevantes (diretas e adjacentes) para o seu chat e para o grupo de destino (GRUPO_DESTINO_ID).

Compartilha o histórico (vagas_enviadas.json) com a varredura retroativa: se o listener ficar fora
do ar, rode `python retroativo.py --periodo dia` para recuperar o que passou, sem duplicatas.

Extras (opcionais, via .env):
    RESUMO_HORA=08:00          hora local em que o resumo do dia anterior é enviado
    RESUMO_NO_GRUPO=1          1 = resumo (versão simples) também vai ao grupo; 0 = só para você
                               (avisos técnicos e a versão detalhada vão SEMPRE só para o seu chat)
    HEARTBEAT_URL=https://...  URL de monitor externo (ex.: Healthchecks.io) pingada a cada 5 min
    HEARTBEAT_MIN=5            intervalo do ping em minutos
    RPM=12                     máximo de chamadas por minuto ao Gemini

Uso:
    python listener.py

IMPORTANTE: não rode o listener e o retroativo ao mesmo tempo com o mesmo arquivo de sessão:
o Telethon usa SQLite e vai reclamar de "database is locked".
"""
import asyncio
import json
import os
from datetime import datetime, timedelta
from urllib import request

from telethon import events

import banco
import core

RPM = int(os.environ.get("RPM", "12"))
MIN_CHARS_SEM_IMAGEM = 25

destinos = [core.MEU_CHAT_ID] + ([core.GRUPO_DESTINO_ID] if core.GRUPO_DESTINO_ID else [])
historico = core.carregar_historico()  # hashes das vagas já enviadas (compartilhado com o retroativo)
vistos: set[str] = set()  # tudo que já foi analisado nesta execução (evita reclassificar repetidas)
limitador = core.LimitadorRPM(RPM)
semaforo = asyncio.Semaphore(2)
tarefas: set[asyncio.Task] = set()

# ---------------------------------------------------------------- estatísticas diárias
ARQUIVO_ESTATISTICAS = core.DATA_DIR / "estatisticas_diarias.json"
RESUMO_HORA = os.environ.get("RESUMO_HORA", "08:00").strip()
RESUMO_NO_GRUPO = os.environ.get("RESUMO_NO_GRUPO", "1").strip().lower() not in ("0", "false", "nao", "não")
HEARTBEAT_URL = os.environ.get("HEARTBEAT_URL", "").strip()
HEARTBEAT_MIN = int(os.environ.get("HEARTBEAT_MIN", "5"))
CAMPOS = ("postagens", "vagas", "relevantes", "diretas", "adjacentes", "nao_classificadas")


def carregar_estatisticas() -> dict:
    if ARQUIVO_ESTATISTICAS.exists():
        try:
            return json.loads(ARQUIVO_ESTATISTICAS.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


estatisticas = carregar_estatisticas()


def _salvar_estatisticas() -> None:
    ARQUIVO_ESTATISTICAS.write_text(json.dumps(estatisticas, ensure_ascii=False), encoding="utf-8")


def hoje_local() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d")


def estat_registrar(**incrementos: int) -> None:
    dia = estatisticas.setdefault(hoje_local(), {c: 0 for c in CAMPOS})
    for campo, valor in incrementos.items():
        dia[campo] = dia.get(campo, 0) + valor
    for chave in sorted(k for k in estatisticas if not k.startswith("__"))[:-60]:  # guarda 60 dias
        estatisticas.pop(chave, None)
    _salvar_estatisticas()


def montar_resumo(dia: str, detalhado: bool = True) -> str:
    d = estatisticas.get(dia, {})
    vagas, relevantes = d.get("vagas", 0), d.get("relevantes", 0)
    data_br = datetime.strptime(dia, "%Y-%m-%d").strftime("%d/%m/%Y")
    msg = f"📊 Resumo de {data_br}\n"
    if vagas == 0:
        msg += "Nenhuma vaga foi recebida/classificada neste dia."
    else:
        pct = f"{relevantes / vagas * 100:.1f}".replace(".", ",")
        msg += (
            f"Foram recebidas {vagas} vagas, sendo {relevantes} na {core.NOME_AREA}, "
            f"equivalente a {pct}%."
        )
        if relevantes:
            msg += f"\n• Diretas: {d.get('diretas', 0)} | Adjacentes: {d.get('adjacentes', 0)}"
    msg += f"\nPostagens analisadas: {d.get('postagens', 0)}"
    if detalhado and d.get("nao_classificadas"):
        msg += f" ({d['nao_classificadas']} não puderam ser classificadas: erro ou cota do Gemini)"
    return msg


async def resumo_diario_loop() -> None:
    """Envia o resumo do dia anterior uma vez por dia, depois de RESUMO_HORA.
    Se o listener estava desligado na hora, envia assim que voltar (no mesmo dia)."""
    try:
        hora, minuto = (int(x) for x in RESUMO_HORA.split(":"))
    except ValueError:
        hora, minuto = 8, 0
    while True:
        try:
            agora = datetime.now().astimezone()
            hoje = agora.strftime("%Y-%m-%d")
            if (agora.hour, agora.minute) >= (hora, minuto) and estatisticas.get("__ultimo_resumo__") != hoje:
                ontem = (agora - timedelta(days=1)).strftime("%Y-%m-%d")
                await asyncio.to_thread(core.enviar_texto, montar_resumo(ontem))  # você: versão detalhada
                if RESUMO_NO_GRUPO and core.GRUPO_DESTINO_ID:
                    try:  # grupo: versão simples, sem detalhes técnicos
                        await asyncio.to_thread(
                            core.enviar_texto, montar_resumo(ontem, detalhado=False), core.GRUPO_DESTINO_ID
                        )
                    except Exception as exc:
                        print(f"[ERRO RESUMO GRUPO] {exc}")
                estatisticas["__ultimo_resumo__"] = hoje
                _salvar_estatisticas()
                print(f"[RESUMO] enviado: {ontem}")
        except Exception as exc:
            print(f"[ERRO RESUMO] {exc}")
        await asyncio.sleep(60)


alertas_enviados: set[tuple[str, str]] = set()


async def alerta_pessoal(tipo: str, texto: str) -> None:
    """Avisos técnicos vão SOMENTE para o seu chat (nunca para o grupo), no máximo 1 por tipo por dia."""
    chave = (hoje_local(), tipo)
    if chave in alertas_enviados:
        return
    alertas_enviados.add(chave)
    try:
        await asyncio.to_thread(core.enviar_texto, "⚠️ " + texto)  # sem chat_id = seu chat
    except Exception as exc:
        print(f"[ERRO ALERTA] {exc}")


def _ping() -> None:
    with request.urlopen(HEARTBEAT_URL, timeout=15) as resp:
        resp.read()


async def heartbeat_loop() -> None:
    """Avisa um monitor externo que o listener está vivo; se os avisos pararem, o monitor te alerta."""
    while True:
        try:
            await asyncio.to_thread(_ping)
        except Exception as exc:
            print(f"[ERRO HEARTBEAT] {exc}")
        await asyncio.sleep(max(HEARTBEAT_MIN, 1) * 60)


# ---------------------------------------------------------------- processamento das postagens
async def montar_postagem(msgs: list) -> dict:
    p = {"id": min(m.id for m in msgs), "data": msgs[0].date, "texto": "", "imagens": []}
    for m in msgs:
        t = core.texto_da_mensagem(m)  # texto + prévia do link
        if t:
            p["texto"] = (p["texto"] + "\n" + t).strip()
        if len(p["imagens"]) < core.MAX_IMAGENS_POR_POSTAGEM:
            img = await core.baixar_imagem(m)
            if img:
                p["imagens"].append(img)
    return p


async def processar(msgs: list) -> None:
    p = await montar_postagem(msgs)
    texto, imagens = p["texto"], p["imagens"]

    if not texto.strip() and not imagens:
        return
    if not imagens and len(texto.strip()) < MIN_CHARS_SEM_IMAGEM:
        return  # conversa curta: nem gasta cota

    h = core.calcular_hash(texto, imagens)
    if h in vistos or h in historico:
        return
    vistos.add(h)

    try:
        async with semaforo:
            await limitador.esperar()
            resultados = await asyncio.to_thread(core.classificar_vaga, texto, imagens)
    except core.CotaDiariaEsgotada:
        print(f"[COTA] id={p['id']}: cota diária do Gemini esgotada; rode o retroativo depois para recuperar")
        vistos.discard(h)
        estat_registrar(nao_classificadas=1)
        await alerta_pessoal(
            "cota", "A cota diária do Gemini esgotou. As novas vagas não serão classificadas até reiniciar; "
            "depois rode a varredura retroativa para recuperar."
        )
        return
    except core.ModeloIndisponivel as exc:
        print(f"[ERRO] modelo '{core.GEMINI_MODEL}' indisponível: {exc}")
        vistos.discard(h)
        estat_registrar(nao_classificadas=1)
        await alerta_pessoal(
            "modelo", f"O modelo '{core.GEMINI_MODEL}' do Gemini está indisponível. Troque GEMINI_MODEL no .env."
        )
        return
    except Exception as exc:
        print(f"[ERRO CLASSIFICACAO] id={p['id']}: {exc}")
        vistos.discard(h)
        estat_registrar(nao_classificadas=1)
        return

    relevantes = [r for r in resultados if core.eh_vaga_relevante(r)]
    adjacentes = sum(1 for r in relevantes if str(r.get("relevancia")).lower() == "adjacente")
    estat_registrar(
        postagens=1,
        vagas=sum(1 for r in resultados if r.get("is_job") is True),
        relevantes=len(relevantes),
        diretas=len(relevantes) - adjacentes,
        adjacentes=adjacentes,
    )
    try:  # guarda TODAS as vagas (de qualquer área) no banco; falha no banco nunca derruba o listener
        banco.salvar_vagas(p, h, resultados)
    except Exception as exc:
        print(f"[ERRO BANCO] id={p['id']}: {exc}")
    resumo = "; ".join(
        f"{r.get('cargo')} [{r.get('relevancia')}]"
        + (f" <- {r.get('evidencia')}" if core.eh_vaga_relevante(r) else "")
        for r in resultados
    ) or "-"
    print(f"[MSG] id={p['id']} -> {resumo}")
    if not relevantes:
        return

    try:
        for r in relevantes:
            await asyncio.to_thread(core.enviar_vaga, r, p, destinos)
            await asyncio.sleep(1.2)
        historico.add(h)
        core.salvar_historico(historico)
        try:
            banco.marcar_enviadas(h, [i for i, r in enumerate(resultados) if core.eh_vaga_relevante(r)])
        except Exception as exc:
            print(f"[ERRO BANCO] id={p['id']}: {exc}")
        print(f"[ENVIADO] id={p['id']}: {len(relevantes)} vaga(s) relevante(s)")
    except Exception as exc:
        print(f"[ERRO ENVIO] id={p['id']}: {exc}")


async def tratar(msgs: list) -> None:
    try:
        await processar(msgs)
    except Exception as exc:  # um erro numa postagem nunca derruba o listener
        print(f"[ERRO] {exc}")


def agendar(msgs: list) -> None:
    t = asyncio.create_task(tratar(msgs))
    tarefas.add(t)
    t.add_done_callback(tarefas.discard)


@core.client.on(events.Album(chats=core.GRUPO_VAGAS))
async def ao_receber_album(event) -> None:
    agendar(list(event.messages))


@core.client.on(events.NewMessage(chats=core.GRUPO_VAGAS))
async def ao_receber_mensagem(event) -> None:
    if event.message.grouped_id:
        return  # mensagens de álbum são tratadas pelo evento Album
    agendar([event.message])


async def main() -> None:
    for rotina in (resumo_diario_loop, heartbeat_loop if HEARTBEAT_URL else None):
        if rotina:
            tarefas.add(asyncio.create_task(rotina()))
    while True:
        try:
            await core.client.start()
            print(
                f"[LISTENER] ativo | destinos: {', '.join(destinos)} | modelo: {core.GEMINI_MODEL} | {RPM} req/min "
                f"| resumo às {RESUMO_HORA} | heartbeat: {'sim' if HEARTBEAT_URL else 'não'} "
                f"| prompt: {core.VERSAO_PROMPT}"
            )
            await core.client.run_until_disconnected()
        except Exception as exc:
            print(f"[ERRO] conexão caiu: {exc}. Tentando de novo em 30s...")
            await asyncio.sleep(30)


if __name__ == "__main__":
    asyncio.run(main())
