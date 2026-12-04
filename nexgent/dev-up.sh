#!/bin/sh
set -eu

cd "$(dirname "$0")"

# The application database belongs to the separate RAG Compose project.
# Wait for it before starting services that run migrations at startup.
docker compose --project-directory RAG --env-file RAG/.env -f RAG/compose.yaml up -d --wait postgres
docker compose up --build -d "$@"
