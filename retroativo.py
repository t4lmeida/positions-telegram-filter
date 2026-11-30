"""
Varredura retroativa do grupo de vagas do Telegram.

Lê as mensagens do período (dia, semana, mês ou N dias), classifica com o Gemini e envia pelo bot
apenas as vagas que se encaixam no seu critério (criterio.txt), com a imagem ou o texto.

Uso:
    python retroativo.py --periodo dia
    python retroativo.py --periodo semana
    python retroativo.py --periodo mes
    python retroativo.py --dias 3
    python retroativo.py --periodo semana --dry-run          # só imprime, não envia
    python retroativo.py --periodo mes --ignorar-historico   # reenvia mesmo as já enviadas
    python retroativo.py --periodo mes --so-banco            # só alimenta o banco (vagas.db), sem enviar
"""
import argparse
import asyncio
import time
from datetime import datetime, timedelta

import banco
import core


def calcular_inicio(periodo: str | None, dias: int | None) -> datetime:
    agora = datetime.now().astimezone()
    if dias:
        return agora - timedelta(days=dias)
    if periodo == "dia":
        return agora.replace(hour=0, minute=0, second=0, microsecond=0)  # hoje desde 00:00
    if periodo == "semana":
        return agora - timedelta(days=7)
    if periodo == "mes":
        return agora - timedelta(days=30)
    raise ValueError("Informe --periodo ou --dias")


async def coletar_postagens(inicio: datetime) -> list[dict]:
    """Percorre o grupo do mais novo para o mais antigo até passar do início do período.
    Mensagens de um mesmo álbum (grouped_id) viram uma única postagem."""
    postagens: dict[str, dict] = {}
    total_msgs = 0

    async for msg in core.client.iter_messages(core.GRUPO_VAGAS):
        if msg.date < inicio:
            break
        total_msgs += 1

        chave = f"album-{msg.grouped_id}" if msg.grouped_id else f"msg-{msg.id}"
        p = postagens.setdefault(chave, {"id": msg.id, "data": msg.date, "texto": "", "imagens": []})
        p["id"] = min(p["id"], msg.id)
        if msg.raw_text and msg.raw_text.strip():
            p["texto"] = (p["texto"] + "\n" + msg.raw_text).strip()
        if len(p["imagens"]) < core.MAX_IMAGENS_POR_POSTAGEM:
            img = await core.baixar_imagem(msg)
            if img:
                p["imagens"].append(img)

    print(f"[COLETA] {total_msgs} mensagens -> {len(postagens)} postagens no período")
    return sorted(postagens.values(), key=lambda p: p["data"])  # da mais antiga para a mais nova


async def classificar_postagem(
    sem: asyncio.Semaphore, limitador: core.LimitadorRPM, n: int, total: int, p: dict
) -> list[dict]:
    """Classifica uma postagem; o semáforo limita chamadas simultâneas e o limitador o ritmo por minuto."""
    async with sem:
        if core.COTA["esgotada"]:
            raise core.CotaDiariaEsgotada("cota diária já esgotada")
        await limitador.esperar()
        try:
            resultados = await asyncio.to_thread(core.classificar_vaga, p["texto"], p["imagens"])
        except core.CotaDiariaEsgotada:
            core.COTA["esgotada"] = True
            raise
    for r in resultados:
        print(
            f"[{n}/{total}] id={p['id']} is_job={r.get('is_job')} "
            f"relevancia={r.get('relevancia')} cargo={r.get('cargo')}"
        )
    return resultados


async def main(args) -> None:
    t0 = time.time()
    destinos = []
    if args.destino in ("ambos", "eu"):
        destinos.append(core.MEU_CHAT_ID)
    if args.destino in ("ambos", "grupo"):
        if core.GRUPO_DESTINO_ID:
            destinos.append(core.GRUPO_DESTINO_ID)
        elif args.destino == "grupo":
            print("[ERRO] --destino grupo exige GRUPO_DESTINO_ID no .env")
            return
    inicio = calcular_inicio(args.periodo, args.dias)
    print(f"[DESTINOS] {', '.join(destinos)}")
    print(f"[PERÍODO] desde {inicio.strftime('%d/%m/%Y %H:%M')} até agora")

    # sempre carrega o histórico para não perdê-lo ao salvar; --ignorar-historico só desliga o filtro
    historico = core.carregar_historico()
    pular = set() if (args.ignorar_historico or args.so_banco) else historico
    nao_enviar = args.dry_run or args.so_banco
    hashes_sessao: set[str] = set()

    await core.client.start()
    postagens = await coletar_postagens(inicio)
    await core.client.disconnect()
    print(f"[TEMPO] coleta: {time.time() - t0:.0f}s")

    # 1) separa o que realmente precisa ir para o Gemini
    candidatas: list[tuple[str, dict]] = []
    for p in postagens:
        if not p["texto"].strip() and not p["imagens"]:
            continue
        # sem imagem e com texto muito curto = conversa, descarta sem gastar a cota da API
        if not p["imagens"] and len(p["texto"].strip()) < 25:
            continue
        h = core.calcular_hash(p["texto"], p["imagens"])
        if h in hashes_sessao or h in pular:
            continue
        hashes_sessao.add(h)
        candidatas.append((h, p))

    cache = {"__versao__": core.VERSAO_PROMPT} if args.sem_cache else core.carregar_cache()
    novas = [(h, p) for h, p in candidatas if h not in cache]
    print(
        f"[ANÁLISE] {len(candidatas)} postagens ({len(candidatas) - len(novas)} já no cache, "
        f"{len(novas)} para o Gemini a {args.rpm} req/min, {args.paralelo} em paralelo)"
    )

    # 2) classifica as novas, respeitando o limite por minuto
    sem = asyncio.Semaphore(args.paralelo)
    limitador = core.LimitadorRPM(args.rpm)
    novas_saidas = await asyncio.gather(
        *(classificar_postagem(sem, limitador, n, len(novas), p) for n, (_, p) in enumerate(novas, 1)),
        return_exceptions=True,
    )
    print(f"[TEMPO] classificação: {time.time() - t0:.0f}s acumulados")

    for (h, _), saida in zip(novas, novas_saidas):
        if isinstance(saida, list):
            cache[h] = saida
    core.salvar_cache(cache)

    for s_ in novas_saidas:
        if isinstance(s_, core.ModeloIndisponivel):
            print(f"[ERRO] Modelo '{core.GEMINI_MODEL}' indisponível: {s_}")
            print("Defina GEMINI_MODEL no .env com um modelo disponível e rode de novo.")
            return
    if any(isinstance(s_, core.CotaDiariaEsgotada) for s_ in novas_saidas):
        print("[AVISO] Cota diária do Gemini esgotada. O que já foi classificado ficou no cache;")
        print("        rode de novo depois que a cota reiniciar para continuar de onde parou.")

    por_hash = {h: s_ for (h, _), s_ in zip(novas, novas_saidas)}
    saidas = [cache[h] if h in cache else por_hash.get(h, []) for h, _ in candidatas]

    # 3) envia as vagas relevantes em ordem cronológica
    analisadas = vagas_relevantes = erros = 0
    for (h, p), saida in zip(candidatas, saidas):
        if isinstance(saida, Exception):
            erros += 1
            print(f"[ERRO CLASSIFICACAO] postagem {p['id']}: {saida}")
            continue

        analisadas += 1
        try:  # guarda TODAS as vagas (de qualquer área) no banco
            banco.salvar_vagas(p, h, saida)
        except Exception as exc:
            print(f"[ERRO BANCO] postagem {p['id']}: {exc}")
        relevantes = [r for r in saida if core.eh_vaga_relevante(r)]
        if not relevantes:
            continue
        vagas_relevantes += len(relevantes)

        if nao_enviar:
            print(
                f"[RELEVANTE] id={p['id']}: "
                + "; ".join(f"{r.get('cargo')} [{r.get('relevancia')}]" for r in relevantes)
                + " (dry-run, não enviado)"
            )
            continue
        try:
            for r in relevantes:
                await asyncio.to_thread(core.enviar_vaga, r, p, destinos)
                await asyncio.sleep(1.2)  # respeita o limite do bot
            historico.add(h)
            core.salvar_historico(historico)  # salva a cada envio: se cair, não reenvia
            try:
                banco.marcar_enviadas(h, [i for i, r in enumerate(saida) if core.eh_vaga_relevante(r)])
            except Exception as exc:
                print(f"[ERRO BANCO] postagem {p['id']}: {exc}")
        except Exception as exc:
            erros += 1
            print(f"[ERRO ENVIO BOT] postagem {p['id']}: {exc}")

    resumo = (
        f"Varredura concluída ({inicio.strftime('%d/%m/%Y')} até hoje): "
        f"{analisadas} postagens analisadas, {vagas_relevantes} vagas relevantes, {erros} erros."
    )
    print(f"\n[FIM] {resumo} Tempo total: {time.time() - t0:.0f}s")
    if not nao_enviar:
        await asyncio.to_thread(core.enviar_texto, "✅ " + resumo)  # só para o seu chat


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Varredura retroativa de vagas do Telegram")
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--periodo", choices=["dia", "semana", "mes"],
                       help="dia = hoje desde 00:00; semana = 7 dias; mes = 30 dias")
    grupo.add_argument("--dias", type=int, help="últimos N dias")
    parser.add_argument("--dry-run", action="store_true", help="classifica e imprime, sem enviar pelo bot")
    parser.add_argument("--ignorar-historico", action="store_true",
                        help="reenvia vagas já enviadas em execuções anteriores")
    parser.add_argument("--paralelo", type=int, default=3, help="chamadas simultâneas ao Gemini (padrão 3)")
    parser.add_argument("--rpm", type=int, default=12,
                        help="máximo de chamadas por minuto (padrão 12; ajuste ao limite da sua conta)")
    parser.add_argument("--destino", choices=["ambos", "eu", "grupo"], default="ambos",
                        help="onde enviar: seu chat, o grupo (GRUPO_DESTINO_ID) ou ambos (padrão)")
    parser.add_argument("--so-banco", action="store_true",
                        help="carga histórica: classifica e grava no banco, ignorando o histórico, SEM enviar nada")
    parser.add_argument("--sem-cache", action="store_true", help="ignora o cache e reclassifica tudo")
    asyncio.run(main(parser.parse_args()))
