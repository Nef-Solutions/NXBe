from django.core.management.base import BaseCommand

from apps.payments.services import expire_pending_payments


class Command(BaseCommand):
    help = 'Marca como fallidos los pagos pendientes con más de 30 minutos.'

    def handle(self, *args, **options):
        count = expire_pending_payments()
        self.stdout.write(self.style.SUCCESS(f'{count} pago(s) pendiente(s) vencido(s).'))
