"""Quoridor game engine: state, rules, path finding, and undo/redo history.

This module contains only game rules (no UI, no AI).

Board representation
--------------------
The 9x9 board is stored as a 17x17 grid so squares and the edges between them
share one coordinate system:

    (even row, even col)  pawn square
    (odd row,  even col)  edge between two vertically stacked squares
    (even row, odd col)   edge between two horizontally adjacent squares
    (odd row,  odd col)   corner point where walls cross

A wall is 2 squares long, so it fills 3 grid cells. It is addressed by its
center (odd row, odd col) and an orientation:

    "H"  fills (r, c-1), (r, c), (r, c+1)   blocks vertical movement
    "V"  fills (r-1, c), (r, c), (r+1, c)   blocks horizontal movement

Player 1 starts at (16, 8) and wins on row 0.
Player 2 starts at (0, 8) and wins on row 16. Player 1 moves first.

Public API (used by ailogic.py, pygame_gui.py and the tests)
------------------------------------------------------------
State:    board, p1_pos, p2_pos, p1_walls, p2_walls, p1_goal_row,
          p2_goal_row, current_turn, game_over, winner, mode
Methods:  get_legal_pawn_moves(player_id) -> list of (row, col)
          move_pawn(row, col)             -> bool
          is_valid_wall(row, col, orient) -> bool  (for the current player)
          place_wall(row, col, orient)    -> bool
          undo() / redo()                 -> bool

Methods that change the game return False and change nothing when the action
is illegal. After a win, current_turn stays on the winner.
"""

import collections

BOARD_SIZE = 17
EMPTY = 0
WALL = 1
STARTING_WALLS = 10

# Unit steps in grid coordinates: up, down, left, right. A neighbouring square
# is 2 cells away; the edge between the two squares is 1 cell away.
DIRECTIONS = ((-1, 0), (1, 0), (0, -1), (0, 1))


def _in_bounds(row, col):
    return 0 <= row < BOARD_SIZE and 0 <= col < BOARD_SIZE


class QuoridorEngine:
    """State and rules of a two-player Quoridor game."""

    def __init__(self, mode="multiplayer"):
        # `mode` ('single' or 'multiplayer') is only a tag for the UI; the
        # rules never depend on it.
        self.board = [[EMPTY] * BOARD_SIZE for _ in range(BOARD_SIZE)]
        self.p1_pos = (16, 8)
        self.p1_goal_row = 0
        self.p1_walls = STARTING_WALLS
        self.p2_pos = (0, 8)
        self.p2_goal_row = 16
        self.p2_walls = STARTING_WALLS
        self.current_turn = 1
        self.game_over = False
        self.winner = None
        self.mode = mode
        self._history = []
        self._redo_stack = []
        self._push_history()

    # ------------------------------------------------------------------
    # Undo / redo (snapshot of the full state after every action)
    # ------------------------------------------------------------------
    def _snapshot(self):
        return {
            "board": [row[:] for row in self.board],
            "p1_pos": self.p1_pos,
            "p2_pos": self.p2_pos,
            "p1_walls": self.p1_walls,
            "p2_walls": self.p2_walls,
            "current_turn": self.current_turn,
            "game_over": self.game_over,
            "winner": self.winner,
        }

    def _restore(self, snapshot):
        self.board = [row[:] for row in snapshot["board"]]
        self.p1_pos = snapshot["p1_pos"]
        self.p2_pos = snapshot["p2_pos"]
        self.p1_walls = snapshot["p1_walls"]
        self.p2_walls = snapshot["p2_walls"]
        self.current_turn = snapshot["current_turn"]
        self.game_over = snapshot["game_over"]
        self.winner = snapshot["winner"]

    def _push_history(self):
        self._history.append(self._snapshot())

    def undo(self):
        """Revert the last action. Return False if there is nothing to undo."""
        if len(self._history) <= 1:  # the first entry is the starting position
            return False
        self._redo_stack.append(self._history.pop())
        self._restore(self._history[-1])
        return True

    def redo(self):
        """Re-apply the last undone action. Return False if there is none."""
        if not self._redo_stack:
            return False
        snapshot = self._redo_stack.pop()
        self._history.append(snapshot)
        self._restore(snapshot)
        return True

    # ------------------------------------------------------------------
    # Pawn movement
    # ------------------------------------------------------------------
    def _step(self, position, direction):
        """Return the square next to `position` in `direction`.

        Return None if the board edge or a wall is in the way.
        """
        row, col = position
        d_row, d_col = direction
        target_row, target_col = row + 2 * d_row, col + 2 * d_col
        if not _in_bounds(target_row, target_col):
            return None
        if self.board[row + d_row][col + d_col] == WALL:
            return None
        return target_row, target_col

    def get_legal_pawn_moves(self, player_id):
        """Return the squares (row, col) the given player's pawn may move to.

        Works for either player regardless of whose turn it is. Returns []
        if the game is over or `player_id` is not 1 or 2.
        """
        if self.game_over or player_id not in (1, 2):
            return []

        position = self.p1_pos if player_id == 1 else self.p2_pos
        opponent_pos = self.p2_pos if player_id == 1 else self.p1_pos
        moves = []
        for direction in DIRECTIONS:
            target = self._step(position, direction)
            if target is None:
                continue
            if target != opponent_pos:
                moves.append(target)
                continue

            # Adjacent opponent: jump straight over, or if a wall or the edge
            # blocks that, step diagonally to either side of the opponent.
            straight = self._step(target, direction)
            if straight is not None:
                moves.append(straight)
                continue
            d_row, d_col = direction
            for side in ((d_col, d_row), (-d_col, -d_row)):
                diagonal = self._step(target, side)
                if diagonal is not None:
                    moves.append(diagonal)
        return moves

    def move_pawn(self, row, col):
        """Move the current player's pawn. Return True if the move was legal."""
        if self.game_over:
            return False
        if (row, col) not in self.get_legal_pawn_moves(self.current_turn):
            return False

        self._redo_stack.clear()
        if self.current_turn == 1:
            self.p1_pos = (row, col)
            reached_goal = row == self.p1_goal_row
        else:
            self.p2_pos = (row, col)
            reached_goal = row == self.p2_goal_row
        if reached_goal:
            self.winner = self.current_turn
            self.game_over = True
        self._end_turn()
        return True

    # ------------------------------------------------------------------
    # Walls
    # ------------------------------------------------------------------
    @staticmethod
    def _wall_cells(row, col, orientation):
        """Return the 3 grid cells a wall centered at (row, col) occupies."""
        if orientation == "H":
            return [(row, col - 1), (row, col), (row, col + 1)]
        if orientation == "V":
            return [(row - 1, col), (row, col), (row + 1, col)]
        return []

    def is_valid_wall(self, row, col, orientation):
        """Return True if the current player may place this wall now.

        Rejects: game over, bad orientation, center not on an (odd, odd)
        point, no walls left, wall off the board, overlapping or crossing an
        existing wall, and any wall that leaves a player with no path to their
        goal (checked with BFS). The board is left unchanged.
        """
        if self.game_over or orientation not in ("H", "V"):
            return False
        if row % 2 == 0 or col % 2 == 0:
            return False
        walls_left = self.p1_walls if self.current_turn == 1 else self.p2_walls
        if walls_left <= 0:
            return False

        cells = self._wall_cells(row, col, orientation)
        for cell_row, cell_col in cells:
            if not _in_bounds(cell_row, cell_col):
                return False
            if self.board[cell_row][cell_col] == WALL:
                return False

        # Place the wall temporarily, test the path rule, always remove it.
        for cell_row, cell_col in cells:
            self.board[cell_row][cell_col] = WALL
        try:
            return self._has_path(self.p1_pos, self.p1_goal_row) and self._has_path(
                self.p2_pos, self.p2_goal_row
            )
        finally:
            for cell_row, cell_col in cells:
                self.board[cell_row][cell_col] = EMPTY

    def place_wall(self, row, col, orientation):
        """Place a wall for the current player. Return True if it was legal."""
        if not self.is_valid_wall(row, col, orientation):
            return False

        for cell_row, cell_col in self._wall_cells(row, col, orientation):
            self.board[cell_row][cell_col] = WALL
        self._redo_stack.clear()
        if self.current_turn == 1:
            self.p1_walls -= 1
        else:
            self.p2_walls -= 1
        self._end_turn()
        return True

    # ------------------------------------------------------------------
    # Turn handling and path finding
    # ------------------------------------------------------------------
    def _end_turn(self):
        """Pass the turn (unless the game just ended) and record the state."""
        if not self.game_over:
            self.current_turn = 2 if self.current_turn == 1 else 1
        self._push_history()

    def _has_path(self, start, goal_row):
        """BFS: return True if `start` can reach any square on `goal_row`.

        Walls block movement; pawns are ignored because jumps get around them.
        """
        queue = collections.deque([start])
        visited = {start}
        while queue:
            row, col = queue.popleft()
            if row == goal_row:
                return True
            for d_row, d_col in DIRECTIONS:
                next_row, next_col = row + 2 * d_row, col + 2 * d_col
                if (
                    _in_bounds(next_row, next_col)
                    and self.board[row + d_row][col + d_col] == EMPTY
                    and (next_row, next_col) not in visited
                ):
                    visited.add((next_row, next_col))
                    queue.append((next_row, next_col))
        return False