from django.contrib import admin
from django.contrib.staticfiles.views import serve
from django.urls import include, path, re_path

from scoring.views import HealthView, PublicSchemaView, PublicSwaggerView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("health", HealthView.as_view(), name="health"),
    path("v1/", include("scoring.urls")),
    path("v1/schema/", PublicSchemaView.as_view(), name="schema"),
    path("docs/", PublicSwaggerView.as_view(url_name="schema"), name="docs"),
    re_path(r"^static/(?P<path>.*)$", serve, {"insecure": True}),
]
