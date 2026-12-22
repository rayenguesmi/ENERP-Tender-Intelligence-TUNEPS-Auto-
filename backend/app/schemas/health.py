from datetime import datetime

from pydantic import BaseModel


class HealthCheckDetailed(BaseModel):
    status: str
    database: str
    project_name: str
    version: str
    environment: str
    timestamp: datetime
