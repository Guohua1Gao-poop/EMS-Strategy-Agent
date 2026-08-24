from __future__ import annotations

from typing import Any

from Agent.utils.currency import DISPLAY_CURRENCY, DISPLAY_PRICE_UNIT, require_eur_currency, require_eur_price_unit

from ..models import BuildRequest, SourceManifest, SourceResult


class ProvenanceBuilder:
    def build(
        self,
        request: BuildRequest,
        generated_at: str,
        forecast: SourceResult,
        site_config: SourceResult,
        telemetry: SourceResult,
        strategy: SourceResult,
        source_versions: dict[str, str],
        field_sources: dict[str, str],
    ) -> SourceManifest:
        currency, price_unit = self._price_metadata(forecast)
        return SourceManifest(
            run_id=str(request.run_id),
            site_id=request.site_id,
            generated_at=generated_at,
            forecast=self._source_summary(forecast),
            site_config=self._source_summary(site_config),
            telemetry=self._source_summary(telemetry),
            strategy_draft=self._source_summary(strategy),
            confirmed_intent={
                "intent_id": request.intent_id or request.confirmed_intent.get("intent_id"),
                "confirmed_at": self._text(request.confirmed_at or request.confirmed_intent.get("confirmed_at")),
                "assumptions": request.confirmed_intent.get("assumptions", []),
                "payload": request.confirmed_intent,
            },
            source_versions=source_versions,
            currency=currency,
            price_unit=price_unit,
            field_sources=field_sources,
        )

    @staticmethod
    def _source_summary(result: SourceResult) -> dict[str, Any]:
        return {
            "source": result.source,
            "version": result.version,
            "generated_at": result.generated_at,
            "status": result.status,
            "warnings": result.warnings,
            "errors": result.errors,
            "metadata": result.metadata,
        }

    @staticmethod
    def _text(value: Any) -> str | None:
        if value is None:
            return None
        return str(value)

    @staticmethod
    def _price_metadata(result: SourceResult) -> tuple[str, str]:
        metadata = result.metadata if isinstance(result.metadata, dict) else {}
        audit_context = metadata.get("audit_context") if isinstance(metadata.get("audit_context"), dict) else {}
        try:
            currency = require_eur_currency(
                metadata.get("currency") or audit_context.get("currency") or DISPLAY_CURRENCY,
                context="source manifest forecast metadata",
            )
            price_unit = require_eur_price_unit(
                metadata.get("price_unit") or audit_context.get("price_unit") or DISPLAY_PRICE_UNIT,
                context="source manifest forecast metadata",
            )
        except ValueError:
            currency, price_unit = DISPLAY_CURRENCY, DISPLAY_PRICE_UNIT
        return currency, price_unit
