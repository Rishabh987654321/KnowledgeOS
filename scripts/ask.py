"""Ask a question from the terminal, as one of your users: make ask Q="..."

For development only. It needs the database settings, so it trusts whoever runs it, but it finds
exactly what that user would find.
"""

import argparse
import asyncio
import os
import shlex
import sys

from app.core.config import ApiSettings
from app.core.dependencies import CurrentUser
from app.core.errors import ApiError
from app.repositories import organizations
from app.services.answering import Answer, Asker, Stage, Token, ask
from knowledgeos_common.logging import configure_logging
from knowledgeos_common.settings import AppEnv, ConfigError, exit_config_error, load_settings
from knowledgeos_db import create_engine, create_session_factory, tenant_session
from knowledgeos_db.models import User
from knowledgeos_db.session import SessionFactory
from knowledgeos_rag.providers import open_providers
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError


async def find_asker(
    sessions: SessionFactory, question: str, email: str | None, slug: str | None
) -> tuple[CurrentUser, str]:
    async with tenant_session(sessions) as session:
        users = (await session.execute(select(User.id, User.email))).all()
    found = []
    for user in users:
        if email and user.email.lower() != email.lower():
            continue
        async with tenant_session(sessions, user_id=user.id) as session:
            for org in await organizations.list_for_user(session, user.id):
                if not slug or org.slug == slug:
                    found.append((CurrentUser(user.id, user.email, access_token=""), org.slug))
    if len(found) == 1:
        return found[0]
    if not found:
        raise SystemExit("No such user or organization. Sign up in the web app first.")
    orgs = {org for _, org in found}
    choices = "\n".join(
        f"  make ask Q={shlex.quote(question)} EMAIL={user.email}"
        + (f" ORG={org}" if len(orgs) > 1 else "")
        for user, org in found
    )
    raise SystemExit(f"Who is asking? People can see different documents. Run one of:\n{choices}")


def pages(start: int | None, end: int | None) -> str:
    if start is None:
        return ""
    return f", page {start}" if end in (None, start) else f", pages {start}-{end}"


async def main(args: argparse.Namespace, settings: ApiSettings) -> None:
    engine = create_engine(settings.database_url.get_secret_value())
    sessions = create_session_factory(engine)
    try:
        user, slug = await find_asker(sessions, args.question, args.email, args.org)
        async with open_providers(settings) as providers:
            asker = Asker(sessions, providers, settings)
            async for event in ask(asker, slug, user, args.question):
                match event:
                    case Stage(name):
                        print(f"({name}...)", file=sys.stderr)
                    case Token(text) if args.stream:
                        print(text, end="", flush=True)
                    case Answer():
                        show(event)
    except ApiError as exc:
        raise SystemExit(exc.message) from None
    except (SQLAlchemyError, OSError) as exc:
        reason = type(exc).__name__
        raise SystemExit(f"The database can't be used ({reason}). Run make migrate.") from None
    finally:
        await engine.dispose()


def show(answer: Answer) -> None:
    print(f"\n{answer.text}\n")
    if answer.cut_short:
        print("(The answer was cut off at its length limit.)\n")
    for source in answer.citations:
        found = source.candidate
        section = f", {found.heading}" if found.heading else ""
        where = pages(source.page_start, source.page_end)
        print(f"[{source.label}] {found.title}{section}{where}\n     {source.snippet}")
    print(f"\nCitations: {answer.status}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", nargs="?", default=os.environ.get("Q", ""))
    parser.add_argument("--email", default=os.environ.get("EMAIL") or None)
    parser.add_argument("--org", default=os.environ.get("ORG") or None)
    parser.add_argument("--stream", action="store_true", help="also print it as it is written")
    try:
        loaded = load_settings(ApiSettings)
    except ConfigError as exc:
        exit_config_error(exc)
    if loaded.app_env not in (AppEnv.development, AppEnv.test):
        raise SystemExit("This is only for development")
    configure_logging("WARNING")
    asyncio.run(main(parser.parse_args(), loaded))
