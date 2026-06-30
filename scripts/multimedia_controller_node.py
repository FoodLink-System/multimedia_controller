#!/usr/bin/env python
"""
Multimedia Controller Node

Synchronizes audio, animation, and display systems for coordinated multimedia presentations.
Controls all three subsystems through a unified interface with preset support.

Author: Nelsen Edbert Winata
"""

import threading
import time
import yaml
import os
from enum import IntEnum
from collections import deque

# ROS imports with try/except for CI compatibility
try:
    import rospy
    ROS_AVAILABLE = True
except ImportError:
    ROS_AVAILABLE = False

# Message imports
if ROS_AVAILABLE:
    from foodlink_msgs.msg import (
        MultimediaCommand, MultimediaStatus, MultimediaPreset,
        DisplayCommand, DisplayStatus
    )
    from deligo_msgs.msg import (
        AudioCommand, AudioStatus,
        AnimationCommand, AnimationStatus
    )

    # Service imports
    from foodlink_msgs.srv import (
        LoadMultimediaPreset, LoadMultimediaPresetResponse,
        GetMultimediaStatus, GetMultimediaStatusResponse,
        RegisterMultimediaPreset, RegisterMultimediaPresetResponse
    )


class ControllerState(IntEnum):
    """Controller state machine states"""
    IDLE = 0
    INITIALIZING = 1
    PLAYING = 2
    PAUSED = 3
    STOPPING = 4
    STOPPED = 5
    ERROR = 6
    PARTIAL = 7


class SyncStatus(IntEnum):
    """Synchronization status"""
    SYNC_OK = 0
    SYNC_WAITING = 1
    SYNC_DEGRADED = 2
    SYNC_FAILED = 3


class MultimediaController:
    """Main multimedia controller class"""
    
    def __init__(self):
        rospy.init_node('multimedia_controller', anonymous=False)
        
        # Parameters
        self.preset_directory = rospy.get_param('~preset_directory', 
                                               os.path.expanduser('~/.ros/multimedia_presets'))
        self.status_publish_rate = rospy.get_param('~status_publish_rate', 10.0)
        self.sync_timeout = rospy.get_param('~sync_timeout', 5.0)
        self.retry_on_failure = rospy.get_param('~retry_on_failure', True)
        self.max_retries = rospy.get_param('~max_retries', 3)
        self.enable_preemption = rospy.get_param('~enable_preemption', True)
        self.queue_size = rospy.get_param('~queue_size', 5)
        self.default_sync_mode = rospy.get_param('~default_sync_mode', 0)
        
        # Create preset directory if it doesn't exist
        if not os.path.exists(self.preset_directory):
            os.makedirs(self.preset_directory)
            rospy.loginfo("Created preset directory: %s", self.preset_directory)
        
        # State variables
        self.state = ControllerState.IDLE
        self.sync_status = SyncStatus.SYNC_OK
        self.current_command = None
        self.current_preset = None
        self.command_id = 0
        self.command_queue = deque(maxlen=self.queue_size)
        
        # Subsystem status
        self.audio_status = None
        self.animation_status = None
        self.display_status = None
        
        # Timing
        self.start_time = None
        self.total_duration = 0
        
        # Thread safety
        self.lock = threading.Lock()
        
        # Active timers (for cancellation on stop/pause)
        self._active_timers = []
        
        # Preset storage
        self.presets = {}
        self.load_presets_from_disk()
        
        # Publishers
        self.audio_cmd_pub = rospy.Publisher(
            '/deligo/audio_command', AudioCommand, queue_size=10)
        self.animation_cmd_pub = rospy.Publisher(
            '/deligo/animation_command', AnimationCommand, queue_size=10)
        self.display_cmd_pub = rospy.Publisher(
            '/deligo/display_command', DisplayCommand, queue_size=10)
        self.status_pub = rospy.Publisher(
            '/multimedia/status', MultimediaStatus, queue_size=10)
        
        # Subscribers
        rospy.Subscriber('/deligo/audio_status', AudioStatus, 
                        self.audio_status_callback)
        rospy.Subscriber('/deligo/animation_status', AnimationStatus,
                        self.animation_status_callback)
        rospy.Subscriber('/deligo/display_status', DisplayStatus,
                        self.display_status_callback)
        rospy.Subscriber('/multimedia/command', MultimediaCommand,
                        self.command_callback)
        
        # Services
        rospy.Service('/multimedia/load_preset', LoadMultimediaPreset,
                     self.handle_load_preset)
        rospy.Service('/multimedia/get_status', GetMultimediaStatus,
                     self.handle_get_status)
        rospy.Service('/multimedia/register_preset', RegisterMultimediaPreset,
                     self.handle_register_preset)
        
        # Status publishing timer
        rospy.Timer(rospy.Duration(1.0 / self.status_publish_rate),
                   self.publish_status)
        
        rospy.loginfo("Multimedia Controller initialized")
        rospy.loginfo("Preset directory: %s", self.preset_directory)
        rospy.loginfo("Loaded %d presets", len(self.presets))
    
    def load_presets_from_disk(self):
        """Load all presets from the preset directory"""
        if not os.path.exists(self.preset_directory):
            return
        
        for filename in os.listdir(self.preset_directory):
            if filename.endswith('.yaml') or filename.endswith('.yml'):
                filepath = os.path.join(self.preset_directory, filename)
                try:
                    with open(filepath, 'r') as f:
                        preset_data = yaml.safe_load(f)
                        preset = self.dict_to_preset(preset_data)
                        self.presets[preset.preset_name] = preset
                        rospy.loginfo("Loaded preset: %s", preset.preset_name)
                except Exception as e:
                    rospy.logerr("Failed to load preset %s: %s", filename, str(e))
    
    def dict_to_preset(self, data):
        """Convert dictionary to MultimediaPreset message"""
        preset = MultimediaPreset()
        preset.preset_name = data.get('preset_name', '')
        preset.description = data.get('description', '')
        preset.category = data.get('category', '')
        
        # Audio
        preset.use_audio = data.get('use_audio', False)
        preset.audio_type = data.get('audio_type', 0)
        preset.audio_text = data.get('audio_text', '')
        preset.audio_file = data.get('audio_file', '')
        preset.audio_language = data.get('audio_language', 0)
        preset.audio_delay = data.get('audio_delay', 0.0)
        
        # Animation
        preset.use_animation = data.get('use_animation', False)
        preset.animation_name = data.get('animation_name', '')
        preset.animation_duration = data.get('animation_duration', 0)
        preset.animation_delay = data.get('animation_delay', 0.0)
        
        # Display
        preset.use_display = data.get('use_display', False)
        preset.display_media = data.get('display_media', '')
        preset.display_duration = data.get('display_duration', 0)
        preset.display_repeat_count = data.get('display_repeat_count', 1)
        preset.display_delay = data.get('display_delay', 0.0)
        
        # Global
        preset.total_duration = data.get('total_duration', 0)
        preset.auto_stop = data.get('auto_stop', True)
        preset.priority = data.get('priority', 0)
        preset.sync_mode = data.get('sync_mode', 0)
        
        return preset
    
    def preset_to_dict(self, preset):
        """Convert MultimediaPreset message to dictionary"""
        return {
            'preset_name': preset.preset_name,
            'description': preset.description,
            'category': preset.category,
            'use_audio': preset.use_audio,
            'audio_type': preset.audio_type,
            'audio_text': preset.audio_text,
            'audio_file': preset.audio_file,
            'audio_language': preset.audio_language,
            'audio_delay': preset.audio_delay,
            'use_animation': preset.use_animation,
            'animation_name': preset.animation_name,
            'animation_duration': preset.animation_duration,
            'animation_delay': preset.animation_delay,
            'use_display': preset.use_display,
            'display_media': preset.display_media,
            'display_duration': preset.display_duration,
            'display_repeat_count': preset.display_repeat_count,
            'display_delay': preset.display_delay,
            'total_duration': preset.total_duration,
            'auto_stop': preset.auto_stop,
            'priority': preset.priority,
            'sync_mode': preset.sync_mode,
        }
    
    def audio_status_callback(self, msg):
        """Handle audio status updates"""
        with self.lock:
            self.audio_status = msg
    
    def animation_status_callback(self, msg):
        """Handle animation status updates"""
        with self.lock:
            self.animation_status = msg
    
    def display_status_callback(self, msg):
        """Handle display status updates"""
        with self.lock:
            self.display_status = msg
    
    def command_callback(self, msg):
        """Handle multimedia commands"""
        rospy.loginfo("Received command: type=%d, preset=%s", 
                     msg.command_type, msg.preset_name)
        
        with self.lock:
            if self.enable_preemption or self.state == ControllerState.IDLE:
                self.process_command(msg)
            else:
                if len(self.command_queue) < self.queue_size:
                    self.command_queue.append(msg)
                    rospy.loginfo("Command queued (queue size: %d)", 
                                 len(self.command_queue))
                else:
                    rospy.logwarn("Command queue full, dropping command")
    
    def process_command(self, cmd):
        """Process a multimedia command"""
        self.command_id += 1
        self.current_command = cmd
        
        if cmd.command_type == MultimediaCommand.LOAD_PRESET:
            self.load_and_play_preset(cmd.preset_name)
        
        elif cmd.command_type == MultimediaCommand.PLAY:
            self.play_multimedia(cmd)
        
        elif cmd.command_type == MultimediaCommand.STOP:
            self.stop_all()
        
        elif cmd.command_type == MultimediaCommand.PAUSE:
            self.pause_all()
        
        elif cmd.command_type == MultimediaCommand.RESUME:
            self.resume_all()
    
    def load_and_play_preset(self, preset_name):
        """Load and play a preset"""
        if preset_name not in self.presets:
            rospy.logerr("Preset not found: %s", preset_name)
            self.state = ControllerState.ERROR
            return
        
        preset = self.presets[preset_name]
        self.current_preset = preset_name
        
        # Convert preset to command
        cmd = MultimediaCommand()
        cmd.command_type = MultimediaCommand.PLAY
        cmd.sync_mode = preset.sync_mode
        
        # Audio
        cmd.enable_audio = preset.use_audio
        cmd.audio_type = preset.audio_type
        cmd.audio_text = preset.audio_text
        cmd.audio_file = preset.audio_file
        cmd.audio_language = preset.audio_language
        cmd.audio_delay = preset.audio_delay
        
        # Animation
        cmd.enable_animation = preset.use_animation
        cmd.animation_name = preset.animation_name
        cmd.animation_duration = preset.animation_duration
        cmd.animation_delay = preset.animation_delay
        
        # Display
        cmd.enable_display = preset.use_display
        cmd.display_media = preset.display_media
        cmd.display_duration = preset.display_duration
        cmd.display_repeat_count = preset.display_repeat_count
        cmd.display_delay = preset.display_delay
        
        # Global
        cmd.total_duration = preset.total_duration
        cmd.auto_stop = preset.auto_stop
        cmd.priority = preset.priority
        
        self.play_multimedia(cmd)
    
    def play_multimedia(self, cmd):
        """Play multimedia with synchronization"""
        self.state = ControllerState.INITIALIZING
        self.start_time = rospy.Time.now()
        self.total_duration = cmd.total_duration
        
        rospy.loginfo("Starting multimedia playback (sync_mode=%d)", cmd.sync_mode)
        
        # Start systems based on sync mode
        if cmd.sync_mode == MultimediaCommand.SYNC_ALL:
            self.start_all_sync(cmd)
        elif cmd.sync_mode == MultimediaCommand.SYNC_SEQUENTIAL:
            self.start_sequential(cmd)
        elif cmd.sync_mode == MultimediaCommand.SYNC_AUDIO_FIRST:
            self.start_audio_first(cmd)
        elif cmd.sync_mode == MultimediaCommand.SYNC_BEST_EFFORT:
            self.start_best_effort(cmd)
        
        self.state = ControllerState.PLAYING
    
    def _schedule_timer(self, delay, callback):
        """Create and track a timer so it can be cancelled on stop/pause."""
        if delay <= 0:
            callback()
            return
        timer = threading.Timer(delay, callback)
        timer.daemon = True
        self._active_timers.append(timer)
        timer.start()
    
    def _cancel_active_timers(self):
        """Cancel all pending (not yet fired) timers and clear the list."""
        still_running = []
        for timer in self._active_timers:
            if timer.is_alive():
                timer.cancel()
            else:
                still_running.append(timer)
        self._active_timers.clear()
    
    def start_all_sync(self, cmd):
        """Start all systems together"""
        # Apply delays if specified
        if cmd.enable_display and cmd.display_delay == 0:
            self.send_display_command(cmd)
        
        if cmd.enable_animation and cmd.animation_delay == 0:
            self.send_animation_command(cmd)
        
        if cmd.enable_audio and cmd.audio_delay == 0:
            self.send_audio_command(cmd)
        
        # Handle delayed starts
        if cmd.enable_display and cmd.display_delay > 0:
            self._schedule_timer(cmd.display_delay,
                                 lambda: self.send_display_command(cmd))
        
        if cmd.enable_animation and cmd.animation_delay > 0:
            self._schedule_timer(cmd.animation_delay,
                                 lambda: self.send_animation_command(cmd))
        
        if cmd.enable_audio and cmd.audio_delay > 0:
            self._schedule_timer(cmd.audio_delay,
                                 lambda: self.send_audio_command(cmd))
    
    def start_sequential(self, cmd):
        """Start systems sequentially: display → animation → audio"""
        delay = 0.0
        
        if cmd.enable_display:
            self._schedule_timer(delay + cmd.display_delay,
                                 lambda: self.send_display_command(cmd))
            delay += 0.5  # 500ms between starts
        
        if cmd.enable_animation:
            self._schedule_timer(delay + cmd.animation_delay,
                                 lambda: self.send_animation_command(cmd))
            delay += 0.5
        
        if cmd.enable_audio:
            self._schedule_timer(delay + cmd.audio_delay,
                                 lambda: self.send_audio_command(cmd))
    
    def start_audio_first(self, cmd):
        """Start audio first, then others together"""
        if cmd.enable_audio:
            self._schedule_timer(cmd.audio_delay,
                                 lambda: self.send_audio_command(cmd))
        
        delay = 0.3  # Small delay after audio starts
        
        if cmd.enable_display:
            self._schedule_timer(delay + cmd.display_delay,
                                 lambda: self.send_display_command(cmd))
        
        if cmd.enable_animation:
            self._schedule_timer(delay + cmd.animation_delay,
                                 lambda: self.send_animation_command(cmd))
    
    def start_best_effort(self, cmd):
        """Start all ASAP without waiting"""
        if cmd.enable_audio:
            self._schedule_timer(cmd.audio_delay,
                                 lambda: self.send_audio_command(cmd))
        
        if cmd.enable_animation:
            self._schedule_timer(cmd.animation_delay,
                                 lambda: self.send_animation_command(cmd))
        
        if cmd.enable_display:
            self._schedule_timer(cmd.display_delay,
                                 lambda: self.send_display_command(cmd))
    
    def send_audio_command(self, cmd):
        """Send audio command"""
        audio_cmd = AudioCommand()
        audio_cmd.command_type = cmd.audio_type
        audio_cmd.text = cmd.audio_text
        audio_cmd.file_path = cmd.audio_file
        audio_cmd.language = cmd.audio_language
        
        self.audio_cmd_pub.publish(audio_cmd)
        rospy.logdebug("Sent audio command")
    
    def send_animation_command(self, cmd):
        """Send animation command"""
        anim_cmd = AnimationCommand()
        anim_cmd.command_type = AnimationCommand.PLAY
        anim_cmd.animation_name = cmd.animation_name
        anim_cmd.duration = cmd.animation_duration
        
        self.animation_cmd_pub.publish(anim_cmd)
        rospy.logdebug("Sent animation command")
    
    def send_display_command(self, cmd):
        """Send display command"""
        disp_cmd = DisplayCommand()
        disp_cmd.command_type = DisplayCommand.PLAY
        disp_cmd.media_filename = cmd.display_media
        disp_cmd.duration = cmd.display_duration
        disp_cmd.repeat_count = cmd.display_repeat_count
        
        self.display_cmd_pub.publish(disp_cmd)
        rospy.logdebug("Sent display command")
    
    def stop_all(self):
        """Stop all systems"""
        rospy.loginfo("Stopping all multimedia systems")
        self.state = ControllerState.STOPPING
        
        # Cancel any pending timers
        self._cancel_active_timers()
        
        # Send stop commands
        audio_cmd = AudioCommand()
        audio_cmd.command_type = AudioCommand.STOP
        self.audio_cmd_pub.publish(audio_cmd)
        
        anim_cmd = AnimationCommand()
        anim_cmd.command_type = AnimationCommand.STOP
        self.animation_cmd_pub.publish(anim_cmd)
        
        disp_cmd = DisplayCommand()
        disp_cmd.command_type = DisplayCommand.STOP
        self.display_cmd_pub.publish(disp_cmd)
        
        self.state = ControllerState.STOPPED
        self.current_preset = None
        
        # Process next queued command if any
        if self.command_queue:
            next_cmd = self.command_queue.popleft()
            rospy.loginfo("Processing next queued command after stop")
            self.process_command(next_cmd)
    
    def pause_all(self):
        """Pause all systems"""
        rospy.loginfo("Pausing all multimedia systems")
        
        # Cancel pending timers (they should not fire while paused)
        self._cancel_active_timers()
        
        audio_cmd = AudioCommand()
        audio_cmd.command_type = AudioCommand.PAUSE
        self.audio_cmd_pub.publish(audio_cmd)
        
        anim_cmd = AnimationCommand()
        anim_cmd.command_type = AnimationCommand.PAUSE
        self.animation_cmd_pub.publish(anim_cmd)
        
        disp_cmd = DisplayCommand()
        disp_cmd.command_type = DisplayCommand.PAUSE
        self.display_cmd_pub.publish(disp_cmd)
        
        self.state = ControllerState.PAUSED
    
    def resume_all(self):
        """Resume all systems"""
        rospy.loginfo("Resuming all multimedia systems")
        
        audio_cmd = AudioCommand()
        audio_cmd.command_type = AudioCommand.RESUME
        self.audio_cmd_pub.publish(audio_cmd)
        
        anim_cmd = AnimationCommand()
        anim_cmd.command_type = AnimationCommand.RESUME
        self.animation_cmd_pub.publish(anim_cmd)
        
        disp_cmd = DisplayCommand()
        disp_cmd.command_type = DisplayCommand.RESUME
        self.display_cmd_pub.publish(disp_cmd)
        
        self.state = ControllerState.PLAYING
    
    def publish_status(self, event):
        """Publish status at regular intervals"""
        with self.lock:
            status = MultimediaStatus()
            status.status = self.state
            status.sync_status = self.sync_status
            status.is_playing = (self.state == ControllerState.PLAYING)
            status.current_preset = self.current_preset or ""
            status.command_id = self.command_id
            
            # Audio status
            if self.audio_status:
                status.audio_active = self.audio_status.is_playing
                status.audio_status = self.audio_status.status
                status.audio_message = self.audio_status.reason
            
            # Animation status
            if self.animation_status:
                status.animation_active = self.animation_status.is_playing
                status.animation_status = self.animation_status.status
                status.animation_message = self.animation_status.message
                status.animation_ui_state = self.animation_status.current_ui_state
            
            # Display status
            if self.display_status:
                status.display_active = self.display_status.is_playing
                status.display_status = self.display_status.status
                status.display_message = self.display_status.message
                status.display_elapsed = self.display_status.elapsed_time
            
            # Count active systems
            status.systems_playing = sum([
                status.audio_active,
                status.animation_active,
                status.display_active
            ])
            
            # Timing
            if self.start_time:
                elapsed = (rospy.Time.now() - self.start_time).to_sec()
                status.elapsed_time = elapsed
                
                if self.total_duration > 0:
                    status.remaining_time = max(0, self.total_duration - elapsed)
                    
                    # Auto-stop: duration exceeded, process next queued command
                    if (self.state == ControllerState.PLAYING
                            and elapsed >= self.total_duration
                            and self.current_command
                            and self.current_command.auto_stop):
                        rospy.loginfo("Auto-stop: duration exceeded")
                        self.stop_all()
            
            self.status_pub.publish(status)
    
    def handle_load_preset(self, req):
        """Service handler for loading presets"""
        response = LoadMultimediaPresetResponse()
        
        if req.preset_name not in self.presets:
            response.success = False
            response.message = f"Preset '{req.preset_name}' not found"
            response.available_presets = list(self.presets.keys())
            return response
        
        self.current_preset = req.preset_name
        
        if req.auto_play:
            # NOTE: This acquires the lock, so if command_callback is currently
            # processing a command (holding the lock), this service call will block
            # until that processing completes. This is intentional for correctness.
            with self.lock:
                self.load_and_play_preset(req.preset_name)
        
        response.success = True
        response.message = f"Loaded preset '{req.preset_name}'"
        response.available_presets = list(self.presets.keys())
        
        return response
    
    def handle_get_status(self, req):
        """Service handler for getting status"""
        response = GetMultimediaStatusResponse()
        response.success = True
        
        with self.lock:
            status = MultimediaStatus()
            status.status = self.state
            status.sync_status = self.sync_status
            status.is_playing = (self.state == ControllerState.PLAYING)
            status.current_preset = self.current_preset or ""
            
            response.status = status
            response.active_presets = [self.current_preset] if self.current_preset else []
            response.queue_size = len(self.command_queue)
        
        return response
    
    def handle_register_preset(self, req):
        """Service handler for registering presets"""
        response = RegisterMultimediaPresetResponse()
        
        preset_name = req.preset.preset_name
        
        if not preset_name:
            response.success = False
            response.message = "Preset name cannot be empty"
            return response
        
        if preset_name in self.presets and not req.overwrite_existing:
            response.success = False
            response.message = f"Preset '{preset_name}' already exists"
            return response
        
        # Store in memory
        self.presets[preset_name] = req.preset
        
        # Save to disk
        try:
            filepath = os.path.join(self.preset_directory, f"{preset_name}.yaml")
            preset_dict = self.preset_to_dict(req.preset)
            
            with open(filepath, 'w') as f:
                yaml.dump(preset_dict, f, default_flow_style=False)
            
            response.success = True
            response.message = f"Registered preset '{preset_name}'"
            response.preset_name = preset_name
            
            rospy.loginfo("Registered and saved preset: %s", preset_name)
        except Exception as e:
            response.success = False
            response.message = f"Failed to save preset: {str(e)}"
        
        return response
    
    def run(self):
        """Main run loop"""
        rospy.loginfo("Multimedia Controller running")
        rospy.spin()


def main():
    if not ROS_AVAILABLE:
        print("Error: ROS (rospy) is not available. This script requires a ROS environment.")
        return 1
    
    try:
        controller = MultimediaController()
        controller.run()
    except rospy.ROSInterruptException:
        pass
    except Exception as e:
        rospy.logerr("Fatal error: %s", str(e))
        import traceback
        traceback.print_exc()
    return 0


if __name__ == '__main__':
    exit(main())
