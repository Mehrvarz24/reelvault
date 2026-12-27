"""Private editing notes and public chapter markers share one clock."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field


class Marker(BaseModel):
    at: float = Field(ge=0, allow_inf_nan=False)
    text: str = Field(min_length=1, max_length=400)
    kind: Literal["note", "chapter"] = "note"


class Resolution(BaseModel):
    done: bool


def mount_review(app, require_key, lookup):
    db = app.state.db
    routes = APIRouter(prefix="/v1/videos/{vid}/markers", dependencies=[Depends(require_key)])

    @routes.get("")
    def markers(vid: str):
        lookup(vid)
        return {"data": db.markers(vid)}

    @routes.post("", status_code=201)
    def create(vid: str, marker: Marker):
        video = lookup(vid)
        if video["status"] != "ready":
            raise HTTPException(409, "video not ready")
        if not marker.text.strip() or marker.at >= (video["duration"] or 0):
            raise HTTPException(422, "invalid marker")
        mid = db.add_marker(vid, marker.at, marker.text.strip(), marker.kind)
        if mid is None:
            raise HTTPException(409, "video missing or duplicate chapter time")
        app.state.events.emit("marker.created", {"id": vid, "marker_id": mid, "kind": marker.kind, "at": marker.at})
        return {"id": mid}

    @routes.patch("/{mid}", status_code=204)
    def resolve(vid: str, mid: int, change: Resolution):
        if not db.resolve_marker(vid, mid, change.done):
            raise HTTPException(404, "note not found")
        return Response(status_code=204)

    @routes.delete("/{mid}", status_code=204)
    def delete(vid: str, mid: int):
        if not db.delete_marker(vid, mid):
            raise HTTPException(404, "marker not found")
        return Response(status_code=204)

    app.include_router(routes)
