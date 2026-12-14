from pydantic import BaseModel, Field


class PlannerOutput(BaseModel):

    plan: str = Field()

    is_simple: bool = Field(description="True when no external evidence is needed, regardless of answer depth.")
<<<<<<< HEAD
    research_tasks: list[str] = Field(default_factory=list, description="Up to three independent focused web research questions; empty for simple or document-only requests")
=======
    research_tasks: list[str] = Field(default_factory=list, description="Focused web research questions: four to six for broad in-depth research, up to three otherwise, and empty for simple or document-only requests")
>>>>>>> master
