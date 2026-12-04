# Reconstructed DGI source from 0.1.0-poc.14 with uncompyle6 3.9.2.
# Original Python 2.7 bytecode SHA-256: cd86cb4de39c3073df9c3afe1d6a02394101c098f6971b636498c09c8bd496ae
"""Read-only player telemetry for a battle (``BattleTelemetrySource``).

Only the local player's own data is read; nothing about hidden enemy state is accessed and no
gameplay input is generated. Every value is either taken from a verified native source or is
``None`` ("unavailable") - nothing is estimated or simulated at runtime.

Sources (CT 2.4.2 decompiled Python, tag [SRC]; NOT yet observed in a running client):

* ``battle_time`` - elapsed seconds of the BATTLE period: ``arena.onPeriodChange(period, endTime,
  length, info)`` (the event the native ``ArenaPeriodListener`` uses) gives the anchor, and
  ``BigWorld.serverTime()`` the clock, exactly like ``ArenaPeriodController._calculate``
  (``elapsed = length - (endTime - serverTime)``). While the period is BATTLE one
  ``BigWorld.callback`` is armed for the next whole second (the native controller also ticks at
  1 Hz); it is cancelled on any other period and on :meth:`stop`.
* ``damage`` - total damage dealt by the player: ``personalEfficiencyCtrl.onTotalEfficiencyUpdated``
  (aggregated from ``PLAYER_DAMAGED_HP_ENEMY`` feedback, the controller behind the native damage
  log) and ``getTotalEfficiency(PERSONAL_EFFICIENCY_TYPE.DAMAGE)`` for the initial value.
* ``shots`` - **no reliable source exists**. The only own-fire signals found are not usable:
  ``g_playerEvents.onTracerReceived(shotID)`` fires for every shooter and carries no shooter id;
  ``ammo.onGunReloadTimeSet`` also fires for ammunition/shell changes (an inference the project
  refuses to make); wrapping ``Avatar.shoot`` would be a monkey-patch. ``shots`` is therefore always
  ``None`` ("N/A").

The source never raises into the client: native failures are reported through diagnostics and the
affected value stays ``None``. ``stop`` is idempotent and a callback that fires after ``stop``
(or from an earlier start) is ignored.
"""
from __future__ import absolute_import
from .. import diagnostics
from . import natives as natives_mod
SHOTS_SOURCE = None
STATUS_OK = 'ok'
STATUS_UNAVAILABLE = 'unavailable'

class BattleTelemetrySource(object):

    def __init__(self, natives=None, collector=None, component='dgi_battle_telemetry'):
        self._natives = natives
        self._diag = collector if collector is not None else diagnostics.default_collector()
        self._component = component
        self._listener = None
        self._arena = None
        self._ctrl = None
        self._callback_id = None
        self._generation = 0
        self._started = False
        self._snapshot = {'battle_time': None, 'damage': None, 'shots': None}
        self.status = {'battle_time': STATUS_UNAVAILABLE, 'damage': STATUS_UNAVAILABLE, 'shots': STATUS_UNAVAILABLE}
        self.updates = 0
        return

    @property
    def snapshot(self):
        return dict(self._snapshot)

    def is_started(self):
        return self._started

    def start(self, listener):
        """Subscribe and return the initial snapshot. ``listener(snapshot)`` is called on changes."""
        if self._started:
            raise RuntimeError('telemetry source already started')
        nat = self._natives
        if nat is None:
            nat = self._natives = natives_mod.load_battle_telemetry()
        self._nat = nat
        self._listener = None
        self._started = True
        self._generation += 1
        self._start_time()
        self._start_damage()
        self._listener = listener
        return self.snapshot

    def stop(self):
        """Idempotent. Disconnects every listener and cancels the timer."""
        if not self._started:
            return True
        else:
            self._started = False
            self._generation += 1
            self._listener = None
            ok = self._cancel_timer()
            arena, self._arena = self._arena, None
            ctrl, self._ctrl = self._ctrl, None
            if arena is not None:
                ok = self._unsubscribe(arena.onPeriodChange, self._on_period, 'arena.onPeriodChange') and ok
            if ctrl is not None:
                ok = self._unsubscribe(ctrl.onTotalEfficiencyUpdated, self._on_efficiency, 'onTotalEfficiencyUpdated') and ok
            return ok

    def _start_time(self):
        nat = self._nat
        try:
            arena = nat.get_arena()
            if arena is None:
                raise RuntimeError('arena not available')
            arena.onPeriodChange += self._on_period
            self._arena = arena
            self._apply_period(arena.period, arena.periodEndTime, arena.periodLength)
        except Exception as exc:
            self._arena = None
            self._warn('battle_time source unavailable: %s: %s' % (type(exc).__name__, exc))

        return

    def _on_period(self, period, end_time, length, *args):
        if not self._started:
            return
        try:
            self._apply_period(period, end_time, length)
        except Exception as exc:
            self._warn('period update failed: %s: %s' % (type(exc).__name__, exc))

    def _apply_period(self, period, end_time, length):
        nat = self._nat
        self._cancel_timer()
        if period == nat.PERIOD_BATTLE:
            self._tick(self._generation)
            return
        else:
            if period == nat.PERIOD_AFTERBATTLE:
                if self._snapshot['battle_time'] is None:
                    self._set('battle_time', 0)
                self.status['battle_time'] = STATUS_OK
                return
            self.status['battle_time'] = STATUS_OK
            self._set('battle_time', 0)
            return

    def _tick(self, generation):
        if not self._started or generation != self._generation:
            return
        self._callback_id = None
        arena, nat = self._arena, self._nat
        try:
            remaining = arena.periodEndTime - nat.server_time()
            elapsed = arena.periodLength - remaining
            elapsed = max(0.0, min(float(arena.periodLength), float(elapsed)))
            self.status['battle_time'] = STATUS_OK
            self._set('battle_time', int(elapsed))
            delay = max(0.05, int(elapsed) + 1 - elapsed)
            self._callback_id = nat.callback(delay, (lambda : self._tick(generation)))
        except Exception as exc:
            self.status['battle_time'] = STATUS_UNAVAILABLE
            self._set('battle_time', None)
            self._warn('battle time tick failed: %s: %s' % (type(exc).__name__, exc))

        return

    def _cancel_timer(self):
        callback_id, self._callback_id = self._callback_id, None
        if callback_id is None:
            return True
        else:
            try:
                self._nat.cancel_callback(callback_id)
                return True
            except Exception as exc:
                self._diag.error('telemetry.timer', diagnostics.CATEGORY_CLEANUP, 'cancel failed: %s' % exc, component=self._component, context='battle', cleanup='failed')
                return False

            return

    def _start_damage(self):
        nat = self._nat
        try:
            ctrl = nat.get_efficiency_ctrl()
            if ctrl is None:
                raise RuntimeError('personal efficiency controller not available in this mode')
            ctrl.onTotalEfficiencyUpdated += self._on_efficiency
            self._ctrl = ctrl
            self.status['damage'] = STATUS_OK
            self._set('damage', self._to_count(ctrl.getTotalEfficiency(nat.DAMAGE_TYPE)))
        except Exception as exc:
            self._ctrl = None
            self.status['damage'] = STATUS_UNAVAILABLE
            self._warn('damage source unavailable: %s: %s' % (type(exc).__name__, exc))

        return

    def _on_efficiency(self, totals):
        if not self._started:
            return
        try:
            if self._nat.DAMAGE_TYPE in totals:
                self._set('damage', self._to_count(totals[self._nat.DAMAGE_TYPE]))
        except Exception as exc:
            self._warn('damage update failed: %s: %s' % (type(exc).__name__, exc))

    @staticmethod
    def _to_count(value):
        number = int(value)
        if number < 0:
            raise ValueError('negative counter: %r' % (value,))
        return number

    def _set(self, key, value):
        if self._snapshot[key] == value:
            return
        else:
            self._snapshot[key] = value
            self.updates += 1
            listener = self._listener
            if listener is not None:
                try:
                    listener(self.snapshot)
                except Exception as exc:
                    self._warn('telemetry listener failed: %s: %s' % (type(exc).__name__, exc))

            return

    def _unsubscribe(self, event, handler, label):
        try:
            event -= handler
            return True
        except Exception as exc:
            self._diag.error('telemetry.unsubscribe', diagnostics.CATEGORY_CLEANUP, '%s: %s' % (label, exc), component=self._component, context='battle', cleanup='failed')
            return False

    def _warn(self, message):
        self._diag.warning('telemetry', diagnostics.CATEGORY_BACKEND, message, component=self._component, context='battle')
