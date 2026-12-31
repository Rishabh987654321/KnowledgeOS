"""Prepares and updates the hosted database. Run by a person, never by the app or a deployment.

    make hosted-roles       once: creates the restricted logins and writes .env.hosted
    make hosted-migrate     before each deployment that needs a newer database

The administrator's address is read from .env.neon. It can see every organization's data, so the
app never gets it. .env.hosted holds the restricted ones, to copy into the host's settings.
"""

import argparse
import os
import secrets
import subprocess
import sys
from pathlib import Path

import certifi
from dotenv import dotenv_values
from sqlalchemy import URL, make_url

ROOT = Path(__file__).resolve().parent.parent
ADMIN_FILE, HOSTED_FILE = ROOT / ".env.neon", ROOT / ".env.hosted"
CERTIFICATES = "/tmp/certificates.pem"  # noqa: S108 -- public, and inside the container
ROLES = {
    "DATABASE_URL": ("knowledgeos_app", "DB_APP_PASSWORD"),
    "WORKER_DATABASE_URL": ("knowledgeos_worker", "DB_WORKER_PASSWORD"),
    "MIGRATION_DATABASE_URL": ("knowledgeos_owner", "DB_OWNER_PASSWORD"),
}


def setting(file: Path, name: str) -> str:
    value = dotenv_values(file).get(name) if file.exists() else None
    if not value:
        sys.exit(f"{name} is missing from {file.name}")
    return value


def admin_url() -> URL:
    # Not through the pooler: it is for many short connections, and the app keeps a few open.
    return make_url(setting(ADMIN_FILE, "DATABASE_URL_UNPOOLED"))


def hosted_urls(admin: URL) -> dict[str, str]:
    """The same passwords each time, so that repeating this changes nothing."""
    known = dotenv_values(HOSTED_FILE) if HOSTED_FILE.exists() else {}
    urls = {}
    for name, (role, _) in ROLES.items():
        old = known.get(name)
        password = make_url(old).password if old else secrets.token_urlsafe(32)
        url = admin.set(drivername="postgresql+asyncpg", username=role, password=password, query={})
        urls[name] = url.render_as_string(hide_password=False)
    return urls


def write_private(file: Path, text: str) -> None:
    file.touch(mode=0o600)
    file.chmod(0o600)
    file.write_text(text)


def connection(admin: URL) -> dict[str, str]:
    """For psql. It must check that it really talks to the hosted database before it logs in."""
    return {
        "PGHOST": admin.host or "",
        "PGPORT": str(admin.port or 5432),
        "PGUSER": admin.username or "",
        "PGPASSWORD": str(admin.password or ""),
        "PGDATABASE": admin.database or "",
        "PGSSLMODE": "verify-full",
        "PGSSLROOTCERT": CERTIFICATES,
    }


def psql(given: dict[str, str], *arguments: str) -> None:
    """In the local database's container, which has psql but no list of trusted certificates."""
    inside = ["docker", "compose", "exec", "-T"]
    subprocess.run(  # noqa: S603
        [*inside, "db", "sh", "-c", f"cat > {CERTIFICATES}"],
        cwd=ROOT,
        input=Path(certifi.where()).read_bytes(),
        check=True,
    )
    # Names only, so that no password is in the command.
    names = [part for name in given for part in ("-e", name)]
    subprocess.run(  # noqa: S603
        [*inside, *names, "db", "psql", "-v", "ON_ERROR_STOP=1", *arguments],
        cwd=ROOT,
        env={**os.environ, **given},
        check=True,
    )


def create_roles() -> None:
    admin = admin_url()
    urls = hosted_urls(admin)
    # Written first: if the next step fails, repeating it uses the same passwords.
    old = HOSTED_FILE.read_text().splitlines() if HOSTED_FILE.exists() else []
    others = [line for line in old if line.split("=")[0] not in urls]
    write_private(
        HOSTED_FILE, "\n".join([*others, *(f"{name}={url}" for name, url in urls.items()), ""])
    )
    passwords = {
        variable: str(make_url(urls[name]).password) for name, (_, variable) in ROLES.items()
    }
    psql({**connection(admin), **passwords}, "-q", "-f", "/bootstrap.sql")
    print(f"The restricted logins are ready, and their addresses are in {HOSTED_FILE.name}.")


def migrate() -> None:
    url = setting(HOSTED_FILE, "MIGRATION_DATABASE_URL")
    print(f"Updating {make_url(url).host}")
    alembic = [sys.executable, "-m", "alembic", "-c", "apps/api/alembic.ini"]
    env = {**os.environ, "MIGRATION_DATABASE_URL": url}
    for command in (["current"], ["upgrade", "head"], ["current"]):
        subprocess.run([*alembic, *command], cwd=ROOT, env=env, check=True)  # noqa: S603


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("roles", "migrate"))
    create_roles() if parser.parse_args().action == "roles" else migrate()
