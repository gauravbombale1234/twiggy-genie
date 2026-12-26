import { useState } from "react";
import { api } from "../api/client";

/** Lets a user connect Claude Desktop / Cursor / MCP Inspector to their own Twiggy account. */
export function ConnectPage() {
  const [token, setToken] = useState<string | null>(null);
  const origin = (import.meta.env.VITE_API_BASE as string | undefined) || "http://localhost:8000";
  const url = `${origin.replace(/\/$/, "")}/mcp`;
  const cfg = JSON.stringify(
    { mcpServers: { twiggy: { command: "npx", args: ["-y", "mcp-remote", url, "--header", `Authorization:Bearer ${token ?? "<your token>"}`] } } },
    null,
    2,
  );
  return (
    <div className="page narrow">
      <h2>Connect an AI assistant</h2>
      <p className="muted">Twiggy is an MCP server. Any MCP client can search, build your cart and order for you, with the same safety rules as Genie.</p>
      <div className="card">
        <div className="kv"><span>MCP endpoint</span><code>{url}</code></div>
        <div className="kv"><span>Transport</span><code>Streamable HTTP</code></div>
        <div className="kv"><span>Auth</span><code>Authorization: Bearer &lt;token&gt;</code></div>
        <button className="btn primary" onClick={async () => setToken((await api.mcpToken()).token)}>Generate a 30-day MCP token</button>
        {token && (
          <div className="token-box">
            <code>{token}</code>
            <button className="btn small" onClick={() => navigator.clipboard.writeText(token)}>Copy</button>
            <p className="muted small">Shown once. Anyone with this token can order as you: keep it secret.</p>
          </div>
        )}
      </div>
      <div className="card">
        <h3>Claude Desktop</h3>
        <p className="small muted">Add this to <code>claude_desktop_config.json</code> and restart Claude:</p>
        <pre>{cfg}</pre>
        <h3>MCP Inspector</h3>
        <pre>npx @modelcontextprotocol/inspector</pre>
        <p className="small muted">Choose “Streamable HTTP”, URL <code>{url}</code>, and add the header <code>Authorization: Bearer &lt;token&gt;</code>.</p>
      </div>
    </div>
  );
}
