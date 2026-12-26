import asyncio
import sys
import unittest
from pathlib import Path

class MCPSchemaTests(unittest.TestCase):
    def test_unknown_typed_arguments_rejected_before_game_access(self):
        try:
            from mcp import ClientSession,StdioServerParameters
            from mcp.client.stdio import stdio_client
        except ImportError:self.skipTest('Install MCP extra')
        async def check():
            script=Path(__file__).resolve().parents[1]/'runner.py'
            async with stdio_client(StdioServerParameters(command=sys.executable,args=[str(script),'mcp'])) as (r,w):
                async with ClientSession(r,w) as session:
                    await session.initialize()
                    listing=await session.list_tools()
                    self.assertTrue(any(t.name=='game_resume_order' for t in listing.tools))
                    self.assertTrue(all(t.inputSchema['additionalProperties'] is False for t in listing.tools))
                    result=await session.call_tool('game_mine',{'name':'iron-ore','x':0,'y':0,'action_id':'schema-test','max_ticks':90})
                    self.assertTrue(result.isError)
                    self.assertIn('Unknown game_mine argument(s): max_ticks',str(result.content))
        asyncio.run(check())
