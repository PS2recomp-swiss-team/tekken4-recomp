"""Loopback release checks need complete, confirmed sets and local endpoints."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import online_loopback as loop


class Loopback(unittest.TestCase):
    def test_native_endpoint_guard(self):
        env = dict(TEKKEN4_NET_BIND=loop.LOOP, TEKKEN4_NET="host:1234",
                   TEKKEN4_NET_PEER="127.0.0.1:4567")
        loop.check_game_endpoint(env)
        with self.assertRaises(ValueError):
            loop.check_game_endpoint(dict(env, TEKKEN4_NET_PEER="192.0.2.1:4567"))
        env["TEKKEN4_NET"] = "join:127.0.0.1:1234"
        loop.check_game_endpoint(env)
        for bad in (dict(TEKKEN4_NET_BIND="0.0.0.0"), dict(TEKKEN4_NET="join:127.0.0.1.invalid:1234")):
            with self.assertRaises(ValueError):
                loop.check_game_endpoint(dict(env, **bad))

    def test_result_while_game_is_running(self):
        game, update = Mock(), Mock()
        game.running.return_value = True
        result = {"winner": 1, "score": [1, 3]}
        with patch.object(loop.time, "sleep"):
            self.assertEqual(loop.wait_for_result(game, Mock(side_effect=[None, result]), update, 5), result)
        update.assert_called_once()
        game.proc.wait.assert_not_called()
        game.running.return_value = False
        with self.assertRaises(RuntimeError):
            loop.wait_for_result(game, lambda: None, update, 5)

    def test_complete_ranked_set(self):
        first = {"status": "confirmed", "set": {"id": "a", "state": "active", "next": {"number": 2}}}
        last = {"status": "confirmed", "set": {"id": "a", "state": "ended", "wins": [2, 0],
                                               "result": {"status": "confirmed"}}}
        loop.check_ranked([first, last])
        for incomplete in ([first], [first, first], [dict(first, status="void"), last],
                           [first, dict(last, set=dict(last["set"], id="b"))]):
            with self.assertRaises(RuntimeError):
                loop.check_ranked(incomplete)


if __name__ == "__main__":
    unittest.main()
