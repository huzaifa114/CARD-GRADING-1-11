import asyncio

import asyncpg


async def test():
    try:
        conn = await asyncpg.connect("postgresql://ags:ags_dev_pass@127.0.0.1:5432/ags_db")
        print("Success!")
        await conn.close()
    except Exception as e:
        print(f"Failed: {e}")


asyncio.run(test())
