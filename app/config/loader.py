import os
import yaml
from pathlib import Path

DEFAULT_CONFIG = {
    "project_root": str(Path(__file__).resolve().parent.parent.parent),
    "day_boundary": {
        "hour": 8,
        "minute": 0
    },
    "logging": {
        "log_file": "{project_root}/logs/kaka-bhushundi.log",
        "max_bytes": 10485760,
        "backup_count": 5,
        "level": "INFO"
    },
    "intake": {
        "socket_path": "{project_root}/run/intake.sock",
        "spool_dir": "{project_root}/logs/spool"
    },
    "data_dir": "{project_root}/data",
    "privacy": {
        "private_mode": False,
        "excluded_apps": [],
        "excluded_domains": [],
        "excluded_paths": []
    }
}

class Config:
    def __init__(self, config_dict: dict):
        self.raw = config_dict
        
        self.project_root = os.path.expanduser(config_dict.get("project_root", DEFAULT_CONFIG["project_root"]))
        
        # Resolve day boundary
        day_bound = config_dict.get("day_boundary", {})
        self.day_boundary_hour = int(day_bound.get("hour", 8))
        self.day_boundary_minute = int(day_bound.get("minute", 0))
        
        # Resolve logging
        log_cfg = config_dict.get("logging", {})
        self.log_file = self._interpolate(log_cfg.get("log_file", DEFAULT_CONFIG["logging"]["log_file"]))
        self.log_max_bytes = int(log_cfg.get("max_bytes", DEFAULT_CONFIG["logging"]["max_bytes"]))
        self.log_backup_count = int(log_cfg.get("backup_count", DEFAULT_CONFIG["logging"]["backup_count"]))
        self.log_level = log_cfg.get("level", DEFAULT_CONFIG["logging"]["level"]).upper()
        
        # Resolve intake
        intake_cfg = config_dict.get("intake", {})
        self.socket_path = self._interpolate(intake_cfg.get("socket_path", DEFAULT_CONFIG["intake"]["socket_path"]))
        self.spool_dir = self._interpolate(intake_cfg.get("spool_dir", DEFAULT_CONFIG["intake"]["spool_dir"]))
        
        # Resolve data_dir
        self.data_dir = self._interpolate(config_dict.get("data_dir", DEFAULT_CONFIG["data_dir"]))
        
        # Resolve privacy
        priv_cfg = config_dict.get("privacy", {})
        self.private_mode = bool(priv_cfg.get("private_mode", DEFAULT_CONFIG["privacy"]["private_mode"]))
        self.excluded_apps = [app.lower() for app in priv_cfg.get("excluded_apps", [])]
        self.excluded_domains = [domain.lower() for domain in priv_cfg.get("excluded_domains", [])]
        self.excluded_paths = [os.path.abspath(os.path.expanduser(p)) for p in priv_cfg.get("excluded_paths", [])]

    def _interpolate(self, val: str) -> str:
        if isinstance(val, str):
            val = val.replace("{project_root}", self.project_root)
            val = os.path.abspath(os.path.expanduser(val))
        return val

def load_config(config_path: str = None) -> Config:
    """
    Search and load config.yaml.
    Order of preference:
    1. config_path parameter if provided
    2. config.yaml in CWD
    3. app/config/config.yaml relative to project root
    4. fallback to DEFAULT_CONFIG
    """
    search_paths = []
    if config_path:
        search_paths.append(Path(config_path))
    
    search_paths.append(Path("config.yaml"))
    
    # Path relative to loader.py
    loader_dir = Path(__file__).resolve().parent
    search_paths.append(loader_dir / "config.yaml")
    search_paths.append(loader_dir.parent.parent / "config.yaml")
    
    for path in search_paths:
        if path.exists() and path.is_file():
            try:
                with open(path, "r") as f:
                    data = yaml.safe_load(f)
                    if isinstance(data, dict):
                        return Config(data)
            except Exception as e:
                # Log error or print (logging might not be initialized yet)
                print(f"Warning: Failed to load config from {path}: {e}")
                
    # Fallback to default
    return Config(DEFAULT_CONFIG)
