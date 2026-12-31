"""Read messages from the contact form: make messages. Delete one: make messages DELETE=<id>

For whoever runs KnowledgeOS. It uses the owner's database address, because the app itself can't
read these messages. Set DATABASE to read another database than the one in .env.
"""

import argparse
import asyncio
import os
import sys
from uuid import UUID

from dotenv import load_dotenv
from knowledgeos_db import create_engine
from sqlalchemy import text


async def main(delete: UUID | None) -> None:
    load_dotenv()
    engine = create_engine(os.environ["MIGRATION_DATABASE_URL"], pool_size=1)
    async with engine.begin() as connection:
        if delete:
            done = await connection.execute(
                text("DELETE FROM contact_messages WHERE id = :id"), {"id": delete}
            )
            print("Deleted." if done.rowcount else "There is no such message.")
        else:
            rows = (
                await connection.execute(text("SELECT * FROM contact_messages ORDER BY created_at"))
            ).all()
            for row in rows:
                print(f"{row.created_at:%Y-%m-%d %H:%M} UTC  {row.topic}  {row.id}")
                print(f"From: {row.name} <{row.email}>\n\n{row.message}\n\n{'-' * 60}")
            print(f"{len(rows)} message{'' if len(rows) == 1 else 's'}")
    await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delete", type=UUID)
    sys.exit(asyncio.run(main(parser.parse_args().delete)))
