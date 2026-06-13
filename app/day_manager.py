import os
import logging
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

class DayManager:
    def __init__(self, config):
        self.hour = config.day_boundary_hour
        self.minute = config.day_boundary_minute
        self.data_dir = Path(config.data_dir)
        self.current_start = self.get_day_start(datetime.now().astimezone())

    def get_day_start(self, dt: datetime) -> datetime:
        """
        Given a datetime, returns the start of the 24-hour tracking window (8 AM)
        containing that datetime.
        """
        # Create a datetime at the boundary hour/minute on the same calendar day
        # Preserve the timezone of the input datetime
        tz = dt.tzinfo
        boundary = datetime.combine(
            dt.date(), 
            time(self.hour, self.minute)
        ).replace(tzinfo=tz)
        
        # If the input time is before today's boundary, the tracking day started yesterday
        if dt < boundary:
            boundary -= timedelta(days=1)
            
        return boundary

    def get_day_range(self, dt: datetime) -> tuple[datetime, datetime]:
        """
        Returns (start_dt, end_dt) representing the 8AM to 8AM window for the given datetime.
        """
        start = self.get_day_start(dt)
        end = start + timedelta(days=1)
        return start, end

    def get_folder_name(self, start: datetime) -> str:
        """
        Returns folder name in the format: YYYY-MM-DD_0800_to_YYYY-MM-DD_0800
        """
        end = start + timedelta(days=1)
        start_str = start.strftime("%Y-%m-%d_0800")
        end_str = end.strftime("%Y-%m-%d_0800")
        # Ensure we format with the boundary time
        start_fmt = start.strftime("%Y-%m-%d")
        end_fmt = end.strftime("%Y-%m-%d")
        return f"{start_fmt}_{self.hour:02d}{self.minute:02d}_to_{end_fmt}_{self.hour:02d}{self.minute:02d}"

    def get_day_folder(self, dt: datetime) -> Path:
        """
        Returns the path to the day folder for the given datetime.
        """
        start = self.get_day_start(dt)
        folder_name = self.get_folder_name(start)
        return self.data_dir / folder_name

    def ensure_day_folder(self, dt: datetime) -> Path:
        """
        Creates and returns the day folder path for the given datetime.
        """
        folder_path = self.get_day_folder(dt)
        if not folder_path.exists():
            folder_path.mkdir(parents=True, exist_ok=True)
            logger.info(f"Created day directory: {folder_path}")
        return folder_path

    def is_same_tracking_day(self, dt1: datetime, dt2: datetime) -> bool:
        """
        Returns True if dt1 and dt2 belong to the same 8AM to 8AM tracking day.
        """
        return self.get_day_start(dt1) == self.get_day_start(dt2)

    def check_rollover(self, now: datetime) -> tuple[bool, datetime]:
        """
        Checks if a rollover has occurred compared to self.current_start.
        If yes, updates self.current_start and returns (True, old_start).
        Otherwise returns (False, None).
        """
        new_start = self.get_day_start(now)
        if new_start != self.current_start:
            old_start = self.current_start
            self.current_start = new_start
            logger.info(f"Day rollover detected! Old day: {self.get_folder_name(old_start)}, New day: {self.get_folder_name(new_start)}")
            return True, old_start
        return False, None
