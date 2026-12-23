"""AI provider center API — encrypted keys, health probes, usage analytics."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import rbac
from ..adapters import providers as prov
from ..audit import audit_action

router = APIRouter(prefix="/api/providers", dependencies=[Depends(rbac.viewer)])


@router.get("")
def list_providers():
    return {"providers": prov.list_all()}


class ProviderIn(BaseModel):
    id: int | None = None
    name: str = Field(min_length=1, max_length=64)
    kind: str = Field(default="openai", pattern="^(openai|anthropic|ollama|custom)$")
    base_url: str = Field(default="", max_length=250)
    models: list[str] | str | None = None
    proxy: str = Field(default="none", max_length=60)
    timeout_s: int = Field(default=60, ge=5, le=600)
    enabled: bool = True
    is_default: bool = False
    api_key: str | None = Field(default=None, max_length=500)


@router.post("")
def save(body: ProviderIn, request: Request, user=Depends(rbac.operator)):
    data = body.model_dump()
    key = data.pop("api_key", None)
    out = prov.upsert(data, key_plain=key)
    audit_action(request, "provider.save", target=out["name"],
                 detail=f"key {'updated' if key else 'unchanged'}")
    return {"ok": True, "provider": out}


@router.delete("/{pid}")
def remove(pid: int, request: Request, user=Depends(rbac.operator)):
    if not prov.delete(pid):
        raise HTTPException(404, "provider not found")
    audit_action(request, "provider.delete", target=str(pid))
    return {"ok": True}


@router.post("/{pid}/check")
def check(pid: int, request: Request, user=Depends(rbac.operator)):
    out = prov.check(pid)
    audit_action(request, "provider.check", target=str(pid),
                 detail=out.get("detail", ""), result="ok" if out.get("ok") else "error")
    return out


@router.post("/check-all")
def check_all(request: Request, user=Depends(rbac.operator)):
    results = []
    for p in prov.list_all():
        results.append({"name": p["name"], **prov.check(p["id"])})
    audit_action(request, "provider.check_all", detail=f"{len(results)} providers")
    return {"results": results}


@router.get("/usage")
def usage(days: int = 30):
    from ..adapters import crush as crush_db
    return {"nexus": prov.usage_summary(days), "crush": crush_db.stats(),
            "crush_models": crush_db.configured_models()}
