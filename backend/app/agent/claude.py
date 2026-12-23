"""Claude-backed brain: one structured-output request per workflow step."""

import json
import logging
from dataclasses import dataclass
from typing import Any, TypeVar

import anthropic
import pydantic
from anthropic import AsyncAnthropic

from app.agent import prompts
from app.agent.brain import BrainError
from app.agent.schemas import (
    FilterContext,
    FilterExtraction,
    ListingReport,
    RankContext,
    Ranking,
    ReportContext,
    TurnContext,
    TurnDecision,
)

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=pydantic.BaseModel)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_TOKENS = 16_000
# A response that fails schema enforcement or is cut off can succeed when resent.
ATTEMPTS = 2


@dataclass
class Usage:
    """Tokens of the replies received so far. Output includes thinking tokens.

    A reply the SDK could not parse at all is not counted, so this is a lower bound.
    """

    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


class ClaudeBrain:
    def __init__(
        self,
        client: AsyncAnthropic,
        *,
        model: str,
        effort: str = "low",
        fallbacks: bool = True,
    ) -> None:
        self._client = client
        self._model = model
        self._effort = effort
        self._fallbacks = fallbacks
        self.name = model
        self.usage = Usage()

    async def check(self) -> None:
        """Verify credentials and model availability without spending tokens."""
        try:
            await self._client.models.retrieve(self._model)
        except anthropic.AuthenticationError as exc:
            raise BrainError("the Anthropic credentials were rejected") from exc
        except anthropic.PermissionDeniedError as exc:
            raise BrainError(f"the credentials may not use {self._model}") from exc
        except anthropic.NotFoundError as exc:
            raise BrainError(f"model {self._model} was not found") from exc
        except anthropic.APIStatusError as exc:
            raise BrainError(f"the Anthropic API returned HTTP {exc.status_code}") from exc
        except anthropic.APIConnectionError as exc:
            raise BrainError("the Anthropic API could not be reached") from exc
        except TypeError as exc:
            # What the SDK raises when it finds no API key, token or login profile.
            raise BrainError("no Anthropic credentials are configured") from exc

    async def decide(self, ctx: TurnContext) -> TurnDecision:
        return await self._ask(prompts.DECIDE_SYSTEM, prompts.render_decide(ctx), TurnDecision)

    async def extract_filters(self, ctx: FilterContext) -> FilterExtraction:
        return await self._ask(
            prompts.FILTERS_SYSTEM, prompts.render_filters(ctx), FilterExtraction
        )

    async def rank(self, ctx: RankContext) -> Ranking:
        system = prompts.RANK_SYSTEM.format(limit=ctx.limit)
        return await self._ask(system, prompts.render_rank(ctx), Ranking)

    async def report(self, ctx: ReportContext) -> ListingReport:
        return await self._ask(prompts.REPORT_SYSTEM, prompts.render_report(ctx), ListingReport)

    async def _ask(self, system: str, user: str, schema: type[T]) -> T:
        request: dict[str, Any] = {
            "model": self._model,
            "max_tokens": MAX_TOKENS,
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "output_format": schema,
            # Thinking is always on for current Claude models; effort is the dial.
            "output_config": {"effort": self._effort},
        }
        last_problem = "no response"
        for attempt in range(1, ATTEMPTS + 1):
            try:
                if self._fallbacks:
                    # A request declined by a safety classifier is re-run server-side
                    # on Anthropic's recommended fallback model.
                    response = await self._client.beta.messages.parse(
                        **request, betas=[FALLBACK_BETA], fallbacks="default"
                    )
                else:
                    response = await self._client.messages.parse(**request)
            except (pydantic.ValidationError, json.JSONDecodeError):
                last_problem = "the reply did not match the expected structure"
                logger.warning(
                    "%s: invalid structured output (attempt %d)", schema.__name__, attempt
                )
                continue
            except anthropic.AuthenticationError as exc:
                raise BrainError("the Anthropic credentials were rejected") from exc
            except anthropic.RateLimitError as exc:
                raise BrainError("the Anthropic API rate limit was reached") from exc
            except anthropic.APIStatusError as exc:
                raise BrainError(f"the Anthropic API returned HTTP {exc.status_code}") from exc
            except anthropic.APIConnectionError as exc:
                raise BrainError("the Anthropic API could not be reached") from exc

            self._count(response)
            if response.stop_reason == "refusal":
                raise BrainError("the model declined the request")
            if response.stop_reason == "end_turn" and response.parsed_output is not None:
                return response.parsed_output
            # schema_enforcement_failed, max_tokens or an empty reply: discard and resend.
            last_problem = f"the reply was unusable ({response.stop_reason})"
            logger.warning("%s: %s (attempt %d)", schema.__name__, last_problem, attempt)

        raise BrainError(last_problem)

    def _count(self, response: Any) -> None:
        billed = getattr(response, "usage", None)
        self.usage.requests += 1
        self.usage.input_tokens += getattr(billed, "input_tokens", 0) or 0
        self.usage.output_tokens += getattr(billed, "output_tokens", 0) or 0
