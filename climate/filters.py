import django_filters

from climate.constants import PERIODS

from .models import ClimateRecord


class CharInFilter(django_filters.BaseInFilter, django_filters.CharFilter):
    """Accepts comma-separated values: ?region=UK,Scotland"""


class ClimateRecordFilter(django_filters.FilterSet):
    region = CharInFilter(field_name="region__slug", help_text="Region slug(s), comma-separated")
    parameter = CharInFilter(field_name="parameter__code", help_text="Parameter code(s), comma-separated")
    period = CharInFilter(field_name="period", help_text=f"Period(s): {', '.join(PERIODS)}")
    year = django_filters.NumberFilter(field_name="year")
    year_from = django_filters.NumberFilter(field_name="year", lookup_expr="gte")
    year_to = django_filters.NumberFilter(field_name="year", lookup_expr="lte")
    has_value = django_filters.BooleanFilter(field_name="value", lookup_expr="isnull", exclude=True,
                                             help_text="true = only rows with a value")

    class Meta:
        model = ClimateRecord
        fields = ["region", "parameter", "period", "year", "year_from", "year_to", "has_value"]
