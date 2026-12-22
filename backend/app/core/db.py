from typing import TypedDict

from sqlmodel import Session, col, create_engine, select

from app import crud
from app.core.config import settings
from app.models import Role, RoleName, SearchProfile, TenderCategory, User, UserCreate

engine = create_engine(str(settings.DATABASE_URL), pool_pre_ping=True)


class RoleSeed(TypedDict):
    name: RoleName
    label_fr: str
    label_en: str
    label_ar: str
    description: str


class CategorySeed(TypedDict):
    code: str
    name_fr: str
    name_en: str
    name_ar: str
    description: str
    keywords: list[str]


DEFAULT_ROLES: list[RoleSeed] = [
    {
        "name": RoleName.ADMINISTRATOR,
        "label_fr": "Administrateur",
        "label_en": "Administrator",
        "label_ar": "مدير النظام",
        "description": "Accès complet à la plateforme, aux utilisateurs et aux paramètres.",
    },
    {
        "name": RoleName.COMMERCIAL_MANAGER,
        "label_fr": "Responsable Commercial",
        "label_en": "Commercial Manager",
        "label_ar": "مسؤول تجاري",
        "description": "Gestion des opportunités, qualification commerciale et suivi client.",
    },
    {
        "name": RoleName.TECHNICAL_MANAGER,
        "label_fr": "Responsable Technique",
        "label_en": "Technical Manager",
        "label_ar": "مسؤول تقني",
        "description": "Analyse technique des cahiers des charges, équipements et conformité.",
    },
    {
        "name": RoleName.MANAGEMENT,
        "label_fr": "Direction",
        "label_en": "Management",
        "label_ar": "الإدارة",
        "description": "Supervision exécutive, validation des décisions et rapports.",
    },
    {
        "name": RoleName.READ_ONLY,
        "label_fr": "Lecteur",
        "label_en": "Read-only User",
        "label_ar": "مستخدم للقراءة فقط",
        "description": "Consultation des appels d'offres et des rapports sans modification.",
    },
]

DEFAULT_CATEGORIES: list[CategorySeed] = [
    {
        "code": "photovoltaic_solar",
        "name_fr": "Photovoltaïque et énergie solaire",
        "name_en": "Photovoltaic and Solar Energy",
        "name_ar": "الطاقة الشمسية الكهروضوئية",
        "description": "Centrales solaires, panneaux photovoltaïques, onduleurs et stockage.",
        "keywords": ["photovoltaïque", "solaire", "panneau", "onduleur", "stockage", "pv"],
    },
    {
        "code": "pumping_hydraulics",
        "name_fr": "Pompage et hydraulique",
        "name_en": "Pumping and Hydraulics",
        "name_ar": "الضخ والهيدروليك",
        "description": "Systèmes de pompage d'eau, pompes immergées et forages profonds.",
        "keywords": ["pompage", "pompe", "forage", "hydraulique", "station de pompage"],
    },
    {
        "code": "electricity_automation",
        "name_fr": "Électricité et automatisme",
        "name_en": "Electricity and Automation",
        "name_ar": "الكهرباء والأتمتة",
        "description": "Équipements électriques, armoires, automatisation et instrumentation.",
        "keywords": ["électrique", "armoire", "automatisme", "variateur", "scada", "bt", "mt"],
    },
    {
        "code": "water_treatment",
        "name_fr": "Traitement des eaux",
        "name_en": "Water Treatment",
        "name_ar": "معالجة المياه",
        "description": "Stations de traitement, filtration, dessalement et potabilisation.",
        "keywords": ["traitement", "filtration", "osmose", "dessalement", "station d'épuration"],
    },
    {
        "code": "industrial_equipment",
        "name_fr": "Équipements industriels",
        "name_en": "Industrial Equipment",
        "name_ar": "المعدات الصناعية",
        "description": "Fourniture et installation d'équipements industriels et électromécaniques.",
        "keywords": ["industriel", "électromécanique", "groupe électrogène", "compresseur"],
    },
    {
        "code": "maintenance_services",
        "name_fr": "Maintenance et services",
        "name_en": "Maintenance and Services",
        "name_ar": "الصيانة والخدمات",
        "description": "Contrats de maintenance préventive, corrective et exploitation.",
        "keywords": ["maintenance", "entretien", "réparation", "exploitation", "sav"],
    },
    {
        "code": "other",
        "name_fr": "Autre",
        "name_en": "Other",
        "name_ar": "أخرى",
        "description": "Appels d'offres hors périmètre principal ou à requalifier.",
        "keywords": [],
    },
]


def seed_roles(session: Session) -> dict[RoleName, Role]:
    roles_by_name: dict[RoleName, Role] = {}
    for role_data in DEFAULT_ROLES:
        role_name = role_data["name"]
        existing = session.exec(select(Role).where(Role.name == role_name)).first()
        if not existing:
            existing = Role(
                name=role_data["name"],
                label_fr=role_data["label_fr"],
                label_en=role_data["label_en"],
                label_ar=role_data["label_ar"],
                description=role_data["description"],
            )
            session.add(existing)
            session.flush()
        roles_by_name[role_name] = existing
    session.commit()
    return roles_by_name


def seed_categories(session: Session) -> None:
    for category_data in DEFAULT_CATEGORIES:
        code = category_data["code"]
        existing = session.exec(
            select(TenderCategory).where(TenderCategory.code == code)
        ).first()
        if not existing:
            session.add(
                TenderCategory(
                    code=category_data["code"],
                    name_fr=category_data["name_fr"],
                    name_en=category_data["name_en"],
                    name_ar=category_data["name_ar"],
                    description=category_data["description"],
                    keywords=category_data["keywords"],
                )
            )
    session.commit()


def seed_search_profiles(session: Session) -> None:
    existing_default = session.exec(
        select(SearchProfile).where(col(SearchProfile.is_default).is_(True))
    ).first()
    existing_enerp = session.exec(
        select(SearchProfile).where(SearchProfile.name == "ENERP")
    ).first()
    if existing_default or existing_enerp:
        return
    session.add(
        SearchProfile(
            name="ENERP",
            is_active=True,
            is_default=True,
            keywords_fr=[
                "solaire",
                "photovoltaique",
                "pompage",
                "pompe",
                "onduleur",
                "traitement des eaux",
                "dessalement",
                "electrique",
            ],
            keywords_ar=[],
            keywords_en=[],
            category_codes=[],
            buyers_include=[],
            buyers_exclude=[],
            locations=[],
            open_only=True,
            notes=(
                "Mots-clés initiaux à valider par ENERP. "
                "Attention : 'electrique' est un terme large présentant un risque de bruit."
            ),
        )
    )
    session.commit()


def init_db(session: Session) -> None:
    roles_by_name = seed_roles(session)
    seed_categories(session)
    seed_search_profiles(session)

    user = session.exec(
        select(User).where(User.email == settings.FIRST_SUPERUSER)
    ).first()
    if not user:
        user_in = UserCreate(
            email=settings.FIRST_SUPERUSER,
            password=settings.FIRST_SUPERUSER_PASSWORD,
            is_superuser=True,
            role_id=roles_by_name[RoleName.ADMINISTRATOR].id,
        )
        user = crud.create_user(session=session, user_create=user_in)
    elif user.role_id is None:
        user.role_id = roles_by_name[RoleName.ADMINISTRATOR].id
        session.add(user)
        session.commit()
