from pydantic import BaseModel, Field


class PlannerOutput(BaseModel):

    plan: str = Field()

    is_simple: bool = Field(description="True when no external evidence is needed, regardless of answer depth.")
    research_tasks: list[str] = Field(default_factory=list, description="Up to three independent focused web research questions; empty for simple or document-only requests")
