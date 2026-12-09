"""
URL configuration for recrutement_ia project.
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", TemplateView.as_view(template_name="home.html"), name="home"),
    path("comptes/", include("accounts.urls")),
    path("offres/", include("offres.urls")),
    path("candidatures/", include("candidatures.urls")),
    path("matching/", include("matching.urls")),
    path("gestion/", include("dashboard.urls")),
    path("notifications/", include("notifications.urls")),
    path("entretiens/", include("entretiens.urls")),
    path("reseau/", include("reseau.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
