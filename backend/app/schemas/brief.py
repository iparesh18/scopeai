"""Pydantic schemas for briefs — the shapes of API requests/responses and of the AI's structured output.

Pydantic BaseModel works like a Zod schema: it validates data and gives you typed objects.
(Database tables live in app/models; these schemas are only about data shape.)
"""

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# BriefCreatedResponse  (what POST /briefs sends back)
# ---------------------------------------------------------------------------
class BriefCreatedResponse(BaseModel):
    brief_id: str


# ---------------------------------------------------------------------------
# ClientNeeds  (the structured needs pulled out of a messy brief)
# How it works:
#   - POST /extract passes this class to Groq as a strict JSON schema,
#     so the AI must reply with JSON in exactly this shape.
#   - The description text on each field tells the AI what to put there.
#   - budget/deadline can be None (null) when the brief doesn't mention them.
# ---------------------------------------------------------------------------
class ClientNeeds(BaseModel):
    # Field(description=...) is like z.string().describe(...) — the AI reads these to know what to fill in.
    goals: list[str] = Field(description="Business goals the client wants to achieve.")
    target_users: list[str] = Field(description="Who will use the product.")
    must_have_features: list[str] = Field(description="Features the client says are required.")
    nice_to_have_features: list[str] = Field(description="Features the client calls optional or 'nice to have'.")
    budget: str | None = Field(description="Budget exactly as stated, or null if not mentioned.")  # `str | None` = z.string().nullable()
    deadline: str | None = Field(description="Deadline or launch date as stated, or null if not mentioned.")
    integrations: list[str] = Field(description="Third-party systems or services to connect with.")
