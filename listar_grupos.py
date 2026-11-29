"""
Lista os seus grupos/canais do Telegram com os respectivos IDs, para você preencher
TG_GRUPO_VAGAS (e GRUPO_DESTINO_ID) no .env.

Uso:
    python listar_grupos.py
"""
import asyncio

import core


async def main() -> None:
    await core.client.start()
    print(f"{'ID':>16}  Nome")
    async for d in core.client.iter_dialogs():
        if d.is_group or d.is_channel:
            print(f"{d.id:>16}  {d.name}")
    await core.client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
