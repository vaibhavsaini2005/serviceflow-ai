from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any, Optional

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import AuditLog, WorkflowTemplate, WorkflowVersion

DEFAULTS_DIR = Path(__file__).parent / "defaults"


def load_default_yaml(category_key: str) -> dict[str, Any]:
    path = DEFAULTS_DIR / f"{category_key}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"Default workflow file not found: {path}")
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"Workflow YAML must be a mapping: {path}")
    return data


def ensure_default_workflows(session: Session, organisation_id: int) -> list[WorkflowVersion]:
    """Seed PMS and AC Installation workflow templates if missing."""
    created_or_active: list[WorkflowVersion] = []
    for path in sorted(DEFAULTS_DIR.glob("*.yaml")):
        cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
        category_key = cfg["category_key"]
        tpl = session.execute(
            select(WorkflowTemplate).where(
                WorkflowTemplate.organisation_id == organisation_id,
                WorkflowTemplate.category_key == category_key,
            )
        ).scalar_one_or_none()
        if tpl is None:
            tpl = WorkflowTemplate(
                organisation_id=organisation_id,
                category_key=category_key,
                display_name=cfg.get("display_name", category_key.upper()),
                description=cfg.get("description", "").strip(),
                active=True,
            )
            session.add(tpl)
            session.flush()
            ver = WorkflowVersion(
                template_id=tpl.id,
                version_number=1,
                config_json=deepcopy(cfg),
                change_note="Initial default template loaded from YAML",
                created_by="system",
                is_active=True,
            )
            session.add(ver)
            session.flush()
            session.add(
                AuditLog(
                    organisation_id=organisation_id,
                    entity_type="workflow_version",
                    entity_id=ver.id,
                    action="workflow_seeded",
                    actor="system",
                    detail_json={"category_key": category_key, "version": 1},
                )
            )
            created_or_active.append(ver)
        else:
            active = get_active_workflow(session, organisation_id, category_key)
            if active is not None:
                created_or_active.append(active)
    return created_or_active


def get_active_workflow(
    session: Session, organisation_id: int, category_key: str
) -> Optional[WorkflowVersion]:
    stmt = (
        select(WorkflowVersion)
        .join(WorkflowTemplate, WorkflowVersion.template_id == WorkflowTemplate.id)
        .where(
            WorkflowTemplate.organisation_id == organisation_id,
            WorkflowTemplate.category_key == category_key,
            WorkflowVersion.is_active.is_(True),
        )
        .order_by(WorkflowVersion.version_number.desc())
    )
    return session.execute(stmt).scalars().first()


def get_workflow_by_id(session: Session, version_id: int) -> Optional[WorkflowVersion]:
    return session.get(WorkflowVersion, version_id)


def list_workflow_templates(session: Session, organisation_id: int) -> list[WorkflowTemplate]:
    stmt = (
        select(WorkflowTemplate)
        .where(WorkflowTemplate.organisation_id == organisation_id)
        .order_by(WorkflowTemplate.category_key.asc())
    )
    return list(session.execute(stmt).scalars().all())


def publish_workflow_version(
    session: Session,
    organisation_id: int,
    category_key: str,
    new_config: dict[str, Any],
    actor: str,
    change_note: str = "",
) -> WorkflowVersion:
    """Create a new immutable active version without mutating historical versions."""
    tpl = session.execute(
        select(WorkflowTemplate).where(
            WorkflowTemplate.organisation_id == organisation_id,
            WorkflowTemplate.category_key == category_key,
        )
    ).scalar_one_or_none()
    if tpl is None:
        raise ValueError(f"Unknown workflow category: {category_key}")

    latest = session.execute(
        select(WorkflowVersion)
        .where(WorkflowVersion.template_id == tpl.id)
        .order_by(WorkflowVersion.version_number.desc())
    ).scalars().first()
    next_num = (latest.version_number + 1) if latest else 1

    for v in session.execute(
        select(WorkflowVersion).where(
            WorkflowVersion.template_id == tpl.id,
            WorkflowVersion.is_active.is_(True),
        )
    ).scalars():
        v.is_active = False

    merged = deepcopy(new_config)
    merged["category_key"] = category_key
    ver = WorkflowVersion(
        template_id=tpl.id,
        version_number=next_num,
        config_json=merged,
        change_note=change_note or f"Updated by {actor}",
        created_by=actor,
        is_active=True,
    )
    session.add(ver)
    session.flush()
    session.add(
        AuditLog(
            organisation_id=organisation_id,
            entity_type="workflow_version",
            entity_id=ver.id,
            action="workflow_version_published",
            actor=actor,
            detail_json={
                "category_key": category_key,
                "version": next_num,
                "change_note": ver.change_note,
            },
        )
    )
    return ver
