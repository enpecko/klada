from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from .models import OrisSyncJob


class ActiveOrisSyncJobError(Exception):
    def __init__(self, job):
        self.job = job
        super().__init__("Jiná synchronizace ORIS už čeká nebo probíhá.")


class OrisJobDispatchError(Exception):
    pass


def _fail_stale_jobs():
    now = timezone.now()
    stale_before = now - timedelta(hours=3)
    OrisSyncJob.objects.filter(
        Q(status=OrisSyncJob.Status.QUEUED, created_at__lt=stale_before)
        | Q(status=OrisSyncJob.Status.RUNNING, started_at__lt=stale_before)
    ).update(
        status=OrisSyncJob.Status.FAILED,
        finished_at=now,
        progress_message="Úloha překročila časový limit a byla označena jako neúspěšná.",
        error_summary="Synchronizace zůstala aktivní déle než 3 hodiny.",
    )


def enqueue_oris_sync_job(
    date_from,
    date_to,
    *,
    source=OrisSyncJob.Source.MANUAL,
    requested_by=None,
    scheduled_for=None,
    player=None,
):
    if date_from > date_to:
        raise ValueError("Začátek období musí být před koncem nebo stejný.")

    _fail_stale_jobs()
    try:
        with transaction.atomic():
            job = OrisSyncJob.objects.create(
                source=source,
                scheduled_for=scheduled_for,
                date_from=date_from,
                date_to=date_to,
                player=player,
                requested_by=requested_by,
            )
    except IntegrityError as exc:
        active_job = OrisSyncJob.objects.filter(
            status__in=[OrisSyncJob.Status.QUEUED, OrisSyncJob.Status.RUNNING]
        ).first()
        if active_job is not None:
            raise ActiveOrisSyncJobError(active_job) from exc
        if scheduled_for is not None:
            existing_schedule = OrisSyncJob.objects.filter(
                scheduled_for=scheduled_for
            ).first()
            if existing_schedule is not None:
                return None
        raise

    from .tasks import execute_oris_sync_job

    try:
        result = execute_oris_sync_job.delay(job.pk)
    except Exception as exc:
        job.status = OrisSyncJob.Status.FAILED
        job.finished_at = timezone.now()
        job.progress_message = "Úlohu se nepodařilo zařadit do fronty."
        job.error_summary = f"{type(exc).__name__}: {exc}"[:5000]
        job.save(
            update_fields=[
                "status",
                "finished_at",
                "progress_message",
                "error_summary",
            ]
        )
        raise OrisJobDispatchError(job.error_summary) from exc

    OrisSyncJob.objects.filter(pk=job.pk).update(celery_task_id=result.id)
    job.celery_task_id = result.id
    return job
