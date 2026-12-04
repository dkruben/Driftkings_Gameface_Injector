# Reconstructed DGI source from 0.1.0-poc.14-g4b-topography with uncompyle6 3.9.2.
# Original Python 2.7 bytecode SHA-256: 51f906d8a778daa6e5d4023b4195d335ee8bf9addb87a3e089966c898108a7c4
"""The only module that imports World of Tanks client modules.

Each loader returns a plain namespace with exactly the symbols an adapter
needs. All symbols below were located in the decompiled CT 2.4.2 / EU 2.4.1
sources (see docs/NATIVE_CONTRACTS.md and docs/PHASE2A_REPORT.md for paths).
Loaders raise ``ImportError`` when a symbol is missing; adapters translate
that into an explicit UNSUPPORTED result.
"""
from __future__ import absolute_import

class Natives(object):
    """Simple attribute bag (also used by tests to inject simulated natives)."""

    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)

    def missing(self, *names):
        return [n for n in names if not hasattr(self, n)]


def load_common():
    from frameworks.wulf import ViewModel
    from gui.impl.gen import R
    return Natives(ViewModel=ViewModel, R=R)


def load_hangar():
    """Symbols for the user-missions plugin route (hangar)."""
    base = load_common()
    from gui.impl.lobby.user_missions.hangar_widget.plugins import IUserMissionPlugin
    from gui.impl.lobby.user_missions.hangar_widget.services import IMissionsContainerService
    from gui.impl.pub.view_component import ViewComponent
    from gui.shared.system_factory import registerUserMissionPlugins
    from helpers import dependency

    def get_service():
        return dependency.instance(IMissionsContainerService)

    return Natives(ViewModel=base.ViewModel, R=base.R, IUserMissionPlugin=IUserMissionPlugin, ViewComponent=ViewComponent, registerUserMissionPlugins=registerUserMissionPlugins, get_service=get_service)


def load_battle():
    """Symbols for the owned battle window (same window flags/layer pattern as RandomHUDWindow)."""
    base = load_common()
    from frameworks.wulf import WindowFlags, WindowLayer, WindowStatus
    from gui.impl.pub import WindowImpl
    from gui.impl.pub.view_component import ViewComponent
    from helpers import dependency
    from skeletons.gui.battle_session import IBattleSessionProvider
    from skeletons.gui.impl import IGuiLoader
    from skeletons.gui.app_loader import IAppLoader, ApplicationStateID
    from gui.app_loader.settings import APP_NAME_SPACE

    def get_session_provider():
        return dependency.instance(IBattleSessionProvider)

    def get_app_loader():
        return dependency.instance(IAppLoader)

    def get_windows_manager():
        return dependency.instance(IGuiLoader).windowsManager

    import BigWorld

    def get_viewport_size():
        return BigWorld.windowSize()

    def get_player():
        return BigWorld.player()

    nat = Natives(ViewModel=base.ViewModel, R=base.R, WindowFlags=WindowFlags, WindowLayer=WindowLayer, WindowImpl=WindowImpl, ViewComponent=ViewComponent, WindowStatus=WindowStatus, get_session_provider=get_session_provider, get_windows_manager=get_windows_manager, get_app_loader=get_app_loader, ApplicationStateID=ApplicationStateID, BATTLE_APP_NS=APP_NAME_SPACE.SF_BATTLE, callback=BigWorld.callback, get_viewport_size=get_viewport_size, get_player=get_player)
    _add_arena_identity(nat, dependency, IBattleSessionProvider)
    return nat


def _add_arena_identity(nat, dependency, IBattleSessionProvider):
    """Read-only arena identity for the Topography-only variant (optional: a failure only leaves these names unset).

    Sources (CT sources): ``BattleSessionProvider.start`` assigns ``arenaVisitor`` and ``isReplayPlaying`` BEFORE it fires
    ``onBattleSessionStart`` (``gui/battle_control/battle_session.py:205-222``); the visitor returns ``getArenaGuiType()``,
    ``getArenaBonusType()`` and ``getArenaUniqueID()`` from the live arena (UNKNOWN/0 on an ``AttributeError``,
    ``gui/battle_control/arena_visitor.py:17-56, 681-687``); ``constants.ARENA_GUI_TYPE.MAPS_TRAINING`` and
    ``ARENA_BONUS_TYPE.MAPS_TRAINING`` (``common/constants.py:228, 308``). Nothing is written.
    """
    try:
        from constants import ARENA_GUI_TYPE, ARENA_BONUS_TYPE
        nat.ARENA_GUI_MAPS_TRAINING = ARENA_GUI_TYPE.MAPS_TRAINING
        nat.ARENA_BONUS_MAPS_TRAINING = ARENA_BONUS_TYPE.MAPS_TRAINING

        def get_arena_identity():
            provider = dependency.instance(IBattleSessionProvider)
            visitor = provider.arenaVisitor
            return (visitor.getArenaGuiType(), visitor.getArenaBonusType(), visitor.getArenaUniqueID(),
             bool(provider.isReplayPlaying))

        nat.get_arena_identity = get_arena_identity
    except Exception:
        pass

    try:
        import GUI

        def get_cursor_visible():
            return bool(GUI.mcursor().visible)

        nat.get_cursor_visible = get_cursor_visible
    except Exception:
        pass


def load_battle_telemetry():
    """Symbols for the read-only player telemetry sources (see adapters/battle_telemetry.py).

    Sources (CT 2.4.2 decompiled Python): ``BigWorld.player().arena`` (``onPeriodChange``,
    ``period``, ``periodEndTime``, ``periodLength``), ``BigWorld.serverTime/callback/cancelCallback``,
    ``constants.ARENA_PERIOD``, and the shared ``personalEfficiencyCtrl`` of the battle session
    (``onTotalEfficiencyUpdated``, ``getTotalEfficiency``) with ``PERSONAL_EFFICIENCY_TYPE.DAMAGE``.
    """
    import BigWorld
    from constants import ARENA_PERIOD
    from gui.battle_control.battle_constants import PERSONAL_EFFICIENCY_TYPE
    from helpers import dependency
    from skeletons.gui.battle_session import IBattleSessionProvider

    def get_arena():
        return getattr(BigWorld.player(), 'arena', None)

    def get_efficiency_ctrl():
        return getattr(dependency.instance(IBattleSessionProvider).shared, 'personalEfficiencyCtrl', None)

    return Natives(callback=BigWorld.callback, cancel_callback=BigWorld.cancelCallback, server_time=BigWorld.serverTime, get_arena=get_arena, get_efficiency_ctrl=get_efficiency_ctrl, PERIOD_BATTLE=ARENA_PERIOD.BATTLE, PERIOD_AFTERBATTLE=ARENA_PERIOD.AFTERBATTLE, DAMAGE_TYPE=PERSONAL_EFFICIENCY_TYPE.DAMAGE)


def probe_apis():
    """Names (compatibility.API_*) of the native contracts importable in this client."""
    from .. import compatibility as cp
    available = []
    checks = (
     (
      cp.API_WULF_VIEW, (lambda : __import__('frameworks.wulf', fromlist=['View', 'ViewSettings', 'ViewModel']).ViewSettings)),
     (
      cp.API_WULF_WINDOW, (lambda : __import__('frameworks.wulf', fromlist=['Window', 'WindowSettings']).WindowSettings)),
     (
      cp.API_RESOURCE_TREE, (lambda : __import__('gui.impl.gen', fromlist=['R']).R)),
     (
      cp.API_USER_MISSION_PLUGINS,
      (lambda : (
       __import__('gui.impl.gen.view_models.views.lobby.hangar.user_missions_plugin_model', fromlist=[
        'UserMissionsPluginModel']).UserMissionsPluginModel,
       __import__('gui.shared.system_factory', fromlist=['registerUserMissionPlugins']).registerUserMissionPlugins))))
    for name, probe in checks:
        try:
            probe()
            available.append(name)
        except Exception:
            pass

    return available


def detect_client_info():
    """Realm and version as reported by the client (``realm.CURRENT_REALM`` / ``helpers.getClientVersion``)."""
    from .. import compatibility as cp
    from realm import CURRENT_REALM
    try:
        from helpers import getClientVersion
        version = getClientVersion()
    except Exception:
        version = None

    return cp.ClientInfo(CURRENT_REALM, version, probe_apis())
