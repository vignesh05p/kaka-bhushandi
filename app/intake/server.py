import os
import sys
import json
import uuid
import logging
import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app.config import Config
from app.day_manager import DayManager
from app.privacy import PrivacyFilter

logger = logging.getLogger(__name__)

class IntakeServer:
    def __init__(self, config: Config, day_manager: DayManager, event_queue: Optional[asyncio.Queue] = None):
        self.config = config
        self.day_manager = day_manager
        self.privacy_filter = PrivacyFilter(config)
        self.event_queue = event_queue or asyncio.Queue()
        self.server = None
        self.is_running = False
        
        # Ensure spool and run directories exist
        Path(self.config.spool_dir).mkdir(parents=True, exist_ok=True)
        Path(self.config.socket_path).parent.mkdir(parents=True, exist_ok=True)

    def validate_event(self, event: dict) -> tuple[bool, Optional[str]]:
        """
        Validates event structure and fields.
        Returns (is_valid, error_message).
        """
        required_fields = {
            "event_id": str,
            "collector_instance_id": str,
            "source_seq": int,
            "timestamp": str,
            "source": str,
            "event_type": str,
            "schema_version": int,
            "payload": dict
        }

        # Check required fields and types
        for field, expected_type in required_fields.items():
            if field not in event:
                return False, f"Missing required field: '{field}'"
            if not isinstance(event[field], expected_type):
                return False, f"Invalid type for '{field}': expected {expected_type.__name__}, got {type(event[field]).__name__}"

        # Validate event_id and collector_instance_id are valid UUIDs
        try:
            uuid.UUID(event["event_id"])
        except ValueError:
            return False, f"Invalid UUID format for 'event_id': {event['event_id']}"

        try:
            uuid.UUID(event["collector_instance_id"])
        except ValueError:
            return False, f"Invalid UUID format for 'collector_instance_id': {event['collector_instance_id']}"

        # Validate timestamp is valid ISO 8601 with timezone offset
        try:
            dt = datetime.fromisoformat(event["timestamp"])
            if dt.tzinfo is None:
                return False, "Timestamp must be timezone-aware (naive datetimes not allowed)"
        except ValueError as e:
            return False, f"Invalid ISO 8601 timestamp format: {e}"

        return True, None

    def append_and_flush(self, event: dict, event_dt: datetime):
        """
        Appends the event to the daily raw_events.jsonl file, flushes and fsyncs.
        This is synchronous/blocking to guarantee persistence before queueing.
        """
        day_folder = self.day_manager.ensure_day_folder(event_dt)
        raw_events_file = day_folder / "raw_events.jsonl"
        
        # Format as single-line JSON with newline
        line = json.dumps(event) + "\n"
        
        # Write, flush, fsync
        with open(raw_events_file, "a", encoding="utf-8") as f:
            f.write(line)
            f.flush()
            # Force write to disk
            os.fsync(f.fileno())

    async def handle_connection(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        """
        Handles reading from a client socket connection.
        """
        peer = writer.get_extra_info("peername")
        logger.debug(f"New connection accepted from client")
        
        buffer = bytearray()
        try:
            while self.is_running:
                data = await reader.read(4096)
                if not data:
                    break
                
                buffer.extend(data)
                
                while b"\n" in buffer:
                    line_bytes, _, rest = buffer.partition(b"\n")
                    buffer = rest
                    
                    if not line_bytes.strip():
                        continue
                        
                    try:
                        event = json.loads(line_bytes.decode("utf-8"))
                    except (json.JSONDecodeError, UnicodeDecodeError) as e:
                        logger.warning(f"Failed to parse JSON event from client: {e}")
                        continue
                    
                    # Validate
                    is_valid, err_msg = self.validate_event(event)
                    if not is_valid:
                        logger.warning(f"Rejected malformed event: {err_msg}")
                        continue
                    
                    # Privacy check
                    if self.privacy_filter.should_drop(event):
                        logger.debug(f"Event dropped by privacy filter: {event.get('event_type')}")
                        continue
                    
                    # Add received_at timestamp (timezone-aware)
                    event["received_at"] = datetime.now().astimezone().isoformat()
                    
                    # Parse event timestamp to determine the day folder
                    event_dt = datetime.fromisoformat(event["timestamp"])
                    
                    # Persist event synchronously
                    try:
                        self.append_and_flush(event, event_dt)
                    except Exception as e:
                        logger.error(f"Critical: Failed to persist event to raw_events.jsonl: {e}")
                        # If persistence fails, don't queue the event
                        continue
                    
                    # Queue event for aggregator
                    await self.event_queue.put(event)
                    
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Error handling connection: {e}", exc_info=True)
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    async def start(self):
        """
        Starts the Unix domain socket server.
        """
        socket_path = self.config.socket_path
        
        # Clean up existing socket file if it exists
        if os.path.exists(socket_path):
            try:
                os.remove(socket_path)
            except OSError as e:
                logger.error(f"Failed to clean up stale socket file {socket_path}: {e}")
                raise

        self.is_running = True
        
        # Start the Unix socket server
        self.server = await asyncio.start_unix_server(
            self.handle_connection,
            path=socket_path
        )
        
        # Secure socket permissions: user-only read/write
        try:
            os.chmod(socket_path, 0o600)
        except OSError as e:
            logger.warning(f"Could not set socket permissions to 600: {e}")
            
        logger.info(f"Intake server listening on Unix socket: {socket_path}")

    async def stop(self):
        """
        Stops the server and cleans up the socket file.
        """
        self.is_running = False
        if self.server:
            self.server.close()
            await self.server.wait_closed()
            self.server = None
            
        socket_path = self.config.socket_path
        if os.path.exists(socket_path):
            try:
                os.remove(socket_path)
                logger.info(f"Cleaned up Unix socket: {socket_path}")
            except OSError as e:
                logger.error(f"Failed to remove socket file {socket_path}: {e}")
