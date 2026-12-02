from django.urls import path

from .views import (
    SubscriptionStatusView,
    SubscriptionView,
    TransbankReturnView,
)


urlpatterns = [
    path('subscription/', SubscriptionStatusView.as_view(), name='subscription-status'),
    path('subscription/transbank/', SubscriptionView.as_view(), name='subscription-create'),
    path('transbank/return/', TransbankReturnView.as_view(), name='transbank-return'),
]
