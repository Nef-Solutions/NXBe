import calendar
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.authentication.models import ProfessionalProfile

from .models import Notification, UrgentStrike, VisitRequest


# Apartado urgente: el profesional tiene 3 horas para aceptar. Si no lo hace recibe un strike;
# con 3 strikes vigentes se suspende su participación en urgencias por 1 mes.
URGENT_RESPONSE_WINDOW = timedelta(hours=3)
REGULAR_RESPONSE_WINDOW = timedelta(hours=72)
URGENT_STRIKE_LIMIT = 3
URGENT_SUSPENSION_MONTHS = 1


def add_months(value, months):
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


def active_strike_count(professional):
    return professional.urgent_strikes.filter(status=UrgentStrike.Status.ACTIVE).count()


def _notify(recipient, title, message, visit=None):
    return Notification.objects.create(recipient=recipient, title=title, message=message, related_visit=visit)


def add_urgent_strike(professional, reason, visit=None, created_by=None, now=None):
    """Registra un strike y suspende el apartado urgente si se alcanza el límite."""
    now = now or timezone.now()
    with transaction.atomic():
        professional = (
            ProfessionalProfile.objects.select_for_update()
            .select_related('user')
            .get(pk=professional.pk)
        )
        strike = UrgentStrike.objects.create(
            professional=professional,
            visit=visit,
            reason=reason,
            created_by=created_by,
        )
        active_ids = list(
            professional.urgent_strikes.filter(status=UrgentStrike.Status.ACTIVE).values_list('pk', flat=True)
        )
        _notify(
            professional.user,
            'Recibiste un strike en urgencias',
            f'{reason} Llevas {min(len(active_ids), URGENT_STRIKE_LIMIT)} de {URGENT_STRIKE_LIMIT} strikes. '
            'Puedes apelarlo enviando una solicitud a soporte.',
            visit,
        )
        if len(active_ids) >= URGENT_STRIKE_LIMIT:
            until = add_months(now, URGENT_SUSPENSION_MONTHS)
            professional.urgent_suspended_until = until
            professional.accepts_urgent = False
            professional.save(update_fields=['urgent_suspended_until', 'accepts_urgent'])
            UrgentStrike.objects.filter(pk__in=active_ids).update(
                status=UrgentStrike.Status.SERVED,
                suspension_until=until,
            )
            _notify(
                professional.user,
                'Servicio urgente suspendido',
                f'Acumulaste {URGENT_STRIKE_LIMIT} strikes. No podrás atender solicitudes urgentes '
                f'hasta el {timezone.localtime(until):%d-%m-%Y %H:%M}.',
            )
    strike.refresh_from_db()
    return strike


def revoke_urgent_strike(strike, revoked_by, reason, now=None):
    """Anula un strike. Si era parte de la suspensión vigente, la levanta y
    devuelve los demás strikes de esa suspensión al estado vigente."""
    now = now or timezone.now()
    with transaction.atomic():
        strike = UrgentStrike.objects.select_for_update().get(pk=strike.pk)
        if strike.status == UrgentStrike.Status.REVOKED:
            raise ValueError('El strike ya fue anulado.')
        professional = (
            ProfessionalProfile.objects.select_for_update()
            .select_related('user')
            .get(pk=strike.professional_id)
        )
        was_served = strike.status == UrgentStrike.Status.SERVED
        suspension_until = strike.suspension_until
        strike.status = UrgentStrike.Status.REVOKED
        strike.revoked_by = revoked_by
        strike.revoke_reason = reason
        strike.revoked_at = now
        strike.suspension_until = None
        strike.save(update_fields=['status', 'revoked_by', 'revoke_reason', 'revoked_at', 'suspension_until'])
        lifted = False
        if (
            was_served
            and suspension_until is not None
            and professional.urgent_suspended_until == suspension_until
            and suspension_until > now
        ):
            professional.urgent_suspended_until = None
            professional.save(update_fields=['urgent_suspended_until'])
            UrgentStrike.objects.filter(
                professional=professional,
                status=UrgentStrike.Status.SERVED,
                suspension_until=suspension_until,
            ).update(status=UrgentStrike.Status.ACTIVE, suspension_until=None)
            lifted = True
        message = f'Se anuló el strike #{strike.pk}. Motivo: {reason}'
        if lifted:
            message += ' Tu suspensión del apartado urgente fue levantada; puedes volver a activarlo.'
        _notify(professional.user, 'Strike anulado', message, strike.visit)
    return strike, lifted


def expire_pending_requests(now=None):
    now = now or timezone.now()
    pending = VisitRequest.objects.filter(
        status=VisitRequest.Status.PENDING,
        expires_at__lte=now,
    ).select_related('client', 'professional__user')
    expired_count = 0
    for visit in pending:
        # Actualización condicional: si otra petición ya la venció, no se duplica el strike.
        updated = VisitRequest.objects.filter(
            pk=visit.pk,
            status=VisitRequest.Status.PENDING,
        ).update(status=VisitRequest.Status.EXPIRED, updated_at=now)
        if not updated:
            continue
        visit.status = VisitRequest.Status.EXPIRED
        if visit.is_urgent:
            _notify(
                visit.client,
                'Solicitud urgente vencida',
                'El profesional no aceptó tu solicitud urgente dentro de 3 horas. '
                'Puedes buscar otro profesional disponible en el apartado urgente.',
                visit,
            )
            add_urgent_strike(
                visit.professional,
                f'No aceptaste la solicitud urgente #{visit.pk} dentro del plazo de 3 horas.',
                visit=visit,
                now=now,
            )
        else:
            _notify(
                visit.client,
                'Solicitud vencida',
                'La solicitud superó el plazo de respuesta. Puedes solicitar otra visita.',
                visit,
            )
            _notify(
                visit.professional.user,
                'Solicitud vencida',
                f'La solicitud #{visit.pk} venció sin respuesta.',
                visit,
            )
        expired_count += 1
    return expired_count
