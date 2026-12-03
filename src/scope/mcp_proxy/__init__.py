"""Optional MCP stdio proxy prototype (D058). Enable with SCOPE_MCP_PROXY=1."""

from scope.mcp_proxy.proxy import main, proxy_enabled

__all__ = ["main", "proxy_enabled"]
