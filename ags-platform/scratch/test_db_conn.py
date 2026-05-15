import asyncio
import asyncpg
import os

async def test_conn():
    url = "postgresql://ags:ags_dev_pass@localhost:5432/ags_db"
    try:
        conn = await asyncpg.connect(url)
        print("Connected successfully")
        await conn.close()
    except Exception as e:
        print(f"Failed to connect: {e}")

if __name__ == "__main__":
    asyncio.run(test_conn())
