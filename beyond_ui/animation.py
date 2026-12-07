"""Source springs with finite lifetimes. No bpy, timer or GPU work on import."""

from contextlib import contextmanager, nullcontext
from .optics import active_lift, optical_scope
from math import isfinite
from time import monotonic
from weakref import WeakSet


_REST = nullcontext()


class AnimationSettings:
    """Mutable backend policy. None strength inherits the nearest parent value."""

    def __init__(self, *, enabled=True, strength=None, speed=1.0):
        self._listeners = WeakSet()
        self._enabled = bool(enabled)
        self._strength = self._validate(strength)
        self.speed = speed

    @staticmethod
    def _validate(value):
        if value is None:
            return None
        value = float(value)
        if not isfinite(value) or value < 0:
            raise ValueError("Animation strength must be finite and nonnegative")
        return value

    def _changed(self):
        for motion in tuple(self._listeners):
            motion.clear()

    @property
    def speed(self):
        return self._speed

    @speed.setter
    def speed(self, value):
        value = float(value)
        if not isfinite(value) or not 0.25 <= value <= 4:
            raise ValueError("Animation speed must be finite in [0.25, 4]")
        if value != getattr(self, "_speed", None):
            self._speed = value
            self._changed()

    @property
    def enabled(self):
        return self._enabled

    @enabled.setter
    def enabled(self, value):
        value = bool(value)
        if value != self._enabled:
            self._enabled = value
            self._changed()

    @property
    def strength(self):
        return self._strength

    @strength.setter
    def strength(self, value):
        value = self._validate(value)
        if value != self._strength:
            self._strength = value
            self._changed()


animation_defaults = AnimationSettings(strength=1.0)


class Motion:
    """One retained control's chrome; logical hit regions never deform.

    Regions are declared by its painter. Only visible regions are retained.
    A host calls input() before dispatching an event and schedules while active.
    Text remains stationary, like the source's hover lens presentation.
    """

    def __init__(self, settings=None, *, clock=monotonic):
        self.settings = settings or AnimationSettings()
        self.clock = clock
        self.toggle = False
        self._amplitude_scale = 1.0
        self.wake = None
        self.regions = {}
        self.tracks = {}
        self.positions = {}
        self.lifts = {}
        self.attention_start = None
        self.attention_seen = False
        self.attention_cycle = -1
        self.hover = self.pressed = self.pointer = None
        self.parents = ()
        self.bind(())

    def bind(self, parents, wake=None):
        policies = (animation_defaults, *parents, self.settings)
        if policies != self.parents:
            for policy in self.parents:
                policy._listeners.discard(self)
            self.parents = policies
            for policy in policies:
                policy._listeners.add(self)
            self.clear()
        self.wake = wake

    @property
    def amplitude_scale(self):
        return self._amplitude_scale

    @amplitude_scale.setter
    def amplitude_scale(self, value):
        value = AnimationSettings._validate(value)
        if value is None:
            raise ValueError("Amplitude scale must be a finite nonnegative number")
        if value != self._amplitude_scale:
            self._amplitude_scale = value
            self.clear()

    @property
    def strength(self):
        value = 1.0
        for policy in self.parents:
            if not policy.enabled or policy.strength == 0:
                return 0.0
            if policy.strength is not None:
                value = policy.strength
        return value * self.amplitude_scale

    @property
    def speed(self):
        return next((p.speed for p in reversed(self.parents) if p.speed != 1.0), 1.0)

    def clear(self):
        changed = bool(self.tracks or self.positions or self.lifts or self.attention_start is not None)
        self.attention_start = None
        self.tracks.clear()
        self.positions.clear()
        self.lifts.clear()
        self.hover = self.pressed = self.pointer = None
        if changed and self.wake:
            self.wake(self)

    def begin_paint(self):
        self.regions.clear()

    def region(self, key, rect, *, circular=False):
        # Bounded even if a consumer accidentally emits an unvirtualized list.
        if len(self.regions) < 256 or key in self.regions:
            self.regions[key] = (tuple(rect), circular)

    def sample(self, key, now=None):
        track = self.tracks.get(key)
        if track is None or not self.strength:
            return (1.0, 1.0), 0.0
        start, amount, initial, angle, toggle = track
        now = self.clock() if now is None else now
        from .gpu.style import release_shape

        return release_shape(amount, (now - start) * self.speed, initial, toggle), angle

    def pulse(self, key, amount=0.14, angle=0.0, *, toggle=False):
        toggle = toggle or self.toggle
        strength = self.strength
        if not strength:
            return
        now = self.clock()
        shape, old_angle = self.sample(key, now)
        if shape != (1.0, 1.0):
            angle = old_angle  # No directional discontinuity while retargeting.
        if len(self.tracks) >= 32 and key not in self.tracks:
            self.tracks.pop(next(iter(self.tracks)))
        # Preserve source amplitude at 1x; cap extreme user strength safely.
        amplitude = max(-0.85, min(0.85, amount * strength))
        self.tracks[key] = (now, amplitude, shape[0] - 1.0, angle, toggle)
        if self.wake:
            self.wake(self)

    def attention(self):
        if self.attention_seen or not self.strength:
            return
        self.attention_seen = True
        self.attention_start = self.clock()
        self.attention_cycle = 0
        self.pulse("body", 0.06)

    def attention_amount(self):
        if self.attention_start is None or not self.strength:
            return 0.0
        from math import sin, pi
        elapsed = (self.clock() - self.attention_start) * self.speed
        if elapsed >= 6.0:
            return 0.0
        return sin(pi * (elapsed % 2.0) / 2.0) ** 2 * min(1.0, self.strength)

    def advance(self):
        from .gpu.style import SWITCH_DURATION, HANDLE_DURATION

        now = self.clock()
        if self.attention_start is not None:
            elapsed = (now - self.attention_start) * self.speed
            if not self.strength or elapsed >= 6.0:
                self.attention_start = None
            elif int(elapsed / 2.0) != self.attention_cycle:
                self.attention_cycle = int(elapsed / 2.0)
                self.pulse("body", 0.06)
        for key, track in tuple(self.tracks.items()):
            duration = SWITCH_DURATION if track[4] else HANDLE_DURATION
            if not self.strength or (now - track[0]) * self.speed >= duration:
                del self.tracks[key]
        for key, (start, _, _) in tuple(self.positions.items()):
            if not self.strength or (now - start) * self.speed >= 0.36:
                del self.positions[key]
        moving_lift = False
        for key, (_, _, target) in tuple(self.lifts.items()):
            if not self.strength or self.lift(key, now) == target:
                del self.lifts[key]
            else:
                moving_lift = True
        return bool(self.tracks or self.positions or moving_lift or self.attention_start is not None)

    def position(self, key, value):
        """Read-only eased switch travel; external changes settle immediately."""
        track = self.positions.get(key)
        if track is None or track[2] != float(value) or not self.strength:
            return float(value)
        from .gpu.style import switch_position

        return switch_position(
            track[1], track[2], (self.clock() - track[0]) * self.speed, duration=0.36
        )

    def retarget(self, key, before, after):
        if not self.strength:
            return
        start = self.position(key, before)
        if len(self.positions) >= 32 and key not in self.positions:
            self.positions.pop(next(iter(self.positions)))
        self.positions[key] = (self.clock(), start, float(after))
        self.pulse(key, 0.24, toggle=True)

    def lift(self, key, now=None):
        if key is None or not self.strength:
            return 0.0
        track = self.lifts.get(key)
        if track is None:
            return float(self.pressed == key)
        start, initial, target = track
        elapsed = max(0.0, (self.clock() if now is None else now) - start)
        value = target + (initial - target) * (0.82 ** (60.0 * elapsed * self.speed))
        return target if abs(value - target) < 0.01 else value

    def _press(self, key):
        if self.pressed == key:
            return
        now = self.clock()
        if self.pressed is not None and self.strength:
            self.lifts[self.pressed] = (now, self.lift(self.pressed, now), 0.0)
        if key is not None and self.strength:
            self.lifts[key] = (now, self.lift(key, now), 1.0)
        self.pressed = key

    def input(self, event, x, y):
        from .gpu.style import hover_impulse, velocity_impulse

        if event.type in {"WINDOW_DEACTIVATE", "ESC", "RIGHTMOUSE"}:
            self.clear()
            return
        if event.type not in {"MOUSEMOVE", "LEFTMOUSE"}:
            return
        now = self.clock()
        previous = self.pointer
        dx, dy, dt = (
            (x - previous[0], y - previous[1], now - previous[2])
            if previous
            else (0, 0, 1 / 60)
        )
        self.pointer = (x, y, now)
        target = next(
            (
                key
                for key, (r, _) in reversed(tuple(self.regions.items()))
                if r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3]
            ),
            None,
        )
        if target is not None and target != self.hover:
            r, circular = self.regions[target]
            amount, angle = hover_impulse(r[2], r[3], circular, dx, -dy, dt)
            self.pulse(target, amount, angle)
        self.hover = target
        if event.type == "LEFTMOUSE":
            if event.value in {"PRESS", "DOUBLE_CLICK"}:
                self._press(target)
                if target is not None:
                    self.pulse(target, -0.10)
            elif event.value == "RELEASE":
                if self.pressed is not None:
                    amount, angle = velocity_impulse(dx, -dy, dt)
                    self.pulse(self.pressed, max(0.24, amount), angle)
                self._press(None)
        elif self.pressed is not None and (dx or dy):
            amount, angle = velocity_impulse(dx, -dy, dt)
            self.pulse(self.pressed, amount, angle)

    def deform(self, key, rect):
        """Transform retained geometry only. No allocation on the resting path."""
        shape, angle = self.sample(key)
        lift = self.lift(key) if self.lifts or self.pressed is not None else 0.0
        deformation = _REST if shape == (1.0, 1.0) else self._deformed(rect, shape, angle)
        return self._lifted(deformation, lift) if lift else deformation

    @staticmethod
    @contextmanager
    def _lifted(deformation, lift):
        with optical_scope(active_lift, lift), deformation:
            yield

    @staticmethod
    @contextmanager
    def _deformed(rect, shape, angle):
        import gpu
        from mathutils import Matrix

        x, y, w, h = rect
        with gpu.matrix.push_pop():
            gpu.matrix.translate((x + w / 2, y + h / 2, 0))
            if angle:
                gpu.matrix.multiply_matrix(Matrix.Rotation(angle, 4, "Z"))
            gpu.matrix.scale((*shape, 1))
            if angle:
                gpu.matrix.multiply_matrix(Matrix.Rotation(-angle, 4, "Z"))
            gpu.matrix.translate((-x - w / 2, -y - h / 2, 0))
            yield
