# Multimedia Controller

Synchronized control of Audio, Animation, and Display systems for the Deligo food serving robot. Provides a unified interface for coordinated multimedia presentations.

## Overview

The Multimedia Controller coordinates three subsystems:
- **Audio**: Text-to-Speech (TTS) and audio file playback
- **Animation**: Robot animations and expressions
- **Display**: Media playback on robot's display screen

### Key Features

- **Unified Interface**: Single command to control all subsystems
- **Synchronization Modes**: Multiple sync modes for different scenarios
- **Preset System**: Save and load coordinated multimedia sequences
- **Status Monitoring**: Real-time status of all subsystems
- **Queue Management**: Command queue with preemption support
- **Thread-Safe**: Concurrent command processing with locking

## Installation

### Prerequisites

```bash
# ROS Noetic
sudo apt-get install ros-noetic-catkin ros-noetic-std-msgs

# Python dependencies
pip3 install pyyaml
```

### Catkin Workspace Setup

```bash
cd ~/catkin_ws/src
# Clone or symlink this package
ln -s /path/to/multimedia_controller .

# Build
cd ~/catkin_ws
catkin_make
source devel/setup.bash
```

## Usage

### Launch the Controller

```bash
roslaunch multimedia_controller multimedia_controller.launch
```

### Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `preset_directory` | `~/.ros/multimedia_presets` | Directory for preset YAML files |
| `status_publish_rate` | `10.0` | Status message publishing frequency (Hz) |
| `sync_timeout` | `5.0` | Timeout for synchronization (seconds) |
| `retry_on_failure` | `true` | Automatically retry failed commands |
| `max_retries` | `3` | Maximum retry attempts |
| `enable_preemption` | `true` | Allow new commands to interrupt playback |
| `queue_size` | `5` | Maximum commands in queue |
| `default_sync_mode` | `0` | Default synchronization mode |

## Topics

### Subscribed Topics

| Topic | Message Type | Description |
|-------|--------------|-------------|
| `/multimedia/command` | `MultimediaCommand` | Incoming multimedia commands |
| `/deligo/audio_status` | `AudioStatus` | Audio subsystem status |
| `/deligo/animation_status` | `AnimationStatus` | Animation subsystem status |
| `/deligo/display_status` | `DisplayStatus` | Display subsystem status |

### Published Topics

| Topic | Message Type | Description |
|-------|--------------|-------------|
| `/multimedia/status` | `MultimediaStatus` | Overall controller status |
| `/deligo/audio_command` | `AudioCommand` | Audio subsystem commands |
| `/deligo/animation_command` | `AnimationCommand` | Animation subsystem commands |
| `/deligo/display_command` | `DisplayCommand` | Display subsystem commands |

## Services

### `/multimedia/load_preset`

Load and optionally play a preset.

**Request:**
```yaml
preset_name: string        # Preset name to load
auto_play: bool           # Automatically start playback
```

**Response:**
```yaml
success: bool
message: string
available_presets: string[]
```

### `/multimedia/get_status`

Get current controller status.

**Request:** (empty)

**Response:**
```yaml
success: bool
status: MultimediaStatus   # Current status message
active_presets: string[]   # Currently active preset names
queue_size: int           # Number of queued commands
```

### `/multimedia/register_preset`

Register a new preset.

**Request:**
```yaml
preset: MultimediaPreset  # Preset to register
overwrite_existing: bool   # Allow overwriting existing presets
```

**Response:**
```yaml
success: bool
message: string
preset_name: string
```

## Commands

### MultimediaCommand Message

```python
# Command types
LOAD_PRESET = 0    # Load and play a preset
PLAY = 1           # Play multimedia
STOP = 2           # Stop all playback
PAUSE = 3          # Pause all playback
RESUME = 4         # Resume playback

# Synchronization modes
SYNC_ALL = 0           # Start all systems together
SYNC_SEQUENTIAL = 1    # Start sequentially: display → animation → audio
SYNC_AUDIO_FIRST = 2   # Audio first, then others together
SYNC_BEST_EFFORT = 3   # Start all ASAP without waiting
```

### Example: Play Preset

```python
from foodlink_msgs.msg import MultimediaCommand

cmd = MultimediaCommand()
cmd.command_type = MultimediaCommand.LOAD_PRESET
cmd.preset_name = "greeting_sequence"
cmd.sync_mode = MultimediaCommand.SYNC_ALL

# Publish
pub.publish(cmd)
```

### Example: Direct Play

```python
cmd = MultimediaCommand()
cmd.command_type = MultimediaCommand.PLAY
cmd.sync_mode = MultimediaCommand.SYNC_AUDIO_FIRST

# Audio
cmd.enable_audio = True
cmd.audio_type = 1  # TTS
cmd.audio_text = "Hello! Your order is ready."
cmd.audio_delay = 0.0

# Animation
cmd.enable_animation = True
cmd.animation_name = "happy_wave"
cmd.animation_duration = 2000  # ms
cmd.animation_delay = 0.3  # 300ms after audio

# Display
cmd.enable_display = True
cmd.display_media = "/media/order_ready.jpg"
cmd.display_duration = 5000  # ms
cmd.display_delay = 0.3  # 300ms after audio

# Global
cmd.total_duration = 10.0  # seconds
cmd.auto_stop = True

pub.publish(cmd)
```

## Presets

### Creating a Preset

Presets are YAML files stored in `~/.ros/multimedia_presets/`.

**Example: `greeting_sequence.yaml`**

```yaml
preset_name: greeting_sequence
description: Standard greeting for food delivery
category: delivery

# Audio
use_audio: true
audio_type: 1  # TTS
audio_text: "Hello! Your order is ready."
audio_language: 0
audio_delay: 0.0

# Animation
use_animation: true
animation_name: "happy_wave"
animation_duration: 2000  # ms
animation_delay: 0.3  # 300ms after audio

# Display
use_display: true
display_media: "/media/order_ready.jpg"
display_duration: 5000  # ms
display_repeat_count: 1
display_delay: 0.3  # 300ms after audio

# Global
total_duration: 10.0  # seconds
auto_stop: true
priority: 0
sync_mode: 2  # SYNC_AUDIO_FIRST
```

### Loading a Preset Programmatically

```python
from foodlink_msgs.srv import LoadMultimediaPreset
import rospy

rospy.wait_for_service('/multimedia/load_preset')
load_preset = rospy.ServiceProxy('/multimedia/load_preset', LoadMultimediaPreset)

response = load_preset(
    preset_name="greeting_sequence",
    auto_play=True
)

print(response.message)
```

## Synchronization Modes

### SYNC_ALL
All subsystems start together (with optional delays).

**Best for:** Coordinated presentations where timing is critical.

**Example:** Robot arrives at table, plays greeting animation while speaking and showing order status.

### SYNC_SEQUENTIAL
Start sequentially: display → animation → audio (500ms gaps).

**Best for:** Narrative sequences where each step builds on the previous.

**Example:** Show error message, then animate "sorry", then speak apology.

### SYNC_AUDIO_FIRST
Audio starts first, then display and animation together after 300ms.

**Best for:** Audio-primary content with visual support.

**Example:** Deliver food announcement with supporting animation and display.

### SYNC_BEST_EFFORT
Start all ASAP without waiting.

**Best for:** Low-latency responses, simple notifications.

**Example:** Simple "acknowledged" response.

## Architecture

```
┌─────────────────────────────────────────┐
│     Multimedia Controller Node          │
│                                         │
│  ┌─────────────────────────────────┐   │
│  │    Command Queue + State Machine │   │
│  │                                 │   │
│  │  IDLE → INITIALIZING → PLAYING │   │
│  │       ↓            ↓           │   │
│  │    STOPPING → STOPPED           │   │
│  └─────────────────────────────────┘   │
│                                         │
│  ┌──────────┐  ┌──────────┐  ┌──────┐ │
│  │ Preset   │  │ Status   │  │ Sync │ │
│  │ Manager  │  │ Monitor  │  │ Engine│ │
│  └──────────┘  └──────────┘  └──────┘ │
└─────────────────────────────────────────┘
         │              │              │
         ▼              ▼              ▼
    /audio/       /animation/     /display/
    command      command         command
         │              │              │
         └──────► Subsystems ◄───────┘
                  (ROS topics)
```

## Dependencies

- ROS Noetic packages:
  - `rospy`
  - `std_msgs`
  - `foodlink_msgs`
  - `deligo_msgs`

- Python:
  - `pyyaml`

## Troubleshooting

### Preset Not Found

```bash
# Check preset directory
ls ~/.ros/multimedia_presets/

# Manually load a preset via service
rosservice call /multimedia/load_preset "preset_name: 'your_preset' auto_play: true"
```

### Subsystems Not Responding

```bash
# Check if audio, animation, display controllers are running
rostopic list | grep -E "(audio|animation|display)/status"

# Check individual status
rostopic echo /deligo/audio_status
rostopic echo /deligo/animation_status
rostopic echo /deligo/display_status
```

### Commands Not Executing

```bash
# Check command queue size
rosservice call /multimedia/get_status

# Check for error logs
rosnode info /multimedia_controller
rqt_console
```

## Development

### Running Tests

```bash
# Run Python tests
pytest tests/

# Run flake8 for code style
flake8 . --count --select=E9,F63,F7,F82 --show-source --statistics
```

### Adding New Presets

```bash
# Create preset file
cat > ~/.ros/multimedia_presets/my_preset.yaml << EOF
preset_name: my_preset
description: My custom preset
category: custom

use_audio: true
audio_type: 1
audio_text: "My custom message"
audio_delay: 0.0

use_animation: false

use_display: false

total_duration: 5.0
auto_stop: true
sync_mode: 0
EOF

# Register via service
rosservice call /multimedia/load_preset "preset_name: 'my_preset' auto_play: true"
```

## License

Proprietary - FoodLink Team

## Author

FoodLink Team

## See Also

- **foodlink_msgs**: Message definitions (`MultimediaCommand`, `MultimediaStatus`, `MultimediaPreset`)
- **deligo_msgs**: Subsystem messages (`AudioCommand`, `AnimationCommand`, `DisplayCommand`)
- **Multimedia Controller Design**: `/foodlink_src/MULTIMEDIA_CONTROLLER_DESIGN.md`
- **Multimedia Controller Summary**: `/foodlink_src/MULTIMEDIA_CONTROLLER_SUMMARY.md`
