"""Operations routers: services control, network, tailscale, vpn(xray)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import security
from ..adapters import network, services
from ..audit import audit_action

router = APIRouter(prefix="/api", dependencies=[Depends(security.current_user)])


@router.get("/services")
def list_all():
    return services.list_services()


class ActionIn(BaseModel):
    action: str = Field(pattern="^(start|stop|restart|enable|disable)$")


@router.post("/services/{unit}/action")
def service_action(unit: str, body: ActionIn, request: Request):
    security.require_same_origin(request)
    ok, msg = services.do_action(unit, body.action)
    audit_action(request, f"service.{body.action}", target=unit, detail=msg[:500],
                 result="ok" if ok else "denied")
    if not ok:
        raise HTTPException(403 if "protected" in msg else 400, msg)
    return {"ok": True, "output": msg}


@router.get("/services/{unit}/logs")
def service_logs(unit: str, lines: int = 200):
    return services.logs(unit, max(10, min(1000, lines)))


@router.get("/network/interfaces")
def net_interfaces():
    return network.interfaces()


@router.get("/network/ports")
def net_ports():
    return network.ports()


@router.get("/network/routes")
def net_routes():
    return network.routes()


@router.get("/network/public-ip")
def net_public_ip():
    return network.public_ip()


@router.get("/tailscale/status")
def tailscale():
    return network.tailscale_status()


@router.get("/vpn/xray")
def vpn_xray():
    return network.xray_status(validate=False)


@router.post("/vpn/xray/validate")
def vpn_xray_validate(request: Request):
    security.require_same_origin(request)
    out = network.xray_status(validate=True)
    audit_action(request, "vpn.validate", target="xray.service",
                 detail=str(out.get("validation")),
                 result="ok" if (out.get("validation") or {}).get("ok") else "error")
    return out


@router.get("/processes")
def processes(limit: int = 40, sort: str = "mem"):
    """Top processes — real psutil data; CPU% is sampled over a short interval."""
    import psutil
    n = max(5, min(200, limit))
    rows = []
    for p in psutil.process_iter(["pid", "username", "name", "cmdline", "memory_info",
                                  "create_time", "status"]):
        try:
            info = p.info
            mi = info.get("memory_info")
            rows.append({
                "pid": info["pid"],
                "user": info.get("username") or "",
                "name": (info.get("name") or "")[:48],
                "cmd": (" ".join(info.get("cmdline") or []))[:200],
                "rss": mi.rss if mi else 0,
                "cpu": p.cpu_percent(interval=None),
                "status": info.get("status") or "",
                "created": info.get("create_time") or 0,
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    key = "cpu" if sort == "cpu" else "rss"
    rows.sort(key=lambda r: r[key], reverse=True)
    return {"processes": rows[:n], "total": len(rows), "sorted_by": sort}
