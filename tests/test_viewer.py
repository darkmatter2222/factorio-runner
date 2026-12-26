import unittest
from unittest.mock import patch, MagicMock
from factorio_runner.viewer import set_follow

class ViewerTests(unittest.TestCase):
    def test_follow_uses_versioned_bridge(self):
        with patch('factorio_runner.viewer.Client') as factory:
            client=factory.return_value
            set_follow(player='Ryan')
            self.assertEqual(client.request.call_args_list[0].args,('hello',))
            op,args,identity=client.request.call_args.args
            self.assertEqual((op,args),('follow',{'player':'Ryan'}))
            self.assertTrue(identity.startswith('camera-'))
            client.rcon.command.assert_not_called()

    def test_unfollow_stays_under_bridge_control(self):
        with patch('factorio_runner.viewer.Client') as factory:
            set_follow(follow=False)
            self.assertEqual(factory.return_value.request.call_args.args[0],'unfollow')

    def test_zoom_passed_to_bridge(self):
        with patch('factorio_runner.viewer.Client') as factory:
            set_follow(player='Ryan',zoom=2)
            self.assertEqual(factory.return_value.request.call_args.args[1],{'player':'Ryan','zoom':2})

    def test_invalid_zoom_never_connects(self):
        for value in [0, 5, float('nan'), float('inf'), True, '2']:
            with self.subTest(value=value), patch('factorio_runner.viewer.Client') as factory:
                with self.assertRaises(ValueError):set_follow(zoom=value)
                factory.assert_not_called()
