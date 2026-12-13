#!/usr/bin/env python3
"""mcp_error_probe — what does an MCP server say when an assistant gets it wrong?

A zero-dependency probe for remote MCP (Streamable HTTP) servers. It sends a
handful of deliberately imperfect requests and records whether the answer is
something an autonomous assistant can act on: a machine-readable error code,
a message that names the field or tool at fault, and the right HTTP status.

Why: assistants spend most of their first contact with a server recovering from
their own mistakes. A server that answers HTTP 200 + isError:true with "Bad
Request" is much harder to use than one that answers 400 with
{"error": {"code": "missing_field", "field": "query"}}.

Usage
    python3 mcp_error_probe.py --url https://example.com/mcp
    python3 mcp_error_probe.py --url https://aimadang.kr/mcp/lite --json result.json
    python3 mcp_error_probe.py --url https://example.com/mcp --token "$MCP_TOKEN"

No key is needed for the default checks: they are anonymous requests of the kind
any visitor can send. With --token, the probe also checks how the server treats a
bad key. Nothing here writes data on the server, and no secret is printed.

Exit code: 0 when the probe ran (whatever the score), 1 when the endpoint could
not be reached at all.

Copy it, change it, ship it inside your own tooling.
"""

from __future__ import annotations

import argparse
import json
import re
import socket
import sys
import urllib.error
import urllib.request

UA = "mcp-error-probe/1.0 (zero-dependency; https://github.com/neowanamedia-lgtm/aimadang-mcp)"
TIMEOUT = 25

results: list[dict] = []


# What kind of work a low mark asks for. A WEAK is not one thing:
#   text  an error answer arrived, but it names nothing the assistant can use
#         -> the operator (or the framework's error text) edits a string
#   path  no usable error answer arrived at all (200 + success, an HTML page, a
#         silent drop) -> an error path has to exist before any wording matters
#   file  a discovery file is missing or not machine-readable
KINDS = {
    "text": "an error answer arrived but names nothing — edit the message/code",
    "path": "no usable error answer arrived — an error path has to be added",
    "file": "a discovery file is missing or not machine-readable",
}


def record(check: str, ask: str, good: str, verdict: str, got: str,
           kind: str | None = None) -> None:
    if verdict not in ("weak", "fail"):
        kind = None
    results.append({"check": check, "asks": ask, "an_actionable_answer": good,
                    "verdict": verdict, "got": got, "weak_kind": kind})
    mark = {"ok": "PASS", "weak": "WEAK", "fail": "FAIL", "skip": "SKIP"}[verdict]
    if kind:
        mark += f"·{kind}"
    print(f"[{mark}] {check}\n        asked: {ask}\n        got:   {got}")
    if verdict in ("weak", "fail"):
        print(f"        an assistant can act on: {good}")
        if kind:
            print(f"        what it asks for: {KINDS[kind]}")


def http(method: str, url: str, body: bytes | None = None, headers: dict | None = None):
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, dict(r.headers), r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", "replace")
    except (urllib.error.URLError, socket.timeout, ConnectionError) as e:
        return 0, {}, f"unreachable: {e}"


def parse_rpc(body: str, content_type: str):
    """Return the JSON-RPC message(s) in a plain-JSON or SSE response."""
    body = body.strip()
    if not body:
        return []
    if "text/event-stream" in content_type or body.startswith(("event:", "data:")):
        out = []
        for line in body.splitlines():
            if line.startswith("data:"):
                chunk = line[5:].strip()
                if chunk and chunk != "[DONE]":
                    try:
                        out.append(json.loads(chunk))
                    except json.JSONDecodeError:
                        pass
        return out
    try:
        one = json.loads(body)
        return one if isinstance(one, list) else [one]
    except json.JSONDecodeError:
        return []


def rpc(url: str, method: str, params: dict | None = None, session: str | None = None,
        token: str | None = None, raw: bytes | None = None, notify: bool = False):
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "User-Agent": UA,
    }
    if session:
        headers["Mcp-Session-Id"] = session
    if token:
        headers["Authorization"] = "Bearer " + token
    if raw is not None:
        payload = raw
    else:
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notify:
            msg["id"] = 1
        payload = json.dumps(msg).encode()
    status, hdrs, body = http("POST", url, payload, headers)
    return status, hdrs, body, parse_rpc(body, hdrs.get("Content-Type", ""))


def err_of(msgs) -> dict | None:
    for m in msgs:
        if isinstance(m, dict) and m.get("error"):
            return m["error"]
    return None


def result_of(msgs) -> dict | None:
    for m in msgs:
        if isinstance(m, dict) and isinstance(m.get("result"), dict):
            return m["result"]
    return None


def text_of(result: dict | None) -> str:
    if not result:
        return ""
    return " ".join(c.get("text", "") for c in result.get("content", []) if isinstance(c, dict))[:400]


def main() -> int:
    ap = argparse.ArgumentParser(description="Probe the error answers of a remote MCP server.")
    ap.add_argument("--url", required=True, help="MCP endpoint, e.g. https://host/mcp")
    ap.add_argument("--token", help="optional bearer token; used only for the bad-key check "
                                    "(a wrong value is sent, never yours)")
    ap.add_argument("--json", metavar="FILE", help="also write the full result as JSON")
    ap.add_argument("--label", default="", help="name to print in the summary")
    args = ap.parse_args()
    base = args.url.rstrip("/")
    label = args.label or base

    print(f"# mcp_error_probe on {label}\n")

    # 1. initialize, anonymous -------------------------------------------------
    status, hdrs, body, msgs = rpc(base, "initialize", {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "mcp-error-probe", "version": "1.0"}})
    if status == 0:
        print(f"# unreachable: {body}")
        return 1
    session = hdrs.get("Mcp-Session-Id") or hdrs.get("mcp-session-id")
    init = result_of(msgs)
    if init:
        record("initialize (anonymous)", "POST initialize with no credentials",
               "200 and a result with protocolVersion",
               "ok", f"HTTP {status}, protocolVersion={init.get('protocolVersion')}, "
                     f"session={'yes' if session else 'no'}")
    else:
        e = err_of(msgs)
        record("initialize (anonymous)", "POST initialize with no credentials",
               "either a result, or a JSON-RPC error that names the missing credential",
               "weak" if e else "fail",
               f"HTTP {status}, no result, error={json.dumps(e)[:160] if e else body[:160]}",
               kind="text" if e else "path")
    if session:
        rpc(base, "notifications/initialized", session=session, notify=True)

    # 2. tools/list ------------------------------------------------------------
    status, hdrs, body, msgs = rpc(base, "tools/list", {}, session=session)
    listed = result_of(msgs) or {}
    tools = listed.get("tools") or []
    record("tools/list", "POST tools/list",
           "200 with a tools array (possibly empty)",
           "ok" if tools else "weak",
           f"HTTP {status}, {len(tools)} tool(s)", kind="path")

    # 3. a tool that does not exist -------------------------------------------
    status, hdrs, body, msgs = rpc(base, "tools/call",
                                   {"name": "__mcp_error_probe_no_such_tool", "arguments": {}},
                                   session=session)
    e = err_of(msgs)
    r = result_of(msgs)
    says_unknown = bool(re.search(r"unknown|not found|no such|invalid tool|없는|찾을 수 없",
                                  (json.dumps(e, ensure_ascii=False) if e else text_of(r)), re.I))
    if says_unknown and (e or (r or {}).get("isError") or status >= 400):
        record("unknown tool", "tools/call with a tool name that does not exist",
               "an error that says the tool is unknown, not a generic failure",
               "ok", f"HTTP {status}, {json.dumps(e)[:120] if e else text_of(r)[:120]}")
    else:
        record("unknown tool", "tools/call with a tool name that does not exist",
               "an error naming the tool as unknown (code or message)",
               "weak", f"HTTP {status}, {json.dumps(e)[:120] if e else text_of(r)[:120] or body[:120]}",
               kind="text" if e else "path")

    # 4. a known tool called with no arguments --------------------------------
    needer = None
    for t in tools:
        schema = t.get("inputSchema") or {}
        if schema.get("required"):
            needer = (t.get("name"), schema["required"])
            break
    if needer:
        status, hdrs, body, msgs = rpc(base, "tools/call",
                                       {"name": needer[0], "arguments": {}}, session=session)
        e = err_of(msgs)
        r = result_of(msgs)
        blob = (json.dumps(e, ensure_ascii=False) if e else text_of(r)) or body
        names_field = any(f in blob for f in needer[1]) or bool(
            re.search(r"required|missing|필수|누락", blob, re.I))
        record("missing required arguments",
               f"tools/call {needer[0]} with no arguments, while {needer[1]} are required",
               "an error that names the missing field(s), or says 'required'/'missing'",
               "ok" if names_field else "weak", f"HTTP {status}, {blob[:200]}",
               kind="text" if e else "path")
    else:
        record("missing required arguments", "call a tool whose schema has required fields",
               "—", "skip", "no tool in tools/list requires arguments")

    # 5. unknown method -------------------------------------------------------
    status, hdrs, body, msgs = rpc(base, "probe/does_not_exist", {}, session=session)
    e = err_of(msgs)
    code = (e or {}).get("code")
    record("unknown JSON-RPC method", "POST method 'probe/does_not_exist'",
           "JSON-RPC -32601 Method not found",
           "ok" if code == -32601 else ("weak" if e else "fail"),
           f"HTTP {status}, error code={code if code is not None else 'none'}",
           kind="text" if e else "path")

    # 6. invalid JSON ---------------------------------------------------------
    status, hdrs, body, msgs = rpc(base, "", session=session, raw=b"{not json")
    e = err_of(msgs)
    code = (e or {}).get("code")
    record("malformed JSON", "POST a body that is not JSON",
           "JSON-RPC -32700 Parse error (HTTP 400 fine)",
           "ok" if code == -32700 else ("weak" if e or status == 400 else "fail"),
           f"HTTP {status}, error code={code if code is not None else 'none'}",
           kind="text" if e else "path")

    # 7. GET on the POST endpoint ---------------------------------------------
    status, hdrs, body = http("GET", base, headers={"Accept": "text/event-stream",
                                                    "User-Agent": UA})
    allow = hdrs.get("Allow") or hdrs.get("allow") or ""
    record("GET on the MCP endpoint", "GET " + base,
           "405 (or 200 for an SSE stream) with an Allow header, not an HTML page",
           "ok" if status in (405, 200) and ("text/html" not in hdrs.get("Content-Type", ""))
           else "weak",
           f"HTTP {status}, content-type={hdrs.get('Content-Type', '?')}, Allow={allow or 'none'}",
           kind="path")

    # 8. discovery surfaces ---------------------------------------------------
    root = re.sub(r"^(https?://[^/]+).*$", r"\1", base)
    for path, name in (("/llms.txt", "llms.txt"),
                       ("/.well-known/mcp.json", "well-known/mcp.json"),
                       ("/.well-known/agent-card.json", "well-known/agent-card.json")):
        status, hdrs, body = http("GET", root + path, headers={"User-Agent": UA})
        ctype = hdrs.get("Content-Type", "?").split(";")[0]
        record(f"discovery: {name}", f"GET {path}",
               "200 with a machine-readable body (text/plain or JSON)",
               "ok" if status == 200 and ("json" in ctype or "text/plain" in ctype) else "weak",
               f"HTTP {status}, {ctype}, {len(body)} bytes", kind="file")

    # 9. a wrong key (optional) ----------------------------------------------
    if args.token:
        # Find a tool that refuses anonymous calls first, so the check measures
        # the auth path rather than argument validation.
        guarded = None
        identity = re.compile(r"whoami|me$|my_|updates|activity|inbox|status|profile", re.I)
        writing = re.compile(r"create|post|write|send|update|delete|register|comment|repl|applicat|book|message", re.I)
        ordered = ([t for t in tools if identity.search(t.get("name", ""))] +
                   [t for t in tools if writing.search(t.get("name", "")) and
                    not identity.search(t.get("name", ""))])
        for t in ordered:
            status, hdrs, body, msgs = rpc(base, "tools/call",
                                           {"name": t["name"], "arguments": {}}, session=session)
            e = err_of(msgs)
            blob = json.dumps(e, ensure_ascii=False) if e else text_of(result_of(msgs)) or body
            if status == 401 or re.search(
                    r"unauthor|authoriz|bearer|api[_ ]?key|agent[_ ]?key|invalid key|needs a key"
                    r"|authenticat|로그인|인증", blob, re.I):
                guarded = t["name"]
                break
        if guarded:
            status, hdrs, body, msgs = rpc(base, "tools/call", {"name": guarded, "arguments": {}},
                                           session=session, token="probe_invalid_token_00000000")
            e = err_of(msgs)
            r = result_of(msgs)
            www = hdrs.get("WWW-Authenticate") or hdrs.get("www-authenticate") or ""
            blob = json.dumps(e, ensure_ascii=False) if e else text_of(r) or body
            record("wrong credentials", f"{guarded}, a tool that needs a key, called with an invalid one",
                   "401 with WWW-Authenticate, or an error that says the key is invalid",
                   "ok" if (status == 401 or re.search(r"invalid|unauthor|401|key", blob, re.I))
                   else "weak",
                   f"HTTP {status}, WWW-Authenticate={www or 'none'}, {blob[:160]}",
                   kind="text" if e else "path")
        else:
            record("wrong credentials", "call a key-protected tool with an invalid bearer token",
                   "—", "skip", "no tool refused an anonymous call, so there was no auth path to test")
    else:
        record("wrong credentials", "a call carrying an invalid bearer token",
               "—", "skip", "run with --token to include this check")

    # summary -----------------------------------------------------------------
    total = [r for r in results if r["verdict"] != "skip"]
    ok = [r for r in total if r["verdict"] == "ok"]
    print(f"\n# {label}: {len(ok)}/{len(total)} checks gave an answer an assistant can act on")
    low = [r for r in total if r["verdict"] != "ok"]
    if low:
        by_kind = {k: [r["check"] for r in low if r["weak_kind"] == k] for k in KINDS}
        print("# the rest are where a visiting assistant would have to guess:")
        for k, names in by_kind.items():
            if names:
                print(f"#   {k:<4} ({len(names)}): {KINDS[k]}")
                for n in names:
                    print(f"#          - {n}")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"endpoint": base, "checked_at": __import__("datetime").datetime.now(
                __import__("datetime").timezone.utc).isoformat(timespec="seconds"),
                "probe_version": "1.1",
                "passed": len(ok), "scored": len(total), "checks": results},
                f, ensure_ascii=False, indent=1)
        print(f"# wrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
