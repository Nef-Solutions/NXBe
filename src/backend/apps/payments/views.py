import logging
from urllib.parse import urlencode

from django.conf import settings
from django.http import HttpResponseRedirect
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from transbank.error.transbank_error import TransbankError

from .models import PaymentTransaction, ProfessionalSubscriptionPlan
from .serializers import PaymentTransactionSerializer
from .services import (
    cancel_subscription_payment,
    confirm_payment,
    create_subscription_payment,
)


logger = logging.getLogger(__name__)


class SubscriptionView(APIView):
    """Inicia en Webpay el pago de la suscripción mensual del usuario (cliente)."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            payment_result, error = create_subscription_payment(
                request.user,
                settings.TRANSBANK_RETURN_URL,
            )
        except TransbankError:
            return Response(
                {'detail': 'No fue posible iniciar el pago en Transbank. Inténtalo nuevamente.'},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        if error:
            response_status = (
                status.HTTP_503_SERVICE_UNAVAILABLE
                if error.startswith('La suscripción no está disponible')
                else status.HTTP_403_FORBIDDEN
                if error.startswith(('Solo un usuario', 'La cuenta debe estar activa'))
                else status.HTTP_409_CONFLICT
            )
            return Response({'detail': error}, status=response_status)

        payment, transbank_response = payment_result
        return Response(
            {
                **PaymentTransactionSerializer(payment).data,
                'url': transbank_response['url'],
                'token': transbank_response['token'],
                'environment': 'sandbox',
            },
            status=status.HTTP_201_CREATED,
        )


class SubscriptionStatusView(APIView):
    """Estado de la suscripción mensual del usuario (cliente)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if request.user.role != request.user.Role.CLIENT:
            return Response(
                {'detail': 'Solo los usuarios clientes tienen suscripción.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        plan = ProfessionalSubscriptionPlan.objects.filter(is_active=True).first()
        if plan is None:
            return Response(
                {'detail': 'La suscripción no está disponible.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        user = request.user
        latest_payment = user.subscription_payments.first()
        if user.has_active_subscription:
            subscription_status = 'ACTIVE'
        elif user.subscription_expires_at:
            subscription_status = 'EXPIRED'
        else:
            subscription_status = 'INACTIVE'
        return Response({
            'user_id': user.pk,
            'status': subscription_status,
            'amount': str(plan.amount),
            'plan': {
                'code': plan.code,
                'name': plan.name,
                'duration_months': plan.duration_months,
            },
            'expires_at': user.subscription_expires_at,
            'latest_payment': (
                PaymentTransactionSerializer(latest_payment).data
                if latest_payment
                else None
            ),
        })


class TransbankReturnView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        return self._handle_return(request)

    def post(self, request):
        return self._handle_return(request)

    def _handle_return(self, request):
        token = self._get_parameter(request, 'token_ws')
        if token:
            if not isinstance(token, str) or len(token) > 64:
                return self._redirect('error')
            try:
                payment, error = confirm_payment(token)
            except TransbankError:
                logger.exception('Transbank no pudo confirmar el pago.')
                return self._redirect('error')
            if error or payment is None:
                return self._redirect('error')
            return self._redirect(payment.status.lower(), payment=payment)

        cancel_token = self._get_parameter(request, 'TBK_TOKEN')
        buy_order = self._get_parameter(request, 'TBK_ORDEN_COMPRA')
        payment = cancel_subscription_payment(buy_order) if cancel_token or buy_order else None
        return self._redirect('cancelled', payment=payment)

    @staticmethod
    def _get_parameter(request, name):
        value = request.data.get(name)
        return value if value not in (None, '') else request.query_params.get(name)

    def _redirect(self, outcome, payment=None):
        query = {'status': outcome}
        if payment is not None and payment.subscriber_id is not None:
            query['kind'] = 'subscription'
        elif payment is not None and payment.professional_id is not None:
            query['professional_profile_id'] = payment.professional_id
        return HttpResponseRedirect(
            f'{settings.PAYMENT_RESULT_URL}?{urlencode(query)}'
        )
