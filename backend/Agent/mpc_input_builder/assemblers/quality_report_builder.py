from __future__ import annotations

from typing import Any

from ..models import InputRecord, MissingInput, QualityReport, SourceResult


class QualityReportBuilder:
    CORE_FIELDS = ("load_kw", "pv_kw", "price_buy", "price_sell")

    def build(
        self,
        records: list[InputRecord],
        sources: list[SourceResult],
        warnings: list[str],
        errors: list[str],
        missing_inputs: list[MissingInput],
    ) -> QualityReport:
        source_versions: dict[str, str] = {}
        freshness: dict[str, int | None] = {}

        for source in sources:
            metadata_versions = source.metadata.get("source_versions")
            if isinstance(metadata_versions, dict):
                for key, value in metadata_versions.items():
                    source_versions[str(key)] = str(value)
            else:
                source_versions[source.source] = source.version

            quality = source.metadata.get("quality_report")
            if isinstance(quality, dict):
                quality_freshness = quality.get("freshness")
                if isinstance(quality_freshness, dict):
                    for key, value in quality_freshness.items():
                        freshness[str(key)] = self._int_or_none(value)

            telemetry_age = source.metadata.get("telemetry_age_seconds")
            if telemetry_age is not None:
                freshness["telemetry_age_seconds"] = self._int_or_none(telemetry_age)

        missing_rate = self._missing_rate(records)
        status = "fail" if errors or missing_inputs else ("warning" if warnings else "pass")
        return QualityReport(
            status=status,
            records_count=len(records),
            missing_rate=missing_rate,
            freshness=freshness,
            source_versions=source_versions,
            warnings=self._dedupe(warnings),
            errors=self._dedupe(errors),
            missing_inputs=missing_inputs,
        )

    def _missing_rate(self, records: list[InputRecord]) -> dict[str, float]:
        if not records:
            return {field: 1.0 for field in self.CORE_FIELDS}
        result: dict[str, float] = {}
        for field_name in self.CORE_FIELDS:
            missing = 0
            for record in records:
                value = getattr(record, field_name)
                if value is None:
                    missing += 1
            result[field_name] = round(missing / len(records), 6)
        return result

    @staticmethod
    def _int_or_none(value: Any) -> int | None:
        if value is None:
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _dedupe(values: list[str]) -> list[str]:
        seen: set[str] = set()
        result: list[str] = []
        for value in values:
            text = str(value)
            if text in seen:
                continue
            seen.add(text)
            result.append(text)
        return result
