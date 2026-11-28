from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models.offer import PropertyOffer


class OfferService:
    @staticmethod
    def get_active_offers_for_project(db: Optional[Session], project_identifier: str) -> List[Dict[str, Any]]:
        """
        Retrieves confirmed, currently valid promotional offers for a specific project.
        Returns empty list if no active or valid offers exist.
        Never fabricates unverified discounts or complimentary benefits.
        """
        if not db:
            return []
        
        today = date.today()
        # Query active offers matching project_id or property_name case-insensitively
        stmt = (
            select(PropertyOffer)
            .where(
                (PropertyOffer.project_id.ilike(project_identifier.strip()))
                | (PropertyOffer.property_name.ilike(f"%{project_identifier.strip()}%")),
                PropertyOffer.is_active == True,
                PropertyOffer.valid_from <= today,
                PropertyOffer.valid_until >= today,
            )
            .order_by(PropertyOffer.valid_until.asc())
        )
        try:
            records = db.execute(stmt).scalars().all()
            results = []
            for r in records:
                results.append({
                    "id": str(r.id),
                    "project_id": r.project_id,
                    "property_name": r.property_name,
                    "offer_title": r.offer_title,
                    "discount_type": r.discount_type,
                    "discount_value": float(r.discount_value) if r.discount_value is not None else None,
                    "price_applicability": r.price_applicability,
                    "complimentary_benefit": r.complimentary_benefit,
                    "valid_from": r.valid_from.isoformat(),
                    "valid_until": r.valid_until.isoformat(),
                    "eligibility_conditions": r.eligibility_conditions,
                    "official_source": r.official_source,
                    "last_verified_at": r.last_verified_at.isoformat() if r.last_verified_at else None,
                    "is_active": r.is_active,
                })
            return results
        except Exception as exc:
            return []

    @staticmethod
    def create_offer(db: Session, data: Dict[str, Any], verified_by: Optional[str] = None) -> PropertyOffer:
        offer = PropertyOffer(
            project_id=data["project_id"],
            property_name=data["property_name"],
            offer_title=data["offer_title"],
            discount_type=data.get("discount_type", "percentage"),
            discount_value=data.get("discount_value"),
            price_applicability=data.get("price_applicability", "Base Selling Price (BSP)"),
            complimentary_benefit=data.get("complimentary_benefit"),
            valid_from=data["valid_from"],
            valid_until=data["valid_until"],
            eligibility_conditions=data.get("eligibility_conditions", "Subject to official developer terms."),
            official_source=data.get("official_source", "Developer Official Bulletin"),
            last_verified_at=datetime.now(timezone.utc),
            verified_by_user=verified_by,
            is_active=data.get("is_active", True),
        )
        db.add(offer)
        db.commit()
        db.refresh(offer)
        return offer
