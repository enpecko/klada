import logging
from datetime import timedelta

from celery import shared_task
from celery.exceptions import Retry
from django.conf import settings
from django.db import connection, close_old_connections
from django.utils import timezone

from .models import OrisSyncJob
from .oris_jobs import ActiveOrisSyncJobError, enqueue_oris_sync_job
from .services.oris_ingestion import (
    ingestion_has_errors,
    run_oris_ingestion,
    sync_player_oris_results,
)


logger = logging.getLogger(__name__)
ORIS_SYNC_ADVISORY_LOCK = 87310421


@shared_task(
    bind=True,
    name="klada.execute_oris_sync_job",
    acks_late=True,
    reject_on_worker_lost=True,
    max_retries=60,
)
def execute_oris_sync_job(self, job_id):
    close_old_connections()
    lock_acquired = False
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_try_advisory_lock(%s)", [ORIS_SYNC_ADVISORY_LOCK]
            )
            lock_acquired = cursor.fetchone()[0]
        if not lock_acquired:
            raise self.retry(countdown=30)

        job = OrisSyncJob.objects.get(pk=job_id)
        if job.status in {
            OrisSyncJob.Status.SUCCEEDED,
            OrisSyncJob.Status.PARTIAL,
            OrisSyncJob.Status.FAILED,
        }:
            return job.status

        now = timezone.now()
        if job.status == OrisSyncJob.Status.QUEUED:
            job.status = OrisSyncJob.Status.RUNNING
            job.started_at = now
        job.progress_message = (
            f"Připravuji načtení výsledků pro {job.player}."
            if job.player_id is not None
            else "Připravuji načtení závodů z ORISu."
        )
        job.save(update_fields=["status", "started_at", "progress_message"])

        def update_progress(message):
            OrisSyncJob.objects.filter(pk=job.pk).update(progress_message=message[:250])

        try:
            if job.player_id is not None:
                totals = {
                    "result_sync": sync_player_oris_results(
                        job.player,
                        job.date_from,
                        job.date_to,
                        progress=update_progress,
                    )
                }
            else:
                totals = run_oris_ingestion(
                    job.date_from,
                    job.date_to,
                    progress=update_progress,
                )
        except Exception as exc:
            job.status = OrisSyncJob.Status.FAILED
            job.finished_at = timezone.now()
            job.progress_message = "Synchronizace selhala."
            job.error_summary = f"{type(exc).__name__}: {exc}"[:5000]
            job.save(
                update_fields=[
                    "status",
                    "finished_at",
                    "progress_message",
                    "error_summary",
                ]
            )
            raise

        errors = []
        for section in totals.values():
            errors.extend(section.get("error_details", []))
        job.counters = totals
        job.error_summary = "\n".join(errors)[:10000]
        job.status = (
            OrisSyncJob.Status.PARTIAL
            if ingestion_has_errors(totals)
            else OrisSyncJob.Status.SUCCEEDED
        )
        job.progress_message = (
            "Dokončeno s chybami."
            if job.status == OrisSyncJob.Status.PARTIAL
            else "Synchronizace dokončena."
        )
        job.finished_at = timezone.now()
        job.save(
            update_fields=[
                "counters",
                "error_summary",
                "status",
                "progress_message",
                "finished_at",
            ]
        )
        return job.status
    except Retry:
        raise
    except Exception:
        logger.exception("ORIS sync job %s failed", job_id)
        raise
    finally:
        if lock_acquired:
            try:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT pg_advisory_unlock(%s)", [ORIS_SYNC_ADVISORY_LOCK]
                    )
            except Exception:
                logger.exception("Could not release ORIS sync advisory lock")
        close_old_connections()


@shared_task(name="klada.enqueue_weekly_oris_sync")
def enqueue_weekly_oris_sync():
    today = timezone.localdate()
    date_from = today - timedelta(days=settings.ORIS_AUTO_SYNC_PAST_DAYS)
    date_to = today + timedelta(days=settings.ORIS_AUTO_SYNC_FUTURE_DAYS)
    try:
        job = enqueue_oris_sync_job(
            date_from,
            date_to,
            source=OrisSyncJob.Source.SCHEDULED,
            scheduled_for=today,
        )
    except ActiveOrisSyncJobError as exc:
        logger.info(
            "Daily ORIS sync skipped because job %s is %s",
            exc.job.pk,
            exc.job.status,
        )
        return None
    if job is None:
        logger.info("Weekly ORIS sync was already queued for %s", today)
        return None
    return job.pk
