# Model Context Protocol servers

**Settings > MCP** lists the configured servers and adds, changes, removes and tests them. It edits the same file described below.

In your home directory, create `.daedalus/mcp.json` outside the application and working directories. Keep the file and server programs writable only by trusted administrators or the account owner. Approving a server starts its program with your account permissions. Review changes to the configuration, executable and scripts before approving calls.

Use an absolute executable path and a list of fixed arguments. Replace the example paths with paths to your installed server.

```json
{
	"mcpServers": {
		"local": {
			"command": "C:/Python310/python.exe",
			"args": ["C:/TrustedTools/server.py"]
		}
	}
}
```

On Linux, use paths such as `/usr/bin/python3` and `/opt/trusted/server.py`. The server runs in the configuration directory and inherits only executable search, home, system root and temporary directory variables. It must speak newline-delimited JSON-RPC on standard input and output. Use standard error for logs.

Call `mcp_list` without arguments for server names. Pass `server` to inspect tools and `cursor` to request another page. For `mcp_call`, pass `server`, `tool` and a JSON object encoded as an `arguments` string. A chat keeps each server it uses running between calls, so a server that holds state keeps it; every request has a 30-second timeout. A server restarts after it exits, after a timeout or Stop, or when its entry in `mcp.json` changes. At most eight servers stay running across all chats, and all stop when Daedalus closes. Stop ends that process. A server can perform persistent actions and launch its own processes. Stopping a request does not undo those actions.

The tools of every configured server are also offered to the model directly, named `mcp_SERVER_TOOL`, so it can call them like built-in tools without listing first. The first message after Daedalus starts, or after `mcp.json` changes, asks once to start the servers and read their tool lists; declining keeps their tools out until the file changes or Daedalus restarts. Each call is reviewed like `mcp_call`. At most 40 tools are offered, and a server that fails to list is skipped.

A remote server is named by its address in place of `command`, with optional headers for an access token:

```json
{
	"mcpServers": {
		"hosted": {
			"url": "https://example.com/mcp",
			"headers": {"Authorization": "Bearer YOUR_TOKEN"}
		}
	}
}
```

The address must be `https`; plain `http` is accepted for `localhost` only. Redirects are refused so the headers never reach another host. Whatever the model sends to a remote server leaves this computer. The token sits in `mcp.json` as plain text, so keep that file private.

The client supports tools only, over standard input and output or the Streamable HTTP transport. It does not provide sampling, roots or elicitation, does not sign in with OAuth and does not use the older HTTP+SSE transport.
