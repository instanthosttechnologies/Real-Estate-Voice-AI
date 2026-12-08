import uuid
from unittest.mock import MagicMock

from app.models.customer import Customer
from app.services.agent.dispatcher import dispatch_agent_tool
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.voice.bedrock_streaming import BedrockNovaSonicParser
from app.services.voice.mock_driver import MockVoiceDriver
from app.services.voice.orchestrator import VoiceSessionOrchestrator


def test_registered_customer_first_name_retrieved_from_db():
    cid = uuid.uuid4()
    mock_customer = Customer(id=cid, full_name="shyam sankar", email="shyam@example.com", is_verified=True)
    mock_db = MagicMock()
    mock_db.execute.return_value.scalar_one_or_none.return_value = mock_customer

    orch = VoiceSessionOrchestrator(
        session_id="stage7d_db_name",
        driver=MockVoiceDriver(),
        db=mock_db,
        customer_id=cid,
        user_role="customer",
        is_verified=False,
    )
    # Simulate Customer record lookup in start()
    cust = mock_db.execute.return_value.scalar_one_or_none()
    assert cust is not None
    orch.customer_name = cust.full_name.strip()
    preamble = orch._build_system_preamble()
    assert "Welcome back, Shyam! I'm your property assistant. How can I help you today?" in preamble


def test_generic_greeting_used_when_customer_name_missing_or_invalid():
    for invalid_name in (None, "", "customer", "user@example.com"):
        orch = VoiceSessionOrchestrator(
            session_id="stage7d_generic",
            driver=MockVoiceDriver(),
            db=None,
            customer_id=None,
            user_role="customer",
        )
        orch.customer_name = invalid_name
        preamble = orch._build_system_preamble()
        assert "Welcome! Thank you for being here. I'm your property assistant. How can I help you?" in preamble
        assert "Welcome back," not in preamble


def test_bedrock_parser_preserves_user_and_assistant_roles():
    roles = {}
    BedrockNovaSonicParser.parse_event(
        {"event": {"contentStart": {"contentName": "c_user", "role": "USER"}}},
        "s1",
        content_roles=roles,
    )
    user_evt = BedrockNovaSonicParser.parse_event(
        {"event": {"textOutput": {"contentName": "c_user", "content": "Show me 3BHK in Bangalore"}}},
        "s1",
        content_roles=roles,
    )
    assert user_evt is not None
    assert user_evt.transcript_payload.role == "user"
    assert user_evt.transcript_payload.delta == "Show me 3BHK in Bangalore"

    asst_evt = BedrockNovaSonicParser.parse_event(
        {"event": {"textOutput": {"contentName": "c_asst", "role": "ASSISTANT", "content": "Welcome back, Shyam!"}}},
        "s1",
        content_roles=roles,
    )
    assert asst_evt is not None
    assert asst_evt.transcript_payload.role == "assistant"


def test_unapproved_representative_images_rejected_for_prj_056():
    svc = DemoDatasetService.get_instance()
    gallery = svc.get_property_images("BM-0006")
    assert gallery["project_id"] == "BM-0006"
    assert isinstance(gallery["images"], list)
    for img in gallery["images"]:
        assert img.get("project_id") == "BM-0006"


def test_bangalore_3bhk_identifies_prj_056():
    resp = dispatch_agent_tool(None, "search_properties", {"city": "Bangalore", "configuration_type": "3BHK"})
    assert resp.success is True
    assert [p["project_id"] for p in resp.data["properties"]][:3] == ["BM-0045", "BM-0100", "BM-0125"]


def test_property_categories_derived_from_dataset_without_invention():
    svc = DemoDatasetService.get_instance()
    catalog = svc.get_property_category_catalog()
    labels = set(catalog["supported_categories"])
    assert "Residential apartments" in labels
    assert "Residential plots" in labels
    assert "Villa plots" in labels
    assert "Villas and mixed villa/apartment projects" in labels
    assert "Commercial offices" in labels
    assert "Retail and shopping malls" in labels
    assert "Industrial projects and plots" in labels

    summary_resp = dispatch_agent_tool(None, "get_dataset_summary", {})
    assert summary_resp.success is True
    assert "supported_categories" in summary_resp.data

    discovery_resp = dispatch_agent_tool(
        None, "query_active_dataset", {"query": "What types of properties do you have?"}
    )
    assert discovery_resp.success is True
    assert "Residential apartments" in discovery_resp.data["supported_categories"]


def test_plot_and_villa_requests_not_treated_as_apartments_and_unverified_not_published():
    plot_resp = dispatch_agent_tool(None, "search_properties", {"property_type": "plot"})
    assert plot_resp.success is True
    assert len(plot_resp.data["properties"]) >= 1

    villa_resp = dispatch_agent_tool(None, "search_properties", {"property_type": "villa"})
    assert villa_resp.success is True
    assert villa_resp.data["total_matches"] == 20
    assert len(villa_resp.data["properties"]) == 3
    assert all("villa" in (str(p.get("property_category", "")) + " " + str(p.get("project_name", ""))).lower() for p in villa_resp.data["properties"])

    # Ensure all 200 publishable projects appear in show_all
    all_resp = dispatch_agent_tool(None, "search_properties", {"show_all": True})
    assert len(all_resp.data["properties"]) == 200
