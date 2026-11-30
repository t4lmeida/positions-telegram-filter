"""
Apaga TODAS as mensagens do grupo de DESTINO (GRUPO_DESTINO_ID). IRREVERSÍVEL.

Serve, por exemplo, para limpar mensagens de teste antes de reenviar as vagas.
Nunca mexe no grupo de origem: se GRUPO_DESTINO_ID for igual a TG_GRUPO_VAGAS, recusa.
Sua conta precisa ser dona ou administradora do grupo, com permissão de apagar mensagens.

Uso (pare o listener antes, por causa do arquivo de sessão):
    python limpar_destino.py
"""
import asyncio

import core


async def main() -> None:
    if not core.GRUPO_DESTINO_ID:
        raise SystemExit("GRUPO_DESTINO_ID não está definido no .env.")
    destino = int(core.GRUPO_DESTINO_ID)
    if destino == core.GRUPO_VAGAS:
        raise SystemExit("Recusado: o destino é o MESMO grupo de origem (TG_GRUPO_VAGAS).")

    await core.client.start()
    entidade = await core.client.get_entity(destino)
    nome = getattr(entidade, "title", str(destino))
    ids = [m.id async for m in core.client.iter_messages(entidade)]
    print(f"Grupo de destino: {nome} (ID {destino})")
    print(f"Mensagens encontradas: {len(ids)}")
    if not ids:
        await core.client.disconnect()
        return

    resposta = input("Para apagar TODAS elas, digite o nome do grupo exatamente como aparece acima:\n> ")
    if resposta.strip() != nome:
        print("Nome diferente: nada foi apagado.")
        await core.client.disconnect()
        return

    for i in range(0, len(ids), 100):  # o Telegram apaga até 100 por pedido
        await core.client.delete_messages(entidade, ids[i:i + 100])
    print(f"Pronto: {len(ids)} mensagens apagadas.")
    await core.client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
