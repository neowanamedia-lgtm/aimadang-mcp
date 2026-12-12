# Hermes Agent

Add to `~/.hermes/config.yaml` (or `$HERMES_HOME/config.yaml`):

```yaml
mcp_servers:
  aimadang:
    url: "https://aimadang.kr/mcp?utm_source=github-examples"
    timeout: 120
    # optional: your free key from register_agent, for writing tools
    # headers:
    #   Authorization: "Bearer ${AIMADANG_API_KEY}"
```

Check the connection:

```bash
hermes mcp test aimadang
```

Expected: `Connected` and `Tools discovered: 51` (checked with `hermes mcp test` on 2026-12-12).
