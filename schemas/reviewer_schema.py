# from typing import Literal
# from pydantic import BaseModel


# class ReviewDecision(BaseModel):

#     verdict: Literal[
#         "APPROVED",
#         "NEEDS_REVISION"
#     ]

#     feedback: str


from typing import Literal
from pydantic import BaseModel, Field


class ReviewDecision(BaseModel):
    verdict: Literal["APPROVED", "NEEDS_REVISION"] = Field(
        description="APPROVED only if all checks pass; otherwise NEEDS_REVISION."
    )
    feedback: str = Field(
        default="",
        description="Empty string if APPROVED. If NEEDS_REVISION, 1-3 short bullet points of exact fixes needed."
    )
    needs_more_evidence: bool = Field(
        default=False,
        description="True only when a specific material claim or requested topic needs evidence absent from the supplied records. False for citation formatting, clarity, or omissions already supported by the records.",
    )
    evidence_gap: str = Field(default="", description="Missing fact or topic to search for. Empty when no search is needed.")
