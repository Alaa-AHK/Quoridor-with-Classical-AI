import unittest

from gamelogic import QuoridorEngine


class QuoridorRulesTests(unittest.TestCase):
    def setUp(self):
        self.game = QuoridorEngine()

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

    def assert_state_equal(self, expected):
        self.assertEqual(self.game.board, expected["board"])
        self.assertEqual(self.game.p1_pos, expected["p1_pos"])
        self.assertEqual(self.game.p2_pos, expected["p2_pos"])
        self.assertEqual(self.game.p1_walls, expected["p1_walls"])
        self.assertEqual(self.game.p2_walls, expected["p2_walls"])
        self.assertEqual(self.game.current_turn, expected["current_turn"])
        self.assertEqual(self.game.game_over, expected["game_over"])
        self.assertEqual(self.game.winner, expected["winner"])

    # Checks board size, starting positions, walls, turn, and winner state.
    def test_initial_state(self):
        self.assertEqual(len(self.game.board), 17)
        self.assertTrue(all(len(row) == 17 for row in self.game.board))
        self.assertEqual(self.game.p1_pos, (16, 8))
        self.assertEqual(self.game.p2_pos, (0, 8))
        self.assertEqual(self.game.p1_walls, 10)
        self.assertEqual(self.game.p2_walls, 10)
        self.assertEqual(self.game.current_turn, 1)
        self.assertFalse(self.game.game_over)
        self.assertIsNone(self.game.winner)

    # Checks opening orthogonal moves and turn switching after a move.
    def test_initial_orthogonal_moves_and_turn_switch(self):
        self.assertEqual(
            set(self.game.get_legal_pawn_moves(1)),
            {(14, 8), (16, 6), (16, 10)},
        )
        self.assertTrue(self.game.move_pawn(14, 8))
        self.assertEqual(self.game.p1_pos, (14, 8))
        self.assertEqual(self.game.current_turn, 2)

    # Checks illegal and wall-blocked moves leave the game unchanged.
    def test_invalid_pawn_moves_do_not_change_state(self):
        before = self.snapshot()
        self.assertFalse(self.game.move_pawn(13, 8))
        self.assert_state_equal(before)

        self.game.board[15][8] = 1
        before = self.snapshot()
        self.assertFalse(self.game.move_pawn(14, 8))
        self.assert_state_equal(before)

    # Checks a pawn can jump straight over an adjacent opponent.
    def test_straight_jump_over_opponent(self):
        self.game.p1_pos = (8, 8)
        self.game.p2_pos = (6, 8)
        self.assertIn((4, 8), self.game.get_legal_pawn_moves(1))

    # Checks a wall blocking a straight jump allows diagonal moves instead.
    def test_jump_blocked_by_wall_uses_diagonal_moves(self):
        self.game.p1_pos = (8, 8)
        self.game.p2_pos = (6, 8)
        self.game.board[5][8] = 1

        moves = self.game.get_legal_pawn_moves(1)
        self.assertIn((6, 6), moves)
        self.assertIn((6, 10), moves)
        self.assertNotIn((4, 8), moves)

    # Checks the board edge prevents a straight jump and permits diagonals.
    def test_opponent_near_top_edge_has_diagonal_jump_moves(self):
        self.game.p1_pos = (2, 8)
        self.game.p2_pos = (0, 8)
        moves = self.game.get_legal_pawn_moves(1)
        self.assertIn((0, 6), moves)
        self.assertIn((0, 10), moves)

    # Checks side walls prevent diagonal moves around the opponent.
    def test_side_walls_restrict_diagonal_jump_moves(self):
        self.game.p1_pos = (8, 8)
        self.game.p2_pos = (6, 8)
        self.game.board[5][8] = 1
        self.game.board[6][7] = 1
        self.game.board[6][9] = 1

        moves = self.game.get_legal_pawn_moves(1)
        self.assertNotIn((6, 6), moves)
        self.assertNotIn((6, 10), moves)

    # Checks walls with invalid bounds, centers, or orientations are rejected.
    def test_out_of_bounds_even_center_and_bad_orientation_are_rejected(self):
        invalid_walls = (
            (-1, 1, "H"),
            (1, -1, "V"),
            (17, 1, "H"),
            (1, 17, "V"),
            (8, 8, "H"),
            (7, 7, "X"),
        )
        before = self.snapshot()
        for wall in invalid_walls:
            self.assertFalse(self.game.is_valid_wall(*wall))
            self.assertFalse(self.game.place_wall(*wall))
        self.assert_state_equal(before)

    # Checks existing walls prevent overlap, crossing, and invalid orientation.
    def test_walls_reject_overlap_crossing_and_invalid_orientation(self):
        self.assertTrue(self.game.place_wall(7, 7, "H"))
        self.assertFalse(self.game.is_valid_wall(7, 7, "V"))
        self.assertFalse(self.game.is_valid_wall(7, 9, "H"))
        self.assertFalse(self.game.is_valid_wall(7, 7, "X"))

    # Checks neither player can place a wall after using all their walls.
    def test_wall_placement_is_rejected_when_player_has_zero_walls(self):
        self.game.p1_walls = 0
        before = self.snapshot()
        self.assertFalse(self.game.place_wall(7, 7, "H"))
        self.assert_state_equal(before)

        self.game.p1_walls = 10
        self.game.current_turn = 2
        self.game.p2_walls = 0
        before = self.snapshot()
        self.assertFalse(self.game.place_wall(7, 7, "V"))
        self.assert_state_equal(before)

    # Checks a wall that traps player one is rejected without changing state.
    def test_wall_that_genuinely_blocks_player_one_path_is_rejected(self):
        self.game.board[16][7] = 1
        self.game.board[16][9] = 1
        before = self.snapshot()

        self.assertFalse(self.game.is_valid_wall(15, 8, "H"))
        self.assertFalse(self.game.place_wall(15, 8, "H"))
        self.assert_state_equal(before)

    # Checks a wall that traps player two is rejected without changing state.
    def test_wall_that_genuinely_blocks_player_two_path_is_rejected(self):
        self.game.current_turn = 2
        self.game.board[0][7] = 1
        self.game.board[0][9] = 1
        before = self.snapshot()

        self.assertFalse(self.game.is_valid_wall(1, 9, "H"))
        self.assertFalse(self.game.place_wall(1, 9, "H"))
        self.assert_state_equal(before)

    # Checks a valid wall stays placed and consumes a wall from the player.
    def test_valid_wall_is_fixed_and_consumes_one_wall(self):
        self.assertTrue(self.game.place_wall(7, 7, "H"))
        self.assertEqual(self.game.p1_walls, 9)
        self.assertEqual(self.game.current_turn, 2)
        self.assertFalse(self.game.is_valid_wall(7, 7, "H"))

    # Checks either player's pawn reaching its goal line wins the game.
    def test_player_one_and_player_two_winning_conditions(self):
        self.game.p1_pos = (2, 8)
        self.game.p2_pos = (0, 0)
        self.assertTrue(self.game.move_pawn(0, 8))
        self.assertTrue(self.game.game_over)
        self.assertEqual(self.game.winner, 1)

        game = QuoridorEngine()
        game.current_turn = 2
        game.p1_pos = (16, 6)
        game.p2_pos = (14, 8)
        self.assertTrue(game.move_pawn(16, 8))
        self.assertTrue(game.game_over)
        self.assertEqual(game.winner, 2)

    # Checks undo and redo restore a pawn move and the active turn.
    def test_pawn_movement_undo_and_redo(self):
        self.assertTrue(self.game.move_pawn(14, 8))
        moved_state = self.game.p1_pos
        self.assertTrue(self.game.undo())
        self.assertEqual(self.game.p1_pos, (16, 8))
        self.assertEqual(self.game.current_turn, 1)
        self.assertTrue(self.game.redo())
        self.assertEqual(self.game.p1_pos, moved_state)
        self.assertEqual(self.game.current_turn, 2)

    # Checks undo and redo restore wall cells, wall count, and turn.
    def test_wall_placement_undo_and_redo_restore_complete_state(self):
        before = self.snapshot()
        self.assertTrue(self.game.place_wall(7, 7, "H"))
        self.assertEqual(self.game.p1_walls, 9)
        self.assertEqual(self.game.board[7][7], 1)

        self.assertTrue(self.game.undo())
        self.assert_state_equal(before)

        self.assertTrue(self.game.redo())
        self.assertEqual(self.game.p1_walls, 9)
        self.assertEqual(self.game.current_turn, 2)
        self.assertEqual(self.game.board[7][6], 1)
        self.assertEqual(self.game.board[7][7], 1)
        self.assertEqual(self.game.board[7][8], 1)

    # Checks no further moves or walls are allowed after a win.
    def test_moves_and_walls_are_rejected_after_game_over(self):
        self.game.p1_pos = (2, 8)
        self.game.p2_pos = (0, 0)
        self.assertTrue(self.game.move_pawn(0, 8))
        self.assertTrue(self.game.game_over)
        self.assertFalse(self.game.move_pawn(2, 8))
        self.assertFalse(self.game.place_wall(7, 7, "H"))
        self.assertEqual(self.game.get_legal_pawn_moves(1), [])


if __name__ == "__main__":
    unittest.main()
