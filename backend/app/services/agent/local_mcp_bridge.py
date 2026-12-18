"""Opt-in MCP v1 stdio bridge. No network listener; only fixed loopback HTTP API.

Run with the official MCP Python SDK installed separately and a short-lived,
verified company customer token in BRAINMAGIC_MCP_ACCESS_TOKEN. No token is
passed as an MCP argument, printed, persisted, or sent to a non-loopback host.
"""
import os
import httpx

URL='http://127.0.0.1:8001/api/v1/company-ai/read'


def call_read(payload,token,*,transport=None):
    if not isinstance(token,str) or not token.strip() or len(token)>8192 or '\r' in token or '\n' in token:
        raise RuntimeError('A valid local company customer session is required.')
    # No environment proxies, arbitrary destinations or redirects.
    try:
        with httpx.Client(timeout=15,trust_env=False,follow_redirects=False,transport=transport) as client:
            response=client.post(URL,json=payload,headers={'Authorization':'Bearer '+token})
            if response.status_code!=200: raise RuntimeError('Local catalogue request denied or unavailable.')
            data=response.json()
            if not isinstance(data,dict) or not isinstance(data.get('data'),dict): raise RuntimeError('Invalid local catalogue response.')
            return data
    except (httpx.HTTPError,ValueError) as exc:
        raise RuntimeError('Local catalogue request unavailable.') from exc


def create_server():
    if os.environ.get('BRAINMAGIC_MCP_STDIO_APPROVED')!='true': raise RuntimeError('Explicit local MCP launch approval required.')
    token=os.environ.get('BRAINMAGIC_MCP_ACCESS_TOKEN','')
    if not token: raise RuntimeError('Verified company customer token required.')
    from mcp.server.fastmcp import FastMCP
    server=FastMCP('Brainmagic Company Catalogue Read Only')

    @server.tool()
    def read_company_catalogue(step:dict)->dict:
        """Read approved records from the authenticated customer's company. No writes or identity override."""
        return call_read({'step':step},token)

    @server.tool()
    def read_company_catalogue_plan(steps:list[dict])->dict:
        """Execute two or three independent read-only queries; no writes or identity override."""
        return call_read({'read_plan':steps},token)
    return server

if __name__=='__main__':
    create_server().run(transport='stdio')
