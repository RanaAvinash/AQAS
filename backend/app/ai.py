"""Calls to Claude for AI-assisted analysis.

Everything here is behind ``Settings.ai_available``: nothing is sent anywhere unless
AI is switched on and an API key is set. Routes get an ``AIService`` from
``app.state.ai_factory`` so tests can substitute a fake.
"""

import json
from dataclasses import dataclass
from typing import Literal, Protocol

import anthropic
from pydantic import BaseModel, ValidationError

from app.config import Settings

MODEL = "claude-opus-5-5"
MAX_SUGGESTIONS = 30
MAX_SENTIMENT = 60
MAX_PROPOSALS = 25

# Sentiment codes, from most negative to most positive. Neutral passages are not coded.
SENTIMENT_ROOT = "Sentiment"
SENTIMENTS = ("Very negative", "Moderately negative", "Moderately positive", "Very positive")
Sentiment = Literal["Very negative", "Moderately negative", "Moderately positive", "Very positive"]


class AIError(Exception):
    """Something went wrong talking to the model; the message is safe to show users."""


@dataclass
class CodebookEntry:
    name: str
    description: str


@dataclass
class ReviewCode:
    """A code as shown to the codebook reviewer."""

    id: int
    path: str
    description: str
    reference_count: int
    examples: list[str]


class SummaryResult(BaseModel):
    summary: str
    key_points: list[str]


class RawSuggestion(BaseModel):
    quote: str
    code_name: str
    is_new_code: bool
    rationale: str


class SuggestionsResult(BaseModel):
    suggestions: list[RawSuggestion]


class RawSentiment(BaseModel):
    quote: str
    sentiment: Sentiment
    rationale: str


class SentimentResult(BaseModel):
    passages: list[RawSentiment]


class RawProposal(BaseModel):
    action: Literal["describe", "rename", "merge"]
    code_id: int
    target_code_id: int
    new_name: str
    description: str
    rationale: str


class ProposalsResult(BaseModel):
    proposals: list[RawProposal]


class AIService(Protocol):
    model: str

    def summarize(self, document_name: str, text: str) -> SummaryResult: ...

    def suggest_codes(
        self,
        document_name: str,
        text: str,
        codebook: list[CodebookEntry],
        allow_new_codes: bool,
    ) -> list[RawSuggestion]: ...

    def classify_sentiment(self, document_name: str, text: str) -> list[RawSentiment]: ...

    def review_codebook(self, codes: list[ReviewCode]) -> list[RawProposal]: ...


def _schema(model: type[BaseModel]) -> dict:
    """A strict JSON schema for structured outputs: every field required, no extras."""

    def strict(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                node["additionalProperties"] = False
                node["required"] = list(node.get("properties", {}))
            node.pop("title", None)
            for value in node.values():
                strict(value)
        elif isinstance(node, list):
            for value in node:
                strict(value)
        return node

    return strict(model.model_json_schema())


SYSTEM = (
    "You assist a qualitative researcher who is analysing interview transcripts, focus "
    "groups, field notes and similar documents. Stay close to what participants actually "
    "said. Do not invent quotes, speakers or facts. Write in plain, neutral language."
)


class ClaudeService:
    """AIService backed by the Claude API."""

    model = MODEL

    def __init__(self, settings: Settings):
        self._client = anthropic.Anthropic(api_key=settings.anthropic_api_key)

    def _ask(self, prompt: str, schema: type[BaseModel], effort: str) -> BaseModel:
        try:
            # Streaming keeps long documents clear of HTTP timeouts.
            with self._client.beta.messages.stream(
                model=self.model,
                max_tokens=32000,
                system=SYSTEM,
                messages=[{"role": "user", "content": prompt}],
                output_config={
                    "effort": effort,
                    "format": {"type": "json_schema", "schema": _schema(schema)},
                },
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            ) as stream:
                message = stream.get_final_message()
        except anthropic.AuthenticationError:
            raise AIError(
                "The Claude API key was not accepted. Check AQAS_ANTHROPIC_API_KEY."
            ) from None
        except anthropic.RateLimitError:
            raise AIError("The Claude API is busy (rate limited). Try again shortly.") from None
        except anthropic.APIStatusError as exc:
            raise AIError(f"The Claude API returned an error ({exc.status_code}).") from None
        except anthropic.APIConnectionError:
            raise AIError("Could not reach the Claude API. Check the network connection.") from None

        if message.stop_reason == "refusal":
            raise AIError("Claude declined to analyse this text.")
        if message.stop_reason == "max_tokens":
            raise AIError("The answer was too long and was cut off. Try a shorter file.")
        text = "".join(b.text for b in message.content if b.type == "text")
        try:
            return schema.model_validate(json.loads(text))
        except (json.JSONDecodeError, ValidationError):
            raise AIError("Claude's answer could not be read. Try again.") from None

    def summarize(self, document_name: str, text: str) -> SummaryResult:
        prompt = (
            f"Summarise the document below for a researcher deciding how to code it.\n"
            f"Give a summary of one or two short paragraphs, then 3 to 7 key points. "
            f"Each key point is one sentence.\n\n"
            f'<document name="{document_name}">\n{text}\n</document>'
        )
        return self._ask(prompt, SummaryResult, effort="medium")

    def suggest_codes(
        self,
        document_name: str,
        text: str,
        codebook: list[CodebookEntry],
        allow_new_codes: bool,
    ) -> list[RawSuggestion]:
        codes = "\n".join(
            f"- {c.name}" + (f": {c.description}" if c.description else "") for c in codebook
        )
        new_rule = (
            "If an important theme has no fitting code, you may propose a new code: set "
            "is_new_code to true and give a short code_name. Prefer existing codes."
            if allow_new_codes
            else "Use only the codes listed. Set is_new_code to false. Never invent a code."
        )
        prompt = (
            "Suggest passages in the document below to code, as a careful qualitative "
            "researcher would.\n"
            "Rules:\n"
            "- quote must be copied exactly from the document, character for character, "
            "and be one meaningful unit: a phrase, sentence or short paragraph.\n"
            "- code_name must match a code in the codebook exactly, unless it is a new code.\n"
            f"- {new_rule}\n"
            "- rationale is one sentence on why the passage fits the code.\n"
            f"- Give at most {MAX_SUGGESTIONS} suggestions, the clearest first. Skip "
            "passages that fit no code.\n\n"
            f"<codebook>\n{codes or '(empty)'}\n</codebook>\n\n"
            f'<document name="{document_name}">\n{text}\n</document>'
        )
        result = self._ask(prompt, SuggestionsResult, effort="high")
        return result.suggestions[:MAX_SUGGESTIONS]

    def classify_sentiment(self, document_name: str, text: str) -> list[RawSentiment]:
        prompt = (
            "Find the passages in the document below that express a clear feeling or "
            "evaluation by a participant, and rate each one.\n"
            "Rules:\n"
            "- quote must be copied exactly from the document, character for character, "
            "and be one sentence or clause, not a whole paragraph.\n"
            "- sentiment is one of: " + ", ".join(SENTIMENTS) + ". Use the 'Very' levels "
            "only for strong language. Leave out neutral, factual or mixed passages, and "
            "questions from the interviewer or facilitator.\n"
            "- rationale is a few words on what makes it positive or negative.\n"
            f"- Give at most {MAX_SENTIMENT} passages, in document order.\n\n"
            f'<document name="{document_name}">\n{text}\n</document>'
        )
        result = self._ask(prompt, SentimentResult, effort="medium")
        return result.passages[:MAX_SENTIMENT]

    def review_codebook(self, codes: list[ReviewCode]) -> list[RawProposal]:
        lines = []
        for c in codes:
            lines.append(
                f'<code id="{c.id}" path="{c.path}" passages="{c.reference_count}">\n'
                f"description: {c.description or '(none)'}\n"
                + "".join(f"example: {e}\n" for e in c.examples)
                + "</code>"
            )
        prompt = (
            "Review the codebook below from a qualitative research project and propose "
            "improvements for the researcher to accept or reject.\n"
            "Actions:\n"
            "- describe: write a description for a code that has none or a vague one. "
            "Base it on the name and example passages; one or two sentences saying when to "
            "apply the code. Put it in description.\n"
            "- rename: give a clearer name in new_name, only when the current one is "
            "unclear, misspelt or misleading.\n"
            "- merge: when two codes mean the same thing, merge code_id into "
            "target_code_id (the clearer or more used one).\n"
            "Rules: use the ids given. Fill unused fields with 0 or an empty string. "
            "rationale is one sentence. Leave out codes that are fine. Never touch codes "
            f"under Sentiment. At most {MAX_PROPOSALS} proposals, most useful first.\n\n"
            "<codebook>\n" + "\n".join(lines) + "\n</codebook>"
        )
        result = self._ask(prompt, ProposalsResult, effort="high")
        return result.proposals[:MAX_PROPOSALS]


def default_factory(settings: Settings) -> AIService:
    return ClaudeService(settings)
