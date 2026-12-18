import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from app.services.real_estate.search import PropertySearchResultItem
from app.services.real_estate.details import PropertyUnitDetail
from app.services.real_estate.availability import AvailabilityStatusReport
from app.services.real_estate.requirements import ExtractedCustomerRequirements
from app.services.real_estate.priority import PriorityEvaluationResult
from app.services.real_estate.leads import LeadDetailResponse
from app.services.real_estate.site_visits import AvailableSlotsResponse, SiteVisitDetailResponse


# -----------------------------------------------------------------------------
# Tool Input Schemas
# -----------------------------------------------------------------------------

class SearchPropertiesToolInput(BaseModel):
    city: Optional[str] = Field(None, description="City name e.g. 'Gurugram', 'Bengaluru', 'Chennai'")
    location_query: Optional[str] = Field(None, description="Neighborhood, landmark, or zip code")
    company_name: Optional[str] = Field(None, description="Developer or company name")
    project_name: Optional[str] = Field(None, description="Project or community name")
    property_type: Optional[str] = Field(None, description="Category or subtype e.g. 'residential', 'commercial', 'industrial', 'apartment', 'villa', 'plot', 'office', 'retail', 'warehouse'")
    property_category: Optional[str] = Field(None, description="Top-level category: 'residential', 'commercial', or 'industrial'")
    property_status: Optional[str] = Field(None, description="e.g. 'Ready to Move' or 'Under Construction'")
    furnishing: Optional[str] = Field(None, description="e.g. 'Fully furnished', 'Semi-furnished', 'Unfurnished'")
    transaction_type: Optional[str] = Field(None, description="Transaction preference e.g. 'buy', 'rent', 'lease'")
    configuration_type: Optional[str] = Field(None, description="e.g. '1BHK', '2BHK', '3BHK', 'Studio', 'Penthouse'")
    allowed_bhks: Optional[List[int]] = Field(default=None, description="Optional list of allowed BHK counts e.g. [2, 3] for '2 or 3 BHK'")
    min_budget: Optional[Decimal] = Field(None, ge=0, description="Minimum price in currency")
    max_budget: Optional[Decimal] = Field(None, ge=0, description="Maximum price in currency")
    currency: Optional[str] = Field(None, description="ISO 4217 currency code. Defaults to INR for Indian property conversations if not explicitly specified as foreign currency.")
    min_carpet_area: Optional[Decimal] = Field(None, gt=0, description="Min carpet area in sqft")
    max_carpet_area: Optional[Decimal] = Field(None, gt=0, description="Max carpet area in sqft")
    required_amenities: Optional[List[str]] = Field(default_factory=list, description="Amenities required e.g. ['Gym', 'Swimming Pool']")
    nearby_facilities: Optional[List[str]] = Field(default_factory=list, description="Required nearby public facilities e.g. ['School', 'Hospital', 'Metro Station', 'Railway Station']")
    availability_status: Optional[str] = Field(default="available", description="'available', 'all'")
    exclude_project_ids: Optional[List[str]] = Field(default_factory=list, description="Project IDs to exclude (already displayed or rejected)")
    show_all: bool = Field(default=False, description="Set to True when customer explicitly asks for all properties in a city or area")
    limit: int = Field(default=10, ge=1, le=100)


class GetPropertyDetailsToolInput(BaseModel):
    unit_id: str = Field(..., description="Unique UUID or identifier of the property unit")
    include_pricing_history: bool = Field(default=False, description="Whether to include historical pricing records")


class GetPropertyLocationToolInput(BaseModel):
    project_id: Optional[str] = Field(None, description="Selected Project_ID e.g. 'BM-0003'")
    project_name: Optional[str] = Field(None, description="Property/Project name e.g. 'Palm Residency'")
    include_nearby_query: bool = Field(default=False, description="True if customer asked about nearby schools, hospitals, transport, or landmarks")


class GetPropertyPriceToolInput(BaseModel):
    unit_id: str = Field(..., description="Unique UUID or identifier of the property unit")
    bhk: Optional[int] = Field(None, description="Optional BHK configuration number e.g. 2, 3, 4")


class GetPropertyOffersToolInput(BaseModel):
    project_identifier: str = Field(..., description="Project_ID (e.g. 'PRJ_029') or project name (e.g. 'Godrej Aristocrat')")


class CheckPropertyAvailabilityToolInput(BaseModel):
    unit_id: str = Field(..., description="Unique UUID or identifier of the property unit")


class ComparePropertiesToolInput(BaseModel):
    unit_ids: List[str] = Field(
        ...,
        min_length=2,
        max_length=5,
        description="List of 2 to 5 property unit UUIDs or identifiers to compare side-by-side"
    )


class ExtractRequirementsToolInput(BaseModel):
    customer_utterance: str = Field(..., description="The spoken or written message from the customer")
    existing_requirements: Optional[ExtractedCustomerRequirements] = None


class CreateLeadToolInput(BaseModel):
    full_name: str = Field(..., min_length=1, description="Customer's full name")
    phone: str = Field(..., min_length=7, description="Customer's phone number")
    email: Optional[str] = None
    project_id: Optional[uuid.UUID] = None
    requirements: ExtractedCustomerRequirements
    notes: Optional[str] = None


class UpdateLeadToolInput(BaseModel):
    lead_id: uuid.UUID
    preferred_config: Optional[str] = None
    budget_min: Optional[Decimal] = None
    budget_max: Optional[Decimal] = None
    preferred_location: Optional[str] = None
    qualification_status: Optional[str] = None
    lead_priority: Optional[str] = None
    append_notes: Optional[str] = None


class CalculateLeadPriorityToolInput(BaseModel):
    requirements: ExtractedCustomerRequirements
    has_scheduled_visit: bool = False
    is_preapproved_loan_or_cash: bool = False


class CheckVisitSlotsToolInput(BaseModel):
    project_id: Optional[Any] = Field(None, description="Project identifier (UUID, Project ID, or project name)")
    project_identifier: Optional[str] = Field(None, description="Project or property name, e.g. 'Godrej Aristocrat', 'Sobha Neopolis'")
    target_date: Optional[Any] = Field(None, description="Date for appointment (YYYY-MM-DD or relative terms like 'tomorrow', 'Saturday')")
    visit_date: Optional[str] = Field(None, description="Visit date string e.g. 'tomorrow', '2026-11-28'")
    requested_time: Optional[str] = Field(
        None,
        description=(
            "Exact requested appointment start time, "
            "for example 03:00 PM. Never substitute another "
            "time without customer approval."
        ),
    )


class BookSiteVisitToolInput(BaseModel):
    customer_id: Optional[Any] = Field(None, description="Optional Customer UUID")
    project_id: Optional[Any] = Field(None, description="Project UUID, Project ID (e.g. PROJ_001), or project name")
    project_identifier: Optional[str] = Field(None, description="Project or property name, e.g. 'Godrej Aristocrat', 'Sobha Neopolis'")
    unit_id: Optional[Any] = Field(None, description="Optional specific unit UUID")
    scheduled_start: Optional[Any] = Field(None, description="Visit start timestamp (ISO 8601)")
    scheduled_end: Optional[Any] = None
    assigned_agent_name: Optional[str] = None
    customer_notes: Optional[str] = None
    customer_name: Optional[str] = Field(None, description="Customer's full name")
    contact_number: Optional[str] = Field(None, description="Customer phone number or contact info")
    customer_email: Optional[str] = Field(None, max_length=320, description="Authenticated customer's registered email address")
    property_name: Optional[str] = Field(None, description="Property/Project name, e.g. 'Godrej Aristocrat' or 'Sobha Neopolis'")
    visit_date: Optional[str] = Field(None, description="Visit date (YYYY-MM-DD or relative like 'tomorrow', 'day after tomorrow', '2026-11-28')")
    visit_time: Optional[str] = Field(None, description="Visit time slot, e.g. '10:00 AM', '02:00 PM', '11:00 AM - 12:00 PM'")
    appointment_type: Optional[str] = Field("In-Person Site Visit", description="'In-Person Site Visit' or 'Video Consultation'")
    idempotency_key: Optional[str] = Field(None, max_length=80, description="Server-generated key for safe retries of one approved proposal")
    conversation_id: Optional[str] = Field(None, max_length=255, description="Voice conversation reference")


class ShowPropertyImagesToolInput(BaseModel):
    project_name: Optional[str] = Field(None, description="Project or property name to show pictures for, e.g. 'Palm Residency', 'Brookfield Point'")
    project_id: Optional[str] = Field(None, description="Optional Project ID e.g. 'BM-0003'")
    image_filter: Optional[str] = Field(
        None,
        description=(
            "Image category or specific amenity requested by the customer: "
            "'interior' (or 'bedroom'), 'exterior', 'amenities', or a specific amenity name "
            "(e.g. 'clubhouse', 'swimming pool', 'gym', 'jogging track', 'yoga studio'). "
            "Use EXTERIOR_AND_INTERIOR for combined exterior and interior pictures. "
            "Use FRONT_ELEVATION for front elevation only. "
            "Use ALL_IMAGES_EXPLICIT only for an explicitly requested complete gallery."
        ),
    )


class GetDatasetSummaryToolInput(BaseModel):
    city: Optional[str] = Field(None, description="Optional city name e.g. 'Gurugram', 'Bengaluru', 'Mumbai', 'Pune'")


class RescheduleSiteVisitToolInput(BaseModel):
    visit_id: Optional[Any] = Field(None, description="Visit appointment UUID or Visiting ID (e.g. VIS-20261205-ABC123)")
    visiting_id: Optional[str] = Field(None, description="Unique Visiting ID (e.g. VIS-20261205-ABC123)")
    customer_id: Optional[Any] = Field(None, description="Authenticated Customer UUID")
    new_scheduled_start: Optional[datetime] = Field(None, description="New start timestamp")
    new_scheduled_end: Optional[datetime] = None
    new_visit_date: Optional[str] = Field(None, description="New date (YYYY-MM-DD or relative)")
    new_visit_time: Optional[str] = Field(None, description="New time slot e.g. '02:00 PM - 03:00 PM'")
    reschedule_reason: Optional[str] = None


class CancelSiteVisitToolInput(BaseModel):
    visit_id: Optional[Any] = Field(None, description="Visit appointment UUID or Visiting ID to cancel")
    visiting_id: Optional[str] = Field(None, description="Unique Visiting ID (e.g. VIS-20261205-ABC123)")
    customer_id: Optional[Any] = Field(None, description="Authenticated Customer UUID")
    cancellation_reason: Optional[str] = None


class TransferToHumanToolInput(BaseModel):
    customer_id: Optional[uuid.UUID] = None
    customer_phone: Optional[str] = None
    reason: str = Field(..., description="Reason for handoff ticket request (e.g. complex legal question, customer request)")
    department: str = Field(default="sales", description="Target department e.g. 'sales', 'support', 'escalations'")
    conversation_summary: Optional[str] = None


class QueryActiveDatasetToolInput(BaseModel):
    query: str = Field(..., description="Natural language search inquiry, e.g. 'DLF 2BHK in Gurugram' or 'Godrej projects with clubhouse'")
    developer: Optional[str] = Field(None, description="Developer or company name e.g. 'DLF', 'Godrej', 'Lodha'")
    city: Optional[str] = Field(None, description="City or primary location e.g. 'Gurugram', 'Mumbai', 'Bengaluru'")
    configuration: Optional[str] = Field(None, description="BHK or layout e.g. '2BHK', '3BHK', 'Penthouse'")
    limit: int = Field(default=4, ge=1, le=10, description="Max matching records to return")


class DatasetReadStep(BaseModel):
    """One bounded, read-only step; never accepts a tenant or dataset override."""
    model_config = {"extra": "forbid"}
    query: Optional[str] = Field(None, max_length=500)
    filters: Optional[Dict[str, Any]] = None
    sort_by: Optional[str] = None
    sort_order: str = "asc"
    limit: int = Field(4, ge=1, le=10)
    intent: str = "search"
    aggregate_field: Optional[str] = None
    aggregate_op: Optional[str] = None
    record_identifiers: Optional[List[str]] = None
    retrieval_mode: str = "keyword"
    use_records_from_step: Optional[int] = Field(None, ge=1, le=2, strict=True, description="For details or comparison only, use every returned identifier from a prior search step. No separate query, identifiers or filters.")
    query_alternatives: Optional[List[str]] = Field(None, min_length=2, max_length=3, description="Explicit alternative descriptive searches sharing the same hard filters. Vector mode only; do not invent alternatives or weaken constraints.")


class QueryBusinessDatasetToolInput(BaseModel):
    """
    Universal domain-neutral query input for any structured business dataset.
    Dynamically maps to the active dataset's approved fields.
    """
    query: Optional[str] = Field(None, description="Natural language inquiry or search keywords across approved fields")
    retrieval_mode: str = Field("keyword", description="Use keyword for exact or structured search; vector for local lexical descriptive search; semantic or hybrid only when local pretrained embeddings and an approved index are configured. Preserve explicit hard filters. Never use similarity for identity, price, count, comparison or booking.")
    read_plan: Optional[List[DatasetReadStep]] = Field(None, min_length=2, max_length=3, description="Optional 2-3 read-only catalogue steps (independent or exact dependent details/comparison), for a multi-part customer question. Never include a write, tenant override or implicit filter relaxation. When using read_plan, omit all other query parameters.")
    filters: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Dynamic field filters on approved fields. Supports exact match, partial match, or operators like {'price': {'<=': 50000}} or {'year': {'>=': 2020}}"
    )
    sort_by: Optional[str] = Field(None, description="Approved field name to sort matching records by")
    sort_order: Optional[str] = Field("asc", description="'asc' or 'desc'")
    limit: int = Field(default=4, ge=1, le=20, description="Max matching records to return")
    intent: Optional[str] = Field(
        "search",
        description="Query intent: 'search', 'count', 'compare', 'aggregate', 'details'"
    )
    aggregate_field: Optional[str] = Field(None, description="Field name for numeric aggregation ('min', 'max', 'avg', 'sum', 'count')")
    aggregate_op: Optional[str] = Field(None, description="Aggregation operation: 'count', 'min', 'max', 'avg', 'sum'")
    record_identifiers: Optional[List[str]] = Field(None, description="Specific record IDs to inspect or compare")
    conversation_context: Optional[Dict[str, Any]] = Field(None, description="Prior conversation context for follow-up questions")
    company_id: Optional[uuid.UUID] = Field(None, description="Tenant company UUID for multi-tenant isolation")
    dataset_id: Optional[uuid.UUID] = Field(None, description="Optional target dataset UUID for direct lookup")


# Alias for explicit handoff semantics
RequestHumanHandoffToolInput = TransferToHumanToolInput


# -----------------------------------------------------------------------------
# Tool Standard Envelope Response
# -----------------------------------------------------------------------------

class AgentToolResponse(BaseModel):
    tool_name: str
    success: bool
    data: Optional[Any] = None
    error_message: Optional[str] = None
    anti_hallucination_guidance: str = Field(
        default="State only the facts returned in 'data'. Do not quote details, prices or units not present in data."
    )
