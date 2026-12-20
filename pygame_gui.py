"""Pygame Graphical User Interface for Quoridor (CSE472s Fall 2026).

Features a Neon Arcade visual theme with optional player customization,
smooth pawn glide animations, cached per-pixel radial glows, path-aware
wall previews, mouse-only and keyboard controls, and a thread-safe
non-blocking AI worker so the interface stays responsive while the AI thinks.
"""

import copy
from dataclasses import dataclass, field
import math
import random
import sys
import threading
import time

import pygame
try:
    from pygame import gfxdraw
except ImportError:
    gfxdraw = None

from ailogic import QuoridorAI
try:
    from gamelogic import QuoridorEngine
except ImportError:
    from gameLogic import QuoridorEngine

# ---------------------------------------------------------------------------
# Board & Window Geometry
# ---------------------------------------------------------------------------
CELL_SIZE = 58
GAP_SIZE = 12
MARGIN = 34
SIDEBAR_W = 254


def _build_offsets():
    """Compute pixel offsets for each index in the 17x17 logical grid."""
    offsets = [0] * 17
    for i in range(1, 17):
        prev_size = CELL_SIZE if (i - 1) % 2 == 0 else GAP_SIZE
        offsets[i] = offsets[i - 1] + prev_size
    return offsets


OFFSETS = _build_offsets()
BOARD_PX = OFFSETS[16] + CELL_SIZE
WIN_W = MARGIN * 2 + BOARD_PX + SIDEBAR_W
WIN_H = MARGIN * 2 + BOARD_PX

# ---------------------------------------------------------------------------
# Neon Arcade Color Palette
# ---------------------------------------------------------------------------
C_BG = (10, 13, 24)
C_BOARD_BG = (16, 20, 36)
C_BOARD_BORDER = (52, 72, 120)
C_CELL = (24, 30, 52)
C_CELL_HOVER = (34, 44, 76)
C_CELL_BORDER = (46, 60, 96)

C_P1 = (255, 58, 132)         # Neon Magenta / Coral (default Player 1)
C_P2 = (0, 220, 255)          # Neon Cyan (default Player 2 / AI)
C_P2_TEXT = (100, 236, 255)

C_HIGHLIGHT = (72, 255, 168)  # Neon Mint for legal moves
C_WALL_PLACED = (255, 196, 46)
C_WALL_CORE = (255, 238, 170)
C_WALL_GHOST = (72, 255, 168)
C_WALL_BAD = (255, 58, 88)
C_WALL_MODE = (255, 202, 58)

C_SIDEBAR_BG = (14, 18, 32)
C_SIDEBAR_DIV = (40, 52, 84)
C_TEXT_MAIN = (238, 244, 255)
C_TEXT_DIM = (128, 144, 178)

C_BTN_BG = (24, 31, 54)
C_BTN_HOVER = (36, 48, 82)
C_BTN_TEXT = (232, 240, 255)

C_WIN_BG = (16, 48, 42)
C_WIN_TEXT = (110, 255, 190)
C_ERROR_TEXT = (255, 92, 118)

# The 4 selectable neon pawn colors used across the app
NEON_PAWN_COLORS = [
    ("Magenta", C_P1),
    ("Cyan", C_P2),
    ("Mint", C_HIGHLIGHT),
    ("Gold", C_WALL_PLACED),
]

FONT_TITLE = 44
FONT_BIG = 26
FONT_MED = 18
FONT_SMALL = 14
FPS = 60

# Shared caches to avoid per-frame SRCALPHA surface allocation churn
_RADIAL_GLOW_CACHE = {}
_RECT_GLOW_CACHE = {}
_OVERLAY_SURFACE = None
_VEIL_SURFACE = None


# ---------------------------------------------------------------------------
# Coordinate Conversion Helpers (17x17 logical grid <-> screen pixels)
# ---------------------------------------------------------------------------
def logical_to_screen(row, col):
    return MARGIN + OFFSETS[col], MARGIN + OFFSETS[row]


def logical_size(row_or_col):
    return CELL_SIZE if row_or_col % 2 == 0 else GAP_SIZE


def cell_center(row, col):
    sx, sy = logical_to_screen(row, col)
    return sx + CELL_SIZE // 2, sy + CELL_SIZE // 2


def screen_to_logical(px, py):
    bx = px - MARGIN
    by = py - MARGIN
    if bx < 0 or by < 0 or bx >= BOARD_PX or by >= BOARD_PX:
        return None
    col = _find_logical_index(bx)
    row = _find_logical_index(by)
    if col is None or row is None:
        return None
    return row, col


def _find_logical_index(pixel_offset):
    for i in range(17):
        size = CELL_SIZE if i % 2 == 0 else GAP_SIZE
        if OFFSETS[i] <= pixel_offset < OFFSETS[i] + size:
            return i
    return None


def get_clicked_pawn_cell(mouse_pos):
    result = screen_to_logical(mouse_pos[0], mouse_pos[1])
    if result is None:
        return None
    row, col = result
    if row % 2 == 0 and col % 2 == 0:
        return row, col
    return None


def get_hovered_wall_center(mouse_pos):
    result = screen_to_logical(mouse_pos[0], mouse_pos[1])
    if result is None:
        return None
    row, col = result
    if row % 2 == 0:
        row = max(1, row - 1)
    if col % 2 == 0:
        col = max(1, col - 1)
    if not (1 <= row <= 15 and 1 <= col <= 15):
        return None
    return row, col


def is_wall_legal_preview(game, wall_row, wall_col, orientation):
    """Use the exact same path-aware validation as QuoridorEngine."""
    return game.is_valid_wall(wall_row, wall_col, orientation)


# ---------------------------------------------------------------------------
# Color & Cached Glow Drawing Primitives
# ---------------------------------------------------------------------------
def _lighten(colour, amount):
    return tuple(min(255, c + amount) for c in colour)


def _mix(c1, c2, t):
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))


def _get_overlay_surface():
    """Return a reusable full-window transparent surface, cleared to empty."""
    global _OVERLAY_SURFACE
    if _OVERLAY_SURFACE is None:
        _OVERLAY_SURFACE = pygame.Surface((WIN_W, WIN_H), pygame.SRCALPHA)
    _OVERLAY_SURFACE.fill((0, 0, 0, 0))
    return _OVERLAY_SURFACE


def _get_rect_glow_surface(w, h, border_radius, glow_size, glow_colour):
    """Build and cache the outer glow halo for a rounded rectangle."""
    key = (w, h, border_radius, glow_size, glow_colour)
    cached = _RECT_GLOW_CACHE.get(key)
    if cached is not None:
        return cached

    pad = glow_size * 2
    surf = pygame.Surface((w + pad * 2, h + pad * 2), pygame.SRCALPHA)
    for step in range(glow_size, 0, -2):
        alpha = int(255 * (1.0 - step / (glow_size + 2)))
        g_rect = pygame.Rect(pad - step, pad - step, w + step * 2, h + step * 2)
        pygame.draw.rect(surf, (*glow_colour, alpha), g_rect, border_radius=border_radius + step // 2)

    if len(_RECT_GLOW_CACHE) > 128:
        _RECT_GLOW_CACHE.clear()
    _RECT_GLOW_CACHE[key] = surf
    return surf


def draw_neon_rect(surface, rect, fill_colour, glow_colour, border_radius=8, glow_size=6, border_width=2, glow_alpha=70):
    """Draw a rounded rectangle with a cached, soft outer neon glow."""
    if glow_size > 0 and glow_alpha > 0:
        pad = glow_size * 2
        glow_surf = _get_rect_glow_surface(rect.w, rect.h, border_radius, glow_size, glow_colour)
        glow_surf.set_alpha(max(0, min(255, int(glow_alpha))))
        surface.blit(glow_surf, (rect.x - pad, rect.y - pad))

    if fill_colour is not None:
        pygame.draw.rect(surface, fill_colour, rect, border_radius=border_radius)
    if border_width > 0:
        pygame.draw.rect(surface, glow_colour, rect, width=border_width, border_radius=border_radius)


def _get_radial_glow_surface(radius, spread, colour):
    """Build and cache a true per-pixel smooth radial gradient surface."""
    key = (radius, spread, colour)
    cached = _RADIAL_GLOW_CACHE.get(key)
    if cached is not None:
        return cached

    max_r = radius + spread
    size = max_r * 2 + 2
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    mid = size / 2.0
    r_col, g_col, b_col = colour

    for y in range(size):
        dy = y + 0.5 - mid
        dy2 = dy * dy
        for x in range(size):
            dx = x + 0.5 - mid
            dist = math.sqrt(dx * dx + dy2)
            if dist >= max_r:
                continue
            if dist <= radius:
                alpha = 255
            else:
                t = 1.0 - (dist - radius) / spread
                falloff = (t * t * (3.0 - 2.0 * t)) * t
                alpha = int(255 * falloff)
            if alpha > 0:
                surf.set_at((x, y), (r_col, g_col, b_col, alpha))

    _RADIAL_GLOW_CACHE[key] = surf
    return surf


def draw_neon_circle(surface, center, radius, colour, spread=12, max_alpha=150):
    """Blit a cached, band-free per-pixel radial neon glow around a circle."""
    if spread <= 0 or max_alpha <= 0:
        return
    glow_surf = _get_radial_glow_surface(radius, spread, colour)
    glow_surf.set_alpha(max(0, min(255, int(max_alpha))))
    surface.blit(glow_surf, (int(center[0]) - glow_surf.get_width() // 2, int(center[1]) - glow_surf.get_height() // 2))


def _draw_aa_circle(surface, cx, cy, radius, colour):
    """Draw a smooth anti-aliased filled circle (falls back to pygame.draw)."""
    if gfxdraw is not None:
        gfxdraw.filled_circle(surface, cx, cy, radius, colour)
        gfxdraw.aacircle(surface, cx, cy, radius, colour)
    else:
        pygame.draw.circle(surface, colour, (cx, cy), radius)


# ---------------------------------------------------------------------------
# Animation, Particles & Render State
# ---------------------------------------------------------------------------
class ParticleSystem:
    """Lightweight neon particle emitter for moves, wall placements, and wins."""

    def __init__(self):
        self.particles = []

    def emit_burst(self, x, y, colour, count=18, speed_range=(1.2, 4.2), life_range=(0.35, 0.75), size_range=(2, 5)):
        for _ in range(count):
            angle = random.uniform(0, math.tau)
            speed = random.uniform(*speed_range)
            life = random.uniform(*life_range)
            self.particles.append({
                "x": float(x),
                "y": float(y),
                "vx": math.cos(angle) * speed,
                "vy": math.sin(angle) * speed,
                "life": life,
                "max_life": life,
                "colour": colour,
                "size": random.randint(*size_range),
            })

    def emit_confetti(self, rect, colours, count=4):
        for _ in range(count):
            x = random.uniform(rect.left, rect.right)
            y = random.uniform(rect.top, rect.top + 40)
            self.particles.append({
                "x": x,
                "y": y,
                "vx": random.uniform(-1.5, 1.5),
                "vy": random.uniform(1.0, 3.2),
                "life": random.uniform(1.0, 1.8),
                "max_life": 1.8,
                "colour": random.choice(colours),
                "size": random.randint(3, 5),
            })

    def update(self, dt):
        alive = []
        for p in self.particles:
            p["life"] -= dt
            if p["life"] > 0:
                p["x"] += p["vx"] * (dt * 60.0)
                p["y"] += p["vy"] * (dt * 60.0)
                p["vx"] *= 0.96
                p["vy"] *= 0.96
                alive.append(p)
        self.particles = alive

    def draw(self, surface):
        if not self.particles:
            return
        layer = _get_overlay_surface()
        for p in self.particles:
            ratio = max(0.0, p["life"] / p["max_life"])
            alpha = int(230 * ratio)
            r = max(1, int(p["size"] * (0.5 + 0.5 * ratio)))
            pygame.draw.circle(layer, (*p["colour"], alpha), (int(p["x"]), int(p["y"])), r)
        surface.blit(layer, (0, 0))


class PawnAnimator:
    """Smoothly glides each pawn between logical squares with ease-out motion."""

    def __init__(self, p1_pos, p2_pos, duration=0.18):
        self.duration = duration
        self.state = {
            1: self._init_entry(p1_pos),
            2: self._init_entry(p2_pos),
        }

    def _init_entry(self, logical_pos):
        cx, cy = cell_center(*logical_pos)
        return {
            "logical": logical_pos,
            "start": (float(cx), float(cy)),
            "target": (float(cx), float(cy)),
            "current": (float(cx), float(cy)),
            "progress": 1.0,
            "trail": [],
        }

    def sync(self, pid, new_logical_pos, instant=False):
        entry = self.state[pid]
        if new_logical_pos == entry["logical"]:
            return
        tx, ty = cell_center(*new_logical_pos)
        entry["logical"] = new_logical_pos
        if instant:
            entry["start"] = (float(tx), float(ty))
            entry["target"] = (float(tx), float(ty))
            entry["current"] = (float(tx), float(ty))
            entry["progress"] = 1.0
            entry["trail"].clear()
        else:
            entry["start"] = entry["current"]
            entry["target"] = (float(tx), float(ty))
            entry["progress"] = 0.0

    def update(self, dt):
        for entry in self.state.values():
            if entry["progress"] < 1.0:
                entry["progress"] = min(1.0, entry["progress"] + dt / self.duration)
                t = 1.0 - (1.0 - entry["progress"]) ** 3  # cubic ease-out
                sx, sy = entry["start"]
                tx, ty = entry["target"]
                cx = sx + (tx - sx) * t
                cy = sy + (ty - sy) * t
                entry["current"] = (cx, cy)
                entry["trail"].append((cx, cy, 0.25))
            entry["trail"] = [(x, y, ttl - dt) for x, y, ttl in entry["trail"] if ttl - dt > 0]

    def get_pos(self, pid):
        return self.state[pid]["current"]

    def get_trail(self, pid):
        return self.state[pid]["trail"]


class AmbientBackdrop:
    """Floating neon dots and subtle grid lines for menu and setup screens."""

    def __init__(self, count=42):
        self.dots = []
        palette = [C_P1, C_P2, C_WALL_PLACED, C_HIGHLIGHT]
        for _ in range(count):
            self.dots.append({
                "x": random.uniform(0, WIN_W),
                "y": random.uniform(0, WIN_H),
                "vx": random.uniform(-0.35, 0.35),
                "vy": random.uniform(-0.45, -0.12),
                "r": random.randint(2, 4),
                "colour": random.choice(palette),
                "phase": random.uniform(0, math.tau),
            })

    def update(self, dt):
        for d in self.dots:
            d["x"] = (d["x"] + d["vx"] * dt * 60.0) % WIN_W
            d["y"] = (d["y"] + d["vy"] * dt * 60.0) % WIN_H

    def draw(self, surface, elapsed):
        grid_spacing = 46
        offset_y = int((elapsed * 14) % grid_spacing)
        grid_colour = (20, 28, 48)
        for gx in range(0, WIN_W, grid_spacing):
            pygame.draw.line(surface, grid_colour, (gx, 0), (gx, WIN_H), 1)
        for gy in range(offset_y, WIN_H, grid_spacing):
            pygame.draw.line(surface, grid_colour, (0, gy), (WIN_W, gy), 1)

        layer = _get_overlay_surface()
        for d in self.dots:
            pulse = 0.55 + 0.45 * math.sin(elapsed * 2.2 + d["phase"])
            alpha = int(120 * pulse)
            pygame.draw.circle(layer, (*d["colour"], alpha // 3), (int(d["x"]), int(d["y"])), d["r"] * 3)
            pygame.draw.circle(layer, (*d["colour"], alpha), (int(d["x"]), int(d["y"])), d["r"])
        surface.blit(layer, (0, 0))


@dataclass
class RenderState:
    """Snapshot of all visual state needed to render a single gameplay frame."""
    game: QuoridorEngine
    mode: str
    difficulty: object
    players_cfg: dict
    animator: PawnAnimator
    particles: ParticleSystem
    wall_flashes: dict = field(default_factory=dict)
    wall_mode: bool = False
    wall_orient: object = None
    ghost_wall: object = None
    ghost_legal: bool = False
    legal_moves: list = field(default_factory=list)
    hovered_cell: object = None
    error_msg: str = ""
    ai_thinking: bool = False
    elapsed: float = 0.0


# ---------------------------------------------------------------------------
# Board & HUD Rendering Functions
# ---------------------------------------------------------------------------
def draw_board_background(surface, active_turn, game_over, elapsed, players_cfg):
    board_rect = pygame.Rect(MARGIN - 8, MARGIN - 8, BOARD_PX + 16, BOARD_PX + 16)
    accent = C_HIGHLIGHT if game_over else players_cfg[active_turn]["color"]
    pulse = int(42 + 22 * math.sin(elapsed * 3.0))
    draw_neon_rect(
        surface,
        board_rect,
        C_BOARD_BG,
        _mix(C_BOARD_BORDER, accent, 0.45),
        border_radius=10,
        glow_size=8,
        border_width=2,
        glow_alpha=pulse,
    )


def draw_cells(surface, hovered_cell=None):
    for row in range(0, 17, 2):
        for col in range(0, 17, 2):
            sx, sy = logical_to_screen(row, col)
            cell_rect = pygame.Rect(sx, sy, CELL_SIZE, CELL_SIZE)
            is_hovered = hovered_cell == (row, col)
            fill = C_CELL_HOVER if is_hovered else C_CELL
            border = C_HIGHLIGHT if is_hovered else C_CELL_BORDER
            pygame.draw.rect(surface, fill, cell_rect, border_radius=5)
            pygame.draw.rect(surface, border, cell_rect, width=1, border_radius=5)


def draw_goal_lines(surface, elapsed, players_cfg):
    pulse = int(55 + 25 * math.sin(elapsed * 3.5))
    p1_col = players_cfg[1]["color"]
    p2_col = players_cfg[2]["color"]

    sx0, sy0 = logical_to_screen(0, 0)
    sx1, _ = logical_to_screen(0, 16)
    goal_top = pygame.Rect(sx0 - 2, sy0 - 5, sx1 - sx0 + CELL_SIZE + 4, 4)
    draw_neon_rect(surface, goal_top, p1_col, p1_col, border_radius=2, glow_size=4, border_width=0, glow_alpha=pulse)

    sx0, sy0 = logical_to_screen(16, 0)
    sx1, _ = logical_to_screen(16, 16)
    goal_bot = pygame.Rect(sx0 - 2, sy0 + CELL_SIZE + 1, sx1 - sx0 + CELL_SIZE + 4, 4)
    draw_neon_rect(surface, goal_bot, p2_col, p2_col, border_radius=2, glow_size=4, border_width=0, glow_alpha=pulse)


def draw_row_col_labels(surface, font_small):
    for idx, col in enumerate(range(0, 17, 2)):
        sx, _ = logical_to_screen(0, col)
        label = font_small.render(str(idx), True, C_TEXT_DIM)
        surface.blit(label, (sx + CELL_SIZE // 2 - label.get_width() // 2, MARGIN - 24))

    for idx, row in enumerate(range(0, 17, 2)):
        _, sy = logical_to_screen(row, 0)
        label = font_small.render(str(idx), True, C_TEXT_DIM)
        surface.blit(label, (MARGIN - 24, sy + CELL_SIZE // 2 - label.get_height() // 2))


def draw_placed_walls(surface, board, wall_flashes=None):
    wall_flashes = wall_flashes or {}
    for row in range(17):
        for col in range(17):
            if board[row][col] == 1:
                sx, sy = logical_to_screen(row, col)
                w = logical_size(col)
                h = logical_size(row)
                wall_rect = pygame.Rect(sx, sy, w, h)
                flash_t = wall_flashes.get((row, col), 0.0)
                wall_col = _mix(C_WALL_PLACED, (255, 255, 255), min(1.0, flash_t))
                glow_alpha = 85 if flash_t > 0 else 45
                draw_neon_rect(
                    surface,
                    wall_rect,
                    wall_col,
                    C_WALL_PLACED,
                    border_radius=3,
                    glow_size=4,
                    border_width=1,
                    glow_alpha=glow_alpha,
                )
                inner = wall_rect.inflate(-4, -4)
                if inner.w > 2 and inner.h > 2:
                    pygame.draw.rect(surface, C_WALL_CORE, inner, border_radius=2)


def draw_highlights(surface, legal_moves, elapsed, hovered_cell=None):
    pulse = 0.5 + 0.5 * math.sin(elapsed * 3.8)
    for (row, col) in legal_moves:
        cx, cy = cell_center(row, col)
        is_hovered = hovered_cell == (row, col)

        glow_alpha = 185 if is_hovered else int(75 + 65 * pulse)
        draw_neon_circle(surface, (cx, cy), radius=6, colour=C_HIGHLIGHT, spread=12, max_alpha=glow_alpha)

        dot_r = 7 if is_hovered else 6
        _draw_aa_circle(surface, cx, cy, dot_r, C_HIGHLIGHT)
        _draw_aa_circle(surface, cx, cy, max(2, dot_r - 3), _lighten(C_HIGHLIGHT, 110))


def draw_pawn(surface, pos_px, colour, label, font_med, is_active=False, elapsed=0.0, trail=None):
    cx, cy = int(pos_px[0]), int(pos_px[1])
    radius = CELL_SIZE // 2 - 7

    if trail:
        trail_layer = _get_overlay_surface()
        for tx, ty, ttl in trail:
            alpha = int(110 * (ttl / 0.25))
            r = max(4, int(radius * (ttl / 0.25)))
            pygame.draw.circle(trail_layer, (*colour, alpha), (int(tx), int(ty)), r)
        surface.blit(trail_layer, (0, 0))

    if is_active:
        pulse = 0.5 + 0.5 * math.sin(elapsed * 4.0)
        draw_neon_circle(surface, (cx, cy), radius, colour, spread=14, max_alpha=int(105 + 85 * pulse))
    else:
        draw_neon_circle(surface, (cx, cy), radius, colour, spread=8, max_alpha=65)

    _draw_aa_circle(surface, cx, cy, radius, _lighten(colour, 95))
    _draw_aa_circle(surface, cx, cy, radius - 2, colour)
    _draw_aa_circle(surface, cx, cy, radius - 5, _mix(colour, (14, 18, 32), 0.38))

    txt = font_med.render(label, True, (255, 255, 255))
    surface.blit(txt, (cx - txt.get_width() // 2, cy - txt.get_height() // 2))


def draw_ghost_wall(surface, wall_row, wall_col, orientation, is_legal, elapsed):
    if orientation == "H":
        cells = [(wall_row, wall_col - 1), (wall_row, wall_col), (wall_row, wall_col + 1)]
    else:
        cells = [(wall_row - 1, wall_col), (wall_row, wall_col), (wall_row + 1, wall_col)]

    base_colour = C_WALL_GHOST if is_legal else C_WALL_BAD
    pulse_alpha = int(130 + 55 * math.sin(elapsed * 7.0))

    ghost_surf = _get_overlay_surface()
    for (r, c) in cells:
        if not (0 <= r < 17 and 0 <= c < 17):
            continue
        sx, sy = logical_to_screen(r, c)
        w = logical_size(c)
        h = logical_size(r)
        rect = pygame.Rect(sx, sy, w, h)
        pygame.draw.rect(ghost_surf, (*base_colour, pulse_alpha // 3), rect.inflate(6, 6), border_radius=4)
        pygame.draw.rect(ghost_surf, (*base_colour, pulse_alpha), rect, border_radius=2)
        pygame.draw.rect(ghost_surf, (*_lighten(base_colour, 70), 220), rect, width=1, border_radius=2)
    surface.blit(ghost_surf, (0, 0))


def _draw_neon_button(surface, rect, label, font, mouse_pos, accent_colour, active=False, elapsed=0.0):
    hovered = rect.collidepoint(mouse_pos)
    fill = C_BTN_HOVER if (hovered or active) else C_BTN_BG
    border = accent_colour if (hovered or active) else C_SIDEBAR_DIV
    glow_alpha = int(95 + 30 * math.sin(elapsed * 6.0)) if hovered else (65 if active else 0)
    glow_size = 6 if (hovered or active) else 0
    draw_rect = rect.move(0, -1) if hovered else rect

    draw_neon_rect(
        surface,
        draw_rect,
        fill,
        border,
        border_radius=7,
        glow_size=glow_size,
        border_width=2 if (hovered or active) else 1,
        glow_alpha=glow_alpha,
    )
    txt_colour = C_TEXT_MAIN if (hovered or active) else C_BTN_TEXT
    txt = font.render(label, True, txt_colour)
    surface.blit(
        txt,
        (draw_rect.x + (draw_rect.w - txt.get_width()) // 2, draw_rect.y + (draw_rect.h - txt.get_height()) // 2),
    )


def _draw_wall_pips(surface, x, y, walls_left):
    """Render a 10-segment neon bar showing remaining walls."""
    pip_w = 15
    pip_h = 6
    gap = 4
    for i in range(10):
        px = x + i * (pip_w + gap)
        rect = pygame.Rect(px, y, pip_w, pip_h)
        colour = C_WALL_PLACED if i < walls_left else (34, 42, 64)
        pygame.draw.rect(surface, colour, rect, border_radius=2)


def _get_sidebar_btn_rects():
    x = MARGIN * 2 + BOARD_PX + 14
    full_w = SIDEBAR_W - 28
    half_w = (full_w - 8) // 2
    return {
        "wall_toggle": pygame.Rect(x, WIN_H - 220, full_w, 32),
        "wall_h": pygame.Rect(x, WIN_H - 182, half_w, 30),
        "wall_v": pygame.Rect(x + half_w + 8, WIN_H - 182, half_w, 30),
        "undo": pygame.Rect(x, WIN_H - 144, half_w, 32),
        "redo": pygame.Rect(x + half_w + 8, WIN_H - 144, half_w, 32),
        "restart": pygame.Rect(x, WIN_H - 102, full_w, 36),
        "menu": pygame.Rect(x, WIN_H - 56, full_w, 34),
    }


def draw_sidebar(surface, state, fonts):
    font_big, font_med, font_small = fonts
    game = state.game
    mode = state.mode
    difficulty = state.difficulty
    players_cfg = state.players_cfg
    wall_orient = state.wall_orient if state.wall_mode else None
    elapsed = state.elapsed

    sidebar_x = MARGIN * 2 + BOARD_PX
    sidebar_rect = pygame.Rect(sidebar_x, 0, SIDEBAR_W, WIN_H)
    pygame.draw.rect(surface, C_SIDEBAR_BG, sidebar_rect)
    pygame.draw.line(surface, C_SIDEBAR_DIV, (sidebar_x, 0), (sidebar_x, WIN_H), 2)

    x = sidebar_x + 14
    full_w = SIDEBAR_W - 28
    y = 16

    title = font_big.render("QUORIDOR", True, C_TEXT_MAIN)
    surface.blit(title, (x, y))
    y += title.get_height() + 2

    mode_str = f"Human vs AI ({difficulty.upper()})" if mode == "single" and difficulty else "Human vs Human"
    mode_label = font_small.render(mode_str, True, C_P2_TEXT if mode == "single" else C_TEXT_DIM)
    surface.blit(mode_label, (x, y))
    y += mode_label.get_height() + 12

    pygame.draw.line(surface, C_SIDEBAR_DIV, (x, y), (x + full_w, y), 1)
    y += 12

    # Turn / AI Thinking / Winner Banner
    if game.game_over:
        win_rect = pygame.Rect(x, y, full_w, 46)
        ai_won = mode == "single" and game.winner == 2
        win_col = C_WALL_BAD if ai_won else players_cfg[game.winner]["color"]
        bg_col = (46, 16, 26) if ai_won else C_WIN_BG
        txt_col = C_ERROR_TEXT if ai_won else C_WIN_TEXT
        draw_neon_rect(surface, win_rect, bg_col, win_col, border_radius=8, glow_size=6, border_width=2, glow_alpha=95)
        if ai_won:
            winner_name = "YOU LOST!"
        elif mode == "single":
            p1_name = players_cfg[1]["name"]
            winner_name = "YOU WIN!" if p1_name == "Player 1" else f"{p1_name.upper()} WINS!"
        else:
            winner_name = f"{players_cfg[game.winner]['name'].upper()} WINS!"
        banner_font = font_small if len(winner_name) > 15 else font_med
        win_txt = banner_font.render(winner_name, True, txt_col)
        surface.blit(win_txt, (win_rect.centerx - win_txt.get_width() // 2, win_rect.centery - win_txt.get_height() // 2))
        y += 58
    elif state.ai_thinking:
        p2_col = players_cfg[2]["color"]
        bar_rect = pygame.Rect(x, y, full_w, 40)
        pulse = int(60 + 40 * math.sin(elapsed * 7.0))
        draw_neon_rect(surface, bar_rect, _mix((14, 18, 32), p2_col, 0.25), p2_col, border_radius=7, glow_size=5, border_width=2, glow_alpha=pulse)
        dots = "." * (int(elapsed * 3) % 4)
        think_txt = font_med.render(f"AI THINKING{dots}", True, _lighten(p2_col, 80))
        surface.blit(think_txt, (bar_rect.x + 12, bar_rect.centery - think_txt.get_height() // 2))
        angle = elapsed * 6.0
        sx = int(bar_rect.right - 20 + math.cos(angle) * 6)
        sy = int(bar_rect.centery + math.sin(angle) * 6)
        pygame.draw.circle(surface, p2_col, (sx, sy), 3)
        y += 52
    else:
        active_cfg = players_cfg[game.current_turn]
        accent = active_cfg["color"]
        bar_colour = _mix((14, 18, 32), accent, 0.25)
        bar_rect = pygame.Rect(x, y, full_w, 38)
        draw_neon_rect(surface, bar_rect, bar_colour, accent, border_radius=7, glow_size=4, border_width=1, glow_alpha=55)
        turn_text = f"{active_cfg['name'].upper()}'S TURN"
        turn_font = font_small if len(turn_text) > 16 else font_med
        turn_label = turn_font.render(turn_text, True, _lighten(accent, 80))
        surface.blit(turn_label, (bar_rect.centerx - turn_label.get_width() // 2, bar_rect.centery - turn_label.get_height() // 2))
        y += 50

    # Player cards with 10-wall pip meters
    for pid in (1, 2):
        pawn_colour = players_cfg[pid]["color"]
        text_colour = _lighten(pawn_colour, 75)
        walls_left = game.p1_walls if pid == 1 else game.p2_walls
        pos = game.p1_pos if pid == 1 else game.p2_pos
        is_turn = (not game.game_over) and (game.current_turn == pid)

        card = pygame.Rect(x, y, full_w, 64)
        card_border = pawn_colour if is_turn else C_SIDEBAR_DIV
        pygame.draw.rect(surface, (20, 26, 44), card, border_radius=7)
        pygame.draw.rect(surface, card_border, card, width=2 if is_turn else 1, border_radius=7)

        pygame.draw.circle(surface, pawn_colour, (x + 16, y + 18), 7)
        display_name = players_cfg[pid]["name"]
        if len(display_name) > 13:
            display_name = display_name[:12] + "…"
        name_lbl = font_med.render(display_name, True, text_colour)
        surface.blit(name_lbl, (x + 30, y + 7))

        pos_lbl = font_small.render(f"({pos[0] // 2},{pos[1] // 2})", True, C_TEXT_DIM)
        surface.blit(pos_lbl, (card.right - pos_lbl.get_width() - 10, y + 10))

        walls_lbl = font_small.render(f"Walls: {walls_left}/10", True, C_TEXT_MAIN)
        surface.blit(walls_lbl, (x + 12, y + 32))
        _draw_wall_pips(surface, x + 12, y + 51, walls_left)

        y += 74

    pygame.draw.line(surface, C_SIDEBAR_DIV, (x, y), (x + full_w, y), 1)
    y += 10

    controls_title = font_small.render("CONTROLS", True, C_TEXT_DIM)
    surface.blit(controls_title, (x, y))
    y += controls_title.get_height() + 5

    controls = [
        "Click: move/wall",
        "W: wall mode",
        "H / V / Space / R-Click: orient",
        "Ctrl+Z / Y: undo/redo",
        "R: restart  |  ESC: menu",
    ]
    for line in controls:
        lbl = font_small.render(line, True, C_TEXT_DIM)
        surface.blit(lbl, (x, y))
        y += font_small.get_height() + 3

    mouse_pos = pygame.mouse.get_pos()
    rects = _get_sidebar_btn_rects()

    wall_label = "WALL MODE: ON  [W]" if wall_orient else "WALL MODE: OFF  [W]"
    _draw_neon_button(surface, rects["wall_toggle"], wall_label, font_small, mouse_pos, C_WALL_MODE, active=bool(wall_orient), elapsed=elapsed)
    _draw_neon_button(surface, rects["wall_h"], "HORIZ  [H]", font_small, mouse_pos, C_WALL_MODE, active=(wall_orient == "H"), elapsed=elapsed)
    _draw_neon_button(surface, rects["wall_v"], "VERT  [V]", font_small, mouse_pos, C_WALL_MODE, active=(wall_orient == "V"), elapsed=elapsed)
    _draw_neon_button(surface, rects["undo"], "UNDO", font_small, mouse_pos, C_P2, elapsed=elapsed)
    _draw_neon_button(surface, rects["redo"], "REDO", font_small, mouse_pos, C_P2, elapsed=elapsed)
    _draw_neon_button(surface, rects["restart"], "RESTART  [R]", font_med, mouse_pos, C_HIGHLIGHT, elapsed=elapsed)
    _draw_neon_button(surface, rects["menu"], "MAIN MENU  [ESC]", font_small, mouse_pos, C_P1, elapsed=elapsed)


def make_fonts():
    font_big = pygame.font.SysFont("Segoe UI", FONT_BIG, bold=True)
    font_med = pygame.font.SysFont("Segoe UI", FONT_MED, bold=True)
    font_small = pygame.font.SysFont("Segoe UI", FONT_SMALL, bold=False)
    return font_big, font_med, font_small


def get_ai_move(game, difficulty, ai):
    move = ai.get_best_move(game, difficulty=difficulty)
    if move is None:
        return None
    kind, payload = move
    if kind == "pawn":
        r, c = payload
        return ("move", r, c)
    r, c, orient = payload
    return ("wall", r, c, orient)


# ---------------------------------------------------------------------------
# Opening Menu & Optional Player Customization Screens
# ---------------------------------------------------------------------------
def run_menu(screen, fonts):
    font_big, font_med, font_small = fonts
    font_title = pygame.font.SysFont("Segoe UI", FONT_TITLE, bold=True)
    clock = pygame.time.Clock()
    backdrop = AmbientBackdrop()
    start_time = time.perf_counter()

    btn_w, btn_h = 290, 52
    cx = WIN_W // 2

    buttons = [
        (pygame.Rect(cx - btn_w // 2, 240, btn_w, btn_h), "Human vs Human", C_HIGHLIGHT, ("multiplayer", None)),
        (pygame.Rect(cx - btn_w // 2, 310, btn_w, btn_h), "vs AI  —  Easy", C_P2, ("single", "easy")),
        (pygame.Rect(cx - btn_w // 2, 380, btn_w, btn_h), "vs AI  —  Medium", C_WALL_PLACED, ("single", "medium")),
        (pygame.Rect(cx - btn_w // 2, 450, btn_w, btn_h), "vs AI  —  Hard", C_P1, ("single", "hard")),
    ]

    while True:
        dt = clock.tick(FPS) / 1000.0
        elapsed = time.perf_counter() - start_time
        backdrop.update(dt)

        screen.fill(C_BG)
        backdrop.draw(screen, elapsed)
        mouse_pos = pygame.mouse.get_pos()

        glow_pulse = 0.5 + 0.5 * math.sin(elapsed * 2.5)
        title_glow = font_title.render("QUORIDOR", True, _mix(C_P2, C_P1, glow_pulse))
        title_main = font_title.render("QUORIDOR", True, C_TEXT_MAIN)
        tx = cx - title_main.get_width() // 2
        ty = 96
        for ox, oy in [(-2, 0), (2, 0), (0, -2), (0, 2)]:
            screen.blit(title_glow, (tx + ox, ty + oy))
        screen.blit(title_main, (tx, ty))

        subtitle1 = font_small.render("CSE472s  Fall 2026  |  Classical AI Edition", True, C_P2_TEXT)
        subtitle2 = font_med.render("SELECT GAME MODE", True, C_TEXT_DIM)
        screen.blit(subtitle1, (cx - subtitle1.get_width() // 2, 158))
        screen.blit(subtitle2, (cx - subtitle2.get_width() // 2, 198))

        bar_w = int(180 + 30 * math.sin(elapsed * 2.0))
        bar_rect = pygame.Rect(cx - bar_w // 2, 184, bar_w, 3)
        draw_neon_rect(screen, bar_rect, C_P2, C_P2, border_radius=2, glow_size=4, border_width=0, glow_alpha=80)

        for rect, label, accent, _ in buttons:
            _draw_neon_button(screen, rect, label, font_med, mouse_pos, accent, elapsed=elapsed)

        footer = font_small.render("Click a mode to begin  •  ESC returns here anytime", True, C_TEXT_DIM)
        screen.blit(footer, (cx - footer.get_width() // 2, WIN_H - 42))

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return None, None
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for rect, _, _, result in buttons:
                    if rect.collidepoint(event.pos):
                        return result

        pygame.display.flip()


def _build_players_cfg(mode, p1_name, p1_color, p2_name=None, p2_color=None):
    """Build normalized player config dict with clean defaults and pawn labels."""
    name1 = p1_name.strip() if p1_name and p1_name.strip() else "Player 1"
    if mode == "single":
        name2 = "Player 2 (AI)"
        col2 = C_P2 if p1_color != C_P2 else C_P1
    else:
        name2 = p2_name.strip() if p2_name and p2_name.strip() else "Player 2"
        col2 = p2_color if (p2_color is not None and p2_color != p1_color) else (C_P2 if p1_color != C_P2 else C_P1)

    def _initial(name, fallback):
        if name.lower() in ("player 1", "player 2", "player 2 (ai)", "ai"):
            return fallback
        for ch in name:
            if ch.isalnum():
                return ch.upper()
        return fallback

    lbl1 = _initial(name1, "1")
    lbl2 = _initial(name2, "2")
    if lbl1 == lbl2:
        lbl1, lbl2 = "1", "2"

    return {
        1: {"name": name1, "color": p1_color, "label": lbl1},
        2: {"name": name2, "color": col2, "label": lbl2},
    }


def run_player_setup(screen, fonts, mode, difficulty):
    """Optional neon customization screen for player names and pawn colors."""
    font_big, font_med, font_small = fonts
    clock = pygame.time.Clock()
    backdrop = AmbientBackdrop(count=32)
    start_time = time.perf_counter()

    is_multi = mode == "multiplayer"
    names = {1: "", 2: ""}
    colors = {1: C_P1, 2: C_P2}
    active_input = 1

    cx = WIN_W // 2
    card_w, card_h = 330, 310
    if is_multi:
        gap = 34
        card_rects = {
            1: pygame.Rect(cx - card_w - gap // 2, 165, card_w, card_h),
            2: pygame.Rect(cx + gap // 2, 165, card_w, card_h),
        }
    else:
        card_rects = {1: pygame.Rect(cx - card_w // 2, 165, card_w, card_h)}

    btn_w, btn_h = 190, 46
    start_btn = pygame.Rect(cx + 12, WIN_H - 110, btn_w, btn_h)
    back_btn = pygame.Rect(cx - btn_w - 12, WIN_H - 110, btn_w, btn_h)
    max_text_w = card_w - 76  # ensures wide letters never overflow the input box

    def get_card_controls(pid):
        card = card_rects[pid]
        input_rect = pygame.Rect(card.x + 24, card.y + 132, card.w - 48, 38)
        swatches = []
        spacing = 60
        start_x = card.centerx - (spacing * (len(NEON_PAWN_COLORS) - 1)) // 2
        sw_y = card.y + 236
        for idx, (cname, col) in enumerate(NEON_PAWN_COLORS):
            swatches.append((cname, col, (start_x + idx * spacing, sw_y), 19))
        return input_rect, swatches

    # Enable key repeat so holding Backspace deletes smoothly
    pygame.key.set_repeat(380, 38)
    try:
        while True:
            dt = clock.tick(FPS) / 1000.0
            elapsed = time.perf_counter() - start_time
            backdrop.update(dt)
            mouse_pos = pygame.mouse.get_pos()

            screen.fill(C_BG)
            backdrop.draw(screen, elapsed)

            mode_tag = f"HUMAN VS AI  •  {difficulty.upper()}" if not is_multi else "HUMAN VS HUMAN"
            tag_lbl = font_small.render(mode_tag, True, C_P2_TEXT if not is_multi else C_HIGHLIGHT)
            title_lbl = font_big.render("CUSTOMIZE PLAYERS", True, C_TEXT_MAIN)
            opt_lbl = font_small.render("Optional — press ENTER or click START GAME to use defaults", True, C_TEXT_DIM)

            screen.blit(tag_lbl, (cx - tag_lbl.get_width() // 2, 46))
            screen.blit(title_lbl, (cx - title_lbl.get_width() // 2, 72))
            screen.blit(opt_lbl, (cx - opt_lbl.get_width() // 2, 114))

            preview_cfg = _build_players_cfg(mode, names[1], colors[1], names[2], colors[2])

            for pid, card in card_rects.items():
                col = colors[pid]
                is_focused = active_input == pid
                draw_neon_rect(
                    screen,
                    card,
                    (15, 20, 36),
                    col if is_focused else _mix(C_SIDEBAR_DIV, col, 0.45),
                    border_radius=12,
                    glow_size=8 if is_focused else 4,
                    border_width=2 if is_focused else 1,
                    glow_alpha=75 if is_focused else 35,
                )

                draw_pawn(
                    screen,
                    (card.centerx, card.y + 52),
                    col,
                    preview_cfg[pid]["label"],
                    font_med,
                    is_active=is_focused,
                    elapsed=elapsed,
                )

                hdr = font_med.render(f"PLAYER {pid}", True, _lighten(col, 80))
                screen.blit(hdr, (card.centerx - hdr.get_width() // 2, card.y + 88))

                input_rect, swatches = get_card_controls(pid)
                lbl_name = font_small.render("Name (optional)", True, C_TEXT_DIM)
                screen.blit(lbl_name, (input_rect.x, input_rect.y - 20))

                box_border = col if is_focused else C_SIDEBAR_DIV
                pygame.draw.rect(screen, (22, 28, 48), input_rect, border_radius=7)
                pygame.draw.rect(screen, box_border, input_rect, width=2 if is_focused else 1, border_radius=7)

                typed = names[pid]
                txt_surf = font_med.render(typed if typed else f"Player {pid}", True, C_TEXT_MAIN if typed else C_TEXT_DIM)
                screen.blit(txt_surf, (input_rect.x + 12, input_rect.centery - txt_surf.get_height() // 2))

                if is_focused and int(elapsed * 2.2) % 2 == 0:
                    caret_x = input_rect.x + 12 + (font_med.size(typed)[0] if typed else 0) + 2
                    pygame.draw.line(screen, col, (caret_x, input_rect.y + 8), (caret_x, input_rect.bottom - 8), 2)

                lbl_col = font_small.render("Pawn Neon Color", True, C_TEXT_DIM)
                screen.blit(lbl_col, (input_rect.x, card.y + 188))

                for _, sw_col, (sx, sy), sr in swatches:
                    selected = colors[pid] == sw_col
                    hovered = math.hypot(mouse_pos[0] - sx, mouse_pos[1] - sy) <= sr + 4
                    if selected or hovered:
                        draw_neon_circle(screen, (sx, sy), sr, sw_col, spread=10, max_alpha=170 if selected else 110)
                    _draw_aa_circle(screen, sx, sy, sr, _lighten(sw_col, 95) if selected else sw_col)
                    _draw_aa_circle(screen, sx, sy, sr - 3, sw_col)
                    if selected:
                        _draw_aa_circle(screen, sx, sy, 5, (255, 255, 255))

                chosen_name = next((n for n, c in NEON_PAWN_COLORS if c == col), "")
                cap = font_small.render(chosen_name, True, _lighten(col, 80))
                screen.blit(cap, (card.centerx - cap.get_width() // 2, card.y + 266))

            _draw_neon_button(screen, back_btn, "BACK  [ESC]", font_med, mouse_pos, C_P1, elapsed=elapsed)
            _draw_neon_button(screen, start_btn, "START GAME", font_med, mouse_pos, C_HIGHLIGHT, active=True, elapsed=elapsed)

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return None

                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        return "back"
                    if event.key == pygame.K_RETURN:
                        return _build_players_cfg(mode, names[1], colors[1], names[2], colors[2])
                    if event.key == pygame.K_TAB and is_multi:
                        active_input = 2 if active_input == 1 else 1
                    elif active_input is not None:
                        if event.key == pygame.K_BACKSPACE:
                            names[active_input] = names[active_input][:-1]
                        elif event.unicode and event.unicode.isprintable() and len(names[active_input]) < 14:
                            candidate = names[active_input] + event.unicode
                            if font_med.size(candidate)[0] <= max_text_w:
                                names[active_input] = candidate

                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if back_btn.collidepoint(event.pos):
                        return "back"
                    if start_btn.collidepoint(event.pos):
                        return _build_players_cfg(mode, names[1], colors[1], names[2], colors[2])

                    clicked_any_input = False
                    for pid in card_rects:
                        input_rect, swatches = get_card_controls(pid)
                        if input_rect.collidepoint(event.pos):
                            active_input = pid
                            clicked_any_input = True
                        for _, sw_col, (sx, sy), sr in swatches:
                            if math.hypot(event.pos[0] - sx, event.pos[1] - sy) <= sr + 4:
                                other_pid = 2 if pid == 1 else 1
                                if is_multi and colors[other_pid] == sw_col:
                                    colors[other_pid] = colors[pid]
                                colors[pid] = sw_col
                                active_input = pid
                                clicked_any_input = True
                    if not clicked_any_input:
                        active_input = None

            pygame.display.flip()
    finally:
        pygame.key.set_repeat(0)


# ---------------------------------------------------------------------------
# Main Gameplay Loop
# ---------------------------------------------------------------------------
def run_game(screen, fonts, mode, difficulty, players_cfg=None):
    clock = pygame.time.Clock()
    start_time = time.perf_counter()

    if players_cfg is None:
        players_cfg = _build_players_cfg(mode, "Player 1", C_P1, "Player 2", C_P2)

    game = QuoridorEngine(mode=mode)
    animator = PawnAnimator(game.p1_pos, game.p2_pos)
    particles = ParticleSystem()
    wall_flashes = {}

    wall_mode = False
    wall_orient = None
    error_msg = ""
    error_timer = 0.0
    legal_moves = game.get_legal_pawn_moves(game.current_turn)
    win_burst_done = False

    # Version counter for caching wall-preview BFS validation
    state_version = 0
    preview_cache = {"key": None, "legal": False}

    # Thread-safe non-blocking AI search state (each search gets its own AI + box)
    active_search = None
    ai_failed = False

    def bump_state():
        nonlocal state_version, legal_moves
        state_version += 1
        legal_moves = game.get_legal_pawn_moves(game.current_turn)

    def trigger_wall_flash(wr, wc, orient):
        cells = [(wr, wc - 1), (wr, wc), (wr, wc + 1)] if orient == "H" else [(wr - 1, wc), (wr, wc), (wr + 1, wc)]
        for cell in cells:
            wall_flashes[cell] = 0.35
        sx, sy = logical_to_screen(wr, wc)
        particles.emit_burst(sx + GAP_SIZE // 2, sy + GAP_SIZE // 2, C_WALL_PLACED, count=16)

    def start_ai_search():
        nonlocal active_search
        search_box = {
            "done": False,
            "action": None,
            "ready_at": time.perf_counter() + 0.45,
        }
        active_search = search_box

        # Fresh snapshot and fresh QuoridorAI instance eliminate all thread races
        game_snapshot = copy.deepcopy(game)
        worker_ai = QuoridorAI(ai_id=2)

        def worker():
            search_box["action"] = get_ai_move(game_snapshot, difficulty, worker_ai)
            search_box["done"] = True

        pygame.display.set_caption("Quoridor  |  AI is thinking…")
        threading.Thread(target=worker, daemon=True).start()

    def cancel_ai_search():
        nonlocal active_search, ai_failed
        active_search = None
        ai_failed = False
        pygame.display.set_caption("Quoridor  |  CSE472s")

    def perform_undo():
        nonlocal error_msg, win_burst_done
        cancel_ai_search()
        if game.undo():
            if mode == "single" and game.current_turn == 2:
                game.undo()
            animator.sync(1, game.p1_pos)
            animator.sync(2, game.p2_pos)
            bump_state()
            error_msg = ""
            win_burst_done = False

    def perform_redo():
        nonlocal error_msg, win_burst_done
        cancel_ai_search()
        if game.redo():
            if mode == "single" and game.current_turn == 2:
                game.redo()
            animator.sync(1, game.p1_pos)
            animator.sync(2, game.p2_pos)
            bump_state()
            error_msg = ""
            win_burst_done = game.game_over

    while True:
        dt = min(clock.tick(FPS) / 1000.0, 0.05)
        elapsed = time.perf_counter() - start_time
        mouse_pos = pygame.mouse.get_pos()

        # Launch or collect non-blocking AI turn
        if mode == "single" and game.current_turn == 2 and not game.game_over and not ai_failed:
            if active_search is None:
                start_ai_search()
            elif active_search["done"] and time.perf_counter() >= active_search["ready_at"]:
                action = active_search["action"]
                active_search = None
                pygame.display.set_caption("Quoridor  |  CSE472s")
                if _apply_ai_action(game, action):
                    if action[0] == "move":
                        animator.sync(2, game.p2_pos)
                        cx, cy = cell_center(*game.p2_pos)
                        particles.emit_burst(cx, cy, players_cfg[2]["color"], count=14)
                    elif action[0] == "wall":
                        trigger_wall_flash(action[1], action[2], action[3])
                    bump_state()
                else:
                    ai_failed = True
                    error_msg = "AI could not make a legal move"
                    error_timer = 3.0

        ai_thinking = active_search is not None

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit()

            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    cancel_ai_search()
                    return "menu"

                if event.key == pygame.K_r:
                    cancel_ai_search()
                    return "restart"

                if event.key == pygame.K_z and (event.mod & pygame.KMOD_CTRL):
                    perform_undo()

                if event.key == pygame.K_y and (event.mod & pygame.KMOD_CTRL):
                    perform_redo()

                if event.key == pygame.K_w and not game.game_over:
                    wall_mode = not wall_mode
                    wall_orient = "H" if wall_mode else None

                if event.key == pygame.K_h and wall_mode:
                    wall_orient = "H"
                if event.key == pygame.K_v and wall_mode:
                    wall_orient = "V"

                if event.key == pygame.K_SPACE and wall_mode:
                    wall_orient = "V" if wall_orient == "H" else "H"

            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 3:
                if wall_mode and not game.game_over:
                    wall_orient = "V" if wall_orient == "H" else "H"

            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                click_pos = event.pos
                btn_rects = _get_sidebar_btn_rects()
                if btn_rects["menu"].collidepoint(click_pos):
                    cancel_ai_search()
                    return "menu"
                if btn_rects["restart"].collidepoint(click_pos):
                    cancel_ai_search()
                    return "restart"
                if btn_rects["undo"].collidepoint(click_pos):
                    perform_undo()
                    continue
                if btn_rects["redo"].collidepoint(click_pos):
                    perform_redo()
                    continue
                if btn_rects["wall_toggle"].collidepoint(click_pos) and not game.game_over:
                    wall_mode = not wall_mode
                    wall_orient = "H" if wall_mode else None
                    continue
                if btn_rects["wall_h"].collidepoint(click_pos) and not game.game_over:
                    wall_mode = True
                    wall_orient = "H"
                    continue
                if btn_rects["wall_v"].collidepoint(click_pos) and not game.game_over:
                    wall_mode = True
                    wall_orient = "V"
                    continue

                if game.game_over:
                    modal_rects = _get_victory_modal_rects()
                    if modal_rects["play_again"].collidepoint(click_pos):
                        cancel_ai_search()
                        return "restart"
                    if modal_rects["main_menu"].collidepoint(click_pos):
                        cancel_ai_search()
                        return "menu"
                    continue

                if ai_thinking or (mode == "single" and game.current_turn == 2):
                    continue

                if wall_mode and wall_orient:
                    wc = get_hovered_wall_center(click_pos)
                    if wc is not None:
                        wr, wcol = wc
                        if game.place_wall(wr, wcol, wall_orient):
                            trigger_wall_flash(wr, wcol, wall_orient)
                            error_msg = ""
                            bump_state()
                        else:
                            error_msg = "Invalid wall placement!"
                            error_timer = 2.5
                    else:
                        error_msg = "Click on the board to place wall"
                        error_timer = 2.0
                else:
                    clicked = get_clicked_pawn_cell(click_pos)
                    if clicked is not None:
                        row, col = clicked
                        moving_pid = game.current_turn
                        if game.move_pawn(row, col):
                            new_pos = game.p1_pos if moving_pid == 1 else game.p2_pos
                            animator.sync(moving_pid, new_pos)
                            cx, cy = cell_center(*new_pos)
                            particles.emit_burst(cx, cy, players_cfg[moving_pid]["color"], count=14)
                            error_msg = ""
                            bump_state()
                        else:
                            error_msg = "Invalid move!"
                            error_timer = 2.0
                    elif screen_to_logical(click_pos[0], click_pos[1]) is not None:
                        error_msg = "Press W to enter wall mode"
                        error_timer = 2.0

        # Update animations, flashes, particles, and error toast timer
        animator.update(dt)
        particles.update(dt)

        for cell in list(wall_flashes.keys()):
            wall_flashes[cell] -= dt
            if wall_flashes[cell] <= 0:
                del wall_flashes[cell]

        if error_timer > 0:
            error_timer = max(0.0, error_timer - dt)
            if error_timer == 0.0:
                error_msg = ""

        # Celebratory neon confetti only when a human player wins (not on AI defeat)
        if game.game_over:
            ai_won = mode == "single" and game.winner == 2
            if not ai_won:
                board_rect = pygame.Rect(MARGIN, MARGIN, BOARD_PX, BOARD_PX)
                if not win_burst_done:
                    win_col = players_cfg[game.winner]["color"]
                    particles.emit_burst(board_rect.centerx, board_rect.centery, win_col, count=45, speed_range=(2.0, 6.5), life_range=(0.7, 1.4))
                    win_burst_done = True
                elif random.random() < 0.25:
                    particles.emit_confetti(board_rect, [C_P1, C_P2, C_HIGHLIGHT, C_WALL_PLACED], count=2)

        # Compute hover states & cached BFS wall-preview validation
        hovered_cell = None if (wall_mode or game.game_over or ai_thinking) else get_clicked_pawn_cell(mouse_pos)
        ghost_wall = None
        ghost_legal = False
        if wall_mode and wall_orient and not game.game_over and not ai_thinking:
            wc = get_hovered_wall_center(mouse_pos)
            if wc is not None:
                ghost_wall = (wc[0], wc[1], wall_orient)
                cache_key = (state_version, wc[0], wc[1], wall_orient)
                if preview_cache["key"] != cache_key:
                    preview_cache["key"] = cache_key
                    preview_cache["legal"] = is_wall_legal_preview(game, wc[0], wc[1], wall_orient)
                ghost_legal = preview_cache["legal"]

        frame_state = RenderState(
            game=game,
            mode=mode,
            difficulty=difficulty,
            players_cfg=players_cfg,
            animator=animator,
            particles=particles,
            wall_flashes=wall_flashes,
            wall_mode=wall_mode,
            wall_orient=wall_orient,
            ghost_wall=ghost_wall,
            ghost_legal=ghost_legal,
            legal_moves=legal_moves,
            hovered_cell=hovered_cell,
            error_msg=error_msg,
            ai_thinking=ai_thinking,
            elapsed=elapsed,
        )
        _render_frame(screen, frame_state, fonts)
        pygame.display.flip()


def _apply_ai_action(game, action):
    if action is None:
        return False
    if action[0] == "move":
        _, r, c = action
        return game.move_pawn(r, c)
    if action[0] == "wall":
        _, r, c, orient = action
        return game.place_wall(r, c, orient)
    return False


def _get_victory_modal_rects():
    """Return layout rectangles for the centered win-state modal over the board."""
    cx = MARGIN + BOARD_PX // 2
    cy = MARGIN + BOARD_PX // 2
    card_w, card_h = 360, 214
    card = pygame.Rect(cx - card_w // 2, cy - card_h // 2, card_w, card_h)
    btn_w, btn_h = 148, 42
    gap = 16
    btn_y = card.y + 126
    return {
        "card": card,
        "play_again": pygame.Rect(cx - btn_w - gap // 2, btn_y, btn_w, btn_h),
        "main_menu": pygame.Rect(cx + gap // 2, btn_y, btn_w, btn_h),
    }


def draw_victory_overlay(surface, game, mode, fonts, elapsed, players_cfg):
    """Draw a centered neon victory modal over the board with replay options."""
    global _VEIL_SURFACE
    font_big, font_med, font_small = fonts
    board_area = pygame.Rect(MARGIN - 8, MARGIN - 8, BOARD_PX + 16, BOARD_PX + 16)

    if _VEIL_SURFACE is None:
        _VEIL_SURFACE = pygame.Surface((board_area.w, board_area.h), pygame.SRCALPHA)
        _VEIL_SURFACE.fill((6, 9, 18, 155))
    surface.blit(_VEIL_SURFACE, board_area.topleft)

    rects = _get_victory_modal_rects()
    card = rects["card"]
    ai_won = mode == "single" and game.winner == 2
    accent = C_WALL_BAD if ai_won else players_cfg[game.winner]["color"]
    pulse = int(65 + 35 * math.sin(elapsed * 3.5))

    draw_neon_rect(
        surface,
        card,
        (14, 18, 34),
        accent,
        border_radius=14,
        glow_size=10,
        border_width=2,
        glow_alpha=pulse,
    )

    if ai_won:
        headline = "YOU LOST!"
        subtitle = "The AI reached your base line"
    elif mode == "single":
        p1_name = players_cfg[1]["name"]
        headline = "YOU WIN!" if p1_name == "Player 1" else f"{p1_name.upper()} WINS!"
        subtitle = "You reached the opposite base line"
    else:
        headline = f"{players_cfg[game.winner]['name'].upper()} WINS!"
        subtitle = "Reached the opposite base line"

    badge = font_small.render("GAME OVER", True, accent)
    title_font = font_med if len(headline) > 16 else font_big
    title = title_font.render(headline, True, C_TEXT_MAIN)
    sub = font_small.render(subtitle, True, C_TEXT_DIM)

    surface.blit(badge, (card.centerx - badge.get_width() // 2, card.y + 20))
    surface.blit(title, (card.centerx - title.get_width() // 2, card.y + 44))
    surface.blit(sub, (card.centerx - sub.get_width() // 2, card.y + 82))

    pygame.draw.line(surface, C_SIDEBAR_DIV, (card.x + 28, card.y + 110), (card.right - 28, card.y + 110), 1)

    mouse_pos = pygame.mouse.get_pos()
    _draw_neon_button(surface, rects["play_again"], "PLAY AGAIN", font_med, mouse_pos, C_HIGHLIGHT, elapsed=elapsed)
    _draw_neon_button(surface, rects["main_menu"], "MAIN MENU", font_med, mouse_pos, accent, elapsed=elapsed)

    hint = font_small.render("Tip: Press Ctrl+Z to undo the winning move", True, C_TEXT_DIM)
    surface.blit(hint, (card.centerx - hint.get_width() // 2, card.bottom - 28))


def _render_frame(screen, state, fonts):
    game = state.game
    players_cfg = state.players_cfg
    screen.fill(C_BG)

    draw_board_background(screen, game.current_turn, game.game_over, state.elapsed, players_cfg)
    draw_cells(screen, hovered_cell=state.hovered_cell)
    draw_goal_lines(screen, state.elapsed, players_cfg)
    draw_row_col_labels(screen, fonts[2])
    draw_placed_walls(screen, game.board, wall_flashes=state.wall_flashes)

    if not state.wall_mode and not game.game_over and not state.ai_thinking:
        draw_highlights(screen, state.legal_moves, state.elapsed, hovered_cell=state.hovered_cell)

    if state.ghost_wall is not None:
        wr, wc, orient = state.ghost_wall
        draw_ghost_wall(screen, wr, wc, orient, state.ghost_legal, state.elapsed)

    for pid in (1, 2):
        draw_pawn(
            screen,
            state.animator.get_pos(pid),
            players_cfg[pid]["color"],
            players_cfg[pid]["label"],
            fonts[1],
            is_active=(not game.game_over and game.current_turn == pid),
            elapsed=state.elapsed,
            trail=state.animator.get_trail(pid),
        )

    if game.game_over:
        draw_victory_overlay(screen, game, state.mode, fonts, state.elapsed, players_cfg)

    state.particles.draw(screen)
    draw_sidebar(screen, state, fonts)

    if state.error_msg:
        msg = fonts[1].render(state.error_msg, True, C_ERROR_TEXT)
        padding_x = 18
        padding_y = 10
        box_w = msg.get_width() + padding_x * 2
        box_h = msg.get_height() + padding_y * 2
        center_x = MARGIN + BOARD_PX // 2
        center_y = MARGIN + BOARD_PX // 2
        box_rect = pygame.Rect(center_x - box_w // 2, center_y - box_h // 2, box_w, box_h)
        draw_neon_rect(screen, box_rect, (16, 12, 24), C_ERROR_TEXT, border_radius=8, glow_size=6, border_width=2, glow_alpha=90)
        screen.blit(msg, (box_rect.x + padding_x, box_rect.y + padding_y))


def main():
    pygame.init()
    screen = pygame.display.set_mode((WIN_W, WIN_H))
    pygame.display.set_caption("Quoridor  |  CSE472s")
    fonts = make_fonts()

    while True:
        mode, difficulty = run_menu(screen, fonts)
        if mode is None:
            break

        players_cfg = run_player_setup(screen, fonts, mode, difficulty)
        if players_cfg is None:
            break
        if players_cfg == "back":
            continue

        result = run_game(screen, fonts, mode, difficulty, players_cfg=players_cfg)
        while result == "restart":
            result = run_game(screen, fonts, mode, difficulty, players_cfg=players_cfg)

    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    main()
