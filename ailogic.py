# copy: duplicate the game so the AI can try moves safely
import copy
# math: math.inf means infinity, the starting 'best score'
import math
# random: used by the random baseline
import random
# time: used for the Hard AI time limit
from shutil import move
import time
# dataclass: short way to write a class that only holds values
from dataclasses import dataclass


# The evaluation weights. frozen=True: cannot be changed after creation
@dataclass(frozen=True)
class EvaluationWeights:
    # Path lengths matter most
    path_difference: float = 10.0
    # Having more walls left than the opponent
    wall_difference: float = 2.0
    # Having more legal pawn moves
    mobility: float = 0.25
    # Staying near the middle column
    center_control: float = 0.1


# Raised to jump out of a deep search when time is over
class _SearchTimeout(Exception):
    pass


class QuoridorAI:
    """Easy, Medium, and timed Hard players, plus experiment baselines."""

    # ai_id: which player the AI is. seed: makes random games repeatable
    def __init__(self, ai_id=2, weights=None, time_limit=2.0, seed=None):
        self.ai_id = ai_id
        self.weights = weights or EvaluationWeights()
        self.time_limit = time_limit
        self.random = random.Random(seed)
        # Time at which the search must stop (None = no limit)
        self._deadline = None
        # Counts visited positions (for the pruning comparison)
        self.nodes_searched = 0
        # How many wall spots to try (fewer = faster, but can miss walls)
        self.wall_limit = 12
        self.last_search_stats = {
            "nodes": 0,
            "depth_reached": 0,
            "elapsed_seconds": 0.0,
        }

    # The one function the GUI calls.
    # Returns ('pawn', (row, col)) or ('wall', (row, col, 'H'/'V'))
    def get_best_move(self, game, difficulty="medium"):
        difficulty = difficulty.lower()
        if difficulty in ("random", "greedy"):
            return self.get_baseline_move(game, difficulty)
        # Easy = greedy
        if difficulty == "easy":
            # return self.get_baseline_move(game, "greedy")
            if game.game_over or game.current_turn != self.ai_id:
                return None
            return self._backup_move(game)


        # Do nothing if the game ended or it is not the AI's turn
        if game.game_over or game.current_turn != self.ai_id:
            return None

        # Medium: depth 3, no pruning
        if difficulty == "medium":
            self.wall_limit = 8  # no pruning, so try fewer walls to stay fast
            return self._search_fixed_depth(game, depth=3, use_alpha_beta=False)
        # Hard: alpha-beta + iterative deepening
        if difficulty == "hard":
            self.wall_limit = 12
            return self._search_iterative_deepening(game)
        raise ValueError("difficulty must be easy, medium, hard, random, or greedy")


    # Baselines: pawn moves only, never walls
    def _backup_move(self, game):
     """Greedy pawn move; if the pawn cannot move, any legal wall."""
     move = self.get_baseline_move(game, "greedy")
     if move is None:
        self.wall_limit = 64  # look at every wall spot
        walls = self._generate_moves(game)
        move = walls[0] if walls else None
        self.wall_limit = 12

     return move

    def get_baseline_move(self, game, policy):
        """Return a legal pawn-only greedy or random baseline move."""
        if game.game_over or game.current_turn != self.ai_id:
            return None

        # Ask the rules engine for legal squares
        legal_moves = game.get_legal_pawn_moves(self.ai_id)
        if not legal_moves:
            return None
        # Random policy: any legal square
        if policy == "random":
            return "pawn", self.random.choice(legal_moves)
        if policy != "greedy":
            raise ValueError("policy must be random or greedy")

        # Greedy: try each square and keep the best score
        best_move = None
        best_score = -math.inf
        for destination in legal_moves:
            # Work on a copy, never on the real game
            child = self._clone(game)
            child.move_pawn(*destination)
            # Full evaluation; path length dominates it
            score = self.evaluate_state(child)
            if score > best_score:
                best_move, best_score = ("pawn", destination), score
        return best_move

    # Used by experiments.py: returns the move and the node count
    def search_fixed_depth(self, game, depth, use_alpha_beta=True):
        """Search a fixed number of plies and return (move, node_count)."""
        self.wall_limit = 12
        move = self._search_fixed_depth(game, depth, use_alpha_beta)
        return move, self.nodes_searched

    def _search_fixed_depth(self, game, depth, use_alpha_beta):
        if game.game_over or game.current_turn != self.ai_id:
            return None

        self._deadline = None
        self.nodes_searched = 0
        started = time.perf_counter()
        # All legal candidate moves, best-looking first
        moves = self._order_moves(game, self._generate_moves(game))
        if not moves:
            return None

        best_move = moves[0]
        best_score = -math.inf
        # alpha = best I can already get, beta = best the opponent can allow
        alpha, beta = -math.inf, math.inf
        # Root loop: try every AI move
        for move in moves:
            child = self._clone(game)
            self._apply_move(child, move)
            # The opponent moves next, so minimizing
            score = self._minimax(
                child,
                depth - 1,
                alpha,
                beta,
                maximizing=False,
                use_alpha_beta=use_alpha_beta,
            )
            # Keep the highest score
            if score > best_score:
                best_move, best_score = move, score
            if use_alpha_beta:
                alpha = max(alpha, best_score)

        self.last_search_stats = {
            "nodes": self.nodes_searched,
            "depth_reached": depth,
            # Real search time, used by the experiments
            "elapsed_seconds": time.perf_counter() - started,
        }
        return best_move

    def _search_iterative_deepening(self, game):
        started = time.perf_counter()

        #legal_moves = game.get_legal_pawn_moves(self.ai_id)
        if game.game_over:
            return None

        # Backup move, so there is always a legal answer if time runs out
        best_move = self._backup_move(game)
        if best_move is None:
            return None

        # # Backup move: greedy, so it is sensible even if time runs out
        # best_move = self.get_baseline_move(game, "greedy")

        # Leave time for exception unwinding and returning the completed legal move.
        # Keep a 10 ms safety margin
        search_budget = max(0.0, self.time_limit - 0.01)
        self._deadline = started + search_budget
        self.nodes_searched = 0
        depth_reached = 0

        try:
            moves = self._order_moves(game, self._generate_moves(game))
            # Iterative deepening: depth 1, then 2, then 3...
            for depth in range(1, 64):
                depth_best_move = None
                depth_best_score = -math.inf
                alpha, beta = -math.inf, math.inf
                for move in moves:
                    # Stop if out of time
                    self._check_deadline()
                    child = self._clone(game)
                    self._apply_move(child, move)
                    score = self._minimax(
                        child,
                        depth - 1,
                        alpha,
                        beta,
                        maximizing=False,
                        use_alpha_beta=True,
                    )
                    if score > depth_best_score:
                        depth_best_move, depth_best_score = move, score
                    alpha = max(alpha, depth_best_score)
                # Saved only when a whole depth finishes
                best_move = depth_best_move
                depth_reached = depth

                if depth_best_move is not None:
                  try:
                   moves.remove(depth_best_move)
                  except ValueError:
                    pass  # move wasn't in the list, ignore
                  moves.insert(0, depth_best_move)

                # # ISSUE: reorders by static score, not by the best move of the last depth
                # moves = self._order_moves(game, moves)
                
        # Time is over: keep the last finished answer
        except _SearchTimeout:
            pass
        finally:
            elapsed = time.perf_counter() - started
            self._deadline = None
            self.last_search_stats = {
                "nodes": self.nodes_searched,
                "depth_reached": depth_reached,
                "elapsed_seconds": elapsed,
            }
        return best_move

    # The recursive search
    def _minimax(self, game, depth, alpha, beta, maximizing, use_alpha_beta):
        self._check_deadline()
        self.nodes_searched += 1
        # Stop: game over or depth limit
        if game.game_over or depth == 0:
            return self.evaluate_state(game)

        moves = self._generate_moves(game)
        # Sorting only helps pruning, so Medium skips it (same result, faster)
        if use_alpha_beta:
            moves = self._order_moves(game, moves)
        if not moves:
            return self.evaluate_state(game)

        # AI's turn: take the maximum
        if maximizing:
            value = -math.inf
            for move in moves:
                child = self._clone(game)
                self._apply_move(child, move)
                value = max(
                    value,
                    self._minimax(
                        child, depth - 1, alpha, beta, False, use_alpha_beta
                    ),
                )
                # Alpha-beta (Hard only)
                if use_alpha_beta:
                    alpha = max(alpha, value)
                    # Prune: the opponent will never allow this branch
                    if alpha >= beta:
                        break
            return value

        # Opponent's turn: take the minimum
        value = math.inf
        for move in moves:
            child = self._clone(game)
            self._apply_move(child, move)
            value = min(
                value,
                self._minimax(
                    child, depth - 1, alpha, beta, True, use_alpha_beta
                ),
            )
            if use_alpha_beta:
                beta = min(beta, value)
                if alpha >= beta:
                    break
        return value

    # Pawn moves plus candidate walls
    def _generate_moves(self, game):
        moves = [("pawn", move) for move in game.get_legal_pawn_moves(game.current_turn)]
        walls_left = game.p1_walls if game.current_turn == 1 else game.p2_walls
        if walls_left <= 0:
            return moves

        for r, c in self._candidate_walls(game, self.wall_limit):
            self._check_deadline()
            for orient in ("H", "V"):
                self._check_deadline()
                # Engine rejects overlaps, crossings and walls that trap a player
                if game.is_valid_wall(r, c, orient):
                    moves.append(("wall", (r, c, orient)))
        return moves

    # Speed limit: only the wall centres nearest the opponent.
    # Limit: it may miss walls that protect the AI
    @staticmethod
    def _candidate_walls(game, limit=12):
        opponent = game.p1_pos if game.current_turn == 2 else game.p2_pos
        candidates = [
            (r, c)
            for r in range(1, 16, 2)
            for c in range(1, 16, 2)
            if abs(r - opponent[0]) <= 6 and abs(c - opponent[1]) <= 6
        ]
        return sorted(
            candidates,
            key=lambda cell: (
                abs(cell[0] - opponent[0]) + abs(cell[1] - opponent[1]),
                cell[0],
                cell[1],
            ),
        )[:limit]

    # Move ordering: good moves first makes pruning cut more
    def _order_moves(self, game, moves):
        scored = []
        for move in moves:
            self._check_deadline()
            child = self._clone(game)
            if self._apply_move(child, move):
                scored.append((self.evaluate_state(child), move))
        # AI's turn: highest score first. Opponent's turn: lowest first
        scored.sort(key=lambda item: item[0],
                    reverse=(game.current_turn == self.ai_id))
        return [move for _, move in scored]

    # Turns a move tuple into an engine call
    def _apply_move(self, game, move):
        kind, payload = move
        if kind == "pawn":
            return game.move_pawn(*payload)
        if kind == "wall":
            return game.place_wall(*payload)
        return False

    @staticmethod
    # Fast copy: new board, empty undo history. The real game is untouched
    def _clone(game):
        child = copy.copy(game)
        child.board = [row[:] for row in game.board]
        child._history = []
        child._redo_stack = []
        return child

    # Score a position from the AI's point of view (higher = better)
    def evaluate_state(self, game, ai_id=None):
        ai_id = self.ai_id if ai_id is None else ai_id
        if game.game_over:
            # A win or loss outweighs everything
            return 10000 if game.winner == ai_id else -10000

        # Pick positions, goals and walls for 'me' and 'opponent'
        ai_pos = game.p1_pos if ai_id == 1 else game.p2_pos
        opponent_pos = game.p2_pos if ai_id == 1 else game.p1_pos
        ai_goal = game.p1_goal_row if ai_id == 1 else game.p2_goal_row
        opponent_goal = game.p2_goal_row if ai_id == 1 else game.p1_goal_row
        ai_walls = game.p1_walls if ai_id == 1 else game.p2_walls
        opponent_walls = game.p2_walls if ai_id == 1 else game.p1_walls

        # BFS distances to each goal
        ai_distance = self._shortest_path_len(game.board, ai_pos, ai_goal)
        opponent_distance = self._shortest_path_len(
            game.board, opponent_pos, opponent_goal
        )
        # How many pawn moves each side has
        ai_mobility = len(game.get_legal_pawn_moves(ai_id))
        opponent_id = 1 if ai_id == 2 else 2
        opponent_mobility = len(game.get_legal_pawn_moves(opponent_id))
        # # ISSUE (small): only the AI gets a centre bonus
        # center_bonus = 1 - abs(ai_pos[1] - 8) / 16
        center_bonus = (abs(opponent_pos[1] - 8) - abs(ai_pos[1] - 8)) / 16

        return (
            # Positive when the opponent is farther from goal than the AI
            self.weights.path_difference * (opponent_distance - ai_distance)
            + self.weights.wall_difference * (ai_walls - opponent_walls)
            + self.weights.mobility * (ai_mobility - opponent_mobility)
            + self.weights.center_control * center_bonus
        )

    @staticmethod
    # BFS: the first time we reach the goal row is the shortest path
    def _shortest_path_len(board, start, goal_row):
        # Queue of (square, steps so far); index avoids removing from the front
        queue = [(start, 0)]
        visited = {start}
        index = 0
        while index < len(queue):
            (r, c), distance = queue[index]
            index += 1
            if r == goal_row:
                return distance
            # (move 2 cells to the next square) + (the wall cell in between)
            for dr, dc, wr, wc in (
                (-2, 0, -1, 0),
                (2, 0, 1, 0),
                (0, -2, 0, -1),
                (0, 2, 0, 1),
            ):
                target = (r + dr, c + dc)
                wall = (r + wr, c + wc)
                # Inside board, no wall between, not visited yet
                if (
                    0 <= target[0] < 17
                    and 0 <= target[1] < 17
                    and board[wall[0]][wall[1]] == 0
                    and target not in visited
                ):
                    visited.add(target)
                    queue.append((target, distance + 1))
        # No path (the rules never allow this)
        return 99

    def _check_deadline(self):
        # Called often; stops the search when the deadline passes
        if self._deadline is not None and time.perf_counter() >= self._deadline:
            raise _SearchTimeout