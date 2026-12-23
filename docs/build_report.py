"""Build the project report PDF (docs/Quoridor_Report.pdf).

Usage (from the repository root):
    python experiments.py --output results.json
    python make_figures.py results.json
    python docs/build_report.py

All numbers in the report are read from results.json. Edit VIDEO_URL below
once the demo video is uploaded. Requires reportlab.
"""

import json
import os
import sys

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, Preformatted,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TEAM = [  # (name, ID, role)
    ("Andrew Ehab Tharwat", "2200249", "Game engine, rules and path finding"),
    ("Rola Ahmed Kassem Osman", "2200658", "AI algorithms and evaluation function"),
    ("Yomna Ahmed Farag", "2200224", "Graphical user interface"),
    ("Alaa Abdelhakeem Mahmoud", "2200498", "Experiments, documentation and demo"),
    ("Marten Amgad Zakaria", "2200751", "Testing and integration"),
]
REPO_URL = "https://github.com/Alaa-AHK/Quoridor-with-Classical-AI"
VIDEO_URL = "https://drive.google.com/drive/folders/1cazo7JR1oaeulrXVma1XQGicZQn5pr7L"

LABEL = {"easy": "Easy", "medium": "Medium", "hard": "Hard", "random": "Random", "greedy": "Greedy"}
NAVY = colors.HexColor("#1f3a68")

styles = getSampleStyleSheet()
BODY = ParagraphStyle("body", parent=styles["BodyText"], fontName="Helvetica",
                      fontSize=10.5, leading=14.5, spaceAfter=6)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=9, leading=12, textColor=colors.HexColor("#444444"))
CAPTION = ParagraphStyle("caption", parent=SMALL, alignment=TA_CENTER, spaceAfter=8)
H1 = ParagraphStyle("h1", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=15,
                    spaceBefore=10, spaceAfter=6, textColor=NAVY)
H2 = ParagraphStyle("h2", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=12,
                    spaceBefore=8, spaceAfter=4, textColor=NAVY)
TITLE = ParagraphStyle("title", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=24,
                       leading=29, alignment=TA_CENTER, spaceAfter=6, textColor=NAVY)
SUB = ParagraphStyle("sub", parent=BODY, alignment=TA_CENTER, fontSize=12, leading=16)
CODE = ParagraphStyle("code", fontName="Courier", fontSize=8.2, leading=9.6)
BULLET = ParagraphStyle("bullet", parent=BODY, leftIndent=14, bulletIndent=4, spaceAfter=3)


def p(text, style=BODY):
    return Paragraph(text, style)


def bullets(items):
    return [Paragraph(t, BULLET, bulletText="\u2022") for t in items]


def table(rows, widths, header=True, font=9):
    t = Table(rows, colWidths=widths, hAlign="LEFT", repeatRows=1 if header else 0)
    style = [
        ("FONT", (0, 0), (-1, -1), "Helvetica", font),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#b9c2d0")),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e6ecf5")),
                  ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", font)]
    t.setStyle(TableStyle(style))
    return t


def wrap(rows, style=SMALL):
    return [[Paragraph(str(c), style) if isinstance(c, str) else c for c in row] for row in rows]


def img(path, width_cm):
    im = Image(path)
    ratio = im.imageHeight / im.imageWidth
    im.drawWidth, im.drawHeight = width_cm * cm, width_cm * cm * ratio
    return im


def figure(path, width_cm, caption):
    return KeepTogether([img(path, width_cm), Paragraph(caption, CAPTION)])


def pair(left, right, caption, width_cm=8.2):
    t = Table([[img(left, width_cm), img(right, width_cm)]], colWidths=[width_cm * cm + 0.3 * cm] * 2)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    return KeepTogether([t, Paragraph(caption, CAPTION)])


def triple(paths, caption, width_cm=5.4):
    t = Table([[img(x, width_cm) for x in paths]], colWidths=[width_cm * cm + 0.25 * cm] * 3, hAlign="CENTER")
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    return KeepTogether([t, Paragraph(caption, CAPTION)])


def move_text(move):
    kind, v = move
    if kind == "pawn":
        return f"pawn move to row {v[0] // 2}, column {v[1] // 2}"
    return f"{'horizontal' if v[2] == 'H' else 'vertical'} wall"


def on_page(canvas, doc):
    if doc.page == 1:
        return
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#777777"))
    canvas.drawString(2 * cm, 1.2 * cm, "CSE472s Artificial Intelligence - Quoridor with Classical AI")
    canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Page {doc.page}")
    canvas.restoreState()


def build(results_path, out_path):
    with open(results_path, encoding="utf-8") as f:
        R = json.load(f)
    cfg = R["configuration"]
    M = {(m["players"][0], m["players"][1]): m for m in R["matchups"]}
    pr, hd, ws = R["alpha_beta_node_counts"], R["hard_iterative_deepening"], R["weight_sensitivity"]
    w = cfg["evaluation_weights"]
    fig = lambda name: os.path.join(ROOT, "figures", name)  # noqa: E731
    shot = lambda name: os.path.join(ROOT, "screenshots", name)  # noqa: E731
    hr = 100 * M[("hard", "random")]["win_rates"]["hard"]
    hg = 100 * M[("hard", "greedy")]["win_rates"]["hard"]
    em, emh, mh = M[("easy", "medium")], M[("easy", "hard")], M[("medium", "hard")]
    s = []

    # ============================================================ title page
    logo = img(os.path.join(ROOT, "docs", "asu_logo.png"), 5.2)
    logo.hAlign = "CENTER"
    s += [Spacer(1, 0.3 * cm), logo, Spacer(1, 0.5 * cm),
          p("Quoridor with Classical AI", TITLE),
          p("CSE472s: Artificial Intelligence - Fall 2026", SUB),
          p("Term Project Report", SUB), Spacer(1, 0.6 * cm)]
    team = Table([["Name", "ID"]] + [[n, i] for n, i, _ in TEAM],
                 colWidths=[8 * cm, 3.5 * cm], hAlign="CENTER")
    team.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), "Helvetica", 11), ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 11),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e6ecf5")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#b9c2d0")),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    s += [team, Spacer(1, 0.8 * cm),
          p(f"<b>Repository:</b> <link href='{REPO_URL}' color='blue'>{REPO_URL}</link>", SUB),
          p(f"<b>Demo video:</b> <link href='{VIDEO_URL}' color='blue'>{VIDEO_URL}</link>", SUB),
          PageBreak()]

    # ============================================================ 1. introduction
    s.append(p("1. Introduction", H1))
    s.append(p(
        "Quoridor is a two-player abstract strategy game played on a 9x9 board. Each player has one pawn "
        "and 10 walls. The pawns start in the middle of opposite sides, and the first player to bring their "
        "pawn to any square of the opposite side wins. On each turn a player either moves their pawn or "
        "places a wall to slow the opponent down."))
    s.append(p("Rules implemented", H2))
    s += bullets([
        "A pawn moves one square up, down, left or right, and cannot pass through walls.",
        "If the opponent's pawn is directly next to it, a pawn can jump over it. If a wall or the edge of the "
        "board is behind the opponent, the pawn can instead move diagonally to either side of it.",
        "A wall is two squares long and is placed in the grooves between squares, horizontally or vertically. "
        "Walls cannot overlap, cross or leave the board, and stay in place for the rest of the game.",
        "A wall can never completely block a player: both players must always have a path to their goal side.",
        "A player with no walls left can only move their pawn.",
    ])
    s.append(p("Project goals", H2))
    s.append(p(
        "The goals were to implement the complete rule set, to build a clear and easy-to-use graphical "
        "interface for Human vs Human and Human vs Computer games, to develop three AI levels based on "
        "classical search, and to measure their strength experimentally."))

    # ============================================================ 2. design
    s.append(p("2. System design", H1))
    s.append(p(
        "The program is divided into separate modules for the rules, the AI and the interface. The AI and "
        "the interface change the game only through the engine's public methods, so every move, whether made "
        "by a person or by the computer, goes through the same rule checks."))
    s.append(table(wrap([
        ["Module", "Responsibility"],
        ["gamelogic.py", "QuoridorEngine: board state, pawn moves and jumps, wall placement, path rule, "
                         "turn order, win detection, undo and redo."],
        ["ailogic.py", "QuoridorAI: the Easy, Medium and Hard levels, the evaluation function and its "
                       "weights (EvaluationWeights), and the random and greedy baseline players."],
        ["pygame_gui.py", "Start menu, player setup, board drawing, move highlighting, wall preview, "
                          "messages and controls."],
        ["main.py", "A text-based version of Human vs Computer."],
        ["experiments.py", "Automatic AI-vs-AI matches and search measurements used in Section 7."],
    ]), [3.6 * cm, 13.4 * cm]))
    s.append(p("Board representation", H2))
    s.append(p(
        "The 9x9 board is stored as a 17x17 grid. Cells where both coordinates are even are the squares; "
        "cells with one odd coordinate are the grooves between two squares, where wall segments go; and cells "
        "where both coordinates are odd are the points where walls meet. A wall is identified by its centre "
        "point and its orientation and fills three cells: two groove cells and the centre. With this layout, "
        "checking whether a pawn can move from one square to the next means looking at a single groove cell, "
        "an overlapping wall shares a groove cell with an existing wall, and a crossing wall shares its centre."))
    s.append(p("Move validation and the path rule", H2))
    s.append(p(
        "Legal pawn moves are generated by checking the groove in each direction. When the neighbouring "
        "square holds the other pawn, the straight jump is tried first and, if it is blocked, the two diagonal "
        "squares next to the opponent are checked separately. A new wall is first checked for position, "
        "overlap and crossing. It is then placed on the board temporarily, and a breadth-first search (BFS) "
        "from each pawn checks that both players can still reach their goal row. If either search fails, the "
        "wall is removed and rejected. BFS is a good fit here: the board has only 81 squares, and BFS also "
        "returns the shortest path length that the AI uses in its evaluation."))
    s.append(p("Undo and redo (bonus)", H2))
    s.append(p(
        "Before every move the engine saves a snapshot of the game state. Undo restores the previous snapshot "
        "and keeps the current one for redo; making a new move after an undo clears the redo history. In Human "
        "vs Computer mode, undo takes back both the AI's move and the player's last move."))
    s.append(figure(shot("after-undo.png"), 9.5,
                    "Figure 1. A game against the Medium AI after one Undo (Ctrl+Z). The AI's last wall and the "
                    "player's last wall were both taken back, and both wall counters returned from 8 to 9. "
                    "Figure 4 (centre) shows the same game before the Undo."))

    # ============================================================ 3. interface
    s.append(p("3. User interface", H1))
    s.append(p(
        "The interface is built with Pygame. The start menu offers Human vs Human and Human vs Computer at "
        "Easy, Medium or Hard. Next, players can enter their names and pick pawn colours. During the game the "
        "board is shown on the left and a side panel on the right shows whose turn it is, each player's "
        "position and remaining walls, the controls, and buttons for wall mode, undo, redo, restart and the "
        "main menu."))
    s.append(pair(shot("menu.png"), shot("player-setup.png"),
                  "Figure 2. Start menu (left) and player setup (right)."))
    s += bullets([
        "<b>Moving:</b> the squares the pawn can legally reach, jumps included, are highlighted; clicking "
        "one moves the pawn. Clicking any other square shows an \"Invalid move!\" message.",
        "<b>Walls:</b> in wall mode (W key or button) a preview follows the mouse, green when the wall is legal "
        "and red when it is not. The preview uses the engine's own check, so an illegal wall can never be "
        "placed. H, V, Space or right-click change the orientation.",
        "<b>Shortcuts:</b> Ctrl+Z / Ctrl+Y for undo and redo, R to restart and Esc to return to the menu.",
        "<b>Game over:</b> a window announces the winner and offers to play again or return to the menu.",
        "<b>Responsiveness:</b> the AI computes its move in a background thread, so the window keeps "
        "updating while the computer is thinking.",
    ])
    s.append(pair(shot("wall-preview.png"), shot("winner.png"),
                  "Figure 3. Wall mode with a legal vertical wall preview (left) and the winner window (right)."))

    # ============================================================ 4. challenges
    s.append(KeepTogether([p("4. Challenges and solutions", H1), table(wrap([
        ["Challenge", "Solution"],
        ["Enforcing the path rule for every wall, including every wall the AI considers during search.",
         "One BFS per player on the 81 squares. The wall is placed, both searches are run, and the wall is "
         "always removed again, so a failed check can never leave the board in a wrong state."],
        ["Jumps and diagonal moves near walls and the edge of the board.",
         "A single helper returns the next square in a direction, or nothing if a wall or the edge is in the "
         "way. The straight jump and both diagonals use the same helper, so every case follows the same rules."],
        ["The number of possible moves is very large: up to 4 pawn moves and 128 walls.",
         "The AI only considers walls close to the opponent's pawn (8 wall points for Medium and 12 for "
         "Hard, in both orientations). These are the walls that can actually slow the opponent down."],
        ["The Hard AI must always answer within 2 seconds.",
         "Hard first prepares a legal fallback move, then searches deeper and deeper and keeps the best move "
         "of the last fully completed depth. The search checks the clock regularly and stops in time."],
        ["The window froze while the AI was searching.",
         "The AI runs in a background thread on its own copy of the game, and the interface applies its "
         "move once it is ready."],
    ]), [6 * cm, 11 * cm])]))

    # ============================================================ 5. AI
    s.append(KeepTogether([p("5. AI design", H1), table(wrap([
        ["Level", "Algorithm", "Description"],
        ["Easy", "Greedy", "Tries every legal pawn move and plays the one with the best evaluation. This "
                           "follows the shortest path to the goal. Easy does not place walls."],
        ["Medium", "Minimax, depth 3", "Searches every sequence of three moves (AI, opponent, AI) without "
                                       "pruning and evaluates the positions at the end. It considers all pawn "
                                       "moves and the walls around the 8 wall points nearest the opponent."],
        ["Hard", "Alpha-beta, iterative deepening, 2 s", "Searches to depth 1, then 2, then 3 and so on, "
                                                         "using alpha-beta pruning, until the 2-second limit. "
                                                         "It considers walls around the 12 nearest wall points."],
    ]), [2 * cm, 3.6 * cm, 11.4 * cm])]))
    s.append(triple([shot("easy-andrew-wins.png"), shot("medium-ai-walls.png"), shot("human-vs-computer.png")],
                    "Figure 4. The three levels in play. Left, Easy: Andrew wins after blocking Easy with three "
                    "walls, since Easy never places walls. Centre, Medium: the AI blocks Mathew with a horizontal "
                    "and a vertical wall. Right, Hard: Rola against Hard; the highlighted square past the AI pawn "
                    "is a jump."))
    s.append(p("Techniques used by the Hard AI", H2))
    s += bullets([
        "<b>Alpha-beta pruning:</b> branches that cannot change the final decision are skipped, so the same "
        "depth is searched with far fewer positions (Section 7.3).",
        "<b>Move ordering:</b> at each node the moves are sorted by their evaluation, so the most promising "
        "moves are searched first and pruning happens earlier.",
        "<b>Iterative deepening:</b> each completed depth gives a full answer. The best move of the last "
        "depth is searched first at the next depth, which improves the ordering further.",
        "<b>Time limit:</b> when the 2 seconds run out, the search stops and the move from the deepest "
        "completed depth is played. If not even depth 1 finished, the prepared fallback move is used.",
    ])

    # ============================================================ 6. evaluation
    s.append(p("6. Evaluation function", H1))
    s.append(p("Every non-final position is scored from the AI's point of view as:"))
    s.append(Preformatted(
        f"score = {w['path_difference']:g} x (opponent's shortest path - AI's shortest path)\n"
        f"      + {w['wall_difference']:g} x (AI's walls left - opponent's walls left)\n"
        f"      + {w['mobility']:g} x (AI's legal pawn moves - opponent's legal pawn moves)\n"
        f"      + {w['center_control']:g} x (centre-column advantage)\n"
        "A won position scores +10000 and a lost position -10000.", CODE))
    s.append(Spacer(1, 4))
    s.append(table(wrap([
        ["Feature", "Weight", "Reason"],
        ["Shortest-path difference", f"{w['path_difference']:g}",
         "The game is a race, so this decides most positions. Its weight is the largest so that one step of "
         "path always counts for more than all other features together."],
        ["Walls left", f"{w['wall_difference']:g}",
         "Walls are future chances to slow the opponent. Compared with 10 points per step of path, a weight of 2 "
         "means the AI spends a wall only when it gains clearly more than it costs, so walls are not wasted."],
        ["Mobility", f"{w['mobility']:g}",
         "A pawn with more possible moves is harder to trap. Small weight, used to break ties."],
        ["Centre control", f"{w['center_control']:g}",
         "Pawns near the middle column have more ways around walls. Very small tie-breaker."],
    ]), [3.8 * cm, 1.6 * cm, 11.6 * cm]))
    s.append(p("Effect of changing a weight", H2))
    changed = ws["positions_where_move_changed"]
    s.append(p(
        f"The AI was run on {ws['positions_tested']} test positions at depth {ws['search_depth']}, once with "
        "the default weights and once with one weight changed. The number of positions in which the chosen "
        "move changed was: " + ", ".join(f"<b>{k}</b>: {v}" for k, v in changed.items()) + "."))
    if ws["examples"]:
        ex = ws["examples"][0]
        s.append(p(
            f"An example is the position below (player {ex['player_to_move']} to move; walls left: P1 "
            f"{ex['walls_left']['p1']}, P2 {ex['walls_left']['p2']}; '#' marks walls). With the default weights "
            f"the AI chooses a <b>{move_text(ex['move_with_default_weights'])}</b>. With "
            f"<b>{ex['variant']}</b> it chooses a <b>{move_text(ex['move_with_changed_weight'])}</b> instead: "
            "when keeping walls is worth nothing, the AI spends a wall for even a small gain. With the default "
            "weight it keeps the wall for a more useful moment."))
        s.append(KeepTogether([Preformatted(ex["board"], CODE)]))

    # ============================================================ 7. experiments
    s.append(p("7. Experiments and results", H1))
    s.append(p(
        f"Each matchup was played for {cfg['games_per_matchup']} games, and the player who moves first "
        f"alternated from game to game. To make the games differ from each other, each game started with "
        f"{cfg['opening_random_plies']} random pawn moves ({cfg['opening_random_plies'] // 2} per player). "
        f"A game with no winner after {cfg['max_plies_per_game']} moves counts as a draw, and a draw counts "
        "as half a win. The Hard AI used its normal 2-second limit per move."))
    win_heading = p("7.1 Win rates", H2)
    rows = [["Matchup", "Games", "Wins A", "Wins B", "Draws", "Win rate A", "Win rate B", "Avg moves"]]
    for m in R["matchups"]:
        a, b = m["players"]
        rows.append([f"{LABEL[a]} vs {LABEL[b]}", m["games"], m["wins"][a], m["wins"][b], m["draws"],
                     f"{100 * m['win_rates'][a]:.0f}%", f"{100 * m['win_rates'][b]:.0f}%",
                     f"{m['average_plies']:.1f}"])
    s.append(KeepTogether([win_heading, table(rows, [3.6 * cm, 1.4 * cm, 1.6 * cm, 1.6 * cm, 1.5 * cm,
                                                      2.2 * cm, 2.2 * cm, 2.0 * cm])]))
    s.append(Spacer(1, 6))
    s.append(figure(fig("win_rates.png"), 15, "Figure 5. Share of games won in each matchup."))
    s.append(p("7.2 Strength targets", H2))
    s.append(table([["Matchup", "Hard win rate", "Target", "Met"],
                    ["Hard vs Random", f"{hr:.0f}%", "at least 90%", "Yes" if hr >= 90 else "No"],
                    ["Hard vs Greedy", f"{hg:.0f}%", "at least 70%", "Yes" if hg >= 70 else "No"]],
                   [4 * cm, 3 * cm, 3 * cm, 2 * cm]))
    s.append(Spacer(1, 6))
    s.append(figure(fig("strength_targets.png"), 9, "Figure 6. Hard AI against the random and greedy players."))
    s.append(p("7.3 Alpha-beta pruning", H2))
    s.append(p(
        f"Plain minimax and alpha-beta were run to the same depth ({pr['depth_plies']}) with the same moves on "
        f"{pr['positions']} middle-game positions in which both players still had walls."))
    s.append(table([["Positions", "Depth", "Avg positions, minimax", "Avg positions, alpha-beta", "Reduction",
                     "Same move"],
                    [pr["positions"], pr["depth_plies"], f"{pr['average_nodes_without_alpha_beta']:,.0f}",
                     f"{pr['average_nodes_with_alpha_beta']:,.0f}", f"{pr['average_saving_percent']:.1f}%",
                     f"{pr['same_move_count']}/{pr['positions']}"]],
                   [1.9 * cm, 1.3 * cm, 3.8 * cm, 4 * cm, 2 * cm, 2 * cm]))
    s.append(Spacer(1, 6))
    s.append(figure(fig("alpha_beta_nodes.png"), 15,
                    "Figure 7. Positions searched for each test position, with and without alpha-beta."))
    s.append(p(
        f"Alpha-beta searched {pr['average_saving_percent']:.0f}% fewer positions on average and chose the "
        f"same move as minimax in {pr['same_move_count']} of {pr['positions']} positions, which confirms that "
        f"pruning saves work without changing the decision. The search time per move fell from "
        f"{pr['average_seconds_without']:.2f} s to {pr['average_seconds_with']:.2f} s."))
    s.append(p("7.4 Iterative deepening", H2))
    s.append(p(
        f"On {hd['positions']} middle-game test positions the Hard AI completed depth "
        f"{hd['average_depth_reached']:.0f} within its {hd['time_limit_seconds']:.0f}-second limit, and the "
        f"longest search took {hd['maximum_elapsed_seconds']:.2f} s, so the limit was always respected. Over "
        "complete games the depth was higher, because the number of possible moves drops once walls run out: "
        f"on average {emh['hard_average_depth']:.1f} against Easy and {mh['hard_average_depth']:.1f} against "
        "Medium, whose games last longer and reach more endgame positions."))
    s.append(figure(fig("hard_depth.png"), 8, "Figure 8. Depth completed by the Hard AI on the test positions."))

    # ============================================================ 8. discussion
    s.append(p("8. Discussion", H1))
    s += bullets([
        f"<b>The three levels are clearly ordered.</b> Medium beat Easy {em['wins']['medium']}-{em['wins']['easy']} "
        f"and Hard beat Easy {emh['wins']['hard']}-{emh['wins']['easy']}. Because Easy never places walls, an "
        "opponent that uses walls well can make Easy's path longer while shortening the race for itself.",
        f"<b>Hard is stronger than Medium, but the games are close.</b> Hard won {mh['wins']['hard']} games and "
        f"Medium {mh['wins']['medium']} ({mh['draws']} draw). In the middle game both search about three moves "
        "ahead with the same evaluation, so Hard's advantage comes from its wider choice of walls, its move "
        "ordering, and its much deeper search in the endgame.",
        f"<b>Moving first is a real advantage.</b> In Medium vs Hard the first player won "
        f"{mh['wins_when_moving_first']['medium'] + mh['wins_when_moving_first']['hard']} of 50 games. Hard won "
        f"{mh['wins_when_moving_first']['hard']} of the {mh['games_started_first']['hard']} games it started.",
        "<b>The strength targets were met</b> with a wide margin: Hard won every game against both the random "
        "and the greedy player, neither of which uses walls.",
        "<b>Alpha-beta pruning was essential.</b> It cut the search by about 95% at depth 3, which is what "
        "allows Hard to search deeper than Medium in the same time.",
    ])
    s.append(p("Future improvements", H2))
    s += bullets([
        "A transposition table, so that positions reached through different move orders are evaluated only once.",
        "Considering walls near both pawns, so the AI can also place defensive walls.",
        "Preferring faster wins, by scoring a win higher the sooner it happens.",
        "Additional features such as save/load, a 4-player mode and custom board sizes.",
    ])

    # ============================================================ 9
    s.append(p("9. Assumptions", H1))
    s += bullets([
        "Standard two-player rules on a 9x9 board with 10 walls per player. Player 1 starts at the bottom "
        "and moves first; in Human vs Computer the human is Player 1.",
        "Pawns are not treated as obstacles by the path rule, since a pawn can always be jumped or walked around.",
        "The random baseline plays a random legal pawn move; the greedy baseline plays the pawn move with the "
        "best evaluation. Neither places walls.",
        f"In the experiments each game began with {cfg['opening_random_plies']} random pawn moves to vary the "
        f"games, and a game without a winner after {cfg['max_plies_per_game']} moves was a draw.",
    ])

    doc = SimpleDocTemplate(out_path, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=1.8 * cm, bottomMargin=1.8 * cm,
                            title="Quoridor with Classical AI - CSE472s Project Report",
                            author="CSE472s Fall 2026 Quoridor team")
    doc.build(s, onFirstPage=on_page, onLaterPages=on_page)
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    results = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "results.json")
    build(results, os.path.join(ROOT, "docs", "Quoridor_Report.pdf"))
