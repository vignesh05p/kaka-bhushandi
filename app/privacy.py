import os
import fnmatch
from urllib.parse import urlparse
from pathlib import Path
from app.config import Config

class PrivacyFilter:
    def __init__(self, config: Config):
        self.config = config

    def should_drop(self, event: dict) -> bool:
        """
        Applies defense-in-depth filtering. Returns True if the event should be dropped.
        """
        source = event.get("source")
        event_type = event.get("event_type")
        payload = event.get("payload", {})

        # If private mode is enabled in config, drop forbidden event types/sources
        if self.config.private_mode:
            # Input counter must stop completely
            if source == "input_counter":
                return True
            # Browser extension must stop forwarding
            if source == "browser_extension":
                return True
            # Check if active window changed is not properly redacted
            if source == "window_tracker" and event_type == "active_window_changed":
                app = payload.get("app")
                if app != "PRIVATE":
                    # Force redaction or drop to prevent leak
                    return True

        # Check excluded apps
        if self._is_excluded_app(source, payload):
            return True

        # Check excluded domains
        if self._is_excluded_domain(source, payload):
            return True

        # Check excluded paths
        if self._is_excluded_path(source, payload):
            return True

        return False

    def _is_excluded_app(self, source: str, payload: dict) -> bool:
        excluded_apps = self.config.excluded_apps
        if not excluded_apps:
            return False

        # Check window tracker apps
        if source == "window_tracker":
            app = payload.get("app")
            if app and app.lower() in excluded_apps:
                return True

        # Check process monitor names
        if source == "process_monitor":
            name = payload.get("name")
            if name and name.lower() in excluded_apps:
                return True
            # Also check process name in ended event
            name = payload.get("process_name")
            if name and name.lower() in excluded_apps:
                return True

        return False

    def _is_excluded_domain(self, source: str, payload: dict) -> bool:
        excluded_domains = self.config.excluded_domains
        if not excluded_domains:
            return False

        if source == "browser_extension":
            url = payload.get("url")
            if url:
                try:
                    parsed_url = urlparse(url)
                    hostname = parsed_url.hostname
                    if hostname:
                        hostname = hostname.lower()
                        # Match exact domain or subdomains
                        for excluded in excluded_domains:
                            if hostname == excluded or hostname.endswith("." + excluded):
                                return True
                except Exception:
                    pass
        return False

    def _is_excluded_path(self, source: str, payload: dict) -> bool:
        # Check excluded paths from config.privacy
        excluded_paths = self.config.excluded_paths
        path = payload.get("path")
        if path:
            abs_path = os.path.abspath(os.path.expanduser(path))
            for exc_path in excluded_paths:
                # If path matches or is subdirectory of excluded path
                if abs_path == exc_path or abs_path.startswith(exc_path + os.sep):
                    return True

        # Also check file_watcher patterns from config.yaml if they exist
        file_watcher_cfg = self.config.raw.get("file_watcher", {})
        exclude_patterns = file_watcher_cfg.get("exclude_patterns", [])
        if path and exclude_patterns:
            parts = Path(path).parts
            for pattern in exclude_patterns:
                # Check if pattern matches the full path, the filename, or any path segment
                if fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(os.path.basename(path), pattern):
                    return True
                for part in parts:
                    if fnmatch.fnmatch(part, pattern):
                        return True

        return False
