from unittest import mock

import pytest
from django.test import override_settings

from climate.services.chat import extract_intent_basic


@pytest.mark.parametrize("question, expected", [
    ("What was the hottest year in Scotland?", {"regions": ["Scotland"], "parameter": "Tmean", "task": "highest"}),
    ("How much rain fell in Wales in 2020?", {"regions": ["Wales"], "parameter": "Rainfall", "task": "value",
                                              "year_from": 2020, "year_to": 2020}),
    ("driest spring in north scotland", {"regions": ["Scotland_N"], "period": "spr", "task": "lowest"}),
    ("average max temperature in London in the 1990s", {"parameter": "Tmax", "year_from": 1990, "year_to": 1999,
                                                         "task": "average"}),
    ("How has UK summer temperature changed since 1960?", {"regions": ["UK"], "period": "sum", "task": "trend",
                                                           "year_from": 1960}),
    ("Compare sunshine in East Anglia and Northern Ireland", {"regions": ["East_Anglia", "Northern_Ireland"],
                                                              "parameter": "Sunshine"}),
    ("frost days in January", {"parameter": "AirFrost", "period": "jan"}),
])
def test_basic_intent_extraction(question, expected):
    intent = extract_intent_basic(question)
    for key, value in expected.items():
        assert intent[key] == value, (key, intent)


def test_off_topic_question():
    assert extract_intent_basic("tell me a joke")["off_topic"] is True


def test_chat_endpoint_basic_mode(client, loaded):
    response = client.post("/api/chat/", {"question": "What was the highest max temperature in the UK?"},
                           content_type="application/json")
    data = response.json()
    assert response.status_code == 200
    assert data["mode"] == "basic"
    assert "14.0°C in 2025" in data["answer"]


def test_chat_value_for_one_year(client, loaded):
    data = client.post("/api/chat/", {"question": "UK max temperature in 1885"},
                       content_type="application/json").json()
    assert "11.0°C" in data["answer"] and "1885" in data["answer"]


def test_chat_requires_question(client, loaded):
    assert client.post("/api/chat/", {}, content_type="application/json").status_code == 400


@override_settings(LLM_PROVIDER="anthropic", LLM_API_KEY="test-key")
def test_llm_mode_uses_only_database_facts(client, loaded):
    replies = ['{"regions": ["UK"], "parameter": "Tmax", "period": "ann", "task": "highest"}',
               "The warmest year was 2025 at 14.01°C."]
    with mock.patch("climate.services.chat.call_llm", side_effect=replies) as llm:
        data = client.post("/api/chat/", {"question": "warmest year?"}, content_type="application/json").json()
    assert data["mode"] == "llm"
    assert data["answer"] == "The warmest year was 2025 at 14.01°C."
    facts_prompt = llm.call_args_list[1].args[1]
    assert '"year": 2025, "value": 14.01' in facts_prompt


@override_settings(LLM_PROVIDER="anthropic", LLM_API_KEY="test-key")
def test_llm_failure_falls_back_to_basic(client, loaded):
    with mock.patch("climate.services.chat.call_llm", side_effect=TimeoutError("slow")):
        data = client.post("/api/chat/", {"question": "highest UK max temperature"},
                           content_type="application/json").json()
    assert data["mode"] == "basic" and "2025" in data["answer"]
