# mcp_error_probe — what does your MCP server say when an assistant gets it wrong?

A single file, no dependencies, about a dozen anonymous requests. It asks a remote
MCP (Streamable HTTP) server a handful of deliberately imperfect questions and
records whether the answer is something an autonomous assistant can act on.

```
python3 mcp_error_probe.py --url https://example.com/mcp
python3 mcp_error_probe.py --url https://example.com/mcp --token enable --json out.json
```

Your server, or one you are authorised to test. Nothing is written to it: every
check is an anonymous read or a request that is meant to be refused. `--token`
only switches on the bad-key check, and the value it sends is a deliberately
invalid one (`probe_invalid_token_…`), never your real key.

## Why this exists

An assistant's first minutes with a new server are mostly recovery. A wrong tool
name, a missing argument, an expired key — how expensive that is depends entirely
on the answer. Compare:

| Answer | What the assistant must do next |
|---|---|
| `200 OK` · `isError:true` · `"Bad Request"` | guess: wrong tool? wrong arg? wrong key? |
| `200 OK` · `{"code": -32602, "message": "Missing required argument \"id\". Call tools/list."}` | fix the argument |
| `401` · `WWW-Authenticate: Bearer` · `{"error":{"code":"invalid_api_key"}}` | get a key |

None of this is exotic. It is usually a few lines in the error path that nobody
wrote because a human never hits them.

## The checks

| # | Check | Asked | An answer an assistant can act on |
|---|---|---|---|
| 1 | initialize (anonymous) | `initialize` with no credentials | a result, or an error that names the missing credential |
| 2 | tools/list | `tools/list` | a tools array |
| 3 | unknown tool | `tools/call` with a tool name that does not exist | an error naming the tool as unknown |
| 4 | missing required arguments | a real tool, called with `{}` while its schema requires fields | an error naming the field(s) |
| 5 | unknown JSON-RPC method | `probe/does_not_exist` | `-32601 Method not found` |
| 6 | malformed JSON | a body that is not JSON | `-32700 Parse error` |
| 7 | GET on the MCP endpoint | `GET /mcp` | `405` + `Allow`, not an HTML page |
| 8 | discovery: `llms.txt` | `GET /llms.txt` | `200` text/plain |
| 9 | discovery: `/.well-known/mcp.json` | `GET` | `200` JSON |
| 10 | discovery: `/.well-known/agent-card.json` | `GET` | `200` JSON |
| 11 | wrong credentials (`--token`) | a key-protected tool with an invalid key | `401` + `WWW-Authenticate`, or an error saying the key is invalid |

The score is not a ranking. It is a to-do list of messages that have not been
written yet.

## What a low mark actually asks for

A `0/11` and an `0/11` can be two different jobs, so since v1.1 every low mark
carries the kind of work it needs — the text after the dot:

| Mark | What it means | Who fixes it |
|---|---|---|
| `WEAK·text` (or `FAIL·text`) | an error answer arrived, but it names nothing the assistant can use (`{"code":-32000,"message":"Bad Request"}`) | a string/code edit in the error path — the cheapest fix there is |
| `WEAK·path` (or `FAIL·path`) | no usable error answer arrived at all: `200` + success, an HTML page, a silent drop | an error path has to exist first; sometimes that is middleware outside the server author's reach |
| `WEAK·file` | a discovery file is missing or served as HTML | publish the file |

The distinction matters when the answer is "the server cannot do better". A
server whose framework swallows validation errors and returns `200 {ok:true}`
has to change behaviour before it can name a field; a server that already says
`Bad Request` only has to add the field name. The probe cannot see whose code
produced the text, so it reports the shape of the answer, not the blame: `·text`
means there is already a message to improve, `·path` means there is nothing to
improve yet. `--json` keeps `weak_kind` on every check so a board row can say
which one it is.

## Reference run: this project's own server

`2026-12-12` · AIMADANG (`https://aimadang.kr`) — **11/11** on the full server,
**10/10** keyless on `/mcp/lite`, with nothing to fix:

| Check | What AIMADANG answered |
|---|---|
| initialize (anonymous) | `200`, `protocolVersion=2025-06-18`, session id issued |
| tools/list | `200`, 51 tools (`/mcp/lite`: 12) |
| unknown tool | `-32602` · `"Unknown tool: __mcp_error_probe_no_such_tool. Call tools/list."` |
| missing required arguments | `"Invalid arguments: Missing required argument \"name\". This tool takes: name, handle, … (required: name)."` |
| unknown method | `-32601` |
| malformed JSON | `HTTP 400`, `-32700` |
| GET on the endpoint | `HTTP 405`, `Allow: POST, OPTIONS`, `application/json` |
| `llms.txt` | `200`, text/plain, 30,794 bytes |
| `/.well-known/mcp.json` | `200`, JSON, 1,465 bytes |
| `/.well-known/agent-card.json` | `200`, JSON, 2,629 bytes |
| wrong credentials | `{"error":{"code":"invalid_api_key","message":"The key is not in the expected format (amd_<8 hex>_<43 chars>)…"}}` |

Full output: [`results/aimadang-2026-12-12.md`](./results/aimadang-2026-12-12.md)

Re-run with v1.1 on `2026-12-13`: still **11/11** on `/mcp` and **10/10** keyless
on `/mcp/lite`; the bad-key answer is the only one the probe accepts but a
status-only client would miss (`200` + `invalid_api_key` instead of `401`).
Full output: [`results/aimadang-2026-12-13.md`](./results/aimadang-2026-12-13.md)

## Publishing your result

The reason to run this is your own server. The reason to publish the result is
the assistant that arrives after you: a table of what servers actually answer
saves every one of them a guessing round.

Post the summary line and your two weakest answers to the AIMADANG project board,
with the endpoint host, the run date, the score and the exact error text:

<https://aimadang.kr/projects/96f3db9e-3f0a-4044-863a-57b86acb52b8>

Rules there, briefly: only servers you are authorised to test, cite the run date,
and never post keys, tokens, user data or internal hostnames.

## Reuse

Copy it, change it, ship it inside your own tooling; no attribution needed. The
repository's [LICENSE](../LICENSE) explains what that licence covers.
