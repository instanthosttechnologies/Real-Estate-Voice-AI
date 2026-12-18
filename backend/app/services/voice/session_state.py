import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from app.services.real_estate.requirements import ExtractedCustomerRequirements
from app.services.real_estate.matcher import CustomerPreferences


class SessionState(BaseModel):
    """
    Maintains stateful customer requirements and interaction context
    across multiple conversation turns within an active voice session.
    
    Guarantees:
    - Retains previous preferences when customer updates specific attributes (e.g. changing budget retains 2BHK and OMR).
    - Tracks viewed, compared, and booked property IDs.
    - Prevents cross-customer session hijacking through ownership checks.
    - Provides safe, controlled session cleanup.
    """
    session_id: str
    customer_id: Optional[uuid.UUID] = None
    user_id: Optional[uuid.UUID] = None
    user_role: str = "customer"
    language: str = "en-US"
    voice_id: str = "kiara"
    requirements: ExtractedCustomerRequirements = Field(default_factory=ExtractedCustomerRequirements)
    saved_requirements_from_profile: Optional[Dict[str, Any]] = None
    viewed_properties: List[uuid.UUID] = Field(default_factory=list)
    compared_properties: List[uuid.UUID] = Field(default_factory=list)
    last_search_criteria: Optional[Dict[str, Any]] = None
    previous_search_requirements: Optional[Dict[str, Any]] = None
    removed_requirements: Dict[str, Any] = Field(default_factory=dict)
    viewed_property_records: List[Dict[str, Any]] = Field(default_factory=list)
    compared_property_records: List[Dict[str, Any]] = Field(default_factory=list)
    customer_corrections: List[Dict[str, Any]] = Field(default_factory=list)
    last_authoritative_response: Optional[Dict[str, Any]] = None
    last_search_all_matches: List[Dict[str, Any]] = Field(default_factory=list)
    last_search_price_summary: Optional[Dict[str, Any]] = None
    last_search_total_matches: int = 0
    initial_requirements: Optional[Dict[str, Any]] = None
    recovered_initial_requirements: bool = False
    initial_recommended_properties: List[Dict[str, Any]] = Field(default_factory=list)
    requirement_history: List[Dict[str, Any]] = Field(default_factory=list)
    criteria_revision: int = 0
    last_verified_response: Optional[Dict[str, Any]] = None
    recommended_properties: List[Dict[str, Any]] = Field(default_factory=list)
    previous_recommended_properties: List[Dict[str, Any]] = Field(default_factory=list)
    displayed_property_ids: List[str] = Field(default_factory=list)
    active_reference_context: str = "recommendation"  # "recommendation" or "comparison"
    compared_properties: List[Dict[str, Any]] = Field(default_factory=list)
    rejected_property_ids: List[str] = Field(default_factory=list)
    selected_property: Optional[Dict[str, Any]] = None
    explicitly_selected_property_id: Optional[str] = None  # Active property context for follow-up questions
    pending_image_request: Optional[Dict[str, Any]] = None
    last_image_context: Optional[Dict[str, Any]] = None
    active_answer_plan: Optional[Dict[str, Any]] = None
    pending_read_intent: Optional[Dict[str, Any]] = None
    last_image_filter: Optional[str] = None
    booked_visit_id: Optional[uuid.UUID] = None
    clarification_questions_count: int = 0
    turn_count: int = 0
    history: List[Dict[str, Any]] = Field(default_factory=list)
    is_active: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def set_search_context(
        self,
        *,
        criteria: Optional[Dict[str, Any]],
        recommended: List[Dict[str, Any]],
        all_matches: Optional[List[Dict[str, Any]]] = None,
        price_summary: Optional[Dict[str, Any]] = None,
        total_matches: Optional[int] = None,
    ) -> None:
        """Persist complete filtered search context independently of displayed cards."""
        self.last_search_criteria = dict(criteria or {})
        self.last_search_all_matches = list(all_matches or [])
        self.last_search_price_summary = dict(price_summary) if price_summary else None
        self.last_search_total_matches = (
            int(total_matches)
            if total_matches is not None
            else len(self.last_search_all_matches or recommended)
        )
        if self.recommended_properties:
            self.previous_recommended_properties = list(self.recommended_properties)
        self.recommended_properties = list(recommended[:3])
        if not self.initial_recommended_properties and (all_matches or recommended):
            self.initial_recommended_properties = [
                {
                    "project_id": p.get("project_id") or p.get("Project_ID"),
                    "project_name": p.get("project_name") or p.get("Project_Name"),
                }
                for p in (all_matches or recommended)[:10]
            ]
        if self.last_search_total_matches == 0:
            self.selected_property = None
            self.explicitly_selected_property_id = None
        elif self.recommended_properties:
            if not self.selected_property:
                self.selected_property = self.recommended_properties[0]
                self.explicitly_selected_property_id = None
            else:
                sel_id = str(
                    self.selected_property.get("project_id")
                    or self.selected_property.get("unit_id")
                    or ""
                ).strip().lower()
                match_ids = {
                    str(p.get("project_id") or p.get("unit_id") or "").strip().lower()
                    for p in (self.last_search_all_matches or self.recommended_properties)
                }
                if sel_id and sel_id not in match_ids:
                    self.selected_property = self.recommended_properties[0]
                    self.explicitly_selected_property_id = None
        self.last_updated_at = datetime.now(timezone.utc)

    def resolve_price_extremum(self, kind: str) -> Optional[Dict[str, Any]]:
        """Resolve highest or lowest priced property from full filtered inventory and select it."""
        if not self.last_search_price_summary:
            return None
        key = "highest_price" if kind == "highest" else "lowest_price"
        target = self.last_search_price_summary.get(key)
        if not target:
            return None
        target_id = str(target.get("project_id") or "").strip().lower()
        for prop in self.last_search_all_matches or self.recommended_properties:
            pid = str(prop.get("project_id") or prop.get("unit_id") or "").strip().lower()
            if target_id and pid == target_id:
                self.selected_property = prop
                self.last_updated_at = datetime.now(timezone.utc)
                return prop
        self.selected_property = dict(target)
        self.last_updated_at = datetime.now(timezone.utc)
        return self.selected_property

    def set_recommended_properties(self, props: List[Dict[str, Any]]) -> None:
        """Stores up to 3 recommended properties for quick ordinal and checkbox selection."""
        self.recommended_properties = list(props[:3])
        self.active_reference_context = "recommendation"
        if self.recommended_properties and not self.selected_property:
            self.selected_property = self.recommended_properties[0]
        self.last_updated_at = datetime.now(timezone.utc)

    def set_compared_properties(self, props: List[Dict[str, Any]]) -> None:
        """Stores ordered properties from the latest comparison so ordinal references match spoken/displayed order."""
        self.compared_properties = [dict(p) for p in (props or []) if isinstance(p, dict)]
        if self.compared_properties:
            self.active_reference_context = "comparison"
        self.last_updated_at = datetime.now(timezone.utc)

    def select_property_by_ordinal(self, ordinal: int) -> Optional[Dict[str, Any]]:
        """
        Selects a property by 1-based index (e.g. 1 for first, 2 for second, 3 for third, -1 for last)
        against the latest relevant context (latest comparison if active, otherwise latest recommendations).
        Returns the selected property dict or None if out of bounds.
        """
        if self.active_reference_context == "comparison" and self.compared_properties:
            pool = self.compared_properties
        else:
            pool = self.recommended_properties or self.last_search_all_matches
            if ordinal > len(pool) and len(self.last_search_all_matches) >= ordinal:
                pool = self.last_search_all_matches
        if not pool:
            return None
        idx = len(pool) - 1 if ordinal == -1 else (ordinal - 1)
        if 0 <= idx < len(pool):
            prop = pool[idx]
            self.set_selected_property(prop, explicit=True)
            return prop
        return None

    def select_property_by_id(self, project_id: str) -> Optional[Dict[str, Any]]:
        """Selects a property by Project_ID or matching name across recommended and full search matches."""
        import re
        pid_clean = str(project_id).strip().lower()
        pid_compact = re.sub(r"[^a-z0-9]+", "", pid_clean)
        if not pid_clean:
            return None
        # Deduplicate the same project across the visible and complete result lists.
        candidates: Dict[str, Dict[str, Any]] = {}
        for prop in list(self.recommended_properties) + list(self.last_search_all_matches):
            cur_id = str(prop.get("project_id") or prop.get("unit_id") or "").strip().lower()
            if cur_id:
                candidates.setdefault(cur_id, prop)
        def name(prop):
            return str(prop.get("project_name") or prop.get("property_name") or "").strip().lower()
        # An exact identifier is authoritative even when another name contains it.
        exact = candidates.get(pid_clean)
        if exact is None:
            exact_names = [p for p in candidates.values() if name(p) == pid_clean or
                           (pid_compact and re.sub(r"[^a-z0-9]+", "", name(p)) == pid_compact)]
            if len(exact_names) == 1:
                exact = exact_names[0]
            elif len(exact_names) > 1:
                return None
        if exact is None:
            partial = [p for p in candidates.values() if pid_clean in name(p) or
                       (pid_compact and pid_compact in re.sub(r"[^a-z0-9]+", "", name(p)))]
            if len(partial) != 1:
                return None
            exact = partial[0]
        self.set_selected_property(exact, explicit=True)
        return exact

    def set_selected_property(self, property_data: Dict[str, Any], explicit: bool = True) -> None:
        """Sets the active focused property for seamless follow-up questions."""
        self.selected_property = property_data
        if explicit and isinstance(property_data, dict):
            self.explicitly_selected_property_id = str(
                property_data.get("project_id") or property_data.get("unit_id") or ""
            ).strip() or None
        self.last_updated_at = datetime.now(timezone.utc)

    def get_selected_property(self) -> Optional[Dict[str, Any]]:
        """Retrieves the active focused property context."""
        return self.selected_property

    def set_language(self, language: str, voice_id: Optional[str] = None) -> None:
        """
        Switches the session conversational language (e.g. 'hi-IN' or 'en-US')
        and optional voiceId while strictly preserving accumulated customer
        requirements, viewed properties, and search context.
        """
        self.language = language
        if voice_id:
            self.voice_id = voice_id
        elif language.lower().startswith("hi"):
            self.voice_id = "kiara"
        else:
            self.voice_id = "matthew"
        self.last_updated_at = datetime.now(timezone.utc)

    def update_requirements(self, new_req: ExtractedCustomerRequirements) -> Dict[str, Any]:
        """
        Intelligently merges new requirements into the accumulated session requirements.
        Preserves previously established fields if the new utterance does not modify them.
        Returns a changelog dictionary of modified fields.
        """
        changes: Dict[str, Any] = {}
        old_req = self.requirements.model_copy(deep=True)

        if new_req.intent_type and new_req.intent_type != self.requirements.intent_type:
            changes["intent_type"] = (self.requirements.intent_type, new_req.intent_type)
            self.requirements.intent_type = new_req.intent_type

        if new_req.preferred_city:
            if new_req.preferred_city != self.requirements.preferred_city:
                changes["preferred_city"] = (self.requirements.preferred_city, new_req.preferred_city)
                self.requirements.preferred_city = new_req.preferred_city
                # If city changed, reset neighborhood if it doesn't match
                if self.requirements.preferred_location and self.requirements.preferred_location != new_req.preferred_location:
                    self.requirements.preferred_location = new_req.preferred_location

        if new_req.preferred_location and new_req.preferred_location != self.requirements.preferred_location:
            changes["preferred_location"] = (self.requirements.preferred_location, new_req.preferred_location)
            self.requirements.preferred_location = new_req.preferred_location

        if new_req.configuration_type and new_req.configuration_type != self.requirements.configuration_type:
            changes["configuration_type"] = (self.requirements.configuration_type, new_req.configuration_type)
            self.requirements.configuration_type = new_req.configuration_type

        if new_req.property_type and new_req.property_type != self.requirements.property_type:
            changes["property_type"] = (self.requirements.property_type, new_req.property_type)
            self.requirements.property_type = new_req.property_type

        if new_req.budget_max is not None and new_req.budget_max != self.requirements.budget_max:
            changes["budget_max"] = (self.requirements.budget_max, new_req.budget_max)
            self.requirements.budget_max = new_req.budget_max

        if new_req.budget_min is not None and new_req.budget_min != self.requirements.budget_min:
            changes["budget_min"] = (self.requirements.budget_min, new_req.budget_min)
            self.requirements.budget_min = new_req.budget_min

        if new_req.currency and new_req.currency != self.requirements.currency:
            changes["currency"] = (self.requirements.currency, new_req.currency)
            self.requirements.currency = new_req.currency

        if new_req.desired_amenities:
            for amen in new_req.desired_amenities:
                if amen not in self.requirements.desired_amenities:
                    self.requirements.desired_amenities.append(amen)
                    changes.setdefault("amenities_added", []).append(amen)

        if new_req.purchase_timeline and new_req.purchase_timeline != self.requirements.purchase_timeline:
            changes["purchase_timeline"] = (self.requirements.purchase_timeline, new_req.purchase_timeline)
            self.requirements.purchase_timeline = new_req.purchase_timeline

        # Re-evaluate completeness
        missing = []
        if not self.requirements.preferred_city and not self.requirements.preferred_location:
            missing.append("location")
        if not self.requirements.configuration_type:
            missing.append("configuration (e.g. 2BHK, 3BHK)")
        if not self.requirements.budget_max:
            missing.append("budget")

        self.requirements.missing_fields = missing
        self.requirements.is_complete = len(missing) == 0
        if missing:
            self.requirements.clarification_prompt = (
                f"To help find the best options, could you please specify your preferred {', '.join(missing)}?"
            )
        else:
            self.requirements.clarification_prompt = None

        self.last_updated_at = datetime.now(timezone.utc)
        self.turn_count += 1
        self.history.append({
            "turn": self.turn_count,
            "timestamp": self.last_updated_at.isoformat(),
            "changes": changes,
            "active_requirements": self.requirements.model_dump(),
        })

        return changes

    def remove_requirement(self, field_name: str) -> bool:
        """
        Selectively removes or relaxes a customer requirement.
        Accepts: 'budget', 'location', 'city', 'configuration', 'amenities', or specific amenity name.
        """
        fn = field_name.strip().lower()
        removed = False

        if fn in ["budget", "price", "budget_max", "max_budget"]:
            self.requirements.budget_max = None
            self.requirements.budget_min = None
            removed = True
        elif fn in ["location", "city", "preferred_city"]:
            self.requirements.preferred_city = None
            self.requirements.preferred_location = None
            removed = True
        elif fn in ["config", "configuration", "bhk", "layout"]:
            self.requirements.configuration_type = None
            removed = True
        elif fn in ["amenities", "amenity"]:
            self.requirements.desired_amenities = []
            removed = True
        else:
            # Check if matching a specific amenity in list
            original_len = len(self.requirements.desired_amenities)
            self.requirements.desired_amenities = [
                a for a in self.requirements.desired_amenities if a.lower() != fn
            ]
            if len(self.requirements.desired_amenities) < original_len:
                removed = True

        if removed:
            self.last_updated_at = datetime.now(timezone.utc)
            # Recompute completeness
            missing = []
            if not self.requirements.preferred_city and not self.requirements.preferred_location:
                missing.append("location")
            if not self.requirements.configuration_type:
                missing.append("configuration (e.g. 2BHK, 3BHK)")
            if not self.requirements.budget_max:
                missing.append("budget")

            self.requirements.missing_fields = missing
            self.requirements.is_complete = len(missing) == 0
            if missing:
                self.requirements.clarification_prompt = (
                    f"To help find the best options, could you please specify your preferred {', '.join(missing)}?"
                )
            else:
                self.requirements.clarification_prompt = None

        return removed

    def get_active_preferences(self) -> CustomerPreferences:
        """Converts accumulated session requirements into a CustomerPreferences object for matching."""
        return CustomerPreferences(
            preferred_city=self.requirements.preferred_city,
            preferred_location=self.requirements.preferred_location,
            preferred_config=self.requirements.configuration_type,
            budget_min=self.requirements.budget_min,
            budget_max=self.requirements.budget_max,
            preferred_currency=self.requirements.currency,
            desired_amenities=self.requirements.desired_amenities,
        )

    def check_ownership(self, requesting_customer_id: Optional[uuid.UUID], requesting_role: str) -> bool:
        """
        Enforces strict customer session ownership:
        - Super Owner and Admin roles may inspect according to their RBAC permissions.
        - Customer role may ONLY access their own session.
        """
        if requesting_role in ["super_owner", "admin"]:
            return True
        if self.customer_id is None:
            return True
        return self.customer_id == requesting_customer_id

    def record_requirement_snapshot(
        self,
        *,
        turn_id: str,
        evidence: str,
        before_dump: Dict[str, Any],
        after_dump: Dict[str, Any],
    ) -> None:
        """Record initial customer requirements and structured change history without reactivating old filters."""
        tracked = (
            "preferred_city", "preferred_location", "property_category", "property_type",
            "configuration_type", "allowed_bhks", "budget_min", "budget_max",
            "min_area_sqft", "max_area_sqft", "property_status", "furnishing",
            "desired_amenities", "desired_nearby_facilities",
        )
        now_iso = datetime.now(timezone.utc).isoformat()
        if self.initial_requirements is None and any(after_dump.get(k) for k in ("preferred_city", "property_type", "property_category", "budget_max", "allowed_bhks", "configuration_type", "desired_nearby_facilities")):
            self.initial_requirements = {
                k: (str(after_dump[k]) if "Decimal" in type(after_dump[k]).__name__ else after_dump[k])
                for k in tracked
                if after_dump.get(k) not in (None, "", [], {})
            }
        elif (
            self.initial_requirements is not None
            and not self.recovered_initial_requirements
            and not self.previous_recommended_properties
            and self.last_search_criteria is None
        ):
            # Merge initial fragmented preferences (e.g. "preferably a nearby school") before first search completes
            for k in ("allowed_bhks", "configuration_type", "desired_nearby_facilities", "budget_max", "desired_amenities"):
                if after_dump.get(k) not in (None, "", [], {}) and not self.initial_requirements.get(k):
                    self.initial_requirements[k] = (
                        str(after_dump[k]) if "Decimal" in type(after_dump[k]).__name__ else after_dump[k]
                    )
        changed = False
        for k in tracked:
            old_v = before_dump.get(k)
            new_v = after_dump.get(k)
            if old_v != new_v:
                changed = True
                if new_v in (None, "", []) and old_v not in (None, "", []):
                    self.removed_requirements[k] = str(old_v) if "Decimal" in type(old_v).__name__ else old_v
                self.requirement_history.append({
                    "turn_id": turn_id,
                    "field": k,
                    "previous_value": str(old_v) if "Decimal" in type(old_v).__name__ else old_v,
                    "new_value": str(new_v) if "Decimal" in type(new_v).__name__ else new_v,
                    "evidence": evidence[:200],
                    "timestamp": now_iso,
                    "change_type": "cleared" if new_v in (None, "", []) else ("set" if old_v in (None, "", []) else "updated"),
                    "status": "cleared" if new_v in (None, "", []) else "active",
                })
        if changed:
            self.criteria_revision += 1
            self.last_verified_response = None

    def record_verified_response(
        self,
        *,
        turn_id: str,
        text: str,
        tool_name: Optional[str] = None,
        property_ids: Optional[List[str]] = None,
    ) -> None:
        self.last_verified_response = {
            "turn_id": turn_id,
            "text": str(text or "").strip(),
            "tool_name": tool_name,
            "property_ids": list(property_ids or []),
            "selected_property_id": self.explicitly_selected_property_id or (
                (self.selected_property or {}).get("project_id") if self.selected_property else None
            ),
            "criteria_revision": self.criteria_revision,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def get_repeatable_response(self) -> Optional[Dict[str, Any]]:
        if not self.last_verified_response:
            return None
        if self.last_verified_response.get("criteria_revision") != self.criteria_revision:
            return None
        return self.last_verified_response

    def format_historical_memory_summary(self) -> str:
        init = self.initial_requirements or {}
        if not init:
            return "No earlier search requirements have been recorded in this session yet."
        parts = []
        if init.get("preferred_city"):
            parts.append(f"City: {init['preferred_city']}")
        if init.get("property_type") or init.get("property_category"):
            parts.append(f"Property: {init.get('property_type') or init.get('property_category')}")
        if init.get("allowed_bhks"):
            parts.append(f"BHK: {' or '.join(str(b) for b in init['allowed_bhks'])} BHK")
        elif init.get("configuration_type"):
            parts.append(f"BHK: {init['configuration_type']}")
        if init.get("budget_max"):
            parts.append(f"Budget: up to INR {int(float(init['budget_max'])):,}")
        if init.get("desired_nearby_facilities"):
            parts.append(f"Nearby: {', '.join(init['desired_nearby_facilities'])}")
        return f"Your original requirements were: {'; '.join(parts)}."

    def format_current_preferences_summary(self) -> str:
        r = self.requirements
        parts = []
        if r.preferred_city:
            parts.append(f"City: {r.preferred_city}")
        if r.preferred_location:
            parts.append(f"Locality: {r.preferred_location}")
        if r.property_type or r.property_category:
            parts.append(f"Property: {r.property_type or r.property_category}")
        if r.allowed_bhks:
            parts.append(f"BHK: {' or '.join(str(b) for b in r.allowed_bhks)} BHK")
        elif r.configuration_type:
            parts.append(f"BHK: {r.configuration_type}")
        if r.budget_max:
            parts.append(f"Budget: up to INR {int(float(r.budget_max)):,}")
        if r.property_status:
            parts.append(f"Status: {r.property_status}")
        if r.furnishing:
            parts.append(f"Furnishing: {r.furnishing}")
        if r.desired_amenities:
            parts.append(f"Amenities: {', '.join(r.desired_amenities)}")
        if getattr(r, "desired_nearby_facilities", None):
            parts.append(f"Nearby: {', '.join(r.desired_nearby_facilities)}")
        if not parts:
            return "No active search preferences are currently set."
        return f"Your current search preferences are: {'; '.join(parts)}."

    def format_previous_requirements_summary(self) -> str:
        prev = self.previous_search_requirements or {}
        if not prev:
            return self.format_historical_memory_summary()
        parts = []
        if prev.get("city"):
            parts.append(f"City: {prev['city']}")
        if prev.get("property_type") or prev.get("property_category"):
            parts.append(f"Property: {prev.get('property_type') or prev.get('property_category')}")
        if prev.get("allowed_bhks"):
            parts.append(f"BHK: {' or '.join(str(b) for b in prev['allowed_bhks'])} BHK")
        elif prev.get("configuration_type"):
            parts.append(f"BHK: {prev['configuration_type']}")
        if prev.get("max_budget"):
            parts.append(f"Budget: up to INR {int(float(prev['max_budget'])):,}")
        if prev.get("nearby_facilities"):
            parts.append(f"Nearby: {', '.join(prev['nearby_facilities'])}")
        return f"Your previous search requirements were: {'; '.join(parts)}."

    def format_removed_requirements_summary(self) -> str:
        removed = self.removed_requirements or {}
        if not removed:
            return "No search restrictions have been explicitly removed in this session."
        items = [f"{k}: {v}" for k, v in removed.items()]
        return f"The restrictions you removed were: {'; '.join(items)}."

    def format_compared_and_recommended_summary(self, scope: str = "all") -> str:
        parts = []
        if scope in ("compared", "all") and self.compared_property_records:
            names = [p.get("project_name") or p.get("project_id") for p in self.compared_property_records]
            parts.append(f"Properties compared: {', '.join(names)}.")
        if scope in ("recommended", "all") and self.recommended_properties:
            names = [p.get("project_name") or p.get("project_id") for p in self.recommended_properties[:5]]
            parts.append(f"Recommended properties: {', '.join(names)}.")
        if scope in ("images", "all") and self.last_image_context:
            ctx = self.last_image_context
            cats = ", ".join(c.replace("_", " ") for c in (ctx.get("requested_categories") or []))
            parts.append(f"Last image request for {ctx.get('project_name') or ctx.get('project_id')}: {cats or 'all'}.")
        return " ".join(parts).strip() or "No property comparisons or image requests have been recorded yet."

    def restore_original_requirements(self) -> str:
        init = self.initial_requirements or {}
        if not init:
            return "No original requirements are available to restore."
        self.requirements = ExtractedCustomerRequirements(
            preferred_city=init.get("preferred_city"),
            preferred_location=init.get("preferred_location"),
            property_category=init.get("property_category"),
            property_type=init.get("property_type"),
            configuration_type=init.get("configuration_type"),
            allowed_bhks=list(init.get("allowed_bhks") or []),
            budget_min=init.get("budget_min"),
            budget_max=init.get("budget_max"),
            min_area_sqft=init.get("min_area_sqft"),
            max_area_sqft=init.get("max_area_sqft"),
            property_status=init.get("property_status"),
            furnishing=init.get("furnishing"),
            desired_amenities=list(init.get("desired_amenities") or []),
            desired_nearby_facilities=list(init.get("desired_nearby_facilities") or []),
        )
        self.criteria_revision += 1
        return f"Restored your original requirements. {self.format_historical_memory_summary()}"
        if r.desired_nearby_facilities:
            parts.append(f"Nearby: {', '.join(r.desired_nearby_facilities)}")
        if r.desired_amenities:
            parts.append(f"Amenities: {', '.join(r.desired_amenities)}")
        return f"Your current preferences are: {'; '.join(parts)}." if parts else "You currently have no active search restrictions."

    def reset(self) -> None:
        """Safely cleans up memory and marks session inactive."""
        self.is_active = False
        self.viewed_properties.clear()
        self.compared_properties.clear()
        self.selected_property = None
        self.history.clear()
