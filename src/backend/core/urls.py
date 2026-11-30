"""
URL configuration for core project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.generic import RedirectView
from django.conf import settings
from django.views.static import serve
from apps.authentication.views import AdminVerificationMessagesView, VerificationDocumentView
from apps.authentication.views import local_dashboard

urlpatterns = [
    path('', RedirectView.as_view(pattern_name='local-dashboard', permanent=False)),
    path('admin/', admin.site.urls),
    path('local-dashboard/', local_dashboard, name='local-dashboard'),
    path('api/auth/', include('apps.authentication.urls')),
    path('api/admin/verifications/<int:pk>/document/', VerificationDocumentView.as_view(), name='admin-verification-document'),
    path('api/admin/verifications/<int:pk>/messages/', AdminVerificationMessagesView.as_view(), name='admin-verification-messages'),
    path('api/catalog/', include('apps.catalog.urls')),
    path('api/professionals/', include('apps.catalog.professional_urls')),
    path('api/assistant/', include('apps.assistant.urls')),
    path('api/payments/', include('apps.payments.urls')),
    path('api/', include('apps.visits.urls')),
]

urlpatterns += [
    re_path(
        r'^media/(?P<path>.*)$',
        serve,
        {'document_root': settings.MEDIA_ROOT},
    ),
]
