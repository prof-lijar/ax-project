# Development database startup

Date: 2026-11-30

## Implemented

`dev-up.sh` starts the existing RAG PostgreSQL Compose service, waits for its
health check, then builds and starts the Nexgent development stack. The database
continues to use the `nexgent-rag-postgres-data` volume, its existing Compose
project and network, and the loopback-only host port 5433. No database or
credential migration is performed.

Run from the project root:

```bash
sudo ./dev-up.sh
```

Additional service names may be passed to the script. The separate production
Compose stack is unchanged.

## Validation and limits

The startup ordering was checked against both Compose files and the configured
database endpoints. Shell syntax and Compose configuration were validated.
The Docker daemon is inaccessible to this assistant account, so the database
start and full application health remain unverified. To verify on the host:

```bash
sudo ./dev-up.sh
sudo docker compose ps -a
sudo docker compose logs --no-color --tail=100 sumin-migrate backend
```

`sumin-migrate` currently prints a generic error for database failures. If it
still exits after PostgreSQL is healthy, inspect its configuration and database
permissions separately.
