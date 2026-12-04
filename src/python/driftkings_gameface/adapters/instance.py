# Reconstructed DGI source from 0.1.0-poc.14-g4b-topography with uncompyle6 3.9.2.
# Original Python 2.7 bytecode SHA-256: 7853c68e083d03183e20ebe26edee274bf5c76ee8f888f1e51e04cc04c05c346
"""Per-view runtime: bridge channel + model sink + command binding + consumer hook.

One :class:`InstanceRuntime` exists per native view instance (a hangar plugin
presenter, or the owned battle view). ``configure(channel, sink)`` is supplied by
the consumer mod: it registers commands and publishes payloads, and may return
a disposer. ``dispose`` is idempotent and reports cleanup failures instead of
raising; it does NOT prove that the native view released its resources.
"""
from __future__ import absolute_import
from .. import bridge, diagnostics
from . import hangar_requests, wulf_model
_generation = [
 0]

def next_instance_id(context):
    _generation[0] += 1
    return '%s#%d' % (context, _generation[0])


class InstanceRuntime(object):

    def __init__(self, context, component, model, configure, collector=None, request_owner=None):
        self.context = context
        self.instance_id = next_instance_id(context)
        self.component = component
        self._model = model
        self._request_owner = request_owner
        self._unbind_request = None
        self._configure = configure
        self._diag = collector if collector is not None else diagnostics.default_collector()
        self.channel = None
        self.sink = None
        self._unbind = None
        self._user_dispose = None
        self.disposed = False
        self.cleanup_errors = []
        return

    def attach(self):
        """Create the channel, bind the model and call the consumer. Rolls back on failure."""
        if self.disposed or self.channel is not None:
            raise RuntimeError('instance already attached or disposed')
        self.channel = bridge.BridgeChannel(self.component, collector=self._diag, require_js_ready=False)
        self.sink = wulf_model.WulfModelSink(self._model)
        self.channel.instance_id = self.sink.instance_id = self.instance_id
        try:
            self._unbind = wulf_model.bind_on_ready(self._model, self.channel)
            if self._request_owner is not None:
                adapt = hangar_requests.register(self.channel, self._request_owner, self.instance_id,
                                                 lambda: not self.disposed, self._diag)
                self._unbind_request = wulf_model.bind_command(self._model, 'onRequest', self.channel, adapt)
            self.channel.attach(self.sink)
            self._user_dispose = self._configure(self.channel, self.sink)
        except Exception as exc:
            self._diag.error('instance.attach', diagnostics.CATEGORY_BACKEND, '%s: %s' % (type(exc).__name__, exc), component=self.component, context=self.context)
            self.dispose()
            raise

        self._diag.lifecycle('instance.attach', 'id=%s component=%s attached (channel=%s)' % (
         self.instance_id, self.component, self.channel.state), component=self.component, context=self.context)
        return

    def dispose(self):
        """Idempotent. Returns True if every cleanup step succeeded."""
        if self.disposed:
            return not self.cleanup_errors
        else:
            self.disposed = True
            outcomes = []
            steps = [
             (
              'user', self._user_dispose),
             (
              'unbind', self._unbind),
             ('unbind_request', self._unbind_request),
             (
              'channel', self.channel.close if self.channel is not None else None),
             (
              'sink', self.sink.dispose if self.sink is not None else None)]
            for label, step in steps:
                if step is None:
                    outcomes.append('%s:skipped' % label)
                    continue
                try:
                    step()
                    outcomes.append('%s:ok' % label)
                except Exception as exc:
                    outcomes.append('%s:FAILED' % label)
                    text = '%s: %s' % (type(exc).__name__, exc)
                    self.cleanup_errors.append((label, text))
                    self._diag.error('instance.dispose', diagnostics.CATEGORY_CLEANUP, 'cleanup step %s failed: %s' % (label, text), component=self.component, context=self.context, cleanup='failed')

            self._model = None
            self._user_dispose = None
            self._unbind = None
            self._unbind_request = None
            self._diag.lifecycle('instance.dispose', 'id=%s component=%s disposed steps=%s errors=%d' % (
             self.instance_id, self.component, (',').join(outcomes), len(self.cleanup_errors)), component=self.component, context=self.context)
            return not self.cleanup_errors
