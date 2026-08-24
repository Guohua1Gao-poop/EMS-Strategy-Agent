from __future__ import annotations

import argparse
from pathlib import Path
import sys


if __package__ is None or __package__ == "":
    repo_root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repo_root))

from Agent.forecast_service import ForecastRequest, ForecastService


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a ForecastPackage for one site.")
    parser.add_argument("--site-id", default="HFHYZHEMSV3")
    parser.add_argument("--horizon-hours", type=int, default=24)
    parser.add_argument("--resolution-seconds", type=int, default=900)
    parser.add_argument("--generated-at", default=None)
    parser.add_argument("--timezone", default="Asia/Shanghai")
    parser.add_argument("--forecast-profile", default="mvp_baseline")
    parser.add_argument("--usage-mode", default="preview", choices=["preview", "proposal", "scheduled", "backtest"])
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--intent-id", default=None)
    parser.add_argument("--confirmed-at", default=None)
    parser.add_argument(
        "--disallow-demo-site-config",
        action="store_true",
        help="Mark demo site config as disallowed for formal proposal checks.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    service = ForecastService()
    package = service.generate(
        ForecastRequest(
            site_id=args.site_id,
            run_id=args.run_id,
            horizon_hours=args.horizon_hours,
            resolution_seconds=args.resolution_seconds,
            generated_at=args.generated_at,
            timezone=args.timezone,
            forecast_profile=args.forecast_profile,
            usage_mode=args.usage_mode,
            intent_id=args.intent_id,
            confirmed_at=args.confirmed_at,
            allow_demo_site_config=not args.disallow_demo_site_config,
        )
    )

    print(f"forecast_id={package.forecast_id}")
    print(f"quality_status={package.quality_report.status}")
    print(f"records_count={len(package.records)}")
    if package.records:
        print(f"first_time={package.records[0].time}")
        print(f"last_time={package.records[-1].time}")
    print(f"forecast_package_path={package.forecast_package_path}")
    print(f"usage_mode={package.usage_mode}")
    if package.audit_context:
        print(f"audit_context={package.audit_context}")
    if package.quality_report.warnings:
        print("warnings:")
        for warning in package.quality_report.warnings:
            print(f"- {warning}")
    if package.quality_report.errors:
        print("errors:")
        for error in package.quality_report.errors:
            print(f"- {error}")
    return 1 if package.quality_report.status == "fail" else 0


if __name__ == "__main__":
    raise SystemExit(main())
