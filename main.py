"""Play Quoridor against the AI in the terminal.

Put this file next to gamelogic.py and ailogic.py, then run:  python main.py
"""
from ailogic import QuoridorAI
from gamelogic import QuoridorEngine


def show(game):
    """Draw the board. You are 1 (go to the top), the AI is 2 (go to the bottom)."""
    print("\n     " + "   ".join("123456789"))
    for r in range(17):
        line = f" {r // 2 + 1}   " if r % 2 == 0 else "     "
        for c in range(17):
            wall = game.board[r][c] == 1
            if r % 2 == 0 and c % 2 == 0:        # a square
                line += "1" if (r, c) == game.p1_pos else "2" if (r, c) == game.p2_pos else "."
            elif r % 2 == 0:                     # between left and right squares
                line += " | " if wall else "   "
            elif c % 2 == 0:                     # between upper and lower squares
                line += "-" if wall else " "
            else:                                # corner point
                line += " + " if wall else "   "
        print(line)
    print(f"Walls left -> you: {game.p1_walls}   AI: {game.p2_walls}")


def your_turn(game):
    """Ask until the player does something legal. Return False to quit."""
    while True:
        moves = game.get_legal_pawn_moves(1)
        for number, (r, c) in enumerate(moves, 1):
            print(f"  {number}) move to row {r // 2 + 1}, column {c // 2 + 1}")
        print("Type a move number, or:  w ROW COL h|v  (wall),  u (undo),  q (quit)")
        words = input("> ").lower().split()

        if words == ["q"]:
            return False
        if words == ["u"]:
            # Undo twice: the AI's move and your move
            if game.undo():
                game.undo()
            show(game)
        elif len(words) == 1 and words[0].isdecimal() and 1 <= int(words[0]) <= len(moves):
            game.move_pawn(*moves[int(words[0]) - 1])
            return True
        elif (len(words) == 4 and words[0] == "w"
              and words[1].isdecimal() and words[2].isdecimal()):
            # Wall ROW COL (1-8) is the crossing point below and right of that square
            row, col = int(words[1]), int(words[2])
            if (1 <= row <= 8 and 1 <= col <= 8
                    and game.place_wall(2 * row - 1, 2 * col - 1, words[3].upper())):
                return True
            print("That wall is not allowed.")
        else:
            print("I did not understand that.")


def main():
    level = input("Choose the AI level (easy / medium / hard): ").strip().lower()
    if level not in ("easy", "medium", "hard"):
        level = "easy"
    print("Playing against:", level)
    game = QuoridorEngine(mode="single")
    ai = QuoridorAI(ai_id=2)

    while not game.game_over:
        show(game)
        if game.current_turn == 1:
            if not your_turn(game):
                return
        else:
            print("AI is thinking...")
            move = ai.get_best_move(game, level)
            if move is None:
                print("The AI found no move. Stopping.")
                return
            kind, value = move
            if kind == "pawn":
                game.move_pawn(*value)
                print(f"AI moved to row {value[0] // 2 + 1}, column {value[1] // 2 + 1}")
            else:
                game.place_wall(*value)
                print(f"AI placed a wall: {(value[0] + 1) // 2} {(value[1] + 1) // 2} {value[2].lower()}")

    show(game)
    print("You win!" if game.winner == 1 else "The AI wins!")


if __name__ == "__main__":
    main()
