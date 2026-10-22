"""Provider-switchable trade debrief generation."""
from __future__ import annotations

import asyncio
import json
from typing import Any

from app.core.config import settings
from app.schemas.ai_mentor import TradeDebrief
from app.services.ai_mentor import generate_debrief


class AIProvider:
    """Generate structured debriefs using Gemini when configured, otherwise local rules."""

    @property
    def name(self) -> str:
        return "local-riskdesk"

    async def debrief(self, *, symbol: str, side: str, snapshot: dict[str, float | None], notional: float) -> TradeDebrief:
        return generate_debrief(symbol, side, snapshot, notional)


class GeminiProvider(AIProvider):
    @property
    def name(self) -> str:
        return f"gemini:{settings.google_ai_model}"

    async def debrief(self, *, symbol: str, side: str, snapshot: dict[str, float | None], notional: float) -> TradeDebrief:
        return await asyncio.to_thread(self._generate, symbol, side, snapshot, notional)

    def _generate(self, symbol: str, side: str, snapshot: dict[str, float | None], notional: float) -> TradeDebrief:
        try:
            from google import genai
            from google.genai import types
        except ImportError as error:
            raise RuntimeError("Gemini support requires the google-genai package.") from error
        client = genai.Client(api_key=settings.google_api_key.get_secret_value())
        prompt = (
            "You are a friendly Chief Risk Officer for an educational paper-trading app. "
            "Return only the requested structured response. Never give certainty or tell the user to buy/sell. "
            f"Trade: {side} {symbol}, notional ${notional:.2f}. Quantitative snapshot: {json.dumps(snapshot)}."
        )
        response = client.models.generate_content(
            model=settings.google_ai_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=TradeDebrief,
                temperature=0.2,
            ),
        )
        return TradeDebrief.model_validate_json(response.text)


def get_ai_provider() -> AIProvider:
    if settings.ai_provider.lower() == "gemini" and settings.google_api_key.get_secret_value():
        return GeminiProvider()
    return AIProvider()
