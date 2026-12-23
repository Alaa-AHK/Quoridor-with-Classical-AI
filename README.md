# Quoridor with Classical AI

CSE472s Artificial Intelligence, Fall 2026, Ain Shams University: term project.

A complete two-player **Quoridor** game in Python with a **Pygame** interface and a computer opponent built on classical search: greedy play, minimax, and alpha-beta pruning with iterative deepening.

![Human vs Human game](screenshots/human-vs-human.png)

**Demo video:** [Watch on Google Drive](https://drive.google.com/drive/folders/1cazo7JR1oaeulrXVma1XQGicZQn5pr7L)

## The game

Quoridor is played on a 9×9 board. Each player has one pawn and 10 walls. The goal is to be the first to move your pawn to any square on the opposite side of the board.

On your turn you either:
- **move your pawn** one square up, down, left or right. If the other pawn is next to you, you can jump over it. If a wall or the board edge blocks the jump, you can step diagonally around it instead.
- **place a wall** two squares long between squares to slow your opponent down. Walls cannot overlap or cross, and cannot be moved once placed.

A wall may **never cut a player off completely** from their goal. The game checks this with a breadth-first search (BFS) before accepting any wall.

## Features

- Human vs Human (same computer) and Human vs Computer
- Three AI levels: **Easy**, **Medium** and **Hard**, chosen in the start menu
- Highlighted legal moves, and a live wall preview: green if the wall is legal, red if not
- Turn indicator, walls left for each player, invalid-move messages and a winner announcement
- Undo / redo, restart and return to menu
- Optional player names and pawn colors
- The AI thinks in a background thread, so the window never freezes
- Reproducible experiments with charts (`experiments.py`, `make_figures.py`)

## Screenshots

| Start menu | Player setup |
|---|---|
| ![Start menu](screenshots/menu.png) | ![Player setup](screenshots/player-setup.png) |
| **Wall placement preview** | **Human vs Computer (Hard)** |
| ![Wall preview](screenshots/wall-preview.png) | ![Human vs Computer](screenshots/human-vs-computer.png) |
| **Human vs Human** | **Winner announcement** |
| ![Human vs Human](screenshots/human-vs-human.png) | ![Winner](screenshots/winner.png) |
| **Andrew wins against Easy** | **Medium AI blocking with walls** |
| ![Andrew wins against Easy](screenshots/easy-andrew-wins.png) | ![Medium AI walls](screenshots/medium-ai-walls.png) |
| **After pressing Undo** | |
| ![After undo](screenshots/after-undo.png) | |

## Installation

You need **Python 3.8 or newer**.

```powershell
git clone https://github.com/Alaa-AHK/Quoridor-with-Classical-AI.git
cd Quoridor-with-Classical-AI
python -m pip install -r requirements.txt
```

> **Python 3.14:** the standard `pygame` package has no Windows installer for 3.14 yet, so `pip install pygame` tries to compile it and fails with a `distutils.msvccompiler` error. `requirements.txt` installs **`pygame-ce`** (the community edition, same `import pygame`) on 3.14 automatically. To install by hand: `python -m pip install pygame-ce matplotlib`.

## Running the game

```powershell
python pygame_gui.py
```

Pick a mode in the start menu: **Human vs Human**, or **vs AI** at Easy, Medium or Hard. You can then enter player names and colors, or skip that screen. In Human vs Computer you are Player 1 (you start at the bottom and move first).

A terminal version against the AI is also included: `python main.py`.

## Controls

| Input | Action |
|---|---|
| Left-click a highlighted square | Move your pawn |
| `W` or the **Wall mode** button | Turn wall mode on or off |
| `H` / `V` or the **Horiz** / **Vert** buttons | Choose a horizontal or vertical wall |
| `Space` or right-click | Switch the wall orientation |
| Left-click on the board in wall mode | Place the previewed wall |
| `Ctrl+Z` / `Ctrl+Y` or **Undo** / **Redo** | Undo / redo a move |
| `R` or **Restart** | Restart the game |
| `Esc` or **Main menu** | Back to the start menu |

## Project structure

```text
gamelogic.py        Game engine: board, pawn moves and jumps, walls, BFS path rule, undo/redo
ailogic.py          AI: Easy / Medium / Hard, evaluation function, random and greedy baselines
pygame_gui.py       Pygame interface: menu, board, highlighting, wall preview, messages
main.py             Terminal version (Human vs AI)
experiments.py      Runs all experiments of the report and saves results.json
make_figures.py     Builds the charts and tables in figures/ from results.json
results.json        Results of the full experiment run
figures/            Charts and tables used in the report
screenshots/        Screenshots used in this README
docs/               Project report (PDF) and the script that builds it
```

The rules (`gamelogic.py`), the AI (`ailogic.py`) and the interface (`pygame_gui.py`) are separate. The AI and the GUI only change the game through the engine's public methods, so every move goes through the same rule checks.

## How the AI works

| Level | Algorithm |
|---|---|
| **Easy** | Greedy: tries every legal pawn move and plays the one with the best evaluation, which follows the shortest path to the goal. |
| **Medium** | Minimax with a fixed depth of 3 (AI, opponent, AI), no pruning. |
| **Hard** | Minimax with alpha-beta pruning and iterative deepening under a 2-second limit per move. It uses move ordering, tries the previous depth's best move first, and always has a legal fallback move ready. |

All levels use the same hand-designed evaluation function (the weights are in `EvaluationWeights` in `ailogic.py`):

```text
score = 10   × (opponent shortest path − AI shortest path)
      + 2    × (AI walls left − opponent walls left)
      + 0.25 × (AI legal pawn moves − opponent legal pawn moves)
      + 0.1  × centre-column advantage
```

To keep the search fast enough in Python, the AI only considers walls near the opponent's pawn: the 8 closest wall points for Medium and 12 for Hard, in both orientations.

## Experiments

```powershell
python experiments.py --smoke                            # quick check, about 2 minutes
python experiments.py --output results.json --jobs 2      # full run, about 1 hour on 2 cores
python make_figures.py results.json                      # charts and tables in figures/
```

The full run measures what Section 3.5 of the assignment asks for:
- **Win rates:** Easy vs Medium, Easy vs Hard and Medium vs Hard, 50 games each. Who moves first alternates every game.
- **Strength targets:** Hard vs a random player (target ≥ 90%) and Hard vs a greedy player (target ≥ 70%), 50 games each.
- **Alpha-beta pruning:** nodes searched with and without alpha-beta at the same depth (3) on 20 mid-game positions.
- **Iterative deepening:** the average depth Hard completes within 2 seconds, on 20 positions.
- **Weight sensitivity:** positions where changing one evaluation weight changes the AI's move.

Easy, Medium and the greedy baseline are deterministic. Without variation, 50 games would just repeat the same 2 games. So every game starts with 4 random pawn moves (2 per player), chosen with a fixed seed: the games differ, but the whole run can be repeated exactly. A game with no winner after 300 plies counts as a draw.

### Results

| Matchup (50 games each) | Result | Win rate |
|---|---|---|
| Easy vs Medium | Easy 0 – 50 Medium | Easy 0% / Medium 100% |
| Easy vs Hard | Easy 0 – 50 Hard | Easy 0% / Hard 100% |
| Medium vs Hard | Medium 20 – 29 Hard, 1 draw | Medium 41% / Hard 59% |
| Hard vs Random | Hard 50 – 0 Random | Hard 100% / Random 0% |
| Hard vs Greedy | Hard 50 – 0 Greedy | Hard 100% / Greedy 0% |

- **Strength targets:** Hard beat Random in **100%** of games (target 90%) and Greedy in **100%** (target 70%). Both targets were met.
- **Alpha-beta pruning (depth 3, 20 positions):** on average 13,403 nodes without pruning vs 706 with it, **94.7% fewer**, with the same move chosen in 20/20 positions.
- **Iterative deepening:** Hard completed an average depth of **3.00** within 2 s on the benchmark positions (longest search 1.99 s). Over whole games it averaged 6.4 plies against Medium, because the search gets much deeper once walls run out.
- **Medium vs Hard** is the close matchup: whoever moved first won 36 of the 50 games.


![Win rates](figures/win_rates.png)

![Alpha-beta node counts](figures/alpha_beta_nodes.png)

The full analysis is in the [project report](docs/Quoridor_Report.pdf).

## Team

| Name | ID | Responsibility |
|---|---|---|
| Andrew Ehab Tharwat | 2200249 | Game engine, rules and path finding (`gamelogic.py`) |
| Rola Ahmed Kassem Osman | 2200658 | AI algorithms and evaluation function (`ailogic.py`, `main.py`) |
| Yomna Ahmed Farag | 2200224 | Graphical user interface (`pygame_gui.py`) |
| Alaa Abdelhakeem Mahmoud | 2200498 | Experiments, documentation and demo video |
| Marten Amgad Zakaria | 2200751 | Testing and integration |

## References

- [Quoridor official rules (Gigamic)](https://en.gigamic.com/)
- [Quoridor on BoardGameGeek](https://boardgamegeek.com/boardgame/624/quoridor)
- S. Russell and P. Norvig, *Artificial Intelligence: A Modern Approach*, 4th ed.: adversarial search and alpha-beta pruning
- [Pygame](https://www.pygame.org/docs/) and [pygame-ce](https://pyga.me/docs/) documentation
