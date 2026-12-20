"""Data models shared by the whole pipeline."""

from typing import Literal

from pydantic import BaseModel

# Supported recruiting systems. Add a name here when its connector is built.
Ats = Literal["greenhouse", "lever", "ashby", "smartrecruiters", "recruitee"]


class Company(BaseModel):
    """A company from config/companies.yaml and where to find its jobs."""

    name: str
    ats: Ats
    token: str
    target_group: str | None = None
    priority: int | None = None
