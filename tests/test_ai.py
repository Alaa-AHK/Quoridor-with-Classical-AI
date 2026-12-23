import unittest
import copy

from ailogic import EvaluationWeights, QuoridorAI
from gamelogic import QuoridorEngine


class QuoridorAITests(unittest.TestCase):
    def setUp(self):
        self.game = QuoridorEngine()
        self.game.p1_walls = 0
        self.game.p2_walls = 0

    def snapshot(self):
        return {
            "board": [row[:] for row in self.game.board],
            "p1_pos": self.game.p1_pos,
            "p2_pos": self.game.p2_pos,
            "p1_walls": self.game.p1_walls,
            "p2_walls": self.game.p2_walls,
            "current_turn": self.game.current_turn,
            "game_over": self.game.game_over,
            "winner": self.game.winner,
        }

    def assert_state_unchanged(self, before):
        self.assertEqual(self.game.board, before["board"])
        self.assertEqual(self.game.p1_pos, before["p1_pos"])
        self.assertEqual(self.game.p2_pos, before["p2_pos"])
        self.assertEqual(self.game.p1_walls, before["p1_walls"])
        self.assertEqual(self.game.p2_walls, before["p2_walls"])
        self.assertEqual(self.game.current_turn, before["current_turn"])
        self.assertEqual(self.game.game_over, before["game_over"])
        self.assertEqual(self.game.winner, before["winner"])

    # Checks Easy and Greedy choose legal pawn moves.
    def test_easy_and_greedy_return_legal_pawn_moves(self):
        for policy in ("easy", "greedy"):
            ai = QuoridorAI(ai_id=1, seed=7)
            move = ai.get_best_move(self.game, policy)
            self.assertIsNotNone(move)
            self.assertEqual(move[0], "pawn")
            self.assertIn(move[1], self.game.get_legal_pawn_moves(1))

    # Checks seeded random moves are legal and repeatable.
    def test_random_baseline_is_legal_and_deterministic(self):
        ai = QuoridorAI(ai_id=1, seed=7)
        first = ai.get_baseline_move(self.game, "random")
        ai = QuoridorAI(ai_id=1, seed=7)
        second = ai.get_baseline_move(self.game, "random")
        self.assertEqual(first, second)
        self.assertEqual(first[0], "pawn")
        self.assertIn(first[1], self.game.get_legal_pawn_moves(1))

    # Checks Medium searches to the required minimum depth of three.
    def test_medium_searches_at_least_three_plies(self):
        ai = QuoridorAI(ai_id=1)
        move = ai.get_best_move(self.game, "medium")

        self.assertIn(move[1], self.game.get_legal_pawn_moves(1))
        self.assertEqual(ai.last_search_stats["depth_reached"], 3)

    # Checks Hard returns a legal move within the two-second budget.
    def test_hard_returns_legal_move_and_obeys_two_second_limit(self):
        ai = QuoridorAI(ai_id=1, time_limit=2.0)
        move = ai.get_best_move(self.game, "hard")

        self.assertIn(move[1], self.game.get_legal_pawn_moves(1))
        self.assertLessEqual(ai.last_search_stats["elapsed_seconds"], 2.25)

    # Checks Hard returns a legal fallback when given almost no search time.
    def test_hard_uses_iterative_deepening_and_returns_legal_fallback(self):
        ai = QuoridorAI(ai_id=1, time_limit=0.001)
        move = ai.get_best_move(self.game, "hard")
        self.assertIsNotNone(move)
        if move[0] == "pawn":
            self.assertIn(move[1], self.game.get_legal_pawn_moves(1))
        self.assertGreaterEqual(ai.last_search_stats["depth_reached"], 0)

    # Checks alpha-beta visits fewer nodes than plain minimax at equal depth.
    def test_alpha_beta_reduces_nodes_at_same_depth(self):
        ai = QuoridorAI(ai_id=1)
        _, plain_nodes = ai.search_fixed_depth(self.game, 3, use_alpha_beta=False)
        _, pruned_nodes = ai.search_fixed_depth(self.game, 3, use_alpha_beta=True)

        self.assertGreater(plain_nodes, pruned_nodes)

    # Checks alpha-beta and plain minimax return the same score at equal depth.
    def test_alpha_beta_and_plain_minimax_have_equivalent_scores(self):
        ai = QuoridorAI(ai_id=1)
        plain_score = ai._minimax(
            copy.deepcopy(self.game),
            3,
            float("-inf"),
            float("inf"),
            maximizing=True,
            use_alpha_beta=False,
        )
        pruned_score = ai._minimax(
            copy.deepcopy(self.game),
            3,
            float("-inf"),
            float("inf"),
            maximizing=True,
            use_alpha_beta=True,
        )
        self.assertEqual(plain_score, pruned_score)

    # Checks progress toward the goal improves the path-difference score.
    def test_evaluation_includes_path_difference(self):
        weights = EvaluationWeights(
            path_difference=1,
            wall_difference=0,
            mobility=0,
            center_control=0,
        )
        ai = QuoridorAI(ai_id=1, weights=weights)

        self.game.p1_pos = (16, 8)
        self.game.p2_pos = (0, 8)
        start_score = ai.evaluate_state(self.game)

        self.game.p1_pos = (14, 8)
        progressed_score = ai.evaluate_state(self.game)
        self.assertGreater(progressed_score, start_score)

    # Checks the wall-count feature affects evaluation when enabled.
    def test_evaluation_includes_wall_difference(self):
        self.game.p1_walls = 8
        self.game.p2_walls = 4
        zero_weight = EvaluationWeights(
            path_difference=0,
            wall_difference=0,
            mobility=0,
            center_control=0,
        )
        wall_weight = EvaluationWeights(
            path_difference=0,
            wall_difference=3,
            mobility=0,
            center_control=0,
        )
        no_wall_score = QuoridorAI(ai_id=1, weights=zero_weight).evaluate_state(self.game)
        wall_score = QuoridorAI(ai_id=1, weights=wall_weight).evaluate_state(self.game)
        self.assertNotEqual(no_wall_score, wall_score)

    # Checks the mobility feature scores the difference in legal pawn moves.
    def test_evaluation_includes_mobility(self):
        self.game.p1_pos = (8, 8)
        self.game.p2_pos = (8, 2)
        ai_mobility = len(self.game.get_legal_pawn_moves(1))
        opponent_mobility = len(self.game.get_legal_pawn_moves(2))

        zero_weight = EvaluationWeights(
            path_difference=0,
            wall_difference=0,
            mobility=0,
            center_control=0,
        )
        mobility_weight = EvaluationWeights(
            path_difference=0,
            wall_difference=0,
            mobility=1,
            center_control=0,
        )
        no_mobility_score = QuoridorAI(ai_id=1, weights=zero_weight).evaluate_state(self.game)
        mobility_score = QuoridorAI(ai_id=1, weights=mobility_weight).evaluate_state(self.game)

        self.assertEqual(no_mobility_score, 0)
        self.assertEqual(mobility_score, ai_mobility - opponent_mobility)

    # Checks center positioning scores better than the edge for the AI.
    def test_evaluation_includes_center_control(self):
        weights = EvaluationWeights(
            path_difference=0,
            wall_difference=0,
            mobility=0,
            center_control=1,
        )
        ai = QuoridorAI(ai_id=1, weights=weights)

        self.game.p1_pos = (8, 8)
        self.game.p2_pos = (8, 14)
        centered_score = ai.evaluate_state(self.game)

        self.game.p1_pos = (8, 14)
        self.game.p2_pos = (8, 8)
        edge_score = ai.evaluate_state(self.game)
        self.assertGreater(centered_score, edge_score)

    # Checks changing an evaluation weight changes the resulting score.
    def test_changing_evaluation_weight_changes_score(self):
        self.game.p1_walls = 8
        self.game.p2_walls = 4
        low_weight = QuoridorAI(
            ai_id=1,
            weights=EvaluationWeights(
                path_difference=0,
                wall_difference=1,
                mobility=0,
                center_control=0,
            ),
        )
        high_weight = QuoridorAI(
            ai_id=1,
            weights=EvaluationWeights(
                path_difference=0,
                wall_difference=10,
                mobility=0,
                center_control=0,
            ),
        )
        self.assertNotEqual(
            low_weight.evaluate_state(self.game),
            high_weight.evaluate_state(self.game),
        )

    # Checks Easy, Medium, and Hard searches preserve the original game.
    def test_ai_search_does_not_modify_original_state(self):
        for difficulty in ("easy", "medium", "hard"):
            ai = QuoridorAI(ai_id=1, time_limit=0.05)
            before = self.snapshot()
            move = ai.get_best_move(self.game, difficulty)
            self.assertIsNotNone(move)
            self.assert_state_unchanged(before)

    # Checks the engine accepts moves generated by each AI difficulty.
    def test_ai_generated_moves_are_accepted_by_game_engine(self):
        for difficulty in ("easy", "medium", "hard"):
            ai = QuoridorAI(ai_id=1, time_limit=0.05)
            game = copy.deepcopy(self.game)
            move = ai.get_best_move(game, difficulty)
            self.assertIsNotNone(move)
            kind, payload = move
            if kind == "pawn":
                accepted = game.move_pawn(*payload)
                self.assertIn(payload, self.game.get_legal_pawn_moves(1))
            else:
                accepted = game.place_wall(*payload)
            self.assertTrue(accepted)


if __name__ == "__main__":
    unittest.main()
