"""
Development-only demo tender seeder.
All generated records are explicitly labeled [MOCK DATA] with fictional references.
Never run automatically in production or inside init_db().
"""

import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlmodel import Session, select

from app.core.config import settings
from app.core.db import engine
from app.models import TenderCategory, TenderStatus, User
from app.schemas.tender import TenderCreate
from app.services.tender_service import TenderService

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def seed_demo_tenders(session: Session) -> int:
    if settings.FASTAPI_ENV != "development":
        raise RuntimeError(
            "Le jeu de données de démonstration ne peut être exécuté qu'en environnement development."
        )

    admin = session.exec(
        select(User).where(User.email == settings.FIRST_SUPERUSER)
    ).first()
    if not admin:
        raise RuntimeError(
            "Exécutez d'abord app/initial_data.py avant d'injecter les données de démonstration."
        )

    categories = {
        cat.code: cat.id for cat in session.exec(select(TenderCategory)).all()
    }
    now = datetime.now(UTC)

    demo_items: list[TenderCreate] = [
        TenderCreate(
            title="[MOCK DATA] Centrale solaire photovoltaïque 250 kWc — Bâtiment administratif",
            reference_number="DEMO-ENERP-2026-001",
            public_buyer="Organisme Public Démo A (MOCK DATA)",
            description="[MOCK DATA] Exemple fictif pour le développement UI uniquement. Fourniture, pose et raccordement d'une centrale photovoltaïque avec onduleurs triphasés.",
            category_id=categories.get("photovoltaic_solar"),
            publication_date=now - timedelta(days=3),
            submission_deadline=now + timedelta(days=10),
            location="Tunis",
            estimated_budget=Decimal("420000.000"),
            currency="TND",
            source_name="mock_demo",
            source_reference="MOCK-REF-001",
            status=TenderStatus.NEW,
            technical_notes="Donnée fictive de développement (MOCK DATA).",
            is_demo=True,
        ),
        TenderCreate(
            title="[MOCK DATA] Équipement de station de pompage solaire pour forage profond",
            reference_number="DEMO-ENERP-2026-002",
            public_buyer="Organisme Hydraulique Démo B (MOCK DATA)",
            description="[MOCK DATA] Exemple fictif pour le développement UI uniquement. Pompes immergées, variateurs solaires et télégestion.",
            category_id=categories.get("pumping_hydraulics"),
            publication_date=now - timedelta(days=6),
            submission_deadline=now + timedelta(days=6),
            location="Kairouan",
            estimated_budget=Decimal("185000.000"),
            currency="TND",
            source_name="mock_demo",
            source_reference="MOCK-REF-002",
            status=TenderStatus.UNDER_REVIEW,
            technical_notes="Vérification HMT et débit nominal requise (MOCK DATA).",
            is_demo=True,
        ),
        TenderCreate(
            title="[MOCK DATA] Modernisation armoires électriques et automatisme SCADA",
            reference_number="DEMO-ENERP-2026-003",
            public_buyer="Régie Industrielle Démo C (MOCK DATA)",
            description="[MOCK DATA] Exemple fictif pour le développement UI uniquement. Tableaux TGBT, automates programmables et supervision.",
            category_id=categories.get("electricity_automation"),
            publication_date=now - timedelta(days=12),
            submission_deadline=now + timedelta(days=20),
            location="Sfax",
            estimated_budget=Decimal("310000.000"),
            currency="TND",
            source_name="mock_demo",
            source_reference="MOCK-REF-003",
            status=TenderStatus.QUALIFIED,
            technical_notes="Dossier technique pré-validé (MOCK DATA).",
            is_demo=True,
        ),
        TenderCreate(
            title="[MOCK DATA] Maintenance annuelle unité de filtration et osmose inverse",
            reference_number="DEMO-ENERP-2026-004",
            public_buyer="Établissement Public Démo D (MOCK DATA)",
            description="[MOCK DATA] Exemple fictif expiré pour tester les indicateurs d'échéance.",
            category_id=categories.get("water_treatment"),
            publication_date=now - timedelta(days=40),
            submission_deadline=now - timedelta(days=5),
            location="Gabès",
            estimated_budget=Decimal("95000.000"),
            currency="TND",
            source_name="mock_demo",
            source_reference="MOCK-REF-004",
            status=TenderStatus.EXPIRED,
            technical_notes="Échéance dépassée (MOCK DATA).",
            is_demo=True,
        ),
    ]

    service = TenderService(session)
    created_count = 0
    for item in demo_items:
        assert item.source_reference is not None
        if service.repo.get_by_source_ref(item.source_name, item.source_reference):
            continue
        service.create_tender(item, actor=admin)
        created_count += 1
    return created_count


def main() -> None:
    logger.info("Seeding development-only MOCK DATA tenders")
    with Session(engine) as session:
        count = seed_demo_tenders(session)
    logger.info("Created %s mock tenders", count)


if __name__ == "__main__":
    main()
