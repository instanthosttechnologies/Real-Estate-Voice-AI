"""Bounded, same-worker recovery of read-only search preferences after transport loss."""
import hashlib
import json
import math
import re
import threading
import time
from collections import OrderedDict
from app.services.real_estate.requirements import ExtractedCustomerRequirements
from app.schemas.agent_tools import SearchPropertiesToolInput

# Only structured historical search filters. Never store transcript evidence,
# record IDs, pending actions, arbitrary tool arguments, or provider state.
HISTORY_FIELDS = frozenset({
    "preferred_city", "preferred_location", "property_category", "property_type",
    "configuration_type", "allowed_bhks", "budget_min", "budget_max",
    "min_area_sqft", "max_area_sqft", "property_status", "furnishing",
    "desired_amenities", "desired_nearby_facilities",
})
PREVIOUS_FIELDS = frozenset({
    "city", "location_query", "property_type", "property_category", "configuration_type",
    "allowed_bhks", "min_budget", "max_budget", "min_carpet_area", "max_carpet_area",
    "property_status", "furnishing", "required_amenities", "nearby_facilities",
})


def sanitize_history(history):
    """Validate sparse historical filters without injecting current defaults."""
    if not isinstance(history, dict):
        return {}
    result = {}
    for name, fields, schema in (
        ("initial", HISTORY_FIELDS, ExtractedCustomerRequirements),
        ("removed", HISTORY_FIELDS, ExtractedCustomerRequirements),
        ("previous", PREVIOUS_FIELDS, SearchPropertiesToolInput),
    ):
        source = history.get(name)
        if not isinstance(source, dict):
            continue
        sparse = {k: v for k, v in source.items() if k in fields and v not in (None, "", [], {})}
        try:
            validated = schema.model_validate(sparse).model_dump(mode="json", exclude_unset=True)
            # Requirements have no nonnegative budget constraints; reject unsafe historical numbers.
            for key in ("budget_min", "budget_max", "min_budget", "max_budget", "min_area_sqft", "max_area_sqft", "min_carpet_area", "max_carpet_area"):
                if key in validated and (float(validated[key]) < 0 or not math.isfinite(float(validated[key]))):
                    raise ValueError("Invalid historical number")
        except (ValueError, TypeError, OverflowError):
            continue
        if validated:
            result[name] = validated
    return result


def explicit_history_restore(text):
    normalized = " ".join(re.sub(r"[.!?,]", " ", str(text or "").lower()).split())
    return bool(re.fullmatch(
        r"(?:please )?(?:restore|use|go back to|return to|revert to) (?:my |the )?(?:original|initial) (?:search )?(?:requirements|preferences|filters|criteria)(?: please)?",
        normalized,
    ))


def _identity_digest(name):
    if not isinstance(name, str) or not name.strip() or len(name) > 512:
        return None
    return hashlib.sha256(" ".join(name.casefold().split()).encode("utf-8")).hexdigest()


def sanitize_references(references):
    """Bounded exact project IDs and name fingerprints; never old catalogue facts."""
    if not isinstance(references, list):
        return []
    safe = []
    seen = set()
    for item in references[:3]:
        if not isinstance(item, dict):
            continue
        pid, fingerprint = item.get("project_id"), item.get("identity_digest")
        if (not isinstance(pid, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", pid)
                or not isinstance(fingerprint, str) or not re.fullmatch(r"[0-9a-f]{64}", fingerprint)
                or pid in seen):
            continue
        seen.add(pid)
        safe.append({"project_id": pid, "identity_digest": fingerprint})
    return safe


def capture_references(properties):
    return sanitize_references([
        {"project_id": item.get("project_id"), "identity_digest": _identity_digest(item.get("project_name"))}
        for item in properties[:3] if isinstance(item, dict)
    ])


def explicit_recommendation_recall(text):
    normalized = " ".join(re.sub(r"[.!?,]", " ", str(text or "").lower()).split())
    return bool(re.fullmatch(
        r"(?:please )?(?:show|list|repeat|tell me|what were) (?:me )?(?:my |the )?(?:previous recommendations|recommendations before (?:the )?(?:disconnect|disconnection|connection was interrupted))(?: please)?",
        normalized,
    ))


def revalidate_references(references, catalogue):
    """Current exact published record only. No fuzzy lookup, preview or ID replacement."""
    safe = sanitize_references(references)
    valid = []
    for item in safe:
        pid = item["project_id"]
        record = catalogue.projects.get(pid)
        if (not isinstance(record, dict) or not catalogue._is_publishable_project(record)
                or _identity_digest(record.get("Project_Name")) != item["identity_digest"]):
            continue
        valid.append({"project_id": pid, "project_name": record["Project_Name"]})
    return valid, len(safe) - len(valid)


RECOVERY_NOTICE = ("Your connection was interrupted. Any available search preferences have been restored. "
                   "Please repeat your property question or selection. Any pending visit verification "
                   "must be requested again; check My Property Visits before retrying a booking.")

class ReadRecoveryStore:
    def __init__(self, ttl=120, capacity=128, clock=time.monotonic):
        self.ttl, self.capacity, self.clock = ttl, capacity, clock
        self._entries = OrderedDict()
        self._lock = threading.Lock()

    def _prune(self, now):
        for key, entry in list(self._entries.items()):
            if entry[0] <= now:
                del self._entries[key]

    def save(self, session_id, scope, requirements, turn_counter, turn_epoch, history=None, references=None):
        if len(scope or ()) != 4 or not scope[0] or scope[2] is not None:
            return False
        # Explicit schema only; no arbitrary state, transcript or transaction object.
        req = ExtractedCustomerRequirements.model_validate(requirements)
        serialized = req.model_dump_json(exclude={"clarification_prompt"})
        if len(serialized.encode("utf-8")) > 16384:
            return False
        safe_history = sanitize_history(history)
        serialized_history = json.dumps(safe_history, ensure_ascii=False)
        # Preserve existing preference recovery even if optional history exceeds the cap.
        if len(serialized.encode("utf-8")) + len(serialized_history.encode("utf-8")) > 16384:
            serialized_history = "{}"
        safe_refs = sanitize_references(references)
        serialized_refs = json.dumps(safe_refs)
        if sum(len(v.encode("utf-8")) for v in (serialized, serialized_history, serialized_refs)) > 16384:
            serialized_refs = "[]"
        with self._lock:
            now = self.clock()
            self._prune(now)
            existing = self._entries.get(session_id)
            if existing is not None and existing[1] != scope:
                return False
            self._entries[session_id] = (now + self.ttl, scope, serialized, int(turn_counter), int(turn_epoch), serialized_history, serialized_refs)
            self._entries.move_to_end(session_id)
            while len(self._entries) > self.capacity:
                self._entries.popitem(last=False)
        return True

    def take(self, session_id, scope):
        with self._lock:
            self._prune(self.clock())
            entry = self._entries.get(session_id)
            if entry is None or entry[1] != scope:
                return None
            del self._entries[session_id]
        result = {"requirements": json.loads(entry[2]), "turn_counter": entry[3], "turn_epoch": entry[4]}
        history = json.loads(entry[5])
        if history:
            result["history"] = history
        refs = json.loads(entry[6])
        if refs:
            result["references"] = refs
        return result

    def discard(self, session_id, scope):
        with self._lock:
            entry = self._entries.get(session_id)
            if entry is not None and entry[1] == scope:
                del self._entries[session_id]

read_recovery = ReadRecoveryStore()
