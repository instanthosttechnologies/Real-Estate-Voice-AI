"""Universal spoken property name normalization and confidence-based entity resolution.

Builds an in-memory alias index from all verified properties in the active workbook
without hardcoding individual property names or making external LLM calls.
"""
from __future__ import annotations

from difflib import SequenceMatcher
import re
from typing import Any, Dict, List, Optional, Set, Tuple


_UNIT_WORDS: Dict[str, int] = {
    "zero": 0,
    "oh": 0,
    "o": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
}

_TEEN_WORDS: Dict[str, int] = {
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}

_TENS_WORDS: Dict[str, int] = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}

_ALL_NUMBER_WORDS = set(_UNIT_WORDS) | set(_TEEN_WORDS) | set(_TENS_WORDS) | {"hundred", "and"}


def _phonetic_token(token: str) -> str:
    """Lightweight consonant-skeleton phonetic key for English real-estate words."""
    t = re.sub(r"[^a-z0-9]", "", token.lower())
    if not t:
        return ""
    if t.isdigit():
        return t
    # Normalize common phonetic equivalents: ph->f, ck/c/q->k, z->s, d/t at end
    t = t.replace("ph", "f").replace("ck", "k").replace("qu", "k")
    t = re.sub(r"c(?=[eiy])", "s", t)
    t = t.replace("c", "k").replace("q", "k").replace("z", "s")
    first = t[0]
    rest = re.sub(r"[aeiouyh]", "", t[1:])
    # Collapse consecutive duplicate consonants
    collapsed = re.sub(r"(.)\1+", r"\1", first + rest)
    # Soften final voiced/unvoiced alveolar stop (court/code/cot -> krt/kd/kt)
    if collapsed.endswith("d"):
        collapsed = collapsed[:-1] + "t"
    return collapsed


def _parse_number_phrase(tokens: List[str]) -> Optional[str]:
    """Convert a sequence of spoken number words into a digit string."""
    if not tokens:
        return None
    meaningful = [t for t in tokens if t != "and"]
    if not meaningful:
        return None

    # Case 1: Cardinal number with 'hundred', e.g. 'one hundred ninety', 'two hundred'
    if "hundred" in meaningful:
        total = 0
        current = 0
        for tok in meaningful:
            if tok == "hundred":
                current = (current or 1) * 100
                total += current
                current = 0
            elif tok in _UNIT_WORDS:
                current += _UNIT_WORDS[tok]
            elif tok in _TEEN_WORDS:
                current += _TEEN_WORDS[tok]
            elif tok in _TENS_WORDS:
                current += _TENS_WORDS[tok]
            else:
                return None
        return str(total + current)

    # Case 2: All single-digit words ('one nine zero' -> '190', 'zero zero one three' -> '0013')
    if all(tok in _UNIT_WORDS for tok in meaningful):
        return "".join(str(_UNIT_WORDS[tok]) for tok in meaningful)

    # Case 3: Tens + unit ('ninety one' -> '91', 'twenty' -> '20') or teen ('nineteen' -> '19')
    if len(meaningful) == 1:
        tok = meaningful[0]
        if tok in _TEEN_WORDS:
            return str(_TEEN_WORDS[tok])
        if tok in _TENS_WORDS:
            return str(_TENS_WORDS[tok])
    if len(meaningful) == 2 and meaningful[0] in _TENS_WORDS and meaningful[1] in _UNIT_WORDS:
        return str(_TENS_WORDS[meaningful[0]] + _UNIT_WORDS[meaningful[1]])
    # e.g., 'one ninety' -> '190'
    if len(meaningful) == 2 and meaningful[0] in _UNIT_WORDS and meaningful[1] in _TENS_WORDS:
        return str(_UNIT_WORDS[meaningful[0]] * 100 + _TENS_WORDS[meaningful[1]])
    if len(meaningful) == 3 and meaningful[0] in _UNIT_WORDS and meaningful[1] in _TENS_WORDS and meaningful[2] in _UNIT_WORDS:
        return str(_UNIT_WORDS[meaningful[0]] * 100 + _TENS_WORDS[meaningful[1]] + _UNIT_WORDS[meaningful[2]])

    return None


def normalize_spoken_numbers(text: str) -> str:
    """Normalize spoken numeric phrases in property-name strings without touching non-number words."""
    raw = str(text or "").strip().lower()
    if not raw:
        return ""
    tokens = re.findall(r"[a-z0-9]+", raw)
    out: List[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        # Only convert 'and' when it is inside a number phrase (preceded by hundred and followed by number word)
        if tok in _ALL_NUMBER_WORDS and tok != "and":
            j = i
            while j < len(tokens) and tokens[j] in _ALL_NUMBER_WORDS:
                j += 1
            # Trim trailing 'and'
            while j > i and tokens[j - 1] == "and":
                j -= 1
            parsed = _parse_number_phrase(tokens[i:j])
            if parsed is not None:
                out.append(parsed)
                i = j
                continue
        out.append(tok)
        i += 1
    return " ".join(out)


def extract_numeric_tokens(text: str) -> List[str]:
    """Extract numeric tokens after spoken-number normalization."""
    norm = normalize_spoken_numbers(text)
    return re.findall(r"\d+", norm)


class PropertyAliasIndex:
    """Precomputed in-memory alias & phonetic index across all workbook properties."""

    def __init__(self, projects: Dict[str, Dict[str, Any]]):
        self.records: List[Dict[str, Any]] = []
        self.by_id_upper: Dict[str, Dict[str, Any]] = {}
        self.by_exact_lower: Dict[str, Dict[str, Any]] = {}
        self.by_compact: Dict[str, List[Dict[str, Any]]] = {}
        self.by_short_alias: Dict[str, List[Dict[str, Any]]] = {}
        self.by_compact_short_alias: Dict[str, List[Dict[str, Any]]] = {}

        for pid, proj in projects.items():
            name = str(proj.get("Project_Name") or "").strip()
            if not pid or not name:
                continue
            norm_spaced = normalize_spoken_numbers(name)
            compact = re.sub(r"[^a-z0-9]+", "", norm_spaced)
            tokens = norm_spaced.split()
            nums = extract_numeric_tokens(norm_spaced)
            phonetic_tokens = [_phonetic_token(t) for t in tokens]
            rec = {
                "project_id": pid,
                "project_name": name,
                "exact_lower": name.lower(),
                "norm_spaced": norm_spaced,
                "compact": compact,
                "tokens": tokens,
                "phonetic_tokens": phonetic_tokens,
                "nums": nums,
                "project": proj,
            }
            self.records.append(rec)
            self.by_id_upper[pid.upper()] = rec
            self.by_exact_lower[name.lower()] = rec
            self.by_compact.setdefault(compact, []).append(rec)

            # Build shortened aliases (e.g. first token if >=5 chars, or name without trailing number)
            if len(tokens) >= 2:
                first_tok = tokens[0]
                if len(first_tok) >= 5 and not first_tok.isdigit():
                    self.by_short_alias.setdefault(first_tok, []).append(rec)
                    self.by_compact_short_alias.setdefault(re.sub(r"[^a-z0-9]+", "", first_tok), []).append(rec)
                # Prefix without generic suffix like 'court', 'enclave', 'residency', or numeric suffix
                prefix_no_num = " ".join(t for t in tokens if not t.isdigit())
                if prefix_no_num and prefix_no_num != norm_spaced:
                    self.by_short_alias.setdefault(prefix_no_num, []).append(rec)
                    self.by_compact_short_alias.setdefault(re.sub(r"[^a-z0-9]+", "", prefix_no_num), []).append(rec)
                if len(tokens) >= 2 and not tokens[-1].isdigit():
                    base_no_last = " ".join(tokens[:-1])
                    if len(base_no_last) >= 5:
                        self.by_short_alias.setdefault(base_no_last, []).append(rec)
                        self.by_compact_short_alias.setdefault(re.sub(r"[^a-z0-9]+", "", base_no_last), []).append(rec)

    @staticmethod
    def _build_result(
        status: str,
        rec: Optional[Dict[str, Any]],
        confidence: float,
        match_type: str,
        candidates: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        return {
            "status": status,
            "project_id": rec["project_id"] if rec else None,
            "project_name": rec["project_name"] if rec else None,
            "confidence": round(confidence, 4),
            "match_type": match_type,
            "candidates": candidates or [],
        }

    def resolve(self, query: str, context_ids: Optional[Set[str]] = None) -> Dict[str, Any]:
        raw = str(query or "").strip()
        if not raw:
            return self._build_result("unresolved", None, 0.0, "empty")

        # Extract optional trailing city qualifier (e.g. "South Point Code in Bangalore")
        city_hint: Optional[str] = None
        city_match = re.match(r"^(.*?)\s+\bin\s+([a-zA-Z\s]+?)$", raw, re.IGNORECASE)
        if city_match and len(city_match.group(1).strip()) >= 3:
            raw_prop = city_match.group(1).strip()
            city_hint = city_match.group(2).strip().lower()
            if city_hint == "bangalore":
                city_hint = "bengaluru"
        else:
            raw_prop = raw

        # 1. Exact or spoken Property_ID (e.g. 'BM-0013', 'bm 13', 'bm zero zero one three')
        raw_upper = raw_prop.upper()
        if raw_upper in self.by_id_upper:
            return self._build_result("resolved", self.by_id_upper[raw_upper], 1.0, "exact_id")

        norm_spaced = normalize_spoken_numbers(raw_prop)
        id_probe = re.sub(r"[^a-z0-9]+", "", norm_spaced).upper()
        if id_probe in self.by_id_upper:
            return self._build_result("resolved", self.by_id_upper[id_probe], 0.99, "normalized_id")
        bm_match = re.match(r"^BM(\d{1,4})$", id_probe)
        if bm_match:
            padded_id = f"BM-{int(bm_match.group(1)):04d}"
            if padded_id in self.by_id_upper:
                return self._build_result("resolved", self.by_id_upper[padded_id], 0.98, "normalized_id")

        # 2. Exact property name
        low = raw_prop.lower()
        if low in self.by_exact_lower:
            return self._build_result("resolved", self.by_exact_lower[low], 1.0, "exact_name")

        # 3 & 4. Normalized spacing / punctuation / spoken-number-normalized name
        compact_query = re.sub(r"[^a-z0-9]+", "", norm_spaced)
        if compact_query in self.by_compact:
            matches = self.by_compact[compact_query]
            if len(matches) == 1:
                mtype = "spoken_number" if norm_spaced != re.sub(r"[^a-z0-9 ]+", " ", low).strip() else "normalized_name"
                return self._build_result("resolved", matches[0], 0.97, mtype)
            return self._build_result(
                "ambiguous",
                None,
                0.75,
                "ambiguous_exact",
                [{"project_id": m["project_id"], "project_name": m["project_name"], "confidence": 0.75} for m in matches],
            )

        # 5. Unique shortened name (supports both spaced and compact e.g. 'South Point' -> 'southpoint')
        short_matches = self.by_short_alias.get(norm_spaced) or self.by_compact_short_alias.get(compact_query)
        if short_matches:
            unique_recs = {m["project_id"]: m for m in short_matches}
            if len(unique_recs) == 1:
                only = next(iter(unique_recs.values()))
                return self._build_result("resolved", only, 0.92, "unique_short_name")
            if city_hint:
                city_recs = [
                    m for m in unique_recs.values()
                    if city_hint in str(m["project"].get("City") or "").lower()
                ]
                if len(city_recs) == 1:
                    return self._build_result("resolved", city_recs[0], 0.91, "city_short_name")
            if context_ids:
                ctx_recs = [m for m in unique_recs.values() if m["project_id"] in context_ids]
                if len(ctx_recs) == 1:
                    return self._build_result("resolved", ctx_recs[0], 0.90, "context_short_name")
            return self._build_result(
                "ambiguous",
                None,
                0.70,
                "ambiguous_short_name",
                [{"project_id": m["project_id"], "project_name": m["project_name"], "confidence": 0.70} for m in list(unique_recs.values())[:5]],
            )

        # 6. Token, substring, and phonetic similarity across all 200 properties
        q_tokens = norm_spaced.split()
        q_phonetic = [_phonetic_token(t) for t in q_tokens]
        q_nums = extract_numeric_tokens(norm_spaced)

        scored: List[Tuple[float, Dict[str, Any]]] = []
        for rec in self.records:
            # Strict numeric distinction guard: if query specifies a number, reject different numeric suffixes
            if q_nums and rec["nums"] and q_nums != rec["nums"]:
                continue
            if q_nums and not rec["nums"]:
                continue

            seq_score = SequenceMatcher(None, compact_query, rec["compact"]).ratio()
            # Phonetic comparison on joined consonant skeletons (handles 'South Point Code' -> 'Southpoint Court')
            q_phon_joined = "".join(q_phonetic)
            r_phon_joined = "".join(rec["phonetic_tokens"])
            phon_score = SequenceMatcher(None, q_phon_joined, r_phon_joined).ratio() if q_phon_joined and r_phon_joined else 0.0

            # Token prefix / overlap bonus (tolerant of an extra ASR word like 'power')
            matched_tokens = sum(
                1 for qt, qp in zip(q_tokens, q_phonetic)
                if qt in rec["tokens"] or qp in rec["phonetic_tokens"]
            )
            tok_ratio = matched_tokens / max(len(q_tokens), len(rec["tokens"]), 1)

            combined = (0.45 * seq_score) + (0.40 * phon_score) + (0.15 * tok_ratio)
            if city_hint and city_hint in str(rec["project"].get("City") or "").lower():
                combined = min(1.0, combined + 0.08)
            if context_ids and rec["project_id"] in context_ids:
                combined = min(1.0, combined + 0.04)

            if combined >= 0.62:
                scored.append((combined, rec))

        scored.sort(key=lambda item: item[0], reverse=True)
        if not scored:
            return self._build_result("unresolved", None, 0.0, "no_match")

        top_score, top_rec = scored[0]
        second_score = scored[1][0] if len(scored) > 1 else 0.0
        margin = top_score - second_score

        if top_score >= 0.82 and (len(scored) == 1 or margin >= 0.08):
            return self._build_result(
                "resolved",
                top_rec,
                top_score,
                "phonetic_candidate",
                [{"project_id": r["project_id"], "project_name": r["project_name"], "confidence": round(s, 4)} for s, r in scored[:3]],
            )

        candidates = [
            {"project_id": r["project_id"], "project_name": r["project_name"], "confidence": round(s, 4)}
            for s, r in scored[:3]
        ]
        if top_score >= 0.72:
            return self._build_result("ambiguous", None, top_score, "ambiguous_candidate", candidates)
        return self._build_result("unresolved", None, top_score, "weak_candidate", candidates)
