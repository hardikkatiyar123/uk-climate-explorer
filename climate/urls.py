from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("regions", views.RegionViewSet)
router.register("parameters", views.ParameterViewSet)
router.register("records", views.ClimateRecordViewSet)
router.register("ingestion-logs", views.IngestionLogViewSet)

urlpatterns = [
    path("", include(router.urls)),
    path("series/", views.SeriesView.as_view(), name="series"),
    path("stats/", views.StatsView.as_view(), name="stats"),
    path("chat/", views.ChatView.as_view(), name="chat"),
    path("health/", views.HealthView.as_view(), name="health"),
]
