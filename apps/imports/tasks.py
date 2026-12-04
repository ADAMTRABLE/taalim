"""
Part 16: "Import runs as an async Celery job (large files, potentially
slow validation)." The actual parsing/validation logic lives in
services.py as a plain synchronous function — this task is a thin
wrapper so production deployments can dispatch it via `.delay()`
without blocking the request. Tests and the view call
`services.parse_and_validate_csv()` directly rather than through this
task, since this sandbox has no live Celery worker/broker to dispatch
against — the task wrapper exists for real deployments (Docker
Compose's `celery_worker` service, from Phase 1) to use.
"""

from celery import shared_task

from apps.core.tenant_context import tenant_context


@shared_task
def process_import_batch_task(*, entity_type: str, csv_content: str, school_id: str, actor_id: str, original_filename: str = ""):
    from apps.accounts.models import UserAccount
    from apps.core.db import sync_db_session_tenant
    from apps.imports.services import parse_and_validate_csv

    with tenant_context(school_id):
        sync_db_session_tenant(school_id)
        actor = UserAccount.objects.get(id=actor_id)
        batch = parse_and_validate_csv(
            entity_type=entity_type, csv_content=csv_content, school_id=school_id,
            actor=actor, original_filename=original_filename,
        )
        sync_db_session_tenant(None)
    return str(batch.id)
