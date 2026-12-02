from django.db.models import Count, Max, Min
from django.shortcuts import get_object_or_404, render
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .constants import PERIOD_LABELS, PERIODS
from .filters import ClimateRecordFilter
from .models import ClimateRecord, IngestionLog, Parameter, Region
from .serializers import (
    ChatRequestSerializer,
    ChatResponseSerializer,
    ClimateRecordSerializer,
    IngestionLogSerializer,
    ParameterSerializer,
    RegionSerializer,
)
from .services.analytics import get_series, summarise
from .services.chat import answer_question, llm_enabled


# ------------------------------------------------------------------ website
def index(request):
    """The single-page frontend; it reads everything through the API."""
    return render(request, "climate/index.html", {"period_labels": PERIOD_LABELS})


# ---------------------------------------------------------------- reference
@extend_schema(tags=["Reference data"])
class RegionViewSet(viewsets.ReadOnlyModelViewSet):
    """The 17 Met Office regions."""

    queryset = Region.objects.all()
    serializer_class = RegionSerializer
    lookup_field = "slug"
    pagination_class = None


@extend_schema(tags=["Reference data"])
class ParameterViewSet(viewsets.ReadOnlyModelViewSet):
    """The 7 climate parameters with their units."""

    queryset = Parameter.objects.all()
    serializer_class = ParameterSerializer
    lookup_field = "code"
    pagination_class = None


# ------------------------------------------------------------------- data
@extend_schema(tags=["Climate data"])
class ClimateRecordViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Raw records, one value per region / parameter / year / period.

    Example: `/api/records/?region=UK,Scotland&parameter=Tmax&period=jul&year_from=1990`
    """

    queryset = ClimateRecord.objects.select_related("region", "parameter")
    serializer_class = ClimateRecordSerializer
    filterset_class = ClimateRecordFilter


def _series_params(request, require_single_region=False):
    region_param = request.query_params.get("region", "UK")
    parameter_code = request.query_params.get("parameter", "Tmean")
    period = request.query_params.get("period", "ann")
    if period not in PERIODS:
        raise ValidationError({"period": f"Must be one of: {', '.join(PERIODS)}"})
    slugs = [s for s in region_param.split(",") if s][:6]
    if require_single_region:
        slugs = slugs[:1]
    regions = [get_object_or_404(Region, slug=s) for s in slugs]
    parameter = get_object_or_404(Parameter, code=parameter_code)

    def as_int(name):
        value = request.query_params.get(name)
        if value in (None, ""):
            return None
        try:
            return int(value)
        except ValueError:
            raise ValidationError({name: "Must be a whole number (a year)."})

    return regions, parameter, period, as_int("year_from"), as_int("year_to")


SERIES_PARAMETERS = [
    OpenApiParameter("region", str, description="Region slug(s), comma-separated. Default: UK"),
    OpenApiParameter("parameter", str, description="Parameter code. Default: Tmean"),
    OpenApiParameter("period", str, description=f"One of {', '.join(PERIODS)}. Default: ann"),
    OpenApiParameter("year_from", int),
    OpenApiParameter("year_to", int),
]


@extend_schema(tags=["Climate data"], parameters=SERIES_PARAMETERS, responses=OpenApiTypes.OBJECT)
class SeriesView(APIView):
    """
    A time series ready for charting: one point per year for each region.

    Example: `/api/series/?region=UK,Wales&parameter=Rainfall&period=sum`
    """

    def get(self, request):
        regions, parameter, period, year_from, year_to = _series_params(request)
        return Response({
            "parameter": ParameterSerializer(parameter).data,
            "period": {"code": period, "label": PERIOD_LABELS[period]},
            "series": [
                {"region": RegionSerializer(r).data,
                 "points": get_series(r, parameter, period, year_from, year_to)}
                for r in regions
            ],
        })


@extend_schema(tags=["Climate data"], parameters=SERIES_PARAMETERS, responses=OpenApiTypes.OBJECT)
class StatsView(APIView):
    """
    Summary statistics for one series: mean, highest and lowest years, trend
    per decade (least-squares) and the last 10 years against 1961-1990.
    """

    def get(self, request):
        regions, parameter, period, year_from, year_to = _series_params(request, require_single_region=True)
        region = regions[0]
        points = get_series(region, parameter, period, year_from, year_to)
        return Response({
            "region": RegionSerializer(region).data,
            "parameter": ParameterSerializer(parameter).data,
            "period": {"code": period, "label": PERIOD_LABELS[period]},
            "stats": summarise(points),
        })


# ---------------------------------------------------------------- ops / chat
@extend_schema(tags=["Data ingestion"])
class IngestionLogViewSet(viewsets.ReadOnlyModelViewSet):
    """History of downloads from the Met Office (newest first)."""

    queryset = IngestionLog.objects.select_related("region", "parameter")
    serializer_class = IngestionLogSerializer
    filterset_fields = ["status"]


@extend_schema(tags=["Status"], responses=OpenApiTypes.OBJECT)
class HealthView(APIView):
    """Service status: record counts, year range and whether data is loaded."""

    def get(self, request):
        summary = ClimateRecord.objects.aggregate(records=Count("id"), first_year=Min("year"),
                                                  last_year=Max("year"))
        latest = IngestionLog.objects.filter(status=IngestionLog.STATUS_SUCCESS).first()
        return Response({
            "status": "ok",
            "data_loaded": summary["records"] > 0,
            **summary,
            "datasets_loaded": ClimateRecord.objects.values("region", "parameter").distinct().count(),
            "last_ingested_at": latest.created_at if latest else None,
            "source_last_updated": latest.source_last_updated if latest else None,
            "chat_mode": "llm" if llm_enabled() else "basic",
        })


@extend_schema(tags=["Chat"], request=ChatRequestSerializer, responses=ChatResponseSerializer)
class ChatView(APIView):
    """
    Ask a question in plain English, e.g. "What was the wettest year in Wales?".

    The question is turned into a validated query (by an LLM if one is
    configured, otherwise by keyword rules), the numbers come from our
    database, and the answer is written from those numbers only.
    """

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "chat"

    def post(self, request):
        serializer = ChatRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(answer_question(serializer.validated_data["question"]))
