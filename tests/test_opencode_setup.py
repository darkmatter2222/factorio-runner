import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
from factorio_runner.opencode_setup import configure,parse_jsonc,setup

class SetupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def test_no_node_needed_for_configuration(self):
        path=configure(self.root,'python.exe');data,_=parse_jsonc(path.read_text())
        server=data['mcp']['servers']['factorio']
        self.assertEqual(server['command'][0],'python.exe');self.assertFalse(server['codemode'])
        self.assertEqual(server['cwd'],str(self.root.resolve()))
    def test_jsonc_existing_settings_comments_and_backup_preserved(self):
        path=self.root/'opencode.jsonc'
        original='{// provider comment\n"provider":{"url":"https://host/path//x",},"mcp":{"factorio":{"enabled":true},"servers":{"other":{"command":["other"]}}},}'
        path.write_text(original);configure(self.root,'python')
        text=path.read_text();data,_=parse_jsonc(text)
        self.assertIn('// provider comment',text);self.assertEqual(data['provider']['url'],'https://host/path//x')
        self.assertIn('other',data['mcp']['servers']);self.assertNotIn('factorio',data['mcp'])
        self.assertEqual(Path(str(path)+'.factorio-backup').read_text(),original)
    def test_insert_after_commented_trailing_comma(self):
        path=self.root/'opencode.jsonc';path.write_text('{"provider":{}, /* keep */\n}')
        configure(self.root,'python');self.assertIn('/* keep */',path.read_text());parse_jsonc(path.read_text())
    def test_malformed_config_not_overwritten(self):
        path=self.root/'opencode.json';path.write_text('{bad')
        with self.assertRaises(ValueError):configure(self.root,'python')
        self.assertEqual(path.read_text(),'{bad')
    def test_missing_npm_cannot_block_mcp_configuration(self):
        with patch('factorio_runner.opencode_setup.check_mcp',new=AsyncMock(return_value=34)),patch('factorio_runner.opencode_setup.shutil.which',return_value=None):
            result=setup(self.root)
        self.assertEqual(result['mcp_tools_verified'],34);self.assertTrue((self.root/'opencode.json').exists())
    def test_dependency_install_failure_keeps_verified_configuration(self):
        with patch('factorio_runner.opencode_setup.check_mcp',new=AsyncMock(return_value=34)),patch('factorio_runner.opencode_setup.shutil.which',return_value='npm'),patch('factorio_runner.opencode_setup.subprocess.run',side_effect=OSError('failed')):
            result=setup(self.root)
        self.assertEqual(result['plugin_dependencies'],'installation_failed');self.assertTrue((self.root/'opencode.json').exists())
    def test_failed_mcp_probe_does_not_claim_configuration_success(self):
        with patch('factorio_runner.opencode_setup.check_mcp',new=AsyncMock(side_effect=RuntimeError('MCP unavailable'))):
            with self.assertRaisesRegex(RuntimeError,'MCP unavailable'):setup(self.root)
        self.assertFalse((self.root/'opencode.json').exists())
