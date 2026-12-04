# -*- coding: utf-8 -*-
"""Minimal DGI API example using no native World of Tanks modules.

Run from the repository root:
    python examples/basic_usage.py

The activation result is UNSUPPORTED unless a real native Backend adapter is
provided. This example only demonstrates registration, compatibility checks,
the bridge protocol and lifecycle reporting.
"""
from __future__ import print_function

import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'src', 'python'))

from driftkings_gameface import (  # noqa: E402
    ClientInfo,
    Framework,
)
from driftkings_gameface.compatibility import (
    API_RESOURCE_TREE,
    API_WULF_VIEW,
    API_WULF_WINDOW,
)


def main():
    client = ClientInfo(
        realm='CT',
        version_text='v.2.4.2.0 Common Test #996',
        available_apis=(API_WULF_VIEW, API_WULF_WINDOW, API_RESOURCE_TREE),
    )

    # The source tree has no native backend. allow_unvalidated keeps this
    # demonstration engine-independent; activation still fails safely.
    framework = Framework(client, allow_unvalidated=True)

    framework.register_view(
        name='BasicPanel',
        owner='example.basic',
        context='hangar',
        resource='mods/example/basic/panel',
        scripts=('coui://gui/gameface/mods/example/basic.js',),
        styles=('coui://gui/gameface/mods/example/basic.css',),
    )

    channel = framework.bridge_for('BasicPanel')
    publish_result = channel.publish(
        'panel.status',
        {'message': 'DGI example', 'ready': True},
    )

    # No sink is attached, so the payload is buffered rather than delivered.
    activation = framework.activate('BasicPanel', 'hangar')
    print('registered:', framework.registry.names())
    print('published:', publish_result)
    print('activation:', activation.status)
    print('reason:', activation.reason)
    print('lifecycle:', framework.get_status('BasicPanel'))

    removal = framework.remove_view('BasicPanel', 'example.basic')
    print('removed:', removal.status)
    print('shutdown:', framework.shutdown())


if __name__ == '__main__':
    main()
