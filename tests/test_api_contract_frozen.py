"""
Frozen API contract (Stage 0).

docs/openapi.json is regenerated from the code, so test_docs_consistency alone cannot notice a breaking change:
regenerate the spec and it passes. This test compares the *current* spec with a snapshot taken at v0.5.5
(tests/contract/openapi.baseline-0.5.5.json) and only allows additive changes:

  * no path, method or documented response code may disappear
  * no parameter may disappear, change type, or become newly required
  * request bodies may not gain required fields or lose/retype fields
  * response bodies may not lose/retype fields (adding fields is fine)

An intentional breaking change must be approved and then re-baselined by adding a new snapshot file.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
BASELINE = ROOT / "tests" / "contract" / "openapi.baseline-0.5.5.json"
HTTP = {"get", "post", "put", "patch", "delete", "head", "options"}


def _resolve(spec, node):
    while isinstance(node, dict) and "$ref" in node:
        node = spec["components"]["schemas"][node["$ref"].rsplit("/", 1)[-1]]
    return node or {}


def _refs(node, acc):
    """Collect every schema name reachable from `node` through $ref / items / properties / anyOf / allOf / oneOf."""
    if isinstance(node, dict):
        if "$ref" in node:
            acc.add(node["$ref"].rsplit("/", 1)[-1])
        for v in node.values():
            _refs(v, acc)
    elif isinstance(node, list):
        for v in node:
            _refs(v, acc)
    return acc


def _closure(spec, names):
    seen, todo = set(), list(names)
    while todo:
        n = todo.pop()
        if n in seen or n not in spec.get("components", {}).get("schemas", {}):
            continue
        seen.add(n)
        todo.extend(_refs(spec["components"]["schemas"][n], set()))
    return seen


def _request_schema_names(spec):
    roots = set()
    for ops in spec["paths"].values():
        for method, op in ops.items():
            if method in HTTP:
                roots |= _refs(op.get("requestBody", {}), set())
    return _closure(spec, roots)


def _type(spec, prop):
    prop = _resolve(spec, prop)
    t = prop.get("type")
    if t is None and "anyOf" in prop:
        t = sorted(str(_resolve(spec, a).get("type")) for a in prop["anyOf"])
    return t


def breaking_changes(old, new):
    problems = []
    for path, ops in old["paths"].items():
        if path not in new["paths"]:
            problems.append(f"removed path {path}")
            continue
        for method, op in ops.items():
            if method not in HTTP:
                continue
            nop = new["paths"][path].get(method)
            if nop is None:
                problems.append(f"removed {method.upper()} {path}")
                continue
            for code in op.get("responses", {}):
                if code not in nop.get("responses", {}):
                    problems.append(f"{method.upper()} {path}: response {code} removed")
            old_params = {(p["name"], p["in"]): p for p in op.get("parameters", [])}
            new_params = {(p["name"], p["in"]): p for p in nop.get("parameters", [])}
            for key, p in old_params.items():
                if key not in new_params:
                    problems.append(f"{method.upper()} {path}: parameter {key} removed")
                    continue
                q = new_params[key]
                if _type(old, p.get("schema", {})) != _type(new, q.get("schema", {})):
                    problems.append(f"{method.upper()} {path}: parameter {key} changed type")
                if q.get("required") and not p.get("required"):
                    problems.append(f"{method.upper()} {path}: parameter {key} became required")
            for key, q in new_params.items():
                if key not in old_params and q.get("required"):
                    problems.append(f"{method.upper()} {path}: new required parameter {key}")
            if ("requestBody" in nop) and ("requestBody" not in op):
                if nop["requestBody"].get("required"):
                    problems.append(f"{method.upper()} {path}: request body became required")
    request_names = _request_schema_names(old)
    for name, schema in old.get("components", {}).get("schemas", {}).items():
        nschema = new.get("components", {}).get("schemas", {}).get(name)
        if nschema is None:
            problems.append(f"schema {name} removed")
            continue
        for prop, pdef in schema.get("properties", {}).items():
            if prop not in nschema.get("properties", {}):
                problems.append(f"schema {name}: property {prop} removed")
            elif _type(old, pdef) != _type(new, nschema["properties"][prop]):
                problems.append(f"schema {name}: property {prop} changed type")
        if name in request_names:
            added = set(nschema.get("required", [])) - set(schema.get("required", []))
            if added:
                problems.append(f"request schema {name}: new required fields {sorted(added)}")
    return problems


def _current_spec():
    import os
    os.environ.setdefault("OPENSMS_ALLOW_SIMULATION", "1")
    import services.postApi as P
    return json.loads(json.dumps(P.app.openapi()))


def test_current_api_has_no_breaking_change_against_the_v0_5_5_snapshot():
    old = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert breaking_changes(old, _current_spec()) == []


# --- the checker itself must be able to fail, otherwise the test above proves nothing ---
@pytest.fixture()
def spec():
    return json.loads(BASELINE.read_text(encoding="utf-8"))


def test_checker_passes_on_identical_specs(spec):
    assert breaking_changes(spec, json.loads(json.dumps(spec))) == []


def test_checker_flags_removed_path(spec):
    new = json.loads(json.dumps(spec))
    new["paths"].pop("/sms/")
    assert any("removed path /sms/" in p for p in breaking_changes(spec, new))


def test_checker_flags_removed_response_code(spec):
    new = json.loads(json.dumps(spec))
    code = next(iter(new["paths"]["/sms/"]["post"]["responses"]))
    del new["paths"]["/sms/"]["post"]["responses"][code]
    assert any("response" in p for p in breaking_changes(spec, new))


def test_checker_flags_new_required_request_field(spec):
    new = json.loads(json.dumps(spec))
    new["components"]["schemas"]["SmsData"].setdefault("required", []).append("brand_new_field")
    assert any("new required fields" in p for p in breaking_changes(spec, new))


def test_checker_flags_removed_and_retyped_properties(spec):
    new = json.loads(json.dumps(spec))
    props = new["components"]["schemas"]["SmsData"]["properties"]
    first = next(iter(props))
    props[first] = {"type": "boolean"}
    assert any("changed type" in p for p in breaking_changes(spec, new))
    del props[first]
    assert any("removed" in p for p in breaking_changes(spec, new))


def test_checker_allows_additive_changes(spec):
    new = json.loads(json.dumps(spec))
    new["components"]["schemas"]["SmsData"]["properties"]["extra_optional"] = {"type": "string"}
    new["paths"]["/brand-new/"] = {"get": {"responses": {"200": {"description": "ok"}}}}
    assert breaking_changes(spec, new) == []
