from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4


class AgentStore:
    """JSON-file store for MVP auditability and replay."""

    def __init__(self, root: str | Path | None = None) -> None:
        agent_dir = Path(__file__).resolve().parents[1]
        self.root = Path(root) if root else agent_dir / "var" / "agent"
        for folder in ("intents", "proposals", "drafts", "saves", "requirement_sessions", "card_drafts"):
            (self.root / folder).mkdir(parents=True, exist_ok=True)
        self.audit_path = self.root / "audit_log.jsonl"

    def new_id(self, prefix: str) -> str:
        return f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:8]}"

    def put_intent(self, intent_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._put("intents", intent_id, payload)

    def get_intent(self, intent_id: str) -> dict[str, Any]:
        return self._get("intents", intent_id)

    def put_requirement_session(self, session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._put("requirement_sessions", session_id, payload)

    def get_requirement_session(self, session_id: str) -> dict[str, Any]:
        return self._get("requirement_sessions", session_id)

    def put_card_draft(self, card_draft_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._put("card_drafts", card_draft_id, payload)

    def get_card_draft(self, card_draft_id: str) -> dict[str, Any]:
        return self._get("card_drafts", card_draft_id)

    def put_proposal(self, proposal_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._put("proposals", proposal_id, payload)

    def get_proposal(self, proposal_id: str) -> dict[str, Any]:
        return self._get("proposals", proposal_id)

    def put_draft(self, draft_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._put("drafts", draft_id, payload)

    def get_draft(self, draft_id: str) -> dict[str, Any]:
        return self._get("drafts", draft_id)

    def latest_draft(self, site_id: str) -> dict[str, Any] | None:
        return self._latest_by_site("drafts", site_id)

    def put_save(self, save_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._put("saves", save_id, payload)

    def get_save(self, save_id: str) -> dict[str, Any]:
        return self._get("saves", save_id)

    def latest_save(self, site_id: str) -> dict[str, Any] | None:
        return self._latest_by_site("saves", site_id)

    def append_audit(self, event: str, payload: dict[str, Any]) -> str:
        entry = {
            "event": event,
            "created_at": self._now(),
            "payload": payload,
        }
        with self.audit_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return str(self.audit_path)

    def _put(self, folder: str, item_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        item = dict(payload)
        item.setdefault("id", item_id)
        item.setdefault("created_at", self._now())
        path = self.root / folder / f"{item_id}.json"
        path.write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")
        return item

    def _get(self, folder: str, item_id: str) -> dict[str, Any]:
        path = self.root / folder / f"{item_id}.json"
        if not path.exists():
            raise KeyError(f"{folder[:-1]} not found: {item_id}")
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError(f"Expected JSON object in {path}")
        return payload

    def _latest_by_site(self, folder: str, site_id: str) -> dict[str, Any] | None:
        folder_path = self.root / folder
        candidates: list[dict[str, Any]] = []
        for path in folder_path.glob("*.json"):
            payload = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(payload, dict) and payload.get("site_id") == site_id:
                candidates.append(payload)
        if not candidates:
            return None
        return sorted(candidates, key=lambda item: str(item.get("created_at", "")))[-1]

    @staticmethod
    def _now() -> str:
        return datetime.now().astimezone().isoformat(timespec="seconds")
