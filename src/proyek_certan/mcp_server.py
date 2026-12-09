"""Read-only operational tools exposed over MCP stdio."""
import argparse
from dataclasses import asdict
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any

from typing_extensions import TypedDict

from jsonschema import Draft202012Validator
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from proyek_certan.constraint_solver.incident_assignment import Technician, solve_incident_assignment
from proyek_certan.models import Incident
from proyek_certan.search.ucs import uniform_cost_search

class StrictMCP(FastMCP):
    """Advertise and enforce the same strict schemas at the protocol boundary."""

    async def list_tools(self):
        tools = await super().list_tools()
        for tool in tools:
            tool.inputSchema["additionalProperties"] = False
            for field, spec in tool.inputSchema.get("properties", {}).items():
                if field == "incident_ids":
                    spec.update(minItems=1, maxItems=12, uniqueItems=True,
                                items={"type": "string", "pattern": "^INC[0-9]{3}$"})
                else:
                    prefix = "TECH" if field == "technician_id" else "INC"
                    spec.update(pattern=f"^{prefix}[0-9]{{3}}$")
        return tools

    async def call_tool(self, name, arguments):
        schema = next((tool.inputSchema for tool in await self.list_tools()
                       if tool.name == name), None)
        if schema is None or not Draft202012Validator(schema).is_valid(arguments):
            raise ValueError("Invalid tool name or arguments")
        return await super().call_tool(name, arguments)


mcp = StrictMCP("CERTAN")
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
DEFAULT_DB = ".local/operations.sqlite3"


def seed(path: Path) -> None:
    """Import the repository's synthetic fixtures, atomically."""
    fixtures = {
        "incident": ("data/sample_incidents.json", "incident_id"),
        "technician": ("data/sample_technicians.json", "technician_id"),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS records (kind TEXT, id TEXT, payload TEXT, PRIMARY KEY(kind,id))")
        for kind, (filename, key) in fixtures.items():
            records = json.loads(Path(filename).read_text(encoding="utf-8"))
            db.executemany("INSERT OR REPLACE INTO records VALUES (?, ?, ?)",
                           [(kind, row[key], json.dumps(row)) for row in records])


def read(kind: str, identifier: str | None = None) -> list[dict]:
    path = Path(os.environ.get("CERTAN_OPERATIONS_DB", DEFAULT_DB)).resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        if identifier is None:
            rows = db.execute("SELECT payload FROM records WHERE kind=? ORDER BY id LIMIT 101", (kind,))
        else:
            rows = db.execute("SELECT payload FROM records WHERE kind=? AND id=?", (kind, identifier))
        return [validated_record(kind, row[0]) for row in rows]


def validated_record(kind: str, payload: str) -> dict:
    row = json.loads(payload)
    if kind == "incident":
        return asdict(Incident(**row))
    if set(row) != {"technician_id", "skills", "available_slots"}:
        raise ValueError("Invalid technician fields")
    if type(row["skills"]) is not list or type(row["available_slots"]) is not list:
        raise ValueError("Invalid technician collections")
    return asdict(Technician(row["technician_id"], tuple(row["skills"]), tuple(row["available_slots"])))


class OperationResult(TypedDict):
    ok: bool
    data_origin: str
    data: Any
    error: str | None


def result(data=None, *, error=None) -> OperationResult:
    return {"ok": error is None, "data_origin": "synthetic_not_it_del", "data": data, "error": error}


def lookup(kind: str, identifier: str, pattern: str) -> OperationResult:
    if type(identifier) is not str or not re.fullmatch(pattern, identifier):
        return result(error="invalid_id")
    try:
        rows = read(kind, identifier)
    except sqlite3.Error:
        return result(error="database_unavailable")
    except (TypeError, ValueError, KeyError):
        return result(error="invalid_database_record")
    return result(rows[0]) if rows else result(error="not_found")


@mcp.tool(annotations=READ_ONLY)
def get_incident(incident_id: str) -> OperationResult:
    """Get one synthetic incident; ID format INC followed by three digits."""
    return lookup("incident", incident_id, r"INC[0-9]{3}")


@mcp.tool(annotations=READ_ONLY)
def get_technician(technician_id: str) -> OperationResult:
    """Get skills and available slots; ID format TECH followed by three digits."""
    return lookup("technician", technician_id, r"TECH[0-9]{3}")


@mcp.tool(annotations=READ_ONLY)
def list_incidents() -> OperationResult:
    """List synthetic incidents sorted by ID."""
    try:
        rows = read("incident")
    except sqlite3.Error:
        return result(error="database_unavailable")
    except (TypeError, ValueError, KeyError):
        return result(error="invalid_database_record")
    return result(rows) if len(rows) <= 100 else result(error="dataset_limit")


@mcp.tool(annotations=READ_ONLY)
def prioritize_incidents() -> OperationResult:
    """Rank all synthetic incidents by UCS weighted completion cost."""
    listed = list_incidents()
    if not listed["ok"]:
        return listed
    if not 1 <= len(listed["data"]) <= 12:
        return result(error="ucs_dataset_limit")
    try:
        ranking = uniform_cost_search([Incident(**row) for row in listed["data"]])
    except (ValueError, RuntimeError):
        return result(error="solver_failed")
    return result({"incident_ids": [item.incident_id for item in ranking.sequence],
                   "total_cost": ranking.total_cost})


@mcp.tool(annotations=READ_ONLY)
def recommend_assignments(incident_ids: list[str]) -> OperationResult:
    """Recommend CSP assignments for 1â€“12 distinct incident IDs in supplied order."""
    if (type(incident_ids) is not list or not 1 <= len(incident_ids) <= 12
            or any(type(item) is not str or not re.fullmatch(r"INC[0-9]{3}", item) for item in incident_ids)
            or len(set(incident_ids)) != len(incident_ids)):
        return result(error="invalid_incident_ids")
    incidents = []
    for identifier in incident_ids:
        found = get_incident(identifier)
        if not found["ok"]:
            return found
        incidents.append(Incident(**found["data"]))
    try:
        rows = read("technician")
    except sqlite3.Error:
        return result(error="database_unavailable")
    except (TypeError, ValueError, KeyError):
        return result(error="invalid_database_record")
    if not 1 <= len(rows) <= 100:
        return result(error="technician_dataset_limit")
    try:
        solved = solve_incident_assignment(incidents, [Technician(**row) for row in rows])
    except (ValueError, RuntimeError):
        return result(error="solver_failed")
    return result({"status": solved.status, "assignments": [
        {"incident_id": key, "technician_id": value[0], "slot": value[1]}
        for key, value in (solved.assignment or {}).items()
    ]})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", action="store_true")
    args = parser.parse_args()
    if args.seed:
        seed(Path(os.environ.get("CERTAN_OPERATIONS_DB", DEFAULT_DB)))
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()


