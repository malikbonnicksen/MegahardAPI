import importlib
import os
import sys
import types

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)


def _install_spotipy_stub():
    spotipy_module = types.ModuleType("spotipy")

    class DummySpotifyException(Exception):
        def __init__(self, http_status=None):
            super().__init__(f"http_status={http_status}")
            self.http_status = http_status

    class DummySpotifyClient:
        def __init__(self, auth_manager=None):
            self.auth_manager = auth_manager

    spotipy_module.exceptions = types.SimpleNamespace(SpotifyException=DummySpotifyException)
    spotipy_module.Spotify = DummySpotifyClient

    oauth2_module = types.ModuleType("spotipy.oauth2")

    class DummySpotifyOAuth:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    oauth2_module.SpotifyOAuth = DummySpotifyOAuth
    sys.modules["spotipy"] = spotipy_module
    sys.modules["spotipy.oauth2"] = oauth2_module


def _install_cherrypy_stub():
    cherrypy_module = types.ModuleType("cherrypy")

    def identity_decorator(func=None):
        if func is None:
            return lambda f: f
        return func

    class Session(dict):
        def regenerate(self):
            return None

        def clear(self):
            super().clear()

    cherrypy_module.response = types.SimpleNamespace(status=200)
    cherrypy_module.request = types.SimpleNamespace(json={})
    cherrypy_module.session = Session()
    cherrypy_module.tools = types.SimpleNamespace(json_in=lambda: identity_decorator, json_out=lambda: identity_decorator)
    cherrypy_module.expose = identity_decorator
    cherrypy_module.HTTPError = RuntimeError
    cherrypy_module.lib = types.SimpleNamespace(sessions=types.SimpleNamespace(expire=lambda: None))
    sys.modules["cherrypy"] = cherrypy_module


def _install_crypto_stub():
    cryptography_module = types.ModuleType("cryptography")
    fernet_module = types.ModuleType("cryptography.fernet")

    class DummyFernet:
        def __init__(self, key):
            self.key = key

        def decrypt(self, value):
            return value

    fernet_module.Fernet = DummyFernet
    sys.modules["cryptography"] = cryptography_module
    sys.modules["cryptography.fernet"] = fernet_module


def _install_bcrypt_stub():
    bcrypt_module = types.ModuleType("bcrypt")
    bcrypt_module.gensalt = lambda: b"salt"
    bcrypt_module.hashpw = lambda pwd, salt: b"hashed-" + pwd
    bcrypt_module.checkpw = lambda pwd, hashed: hashed == (b"hashed-" + pwd) or hashed.startswith(b"$2")
    sys.modules["bcrypt"] = bcrypt_module


def install_external_stubs():
    _install_spotipy_stub()
    _install_cherrypy_stub()
    _install_crypto_stub()
    _install_bcrypt_stub()


def import_fresh(module_name):
    if module_name in sys.modules:
        del sys.modules[module_name]
    return importlib.import_module(module_name)
