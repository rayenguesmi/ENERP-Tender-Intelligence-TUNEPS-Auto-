from fastapi import APIRouter

from app.api.routes import (
    collection_runs,
    collector,
    dashboard,
    imports,
    login,
    private,
    roles,
    search_profiles,
    tenders,
    users,
    utils,
)
from app.core.config import settings

api_router = APIRouter()
api_router.include_router(login.router)
api_router.include_router(users.router)
api_router.include_router(roles.router)
api_router.include_router(tenders.router)
api_router.include_router(imports.router)
api_router.include_router(collection_runs.router)
api_router.include_router(collector.router)
api_router.include_router(search_profiles.router)
api_router.include_router(dashboard.router)
api_router.include_router(utils.router)


if settings.FASTAPI_ENV == "development":
    api_router.include_router(private.router)
