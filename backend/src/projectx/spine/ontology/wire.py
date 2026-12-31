"""The map of the business, written the way the SDK's generator and client read it."""

from __future__ import annotations

import uuid
from typing import Any

from projectx.spine.ontology import asks, functions
from projectx.spine.ontology.schema import Property, Sight, Type


def ontology_rid(business_id: uuid.UUID) -> str:
    return f"ri.projectx.main.ontology.{business_id}"


def ontology(business_id: uuid.UUID, name: str) -> dict[str, Any]:
    return {
        "apiName": "business",
        "displayName": name,
        "description": f"{name} as objects, links, actions and functions.",
        "rid": ontology_rid(business_id),
        "defaultBranchOntologyVersion": "1",
    }


# ---------------------------------------------------------------- objects and links


def _data_type(p: Property) -> dict[str, Any]:
    if p.kind == "array":
        return {"type": "array", "subType": {"type": "string"}}
    return {"type": "string" if p.kind == "json" else p.kind}


def object_type(t: Type) -> dict[str, Any]:
    return {
        "apiName": t.name,
        "displayName": t.title,
        "pluralDisplayName": t.many,
        "description": t.about,
        "status": "ACTIVE",
        "visibility": "NORMAL",
        "icon": {"type": "blueprint", "name": "cube", "color": "#4C6FFF"},
        "primaryKey": t.primary,
        "titleProperty": t.title_property,
        "rid": f"ri.projectx.main.object-type.{t.name}",
        "aliases": [],
        "datasources": [],
        "properties": {
            p.name: {
                "displayName": p.title,
                "description": p.about,
                "dataType": _data_type(p),
                "rid": f"ri.projectx.main.property.{t.name}.{p.name}",
                "status": {"type": "active"},
                "visibility": "NORMAL",
                "typeClasses": [],
            }
            for p in t.properties.values()
        },
    }


def links(t: Type) -> list[dict[str, Any]]:
    held = {p.column: p.name for p in t.properties.values()}
    out = []
    for x in t.links.values():
        side = {
            "apiName": x.name,
            "displayName": x.title,
            "status": "ACTIVE",
            "objectTypeApiName": x.to,
            "cardinality": "MANY" if x.many else "ONE",
            "linkTypeRid": f"ri.projectx.main.link-type.{t.name}.{x.name}",
        }
        if not x.many and x.here != t.key:
            side["foreignKeyPropertyApiName"] = held[x.here]
        out.append(side)
    return out


def object_full(t: Type) -> dict[str, Any]:
    return {
        "objectType": object_type(t),
        "linkTypes": links(t),
        "implementsInterfaces": [],
        "implementsInterfaces2": {},
        "sharedPropertyTypeMapping": {},
    }


# ---------------------------------------------------------------- actions

_ANSWER = {
    "type": "struct",
    "fields": [
        {"name": "status", "fieldType": {"type": "string"}},
        {"name": "message", "fieldType": {"type": "string"}},
        {"name": "decisionId", "fieldType": {"type": "union", "unionTypes": [{"type": "string"}, {"type": "null"}]}},
        {"name": "objectId", "fieldType": {"type": "union", "unionTypes": [{"type": "string"}, {"type": "null"}]}},
    ],
}


def _input_type(i: asks.Input) -> dict[str, Any]:
    if i.kind == "object":
        return {"type": "object", "objectApiName": i.of, "objectTypeApiName": i.of}
    if i.kind == "objects":
        return {"type": "array", "subType": {"type": "object", "objectApiName": i.of, "objectTypeApiName": i.of}}
    if i.kind == "people":
        fields = [{"name": n, "fieldType": {"type": "string"}, "required": True} for n in ("name", "email")]
        return {"type": "array", "subType": {"type": "struct", "fields": fields}}
    return {"type": i.kind}


def action_type(a: asks.Ask, sight: Sight) -> dict[str, Any]:
    about = a.about
    if "at once" not in about:
        about += " Answers `waiting` when a person has to say yes first, and then nothing has been done yet."
    return {
        "apiName": a.name,
        "displayName": a.title,
        "description": about,
        "status": "ACTIVE",
        "parameters": {
            i.name: {
                "displayName": i.title,
                "description": i.about or None,
                "dataType": _input_type(i),
                "required": i.required,
                "typeClasses": [],
            }
            for i in a.inputs
            if not i.of or i.of in sight.types
        },
        "rid": f"ri.projectx.main.action-type.{a.name}",
        "operations": [{"type": a.does[0], "objectTypeApiName": a.does[1]}],
        "returnType": _ANSWER,
    }


# ---------------------------------------------------------------- functions


def _maybe(kind: dict[str, Any], needed: bool) -> dict[str, Any]:
    return kind if needed else {"type": "union", "unionTypes": [kind, {"type": "null"}]}


def _schema_type(schema: dict[str, Any]) -> dict[str, Any]:
    kind = schema.get("type")
    if kind == "array":
        return {"type": "array", "subType": _schema_type(schema.get("items") or {"type": "string"})}
    if kind == "string" and schema.get("format") == "date":
        return {"type": "date"}
    return {"type": {"integer": "integer", "number": "double", "boolean": "boolean"}.get(str(kind), "string")}


def _schema_about(schema: dict[str, Any]) -> str:
    said = [str(schema.get("description") or schema.get("title") or "").rstrip(".")]
    if schema.get("enum"):
        said.append("One of: " + ", ".join(str(v) for v in schema["enum"]))
    if schema.get("default") not in (None, ""):
        said.append(f"Left out, it is {schema['default']}")
    return ". ".join(s for s in said if s) + "."


_FILE = {
    "type": "struct",
    "fields": [
        {"name": "id", "fieldType": {"type": "string"}},
        {"name": "name", "fieldType": {"type": "string"}},
        {"name": "kind", "fieldType": {"type": "string"}},
        {"name": "size", "fieldType": {"type": "integer"}},
    ],
}
_RESULT = {
    "type": "struct",
    "fields": [
        {"name": "note", "fieldType": {"type": "string"}},
        {"name": "text", "fieldType": _maybe({"type": "string"}, False)},
        {"name": "textCut", "fieldType": _maybe({"type": "boolean"}, False)},
        {"name": "facts", "fieldType": _maybe({"type": "string"}, False)},
        {"name": "files", "fieldType": _maybe({"type": "array", "subType": _FILE}, False)},
    ],
}


def query_type(name: str) -> dict[str, Any]:
    tool = functions.find(name)
    return {
        "apiName": name,
        "displayName": tool.title,
        "description": f"{tool.blurb} Facts come as JSON text.",
        "parameters": {
            k: {
                "description": _schema_about(schema),
                "dataType": _maybe(_schema_type(schema), needed),
                "required": needed,
            }
            for k, (_, schema, needed) in functions.inputs(tool).items()
        },
        "output": _RESULT,
        "rid": f"ri.projectx.main.function.{name}",
        "version": functions.version(tool),
        "typeReferences": {},
    }


def _versioned(name: str) -> str:
    return f"{name}:{functions.version(functions.find(name))}"


# ---------------------------------------------------------------- all of it


def everything(sight: Sight, business_name: str, only: dict[str, Any] | None = None) -> dict[str, Any]:
    """The whole map this person sees, or only the parts named in `only` (the SDK asks for a few types at a time)."""
    offered = asks.offered(sight)
    objects_, actions_, functions_ = list(sight.types), list(offered), list(functions.every())
    if only is not None:
        objects_ = [n for n in objects_ if n in (only.get("objectTypes") or [])]
        actions_ = [n for n in actions_ if n in (only.get("actionTypes") or [])]
        asked = {str(q) for q in only.get("queryTypes") or []}
        functions_ = [n for n in functions_ if n in asked or _versioned(n) in asked]
    actions = {n: action_type(offered[n], sight) for n in actions_}
    return {
        "ontology": ontology(sight.business_id, business_name),
        "objectTypes": {n: object_full(sight.types[n]) for n in objects_},
        "actionTypes": actions,
        "actionTypesFullMetadata": {n: {"actionType": a, "fullLogicRules": []} for n, a in actions.items()},
        "queryTypes": {_versioned(n): query_type(n) for n in functions_},
        "interfaceTypes": {},
        "sharedPropertyTypes": {},
        "valueTypes": {},
    }
