# -*- coding: utf-8 -*-
"""
Visible Battle panel (poc.12, DIAGNOSTIC replay build only): ``DgiBattleVisiblePanel``.
A thin subclass of :class:`battle_probe.BattleInputProbeBackend`. It inherits, unchanged, the lifecycle validated in real
replays (poc.10/poc.11): ``IAppLoader`` readiness with one deferred open, the single ``WindowImpl`` (flags ``WINDOW |
WINDOW_FULLSCREEN`` = 1025, layer ``MARKER`` = 3, no parent), the idempotent open, the disposal order and the read-only
``probe.geo.*`` diagnostics. It uses ONLY the three extension points of the probe (view keyword arguments, after-view-loaded,
before-dispose) and takes the same single ``own_window`` slot, so a probe window and a panel window can never coexist.
What it adds (nothing else):
  * a replay-only guard evaluated at the deferred open (fail closed);
  * a Gameface document with a visible, non-interactive panel (``panel_battle.html``) and a ViewModel with the commands
    ``onReady`` and ``onAckSeen``;
  * the Python side of the bridge protocol, bound to ONE instance id:
      1. ``instance.attach``            payload published (type ``panel``, carries ``instance``)
      2. ``panel.js_ready``             JavaScript called ``onReady``
      3. ``panel.ack_written``          ack ``onReady`` (with ``instance``) written to the model
      4. ``panel.round_trip_confirmed`` JavaScript validated that ack and called ``onAckSeen``; Python then writes ack
                                        ``confirmed`` - JavaScript shows CONNECTED only after reading that second ack.
  * one extra read-only geometry snapshot (``post_ack``).
Deliberately NOT done (same list as the probe): no key/mouse handler, no focus call, no hit-test or transparency API, no
window flag/layer/parent/size change, no GUI control mode, no timer or polling. Payload and logs contain no player, vehicle,
account, chat or replay metadata. Nothing here can show that the real client renders the panel or that input is unaffected.
"""
from __future__ import absolute_import

import json

from .. import diagnostics, injector
from . import battle_probe, instance, wulf_model

VIEW_NAME = 'DgiBattleVisiblePanel' # the only component this backend accepts (never the empty probe)
COMMAND_ACK_SEEN = 'onAckSeen'
PAYLOAD_TYPE = 'panel'
PAYLOAD_VERSION = 1
ACK_VERSION = 1
ACK_ON_READY = 'onReady'
ACK_CONFIRMED = 'confirmed'
SNAPSHOT_POST_ACK = 'post_ack'
REASON_NOT_ELIGIBLE = 'replay_not_eligible'
REPEAT_LOG_LIMIT = 3  # log lines per repeated/late event kind and instance


class _PanelState(object):
    """Protocol state of ONE panel instance. Every handler of an obsolete instance is inert (``disposed``)."""

    def __init__(self):
        self.instance = None
        self.runtime = None
        self.unbind_ack_seen = None
        self.disposed = False
        self.js_ready = False
        self.ack_written = False
        self.confirmed = False
        self.error = None
        self.duplicates = 0
        self.rejected = 0
        self.late = 0


class BattleVisiblePanelBackend(battle_probe.BattleInputProbeBackend):
    SNAPSHOT_COUNT = battle_probe.SNAPSHOT_COUNT + 1
    PAYLOAD_MODE = 'replay_diagnostic' # value of the payload field ``mode`` (a subclass for another scope overrides it)

    def __init__(self, component, enabled=False, natives=None, collector=None, replay_state=None, injector_block=None, focus_limit=battle_probe.DEFAULT_FOCUS_LIMIT):
        battle_probe.BattleInputProbeBackend.__init__(self, component, enabled=enabled, natives=natives, collector=collector, focus_limit=focus_limit)
        self._replay_state = replay_state          # callable -> (playing, launched_as_replay), both bool; None = fail closed
        self._injector_block = injector_block      # callable -> {'name','version','build','experimental'} | None
        self.refused = 0

    # -- Backend -----------------------------------------------------------
    def load(self, spec):
        if getattr(spec, 'name', None) != VIEW_NAME:
            return injector.BackendResult(injector.BACKEND_UNSUPPORTED,
                                          'the visible panel backend only serves %s' % VIEW_NAME)
        return battle_probe.BattleInputProbeBackend.load(self, spec)

    # -- replay-only guard (fail closed) -------------------------------------
    def _eligibility(self):
        """
        ``(eligible, detail)``. Eligible only if the client is playing a replay OR was launched directly with one.
        ``BattleReplay.isPlaying()`` is the native predicate for a running replay; ``g_replayCtrl.isLoading`` is, in the CT
        sources, ``getAutoStartFileName()`` non-empty - a launch-time flag that stays true for the whole direct-replay
        session. Both are false in a normal client, so either one is a sufficient and fail-closed signal. Anything else
        (no reader, exception, malformed value) is NOT eligible.
        """
        reader = self._replay_state
        if reader is None:
            return False, 'no replay state reader'
        try:
            value = reader()
        except Exception as exc:
            return False, 'replay state unavailable (%s)' % type(exc).__name__
        if not (isinstance(value, tuple) and len(value) == 2 and isinstance(value[0], bool) and isinstance(value[1], bool)):
            return False, 'replay state malformed'
        playing, launched = value
        return bool(playing or launched), 'playing=%s launched_as_replay=%s' % (playing, launched)

    def _open_window(self, probe):
        base = battle_probe.BattleInputProbeBackend
        if probe.disposed or self._probe is not probe or probe.window_opened:
            return base._open_window(self, probe)      # stale or repeated callback: the probe's own silent no-op
        eligible, detail = self._eligibility()
        self._diag.lifecycle('panel.guard', 'id=%s eligible=%s %s' % (probe.id, eligible, detail), component=self._component, context='battle')
        if not eligible:
            self.refused += 1
            self._diag.lifecycle('panel.refused', 'id=%s no window is created (not a verified replay: %s)' % (probe.id, detail), component=self._component, context='battle')
            self._dispose(probe, REASON_NOT_ELIGIBLE)
            return None
        return base._open_window(self, probe)

    # -- extension points of the probe ----------------------------------------
    def _view_kwargs(self, probe):
        kwargs = battle_probe.BattleInputProbeBackend._view_kwargs(self, probe)
        kwargs['model'] = wulf_model.payload_model_class(self._nat.ViewModel, self._component, (COMMAND_ACK_SEEN,))
        return kwargs

    def _after_view_loaded(self, probe, view):
        if view is None:
            self._diag.lifecycle('panel.bridge.skipped', 'id=%s no view object; the panel stays static' % probe.id,
                                 component=self._component, context='battle')
            return
        state = probe.panel = _PanelState()
        model = view.getViewModel()
        runtime = instance.InstanceRuntime('battle', self._component, model, self._make_configure(probe, state), self._diag)
        state.runtime = runtime
        try:
            runtime.attach() # logs instance.attach; rolls itself back on failure
        except Exception as exc:
            state.runtime = None
            self._diag.error('panel.bridge', diagnostics.CATEGORY_BACKEND, 'attach failed: %s: %s' % (type(exc).__name__, exc),
                             component=self._component, context='battle')
            return
        try:
            state.unbind_ack_seen = wulf_model.bind_command(model, COMMAND_ACK_SEEN, runtime.channel)
        except Exception as exc:
            self._diag.error('panel.bridge', diagnostics.CATEGORY_BACKEND, 'onAckSeen binding failed: %s: %s' % (type(exc).__name__, exc), component=self._component, context='battle')

    def _before_dispose(self, probe):
        state = getattr(probe, 'panel', None)
        if state is None:
            return
        probe.panel = None
        state.disposed = True
        unbind, state.unbind_ack_seen = state.unbind_ack_seen, None
        if unbind is not None:
            try:
                unbind()
            except Exception as exc:
                self._diag.error('panel.dispose', diagnostics.CATEGORY_CLEANUP, 'onAckSeen unbind failed: %s' % exc, component=self._component, context='battle', cleanup='failed')
        runtime, state.runtime = state.runtime, None
        ok = runtime.dispose() if runtime is not None else True
        self._diag.lifecycle('panel.dispose', 'id=%s instance=%s js_ready=%s ack_written=%s round_trip=%s duplicates=%d rejected=%d late=%d cleanup_ok=%s' % (probe.id, state.instance, state.js_ready, state.ack_written, state.confirmed, state.duplicates, state.rejected, state.late, ok), component=self._component, context='battle')

    # -- Python side of the bridge protocol ------------------------------------
    def _make_configure(self, probe, state):
        backend, component, diag = self, self._component, self._diag

        def repeat_log(kind, text):
            if kind > REPEAT_LOG_LIMIT:
                return
            diag.lifecycle('panel.repeat', text, component=component, context='battle')

        def configure(channel, sink):
            iid = state.instance = channel.instance_id

            def injector_block():
                if backend._injector_block is None:
                    return None
                try:
                    return backend._injector_block()
                except Exception:
                    return None

            def publish(reason):
                body = {'version': PAYLOAD_VERSION, 'component': component, 'context': 'battle', 'instance': iid, 'injector': injector_block(), 'mode': backend.PAYLOAD_MODE, 'error': state.error}
                outcome = channel.publish(PAYLOAD_TYPE, body)
                diag.lifecycle('panel.publish', 'id=%s instance=%s outcome=%s (reason=%s)' % (probe.id, iid, outcome, reason), component=component, context='battle')
                return outcome

            def write_ack(kind):
                sink.send_ack(json.dumps({'v': ACK_VERSION, 'ack': kind, 'context': 'battle', 'component': component, 'instance': iid}, sort_keys=True))

            def late():
                state.late += 1
                repeat_log(state.late, 'id=%s instance=%s command after disposal rejected' % (probe.id, iid))

            def fail(code, text):
                state.error = code
                diag.warning('panel.bridge', diagnostics.CATEGORY_BRIDGE, text, component=component, context='battle')
                try:
                    publish(code)
                except Exception:
                    pass # the window and the lifecycle are unaffected

            def on_ready(arg=None):
                if state.disposed:
                    return late()
                if state.js_ready:
                    state.duplicates += 1
                    return repeat_log(state.duplicates, 'id=%s instance=%s duplicate onReady rejected' % (probe.id, iid))
                state.js_ready = True
                diag.lifecycle('panel.js_ready', 'id=%s instance=%s JavaScript called onReady' % (probe.id, iid),
                               component=component, context='battle')
                try:
                    write_ack(ACK_ON_READY)
                except Exception as exc:
                    return fail('ack_failed', 'ack not delivered: %s: %s' % (type(exc).__name__, exc))
                state.ack_written = True
                diag.lifecycle('panel.ack_written', 'id=%s instance=%s ack=%s written to the model' % (
                    probe.id, iid, ACK_ON_READY), component=component, context='battle')

            def on_ack_seen(arg=None):
                if state.disposed:
                    return late()
                if not state.ack_written:
                    state.rejected += 1
                    return repeat_log(state.rejected, 'id=%s instance=%s onAckSeen before any ack rejected' % (probe.id, iid))
                if state.confirmed:
                    state.duplicates += 1
                    return repeat_log(state.duplicates, 'id=%s instance=%s duplicate onAckSeen rejected' % (probe.id, iid))
                state.confirmed = True
                diag.lifecycle('panel.round_trip_confirmed', 'id=%s instance=%s JavaScript read and validated the ack and '
                               'called onAckSeen' % (probe.id, iid), component=component, context='battle')
                try:
                    write_ack(ACK_CONFIRMED)
                    diag.lifecycle('panel.confirm_written', 'id=%s instance=%s ack=%s written to the model' % (
                        probe.id, iid, ACK_CONFIRMED), component=component, context='battle')
                except Exception as exc:
                    fail('confirm_failed', 'confirmation not delivered: %s: %s' % (type(exc).__name__, exc))
                backend._geo_snapshot(probe, SNAPSHOT_POST_ACK)    # read-only

            def dispose():
                state.disposed = True                              # callbacks still in flight are rejected from now on

            channel.register_command(wulf_model.COMMAND_ON_READY, on_ready)
            channel.register_command(COMMAND_ACK_SEEN, on_ack_seen)
            publish('attach')
            return dispose

        return configure
