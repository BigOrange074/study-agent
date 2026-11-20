from langchain_core.tools import tool
from pydantic import ValidationError

from app.schemas.resource import ResourceCreate, ResourceUpdate
from app.services import resources as service


def _call(function, *args, **kwargs) -> dict:
    try:
        return {"ok": True, "data": function(*args, **kwargs)}
    except service.ResourceConflictError as error:
        return {"ok": False, "error": {"code": "conflict", "message": str(error)}}
    except (ValidationError, ValueError) as error:
        return {"ok": False, "error": {"code": "invalid_input", "message": str(error)}}


@tool
def create_resource(data: ResourceCreate) -> dict:
    """Store one resource. Required: source, resource_type, url. Metadata is a JSON object; timestamps need timezone. Duplicate URL or platform ID returns conflict."""
    return _call(service.create_resource, data)


@tool
def get_resource(resource_id: int) -> dict:
    """Read a resource by local integer ID. A missing resource returns data=null."""
    return _call(service.get_resource, resource_id)


@tool
def list_resources(source: str | None = None, resource_type: str | None = None, limit: int = 20, offset: int = 0) -> dict:
    """List resources newest ID first. Optional exact source/type filters; limit 1-100, offset >=0."""
    return _call(service.list_resources, source=source, resource_type=resource_type, limit=limit, offset=offset)


@tool
def update_resource(resource_id: int, changes: ResourceUpdate) -> dict:
    """Patch explicitly supplied fields. Metadata replaces the entire object. Changed content clears the old summary unless a new summary is supplied. Missing ID returns null."""
    return _call(service.update_resource, resource_id, changes)


@tool
def delete_resource(resource_id: int) -> dict:
    """Permanently delete one resource by ID. Returns true if removed, false if already missing. Use only when deletion is requested."""
    return _call(service.delete_resource, resource_id)


RESOURCE_TOOLS = [create_resource, get_resource, list_resources, update_resource, delete_resource]
for resource_tool in RESOURCE_TOOLS:
    resource_tool.handle_validation_error = "Invalid tool arguments; check the tool schema and required field types."
