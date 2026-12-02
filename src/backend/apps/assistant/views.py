from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .knowledge import answer_about_page
from .policy import OUT_OF_SCOPE_RESPONSE, UNIDENTIFIED_TRADE_RESPONSE, inspect_message, is_injection
from .quota import AssistantQuotaExceeded
from .serializers import ChatMessageSerializer
from .services import AssistantUnavailableError, answer_message


def _fixed_reply(message, user):
    """Respuesta que no necesita a Gemini (intento de manipulación, saludo o pregunta sobre
    la página), o None si hay que clasificar el problema con el modelo."""
    if not isinstance(message, str) or not message.strip():
        return None
    if is_injection(message):
        return OUT_OF_SCOPE_RESPONSE
    return answer_about_page(message, getattr(user, 'role', None))


class AssistantThrottle(ScopedRateThrottle):
    """Límite por hora solo para los mensajes que van a Gemini: las respuestas fijas sobre
    la página y los saludos no gastan los usos de la persona."""

    def allow_request(self, request, view):
        message = request.data.get('message') if hasattr(request.data, 'get') else None
        if _fixed_reply(message, request.user) is not None:
            return True
        return super().allow_request(request, view)


class ChatView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [AssistantThrottle]
    throttle_scope = 'assistant'

    def post(self, request):
        serializer = ChatMessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message = serializer.validated_data['message']

        fixed_reply = _fixed_reply(message, request.user)
        if fixed_reply:
            return Response({'reply': fixed_reply})

        blocked_response = inspect_message(message)
        if blocked_response:
            return Response({'reply': blocked_response})

        try:
            reply = answer_message(request.user, message)
        except AssistantQuotaExceeded as error:
            return Response(
                {'detail': str(error)},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        except AssistantUnavailableError:
            return Response(
                {'detail': 'El asistente no está disponible en este momento. Inténtalo más tarde.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        if reply == UNIDENTIFIED_TRADE_RESPONSE:
            # Sin oficio en el catálogo: el front ofrece abrir un ticket para pedir que se agregue.
            # No se crea nada solo: la persona revisa el borrador y decide si lo envía.
            return Response({'reply': reply, 'ticket': {
                'category': 'NEW_TRADE',
                'subject': 'Agregar un oficio al catálogo',
                'description': message[:500],
            }})
        return Response({'reply': reply})
