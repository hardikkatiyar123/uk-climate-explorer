from django.contrib import admin

from .models import ClimateRecord, IngestionLog, Parameter, Region


@admin.register(Region)
class RegionAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "sort_order")
    search_fields = ("name", "slug")


@admin.register(Parameter)
class ParameterAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "unit", "sort_order")


@admin.register(ClimateRecord)
class ClimateRecordAdmin(admin.ModelAdmin):
    list_display = ("region", "parameter", "year", "period", "value")
    list_filter = ("parameter", "region", "period")
    search_fields = ("year",)
    list_select_related = ("region", "parameter")


@admin.register(IngestionLog)
class IngestionLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "region", "parameter", "status", "rows_saved", "source_last_updated")
    list_filter = ("status", "parameter", "region")
    readonly_fields = [f.name for f in IngestionLog._meta.fields]
