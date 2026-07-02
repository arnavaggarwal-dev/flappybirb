"""
FLAPPY?  -- an experiment in humility  (Kivy / iOS build)
==========================================================
Same game logic as the pygame version. Rendering via Kivy Canvas + Fbo.
Touch anywhere / press Space to flap.
"""

import math
import random

# ── Kivy environment must be set before any kivy import ──────────────────────
import os
os.environ.setdefault("KIVY_NO_ENV_CONFIG", "1")

from kivy.config import Config
Config.set("graphics", "width",  "420")
Config.set("graphics", "height", "680")
Config.set("input", "mouse", "mouse,multitouch_on_demand")

from kivy.app            import App
from kivy.clock          import Clock
from kivy.core.window    import Window
from kivy.graphics       import (
    Color, Rectangle, Ellipse, Line,
    PushMatrix, PopMatrix, Rotate, Translate, Scale,
    Canvas as GCanvas,
)
from kivy.graphics.fbo   import Fbo
from kivy.graphics.texture import Texture
from kivy.uix.widget     import Widget
from kivy.core.text      import Label as CoreLabel

# --------------------------------------------------------------------------
#  CONFIG  (identical to pygame version)
# --------------------------------------------------------------------------
W, H       = 420, 680
FPS        = 60
HORIZON_Y  = int(H * 0.58)
GROUND_Y   = H - 70

GRAVITY    = 0.55
FLAP_V     = -8.4
MAX_FALL   = 12.0

PIPE_W     = 74
GAP        = 172
PIPE_SPEED = 2.9
PIPE_SPACING = 218

# colours as 0-1 floats for Kivy
def k(r, g, b, a=255):
    return (r/255, g/255, b/255, a/255)

SKY_TOP      = k(16,  6,  38)
SKY_MID      = k(54, 12,  66)
SKY_HORIZON  = k(168, 34,  96)
SUN_TOP      = k(255, 214, 66)
SUN_BOT      = k(255,  58, 132)
GRID_MAG     = k(255,  42, 140)
CYAN         = k(0,  238, 255)
PIPE_FILL    = k(10,  11,  30)
PIPE_EDGE    = k(0,  238, 255)
PIPE_LIP     = k(120, 255, 255)
GROUND_FILL  = k(8,    5,  24)
WHITE        = k(240, 240, 250)

NEON_PALETTE = [
    k(255, 45, 149),
    k(0,  238, 255),
    k(167, 92, 255),
    k(255, 214, 60),
    k(54, 255, 156),
]

# raw ints for logic that needs them
NEON_RAW = [
    (255, 45, 149),
    (0,  238, 255),
    (167, 92, 255),
    (255, 214, 60),
    (54, 255, 156),
]

def lerp(a, b, t):
    return a + (b - a) * t

def lerp_col(a, b, t):
    return tuple(lerp(a[i], b[i], t) for i in range(4))

# --------------------------------------------------------------------------
#  TAUNTS  (identical)
# --------------------------------------------------------------------------
DEATH_TAUNTS = [
    "SKILL ISSUE.",
    "THE PIPE WON.",
    "GRAVITY: UNDEFEATED.",
    "WAS THAT ON PURPOSE?",
    "A ROCK COULD DO THIS.",
    "THE BIRD DESERVED BETTER.",
    "TRY USING YOUR EYES.",
    "IMPRESSIVELY BAD.",
    "PHYSICS SAYS NO.",
    "HAVE YOU FLOWN BEFORE?",
    "TUTORIAL: CONSIDER IT.",
    "THAT PIPE HAD KIDS.",
    "BOLD OF YOU TO TRY.",
    "REFUND DENIED.",
    "DID YOU BLINK?",
    "0/10. THE BIRD AGREES.",
    "EMBARRASSING, HONESTLY.",
    "THE SUN SAW THAT.",
    "DELETE THE GAME. TRUST ME.",
    "PATHETIC. ADORABLE, THOUGH.",
    "YOUR THUMBS BETRAYED YOU.",
    "BREAKING: BIRD CAN'T FLY.",
    "YOUR ANCESTORS FELT THAT.",
    "STICK TO CHECKERS.",
    "GG. AND BY GG I MEAN NO.",
]

MENU_TAUNTS = [
    "TAP TO EMBARRASS YOURSELF",
    "PRESS SPACE. I DARE YOU.",
    "THE PIPES ARE WAITING.",
    "STILL HERE? SCARED?",
    "READY TO LOSE?",
    "FLAP TO BEGIN THE SUFFERING",
]

def score_jab(score, is_best):
    if is_best and score > 0:
        return "NEW RECORD. THE BAR WAS ON THE FLOOR."
    if score == 0:
        return "zero. a new low. literally."
    if score <= 2:
        return "%d whole pipes. slow down, legend." % score
    if score <= 5:
        return "okay, mildly less terrible."
    if score <= 10:
        return "fine. that was almost good. almost."
    return "showoff. nobody likes a showoff."

MILESTONES = {
    5:  "wow, five. calm down.",
    10: "double digits. shocking.",
    15: "okay, who ARE you",
    20: "this is getting suspicious",
    25: "are you cheating?",
    30: "the pipes fear you now",
    40: "alright, flex over",
    50: "genuinely, why.",
}

# --------------------------------------------------------------------------
#  FBO TEXT HELPERS  (glow + chromatic aberration, same visual as pygame)
# --------------------------------------------------------------------------
# CoreLabel renders to a texture we blit into an Fbo for glow processing.

def _make_label_texture(text, font_size, bold=True, color=(1,1,1,1)):
    lbl = CoreLabel(text=text, font_size=font_size, bold=bold,
                    font_name="RobotoMono",   # kivy-ios ships this; fallback ok
                    color=color)
    lbl.refresh()
    return lbl.texture

def _fbo_blur(src_fbo, factor):
    """Downsample src_fbo by `factor`, return a new Fbo at original size (blurred)."""
    sw = max(1, src_fbo.size[0] // factor)
    sh = max(1, src_fbo.size[1] // factor)
    small = Fbo(size=(sw, sh))
    with small:
        Color(1, 1, 1, 1)
        Rectangle(size=(sw, sh), texture=src_fbo.texture,
                  tex_coords=src_fbo.texture.tex_coords)
    small.draw()
    out = Fbo(size=src_fbo.size)
    with out:
        Color(1, 1, 1, 1)
        Rectangle(size=src_fbo.size, texture=small.texture,
                  tex_coords=small.texture.tex_coords)
    out.draw()
    return out

def make_neon_label(text, font_size, color, glow_passes=3, glow_factor=5,
                    chroma=False, scale=1):
    """
    Returns an Fbo containing: glow halo + optional chroma split + crisp text.
    The Fbo is sized with padding so the glow has room to bleed.
    """
    pad = 20
    tex = _make_label_texture(text, int(font_size * scale),
                               color=(color[0], color[1], color[2], 1.0))
    if tex is None:
        return None, (1, 1)

    tw, th = tex.size
    fw, fh = tw + pad * 2, th + pad * 2

    # base fbo
    base_fbo = Fbo(size=(fw, fh))
    with base_fbo:
        Color(0, 0, 0, 0)
        Rectangle(size=(fw, fh))
        Color(*color)
        Rectangle(pos=(pad, pad), size=(tw, th),
                  texture=tex, tex_coords=tex.tex_coords)
    base_fbo.draw()

    # glow fbo: blur base, overdraw multiple times
    glow_fbo = _fbo_blur(base_fbo, glow_factor)
    out = Fbo(size=(fw, fh))
    with out:
        Color(0, 0, 0, 0)
        Rectangle(size=(fw, fh))
        for _ in range(glow_passes):
            Color(color[0], color[1], color[2], 0.6)
            Rectangle(size=(fw, fh), texture=glow_fbo.texture,
                      tex_coords=glow_fbo.texture.tex_coords)
        if chroma:
            # red ghost left
            rt = _make_label_texture(text, int(font_size * scale),
                                      color=(1, 0.16, 0.31, 1))
            if rt:
                Color(1, 0.16, 0.31, 0.8)
                Rectangle(pos=(pad - 2, pad), size=(tw, th),
                           texture=rt, tex_coords=rt.tex_coords)
            # cyan ghost right
            ct = _make_label_texture(text, int(font_size * scale),
                                      color=(0.16, 0.86, 1, 1))
            if ct:
                Color(0.16, 0.86, 1, 0.8)
                Rectangle(pos=(pad + 2, pad), size=(tw, th),
                           texture=ct, tex_coords=ct.tex_coords)
        # crisp text on top
        Color(*color)
        Rectangle(pos=(pad, pad), size=(tw, th),
                  texture=tex, tex_coords=tex.tex_coords)
    out.draw()
    return out, (fw, fh)

def draw_fbo(canvas, fbo, cx, cy, alpha=1.0, scale=1.0):
    """Draw an Fbo centred at (cx, cy) into a canvas."""
    if fbo is None:
        return
    fw, fh = fbo.size
    w = fw * scale
    h = fh * scale
    with canvas:
        Color(1, 1, 1, alpha)
        Rectangle(pos=(cx - w/2, cy - h/2), size=(w, h),
                  texture=fbo.texture,
                  tex_coords=fbo.texture.tex_coords)

# --------------------------------------------------------------------------
#  PURE-LOGIC CLASSES  (identical to pygame version, no rendering calls)
# --------------------------------------------------------------------------
class Bird:
    def __init__(self):
        self.x      = 118.0
        self.y      = H * 0.42
        self.vy     = 0.0
        self.angle  = 0.0
        self.wing_t = 0.0
        self.squash = 0.0
        self.dead   = False
        self.spin   = 0.0

    def flap(self):
        self.vy     = FLAP_V
        self.squash = 1.0

    def update(self):
        self.vy = min(self.vy + GRAVITY, MAX_FALL)
        self.y += self.vy
        self.wing_t += 0.35
        if self.squash > 0:
            self.squash = max(0.0, self.squash - 0.08)
        if self.dead:
            self.spin  += 9
            self.angle  = self.spin
        else:
            target = max(-28, min(90, self.vy * 6))
            self.angle += (-target - self.angle) * 0.25

    def rect(self):
        bw, bh = 28, 20    # hitbox (same proportions as pygame BIRD_W-16, BIRD_H-12)
        return (self.x - bw/2, self.y - bh/2, bw, bh)   # x,y,w,h


class Pipe:
    def __init__(self, x):
        self.x      = float(x)
        margin      = 120
        self.gap_c  = random.randint(margin, GROUND_Y - margin)
        self.passed = False

    def top_rect(self):
        h = self.gap_c - GAP // 2
        return (self.x, GROUND_Y - h, PIPE_W, h)   # Kivy y=0 is bottom

    def bot_rect(self):
        y = self.gap_c + GAP // 2
        return (self.x, 0, PIPE_W, GROUND_Y - y)

    # collision rects in logical coords (y from top, like pygame)
    def top_logic(self):
        h = self.gap_c - GAP // 2
        return (self.x, 0, PIPE_W, h)

    def bot_logic(self):
        y = self.gap_c + GAP // 2
        return (self.x, y, PIPE_W, GROUND_Y - y)

    def update(self):
        self.x -= PIPE_SPEED

    def offscreen(self):
        return self.x + PIPE_W < 0


class Particle:
    def __init__(self, x, y, color, vx, vy, life, size):
        self.x, self.y = float(x), float(y)
        self.vx, self.vy = vx, vy
        self.life = life
        self.max  = life
        self.color= color   # kivy 4-tuple
        self.size = size

    def update(self):
        self.x  += self.vx
        self.y  += self.vy
        self.vy -= 0.15     # gravity, but Kivy y flipped so subtract
        self.life -= 1

    def alive(self):
        return self.life > 0


def rects_overlap(ax, ay, aw, ah, bx, by, bw, bh):
    """AABB test in pygame-style top-down coords."""
    return (ax < bx + bw and ax + aw > bx and
            ay < by + bh and ay + ah > by)

# --------------------------------------------------------------------------
#  GAME STATES
# --------------------------------------------------------------------------
MENU, PLAY, DEAD = 0, 1, 2

# --------------------------------------------------------------------------
#  MAIN WIDGET
# --------------------------------------------------------------------------
class FlappyWidget(Widget):

    def __init__(self, **kw):
        super().__init__(**kw)
        self.size = (W, H)

        # pre-bake static textures
        self._bg_fbo        = self._bake_bg()
        self._scanlines_fbo = self._bake_scanlines()
        self._vignette_fbo  = self._bake_vignette()
        self._bird_up_fbo   = self._bake_bird(wing_up=True)
        self._bird_dn_fbo   = self._bake_bird(wing_up=False)

        self.best = 0
        self.grid_phase = 0.0
        self.tick = 0
        self.last_death_taunt = None
        self.menu_taunt   = random.choice(MENU_TAUNTS)
        self.menu_taunt_t = 0

        # cached neon label fbos (rebuilt on death/menu change)
        self._title_fbo  = None
        self._sub_fbo    = None
        self._prompt_fbo = None
        self._taunt_fbo  = None
        self._best_fbo   = None
        self._score_fbo  = None
        self._death_fbo  = None
        self._jab_fbo    = None
        self._sc_fbo     = None
        self._again_fbo  = None
        self._mile_fbo   = None
        self._mile_text  = None

        self._rebuild_menu_labels()

        self._init_run(initial=True)
        self.state = MENU

        Window.bind(on_key_down=self._on_key)
        Clock.schedule_interval(self._tick, 1.0 / FPS)

    # ------------------------------------------------------------------
    #  LABEL CACHE HELPERS
    # ------------------------------------------------------------------
    def _rebuild_menu_labels(self):
        self._title_fbo, self._title_sz  = make_neon_label(
            "FLAPPY?", 40, NEON_PALETTE[0], glow_passes=4, glow_factor=6, scale=2)
        self._sub_fbo, self._sub_sz      = make_neon_label(
            "an experiment in humility", 13, CYAN, glow_passes=2)
        self._prompt_fbo, self._prompt_sz= make_neon_label(
            "TAP / SPACE", 22, k(54,255,156), glow_passes=2)
        self._rebuild_taunt()
        self._rebuild_best()

    def _rebuild_taunt(self):
        self._taunt_fbo, self._taunt_sz = make_neon_label(
            self.menu_taunt, 16, k(255,214,60), glow_passes=2)

    def _rebuild_best(self):
        self._best_fbo, self._best_sz = make_neon_label(
            "BEST %d" % self.best, 16, k(167,92,255), glow_passes=1)

    def _rebuild_score(self):
        self._score_fbo, self._score_sz = make_neon_label(
            str(self.score), 40, WHITE, glow_passes=3, glow_factor=5)

    def _rebuild_death_labels(self, taunt, col):
        self._death_fbo, self._death_sz = make_neon_label(
            taunt, 26, col, glow_passes=4, glow_factor=6, chroma=True, scale=2)
        jcol = k(255,214,60) if self.is_best_run else k(200,200,220)
        self._jab_fbo, self._jab_sz = make_neon_label(
            self.death_jab, 16, jcol, glow_passes=2)
        self._sc_fbo, self._sc_sz = make_neon_label(
            "SCORE %d" % self.score, 22, CYAN, glow_passes=2)
        self._again_fbo, self._again_sz = make_neon_label(
            "TAP TO SUFFER AGAIN", 16, k(54,255,156), glow_passes=2)
        self._rebuild_best()

    def _rebuild_milestone(self, text):
        col = random.choice(NEON_PALETTE)
        self._mile_fbo, self._mile_sz = make_neon_label(text, 16, col, glow_passes=2)
        self._mile_text = text

    # ------------------------------------------------------------------
    #  STATIC BAKES
    # ------------------------------------------------------------------
    def _bake_bg(self):
        fbo = Fbo(size=(W, H))
        with fbo:
            # sky gradient
            for y in range(HORIZON_Y):
                t = y / max(1, HORIZON_Y - 1)
                if t < 0.6:
                    col = lerp_col(SKY_TOP, SKY_MID, t / 0.6)
                else:
                    col = lerp_col(SKY_MID, SKY_HORIZON, (t - 0.6) / 0.4)
                Color(*col)
                # Kivy y=0 at bottom, so flip
                Rectangle(pos=(0, H - y - 1), size=(W, 1))

            # below-horizon fill
            Color(12/255, 6/255, 30/255, 1)
            Rectangle(pos=(0, 0), size=(W, H - HORIZON_Y))

            # sun
            sun_r  = 96
            sun_cx = W // 2
            sun_cy = H - HORIZON_Y + 6   # Kivy coords

            for y in range(sun_r * 2):
                t   = y / (sun_r * 2 - 1)
                col = lerp_col(SUN_BOT, SUN_TOP, t)   # flipped because Kivy y-up
                Color(*col)
                Rectangle(pos=(sun_cx - sun_r, sun_cy - sun_r + y), size=(sun_r*2, 1))

            # cut scanline bars into lower half of sun
            bar_y, thickness = sun_r + 6, 2
            while bar_y < sun_r * 2:
                Color(12/255, 6/255, 30/255, 1)
                Rectangle(pos=(sun_cx - sun_r, sun_cy - sun_r + bar_y),
                          size=(sun_r * 2, thickness))
                bar_y += thickness + 4
                thickness += 1

            # clip sun to circle by drawing dark corners — approximate with
            # 8 corner rects (fast enough for a bake)
            # Actually use an Ellipse mask: draw dark rect, punch circle with Ellipse
            # Kivy Ellipse is filled so we overlay it with the circle colour.
            # Easiest: draw sun rows only inside circle (already done above,
            # just mask outside with bg colour)
            for y in range(sun_r * 2):
                dy = y - sun_r
                inside_w = int(math.sqrt(max(0, sun_r*sun_r - dy*dy))) * 2
                outside_l = sun_r - inside_w // 2
                outside_r = sun_r - inside_w // 2
                if outside_l > 0:
                    Color(12/255, 6/255, 30/255, 1)
                    Rectangle(pos=(sun_cx - sun_r, sun_cy - sun_r + y),
                              size=(outside_l, 1))
                    Rectangle(pos=(sun_cx + sun_r - outside_r, sun_cy - sun_r + y),
                              size=(outside_r, 1))

            # horizon line
            Color(*CYAN)
            Rectangle(pos=(0, H - HORIZON_Y), size=(W, 2))

        fbo.draw()
        return fbo

    def _bake_scanlines(self):
        fbo = Fbo(size=(W, H))
        with fbo:
            Color(0, 0, 0, 0)
            Rectangle(size=(W, H))
            Color(0, 0, 0, 40/255)
            for y in range(0, H, 3):
                Rectangle(pos=(0, y), size=(W, 1))
        fbo.draw()
        return fbo

    def _bake_vignette(self):
        fbo = Fbo(size=(W, H))
        cx, cy = W / 2, H / 2
        maxd = math.hypot(cx, cy)
        step = 6
        with fbo:
            Color(0, 0, 0, 0)
            Rectangle(size=(W, H))
            for y in range(0, H, step):
                for x in range(0, W, step):
                    d = math.hypot(x - cx, y - cy) / maxd
                    a = max(0.0, (d - 0.55)) * (240/255)
                    if a > 0:
                        Color(0, 0, 0, a)
                        Rectangle(pos=(x, y), size=(step, step))
        fbo.draw()
        return fbo

    def _bake_bird(self, wing_up):
        """Draw the bird at 2x (44x32) into an Fbo."""
        bw, bh = 44, 32
        fbo = Fbo(size=(bw, bh))
        OUT   = (18/255, 16/255, 30/255, 1)
        BODY  = (255/255,220/255,40/255, 1)
        BELLY = (255/255,150/255,20/255, 1)

        def ellipse(x, y, w, h, col):
            Color(*col)
            Ellipse(pos=(x*2, bh - (y+h)*2), size=(w*2, h*2))

        def circ(cx, cy, r, col):
            Color(*col)
            Ellipse(pos=((cx-r)*2, bh-(cy+r)*2), size=(r*2*2, r*2*2))

        def poly(points, col, width=0):
            Color(*col)
            pts = []
            for px, py in points:
                pts += [px*2, bh - py*2]
            Line(points=pts, close=True, width=width if width else 1)

        with fbo:
            Color(0, 0, 0, 0)
            Rectangle(size=(bw, bh))

            # body outline
            ellipse(1, 2, 18, 13, OUT)
            ellipse(2, 3, 16, 11, BODY)
            ellipse(3, 8, 11,  6, BELLY)

            # wing
            if wing_up:
                ellipse(5, 2, 8, 5, OUT)
                ellipse(6, 3, 6, 3, (255/255,200/255,30/255,1))
            else:
                ellipse(5, 8, 8, 5, OUT)
                ellipse(6, 9, 6, 3, (230/255,170/255,20/255,1))

            # eye white
            circ(15, 6, 3, (240/255,240/255,250/255,1))
            # pupil
            circ(16, 6, 1, OUT)

            # angry brow
            Color(*OUT)
            Line(points=[12*2, bh-3*2, 17*2, bh-4*2], width=2)

            # beak
            Color(255/255,120/255,0,1)
            Line(points=[18*2, bh-6*2, 22*2, bh-7*2, 18*2, bh-9*2], close=True, width=1)

        fbo.draw()
        return fbo

    # ------------------------------------------------------------------
    #  GAME INIT
    # ------------------------------------------------------------------
    def _init_run(self, initial=False):
        self.bird      = Bird()
        self.pipes     = [Pipe(W + 60), Pipe(W + 60 + PIPE_SPACING)]
        self.particles = []
        self.score     = 0
        self.shake     = 0.0
        self.flash     = 0.0
        self.flash_col = WHITE
        self.death_timer  = 0
        self.is_best_run  = False
        self.milestone_text = None
        self.milestone_t    = 0
        self.death_jab      = None
        self._death_fbo     = None
        self._score_fbo     = None
        self._rebuild_score()
        if not initial:
            self.state = PLAY

    # ------------------------------------------------------------------
    #  INPUT
    # ------------------------------------------------------------------
    def on_touch_down(self, touch):
        self._flap_action()
        return True

    def _on_key(self, window, key, *args):
        from kivy.core.window import Keyboard
        if key in (Keyboard.keycodes.get('spacebar', 32),
                   Keyboard.keycodes.get('up', 273),
                   32, 273, 119):   # space, up, w
            self._flap_action()

    def _flap_action(self):
        if self.state == MENU:
            self._init_run()
        elif self.state == PLAY:
            self.bird.flap()
            self._spawn_flap_dust()
        elif self.state == DEAD and self.death_timer > 26:
            self.menu_taunt   = random.choice(MENU_TAUNTS)
            self._rebuild_taunt()
            self._init_run()

    def _spawn_flap_dust(self):
        for _ in range(6):
            col = random.choice(NEON_PALETTE)
            self.particles.append(Particle(
                self.bird.x - 10, self.bird.y,
                col,
                random.uniform(-2.5, -0.5), random.uniform(-1, 1),
                random.randint(14, 24), random.randint(2, 4)))

    def _spawn_death_burst(self):
        for _ in range(40):
            ang = random.uniform(0, math.tau)
            spd = random.uniform(1.5, 6)
            col = random.choice(NEON_PALETTE)
            self.particles.append(Particle(
                self.bird.x, self.bird.y, col,
                math.cos(ang) * spd, math.sin(ang) * spd + 2,  # +2: upward in Kivy
                random.randint(20, 45), random.randint(2, 5)))

    def kill(self):
        if self.bird.dead:
            return
        self.bird.dead   = True
        self.shake        = 16
        self.flash        = 200
        self.flash_col    = k(255, 60, 90)
        self._spawn_death_burst()
        self.is_best_run  = self.score > self.best
        if self.is_best_run:
            self.best = self.score
        choices = [t for t in DEATH_TAUNTS if t != self.last_death_taunt]
        taunt   = random.choice(choices)
        self.last_death_taunt = taunt
        col = random.choice(NEON_PALETTE)
        self.death_jab = score_jab(self.score, self.is_best_run)
        self._rebuild_death_labels(taunt, col)
        self.state       = DEAD
        self.death_timer = 0

    # ------------------------------------------------------------------
    #  UPDATE  (identical logic to pygame version)
    # ------------------------------------------------------------------
    def _tick(self, dt):
        self.tick += 1
        self.grid_phase = (self.grid_phase + 0.05) % 16

        for p in self.particles:
            p.update()
        self.particles = [p for p in self.particles if p.alive()]

        if self.flash > 0:
            self.flash = max(0, self.flash - 12)
        if self.shake > 0.4:
            self.shake *= 0.86
        else:
            self.shake = 0

        if self.state == MENU:
            self.bird.y = H * 0.42 + math.sin(self.tick * 0.06) * 10
            self.menu_taunt_t += 1
            if self.menu_taunt_t > 150:
                self.menu_taunt_t = 0
                self.menu_taunt   = random.choice(MENU_TAUNTS)
                self._rebuild_taunt()

        elif self.state == PLAY:
            self.bird.update()
            for pipe in self.pipes:
                pipe.update()
            if self.pipes[-1].x < W - PIPE_SPACING:
                self.pipes.append(Pipe(self.pipes[-1].x + PIPE_SPACING))
            self.pipes = [p for p in self.pipes if not p.offscreen()]

            prev_score = self.score
            for pipe in self.pipes:
                if not pipe.passed and pipe.x + PIPE_W < self.bird.x:
                    pipe.passed = True
                    self.score += 1
                    if self.score in MILESTONES:
                        self.milestone_text = MILESTONES[self.score]
                        self.milestone_t    = 90
                        self._rebuild_milestone(self.milestone_text)
            if self.score != prev_score:
                self._rebuild_score()

            if self.milestone_t > 0:
                self.milestone_t -= 1

            bx, by, bw, bh = self.bird.rect()
            if by + bh >= GROUND_Y:
                self.bird.y = GROUND_Y - bh / 2
                self.kill()
            elif by <= 0:
                self.bird.y  = bh / 2
                self.bird.vy = 1
            else:
                for pipe in self.pipes:
                    tx, ty, tw, th = pipe.top_logic()
                    bx2, by2, bw2, bh2 = pipe.bot_logic()
                    if (rects_overlap(bx, by, bw, bh, tx, ty, tw, th) or
                            rects_overlap(bx, by, bw, bh, bx2, by2, bw2, bh2)):
                        self.kill()
                        break

        elif self.state == DEAD:
            self.death_timer += 1
            if self.bird.y < GROUND_Y - 16:
                self.bird.update()
                if self.bird.y >= GROUND_Y - 16:
                    self.bird.y  = GROUND_Y - 16
                    self.bird.vy = -abs(self.bird.vy) * 0.4
                    if abs(self.bird.vy) > 1:
                        self.shake = max(self.shake, 6)
            else:
                self.bird.update()

        self._redraw()

    # ------------------------------------------------------------------
    #  DRAW
    # ------------------------------------------------------------------
    def _redraw(self):
        self.canvas.clear()
        with self.canvas:
            ox = oy = 0
            if self.shake > 0.4:
                ox = random.randint(-int(self.shake), int(self.shake))
                oy = random.randint(-int(self.shake), int(self.shake))

            # background
            Color(1, 1, 1, 1)
            Rectangle(pos=(ox, oy), size=(W, H),
                      texture=self._bg_fbo.texture,
                      tex_coords=self._bg_fbo.texture.tex_coords)

            # scrolling grid
            self._draw_grid(ox, oy)

            # pipes
            if self.state in (PLAY, DEAD):
                for pipe in self.pipes:
                    self._draw_pipe(pipe, ox, oy)

            # ground
            Color(*GROUND_FILL)
            Rectangle(pos=(ox + 0, oy + 0), size=(W, H - GROUND_Y))
            Color(*CYAN)
            Rectangle(pos=(ox + 0, oy + H - GROUND_Y), size=(W, 3))
            Color(0, 90/255, 110/255, 1)
            Rectangle(pos=(ox + 0, oy + H - GROUND_Y - 4), size=(W, 1))

            # particles
            for p in self.particles:
                a = max(0, p.life / p.max)
                Color(p.color[0], p.color[1], p.color[2], a)
                Ellipse(pos=(ox + p.x - p.size, oy + p.y - p.size),
                        size=(p.size * 2, p.size * 2))

            # bird
            self._draw_bird(ox, oy)

            # overlays
            if self.state == MENU:
                self._draw_menu(ox, oy)
            elif self.state == PLAY:
                self._draw_hud(ox, oy)
            elif self.state == DEAD:
                self._draw_dead(ox, oy)

            # flash
            if self.flash > 0:
                Color(self.flash_col[0], self.flash_col[1], self.flash_col[2],
                      self.flash / 255)
                Rectangle(pos=(0, 0), size=(W, H))

            # scanlines + vignette always on top, no shake offset
            Color(1, 1, 1, 1)
            Rectangle(pos=(0, 0), size=(W, H),
                      texture=self._scanlines_fbo.texture,
                      tex_coords=self._scanlines_fbo.texture.tex_coords)
            Rectangle(pos=(0, 0), size=(W, H),
                      texture=self._vignette_fbo.texture,
                      tex_coords=self._vignette_fbo.texture.tex_coords)

    def _draw_grid(self, ox, oy):
        vanish_x = W / 2
        vanish_y = H - HORIZON_Y   # Kivy y-up
        N = 16
        # vertical lines
        for i in range(-9, 10):
            x_bottom = W / 2 + i * 74
            Color(GRID_MAG[0], GRID_MAG[1], GRID_MAG[2], 90/255)
            Line(points=[ox + vanish_x, oy + vanish_y,
                         ox + x_bottom, oy + 0], width=1)
        # horizontal lines scrolling
        for ki in range(N):
            t = ((ki + self.grid_phase) % N) / N
            y_from_bottom = (H - HORIZON_Y) * (1.0 - t * t)
            a = 30/255 + (110/255) * t
            Color(GRID_MAG[0], GRID_MAG[1], GRID_MAG[2], a)
            Line(points=[ox + 0, oy + y_from_bottom,
                         ox + W, oy + y_from_bottom], width=1)

    def _draw_pipe(self, pipe, ox, oy):
        # top pipe: from top of screen down to gap_c - GAP//2
        top_h  = pipe.gap_c - GAP // 2
        bot_y  = pipe.gap_c + GAP // 2
        bot_h  = GROUND_Y - bot_y

        # Kivy y=0 at bottom. top pipe sits at screen top (H-top_h .. H)
        top_ky = H - top_h
        bot_ky = H - GROUND_Y        # bottom pipe sits on ground

        lip = 16
        lip_pad = 5

        for (kx, ky, kw, kh, is_top) in [
            (pipe.x, top_ky, PIPE_W, top_h, True),
            (pipe.x, bot_ky, PIPE_W, bot_h, False),
        ]:
            if kh <= 0:
                continue
            Color(*PIPE_FILL)
            Rectangle(pos=(ox+kx, oy+ky), size=(kw, kh))
            Color(*PIPE_EDGE)
            Line(rectangle=(ox+kx, oy+ky, kw, kh), width=3)
            # inner highlight
            Color(0, 120/255, 150/255, 1)
            Line(points=[ox+kx+5, oy+ky, ox+kx+5, oy+ky+kh], width=2)
            # lip
            if is_top:
                lip_y = ky
            else:
                lip_y = ky + kh - lip
            Color(*PIPE_FILL)
            Rectangle(pos=(ox+kx-lip_pad, oy+lip_y), size=(kw+lip_pad*2, lip))
            Color(*PIPE_LIP)
            Line(rectangle=(ox+kx-lip_pad, oy+lip_y, kw+lip_pad*2, lip), width=3)

    def _draw_bird(self, ox, oy):
        wing_up = self.bird.vy < 0 or math.sin(self.bird.wing_t) > 0
        fbo = self._bird_up_fbo if wing_up else self._bird_dn_fbo
        bw, bh = fbo.size

        sq = self.bird.squash
        sx = 1.0 - 0.18 * sq
        sy = 1.0 + 0.28 * sq

        cx = ox + self.bird.x
        cy = oy + (H - self.bird.y)

        PushMatrix()
        Translate(cx, cy, 0)
        Rotate(angle=self.bird.angle, axis=(0, 0, 1))
        Scale(sx, sy, 1)
        # glow pass
        Color(1, 0.9, 0.4, 0.35)
        Rectangle(pos=(-bw*0.7, -bh*0.7), size=(bw*1.4, bh*1.4),
                  texture=fbo.texture, tex_coords=fbo.texture.tex_coords)
        # crisp bird
        Color(1, 1, 1, 1)
        Rectangle(pos=(-bw/2, -bh/2), size=(bw, bh),
                  texture=fbo.texture, tex_coords=fbo.texture.tex_coords)
        PopMatrix()

    def _draw_menu(self, ox, oy):
        if self._title_fbo:
            draw_fbo(self.canvas, self._title_fbo, ox + W/2, oy + H - 150)
        if self._sub_fbo:
            draw_fbo(self.canvas, self._sub_fbo,   ox + W/2, oy + H - 205)
        if self._taunt_fbo:
            draw_fbo(self.canvas, self._taunt_fbo, ox + W/2, oy + 220)
        if (self.tick // 25) % 2 == 0 and self._prompt_fbo:
            draw_fbo(self.canvas, self._prompt_fbo, ox + W/2, oy + 160)
        if self._best_fbo:
            with self.canvas:
                Color(1, 1, 1, 1)
                Rectangle(pos=(ox+14, oy + H - 30),
                          size=self._best_sz,
                          texture=self._best_fbo.texture,
                          tex_coords=self._best_fbo.texture.tex_coords)

    def _draw_hud(self, ox, oy):
        if self._score_fbo:
            draw_fbo(self.canvas, self._score_fbo, ox + W/2, oy + H - 70)
        if self.milestone_t > 0 and self._mile_fbo:
            a = min(1.0, self.milestone_t / 40.0)
            draw_fbo(self.canvas, self._mile_fbo, ox + W/2, oy + H - 120, alpha=a)

    def _draw_dead(self, ox, oy):
        # dim overlay
        dim_a = min(150/255, self.death_timer * 8 / 255)
        with self.canvas:
            Color(0, 0, 0, dim_a)
            Rectangle(pos=(ox, oy), size=(W, H))

        if self._death_fbo:
            t   = min(1.0, self.death_timer / 12.0)
            pop = 1.35 - 0.35 * t
            fw, fh = self._death_sz
            max_w  = W - 20
            fit    = min(1.0, max_w / fw)
            scale  = min(pop, fit) if fit < 1.0 else pop
            if fw * scale > max_w:
                scale = fit
            draw_fbo(self.canvas, self._death_fbo,
                     ox + W/2, oy + H - 210, scale=scale)

        if self.death_timer > 8 and self._jab_fbo:
            a = min(1.0, (self.death_timer - 8) * 14 / 255)
            draw_fbo(self.canvas, self._jab_fbo, ox + W/2, oy + H - 270, alpha=a)

        if self.death_timer > 16 and self._sc_fbo:
            a = min(1.0, (self.death_timer - 16) * 16 / 255)
            draw_fbo(self.canvas, self._sc_fbo,   ox + W/2, oy + H - 340, alpha=a)
            if self._best_fbo:
                draw_fbo(self.canvas, self._best_fbo, ox + W/2, oy + H - 375, alpha=a)

        if self.death_timer > 28 and (self.tick // 25) % 2 == 0 and self._again_fbo:
            draw_fbo(self.canvas, self._again_fbo, ox + W/2, oy + 160)


# --------------------------------------------------------------------------
#  APP
# --------------------------------------------------------------------------
class FlappyApp(App):
    def build(self):
        Window.size       = (W, H)
        Window.clearcolor = (0, 0, 0, 1)
        return FlappyWidget()


if __name__ == "__main__":
    FlappyApp().run()
