# Reconstructed DGI source from 0.1.0-poc.14-g4b-topography with uncompyle6 3.9.2.
# Original Python 2.7 bytecode SHA-256: 3cf797402f052a71d6e881d5811711ffc165f9603f68c90ca1cf0c5ad79d9886
"""WULF ViewModel binding for the DGI bridge (``ViewSink`` + command binding).

Model contract (all calls verified against ``frameworks/wulf/view/view_model.py``):
properties ``component`` (string marker used by JS to find the model), ``payload``
(string, the serialized bridge envelope) and ``ack`` (string); command ``onReady``.
Updates run inside ``transaction()``. After :meth:`WulfModelSink.dispose` nothing
is written to the model any more.
"""
from __future__ import absolute_import
from .. import bridge
PROP_COMPONENT, PROP_PAYLOAD, PROP_ACK = (0, 1, 2)
COMMAND_ON_READY = 'onReady'
_classes = {}

def payload_model_class(view_model_base, component, extra_commands=()):
    """Return (and cache) the ViewModel subclass for ``component``.

    ``extra_commands`` (default none) adds commands after ``onReady``; the Hangar models never use it.
    ``view_model_base`` is ``frameworks.wulf.ViewModel`` (injected so the module
    imports nothing native). The class takes no constructor arguments because
    native ``ViewComponent`` instantiates ``model()`` itself.
    """
    extra = tuple(extra_commands)
    key = (view_model_base, component, extra)
    cls = _classes.get(key)
    if cls is not None:
        return cls
    else:

        class DgiPayloadModel(view_model_base):
            _dgi_component = component
            _dgi_extra_commands = extra

            def __init__(self):
                super(DgiPayloadModel, self).__init__(properties=3, commands=1 + len(self._dgi_extra_commands))

            def _initialize(self):
                super(DgiPayloadModel, self)._initialize()
                self._addStringProperty('component', self._dgi_component)
                self._addStringProperty('payload', '{}')
                self._addStringProperty('ack', '')
                self.onReady = self._addCommand(COMMAND_ON_READY)
                for name in self._dgi_extra_commands:
                    setattr(self, name, self._addCommand(name))

            def getPayload(self):
                return self._getString(PROP_PAYLOAD)

            def setPayload(self, value):
                self._setString(PROP_PAYLOAD, value)

            def getAck(self):
                return self._getString(PROP_ACK)

            def setAck(self, value):
                self._setString(PROP_ACK, value)

        _classes[key] = DgiPayloadModel
        return DgiPayloadModel


class SinkDisposedError(RuntimeError):
    pass


class WulfModelSink(bridge.ViewSink):
    """Writes serialized envelopes into the ``payload`` property of a model."""

    def __init__(self, model):
        self._model = model
        self.instance_id = None
        self.sent = 0
        self.rejected_after_dispose = 0
        return

    def is_available(self):
        return self._model is not None

    def send(self, text):
        model = self._model
        if model is None:
            self.rejected_after_dispose += 1
            raise SinkDisposedError('model sink was disposed')
        with model.transaction() as vm:
            vm.setPayload(text)
        self.sent += 1
        return

    def send_ack(self, text):
        model = self._model
        if model is None:
            self.rejected_after_dispose += 1
            raise SinkDisposedError('model sink was disposed')
        with model.transaction() as vm:
            vm.setAck(text)
        return

    def dispose(self):
        self._model = None
        return


def bind_on_ready(model, channel):
    """Forward the native ``onReady`` command to ``channel``; returns an unbind callable."""

    def handler(*args):
        channel.handle_command(COMMAND_ON_READY, args[0] if args else None)
        return

    model.onReady += handler

    def unbind():
        model.onReady -= handler

    return unbind


def bind_command(model, command, channel, adapt=None):
    """Forward the native command ``command`` to ``channel``; returns an unbind callable."""
    event = getattr(model, command)

    def handler(*args):
        value = args[0] if args else None
        channel.handle_command(command, adapt(value) if adapt is not None else value)
        return

    event += handler

    def unbind():
        current = getattr(model, command)
        current -= handler

    return unbind
