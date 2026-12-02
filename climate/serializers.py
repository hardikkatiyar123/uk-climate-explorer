from rest_framework import serializers

from .models import ClimateRecord, IngestionLog, Parameter, Region


class RegionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Region
        fields = ["slug", "name"]


class ParameterSerializer(serializers.ModelSerializer):
    class Meta:
        model = Parameter
        fields = ["code", "name", "unit", "description"]


class ClimateRecordSerializer(serializers.ModelSerializer):
    region = serializers.CharField(source="region.slug")
    parameter = serializers.CharField(source="parameter.code")
    unit = serializers.CharField(source="parameter.unit")

    class Meta:
        model = ClimateRecord
        fields = ["region", "parameter", "year", "period", "value", "unit"]


class IngestionLogSerializer(serializers.ModelSerializer):
    region = serializers.CharField(source="region.slug")
    parameter = serializers.CharField(source="parameter.code")

    class Meta:
        model = IngestionLog
        fields = ["region", "parameter", "status", "rows_saved", "source_last_updated",
                  "source_url", "message", "created_at"]


class ChatRequestSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=500, trim_whitespace=True)


class ChatResponseSerializer(serializers.Serializer):
    answer = serializers.CharField()
    mode = serializers.CharField(help_text="'llm' when an LLM wrote the answer, otherwise 'basic'")
    intent = serializers.DictField()
    data = serializers.DictField()
