"""Development-only CLI for submitting the internal deterministic diagnostic task."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from uuid import UUID

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.integrations.supabase import create_supabase_http_client
from app.jobs.dispatcher import RedisJobDispatcher
from app.repositories.jobs import BackgroundJobRepository
from app.services.jobs import BackgroundJobService


async def _run_cli(args: argparse.Namespace) -> int:
    settings = get_settings()
    configure_logging(level=logging.WARNING, app_env=settings.app_env)
    if settings.is_production or not settings.enable_diagnostic_jobs:
        sys.stderr.write("Error: Diagnostic CLI is disabled in production environments.\n")
        return 1

    user_id = UUID(args.user_id)
    project_id = UUID(args.project_id) if args.project_id else None
    room_id = UUID(args.room_id) if args.room_id else None

    http_client = create_supabase_http_client(settings)
    try:
        service = BackgroundJobService(
            settings=settings,
            job_repository=BackgroundJobRepository(settings=settings, http_client=http_client),
            dispatcher=RedisJobDispatcher(settings=settings),
        )
        job, created = await service.submit_job(
            user_id=user_id,
            job_type="diagnostic_echo",
            project_id=project_id,
            room_id=room_id,
            idempotency_key=args.idempotency_key,
            payload={
                "message": args.message,
                "iterations": args.iterations,
            },
        )
        sys.stdout.write(
            json.dumps({"created": created, "job": job.model_dump(mode="json")}, indent=2) + "\n"
        )
        return 0
    finally:
        await http_client.aclose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ruumivo dev diagnostic job submission CLI")
    parser.add_argument("--user-id", required=True, help="Target authenticated user UUID.")
    parser.add_argument("--project-id", default=None, help="Optional owned project UUID.")
    parser.add_argument("--room-id", default=None, help="Optional owned room UUID.")
    parser.add_argument("--message", default="ruumivo-worker-check", help="Diagnostic message.")
    parser.add_argument("--iterations", type=int, default=3, help="Hashing iterations (1-10).")
    parser.add_argument("--idempotency-key", default=None, help="Optional idempotency key.")
    args = parser.parse_args(argv)
    return asyncio.run(_run_cli(args))


if __name__ == "__main__":
    sys.exit(main())
