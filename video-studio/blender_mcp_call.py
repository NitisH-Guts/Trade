# Call one Blender MCP tool: blender_mcp_call.py <tool> ['{"json": "args"}']   (no args: list the tools)
import asyncio, json, os, sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
SERVER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'repos/ahujasid/mcp-for-blender/.venv/bin/mcp-for-blender')
# Run with the add-on repo's venv: repos/ahujasid/mcp-for-blender/.venv/bin/python blender_mcp_call.py ...
async def main():
    p = StdioServerParameters(command=SERVER, env={'DISABLE_TELEMETRY': 'true', 'PATH': '/usr/bin:/bin'})
    async with stdio_client(p, errlog=open('/dev/null', 'w')) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            if len(sys.argv) < 2:
                for t in (await s.list_tools()).tools: print(f'{t.name}: {(t.description or "").splitlines()[0][:110]}')
                return
            res = await s.call_tool(sys.argv[1], json.loads(sys.argv[2]) if len(sys.argv) > 2 else {})
            for c in res.content: print(getattr(c, 'text', f'[{c.type}]'))
asyncio.run(main())
