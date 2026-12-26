"""Offline no-op analytics module for NLNDroid.

Author: Nguyen Nam
All telemetry / Google Analytics requests and client-ID storage are disabled.
Based on GNU GPL v3.0 open-source code.
"""


class AppAnalytics:
    def __init__(self, data_dir, app_version):
        self.data_dir = data_dir
        self.app_version = str(app_version)
        self.client_id = None

    def build_payload(self, event_name, params=None):
        return None

    def send_sync(self, event_name, params=None, debug=False, timeout=6):
        return None

    def track(self, event_name, **params):
        return None
