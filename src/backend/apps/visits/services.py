from django.utils import timezone

from .models import Notification, VisitRequest


def expire_pending_requests(now=None):
    now = now or timezone.now()
    pending = VisitRequest.objects.filter(
        status=VisitRequest.Status.PENDING,
        expires_at__lte=now,
    ).select_related('client', 'professional__user')
    expired_count = 0
    for visit in pending:
        visit.status = VisitRequest.Status.EXPIRED
        visit.save(update_fields=['status', 'updated_at'])
        Notification.objects.create(
            recipient=visit.client,
            title='Solicitud vencida',
            message='La solicitud superó el plazo de respuesta. Puedes solicitar otra visita.',
            related_visit=visit,
        )
        Notification.objects.create(
            recipient=visit.professional.user,
            title='Solicitud vencida',
            message=f'La solicitud #{visit.pk} venció sin respuesta.',
            related_visit=visit,
        )
        expired_count += 1
    return expired_count