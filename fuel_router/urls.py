from django.contrib import admin
from django.urls import path, include
from routing.views import IndexView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("routing.urls")),
    path("", IndexView.as_view(), name="index"),
]