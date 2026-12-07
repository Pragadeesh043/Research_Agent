"""Structured web drafts let Python own citation formatting."""
from pydantic import BaseModel, Field


class ResearchSection(BaseModel):
    heading: str
    finding: str = Field(description="One short paragraph supported by these sources. No links or citation markers.")
    source_ids: list[int] = Field(description="Numbers of the supplied sources supporting the paragraph.")


class ResearchDraft(BaseModel):
    sections: list[ResearchSection]
    evidence_limit: str = Field(default="", description="Concrete missing coverage, or empty when adequately covered.")
