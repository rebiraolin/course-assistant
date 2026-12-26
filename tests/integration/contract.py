"""Reads the files in contracts/ and checks real traffic against them."""

import re
from pathlib import Path

import httpx
import yaml
from jsonschema import Draft202012Validator, FormatChecker

CONTRACTS = Path("/contracts")


def load(name: str) -> dict:
    return yaml.safe_load((CONTRACTS / name).read_text(encoding="utf-8"))


def check(value: object, schema: dict, document: dict) -> None:
    """Fail unless value fits schema. References point into document."""
    whole = {**schema, "components": document["components"]}
    Draft202012Validator(whole, format_checker=FormatChecker()).validate(value)


def resolve(node: dict, document: dict) -> dict:
    while "$ref" in node:
        target = document
        for part in node["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        node = target
    return node


class Service:
    """Calls one service, and fails if a reply is not what its contract says."""

    def __init__(self, name: str) -> None:
        self.contract = load(f"openapi/{name}.yaml")
        port = self.contract["servers"][0]["url"].rsplit(":", 1)[1]
        self.url = f"http://{name}:{port}"

    def call(self, method: str, path: str, token: str | None = None, **options) -> httpx.Response:
        headers = options.pop("headers", {})
        if token:
            headers["Authorization"] = f"Bearer {token}"
        address = path.format(**options.pop("ids", {}))
        reply = httpx.request(method, self.url + address, headers=headers, timeout=60, **options)

        declared = self.contract["paths"][path][method.lower()]["responses"]
        status = str(reply.status_code)
        assert status in declared, f"{method} {path} gave undeclared {status}: {reply.text[:200]}"
        content = resolve(declared[status], self.contract).get("content", {})
        media_type = reply.headers.get("content-type", "").split(";")[0]
        if not content:
            assert reply.content == b"", f"{method} {path} should have no body"
            return reply
        assert media_type in content, f"{method} {path} gave {media_type}"
        if media_type == "application/json":
            check(reply.json(), content[media_type]["schema"], self.contract)
        return reply


# --- Comparing a contract with the OpenAPI document that FastAPI generates ---

LIMITS = ("enum", "minLength", "maxLength", "minimum", "maximum", "minItems", "maxItems")


def describe_schema(schema: dict, document: dict, limits: tuple = LIMITS) -> dict:
    """Keep only what matters to a caller, in one form for both documents."""
    schema = resolve(schema, document)
    options = [describe_schema(item, document, limits) for item in schema.get("anyOf", [])]
    if options:  # FastAPI writes "text or null" this way
        merged = {key: value for option in options for key, value in option.items()}
        merged["types"] = sorted({kind for option in options for kind in option["types"]})
        return merged
    kinds = schema.get("type", [])
    result: dict = {"types": [kinds] if isinstance(kinds, str) else sorted(kinds)}
    result |= {name: schema[name] for name in limits if name in schema}
    if "const" in schema:
        result["enum"] = [schema["const"]]
    if "properties" in schema:
        result["required"] = sorted(schema.get("required", []))
        result["properties"] = {
            name: describe_schema(part, document, limits)
            for name, part in schema["properties"].items()
        }
    if "items" in schema:
        result["items"] = describe_schema(schema["items"], document, limits)
    return result


def describe_api(document: dict) -> dict:
    """Every operation with its parameters, request body and successful reply."""
    result = {}
    for path, item in document["paths"].items():
        for method in {"get", "post", "put", "delete"} & item.keys():
            operation = item[method]
            parameters = {}
            for raw in item.get("parameters", []) + operation.get("parameters", []):
                parameter = resolve(raw, document)
                schema = describe_schema(parameter["schema"], document)
                schema["types"] = [kind for kind in schema["types"] if kind != "null"]
                parameters[parameter["name"]] = (parameter.get("required", False), schema)
            [(status, reply)] = [
                (code, resolve(reply, document))
                for code, reply in operation["responses"].items()
                if code.startswith("2")
            ]
            body = operation.get("requestBody", {}).get("content", {})
            result[f"{method.upper()} {path}"] = {
                "parameters": parameters,
                "body": _describe_content(body, document),
                "status": status,
                # Service.call checks the limits of a reply on its real values
                "reply": _describe_content(reply.get("content", {}), document, ("enum",)),
            }
    return result


def _describe_content(content: dict, document: dict, limits: tuple = LIMITS) -> dict:
    return {
        media_type: describe_schema(part["schema"], document, limits)
        for media_type, part in content.items()
        if "schema" in part
    }


# --- MCP tools ---


def tools_in_contract() -> dict[str, list[str]]:
    """Tool names and their inputs, read from the tables in mcp-tools.md."""
    text = (CONTRACTS / "mcp-tools.md").read_text(encoding="utf-8")
    sections = re.split(r"^### `(\w+)`$", text, flags=re.MULTILINE)[1:]
    return {
        name: sorted(re.findall(r"^\| `(\w+)` \|", section, flags=re.MULTILINE))
        for name, section in zip(sections[::2], sections[1::2])
    }
