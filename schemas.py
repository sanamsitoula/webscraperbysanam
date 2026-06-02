"""
schemas.py — the shape of extracted knowledge.

These Pydantic models are the contract between "messy web text" and "structured
facts". Instructor (Phase 3) forces the LLM to return data matching these models,
retrying automatically if the model returns something invalid.

Keep these small and domain-driven. A giant catch-all schema produces vague
extractions; tight schemas produce sharp ones.
"""

from typing import Any

from pydantic import BaseModel, Field, field_validator


class ExtractedFacts(BaseModel):
    """The primary extraction target: one entity plus its facts and links."""

    title: str = Field(description="Canonical name of the main entity on the page")
    entity_type: str = Field(
        description="One of: Person, Organization, Product, Concept"
    )
    summary: str = Field(description="2-3 sentence neutral summary of the entity")
    facts: dict[str, str] = Field(
        default_factory=dict,
        description="Predicate -> value pairs, e.g. {'founded': '2021', 'ceo': 'Dario Amodei'}",
    )
    related_entities: list[str] = Field(
        default_factory=list,
        description="Names of other people/orgs/products mentioned, for WikiLinks",
    )
    confidence: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="How confident the extraction is, 0.0-1.0",
    )

    @field_validator("facts", mode="before")
    @classmethod
    def _coerce_fact_values_to_str(cls, value: Any) -> Any:
        """
        Different LLMs return fact values in different shapes — a string, a number,
        or a list (e.g. {'cofounders': ['Sam Altman', 'Elon Musk']}). We normalize
        every value to a string so storage and display stay simple: lists become
        comma-joined, everything else is str()'d.
        """
        if not isinstance(value, dict):
            return value
        normalized: dict[str, str] = {}
        for k, v in value.items():
            if isinstance(v, list):
                normalized[str(k)] = ", ".join(str(item) for item in v)
            else:
                normalized[str(k)] = str(v)
        return normalized
