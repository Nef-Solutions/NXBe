from django.urls import path

from .views import (
    ProfessionalSubscriptionStatusView,
    ProfessionalSubscriptionView,
    TransbankReturnView,
)


urlpatterns = [
    path('professional-subscription/', ProfessionalSubscriptionStatusView.as_view(), name='professional-subscription-status'),
    path('professional-subscription/transbank/', ProfessionalSubscriptionView.as_view(), name='professional-subscription-create'),
    path('transbank/return/', TransbankReturnView.as_view(), name='transbank-return'),
]
