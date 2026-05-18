#!/usr/bin/env python
"""
Tests for bugfixes in multimedia_controller_node.py

- Timer tracking and cancellation (Bug #1)
- Command queue processing after stop (Bug #3)
"""

import threading
import time
import unittest
from unittest.mock import MagicMock, patch, call

# Mock ROS before importing the module
import sys

# Create mock modules
mock_rospy = MagicMock()
mock_rospy.Time.now.return_value = MagicMock(to_sec=lambda: 0.0)
mock_rospy.Duration = MagicMock
mock_rospy.loginfo = MagicMock()
mock_rospy.logwarn = MagicMock()
mock_rospy.logerr = MagicMock()
mock_rospy.logdebug = MagicMock()
mock_rospy.ROSInterruptException = Exception
mock_rospy.get_param = MagicMock(return_value=0)
mock_rospy.init_node = MagicMock()
mock_rospy.spin = MagicMock()
mock_rospy.Timer = MagicMock()
mock_rospy.Service = MagicMock()
mock_rospy.Subscriber = MagicMock()
mock_rospy.Publisher = MagicMock()
mock_rospy.is_shutdown = MagicMock(return_value=False)

sys.modules['rospy'] = mock_rospy

# Mock message modules
foodlink_msgs = MagicMock()
foodlink_msgs.msg = MagicMock()
foodlink_msgs.srv = MagicMock()
sys.modules['foodlink_msgs'] = foodlink_msgs
sys.modules['foodlink_msgs.msg'] = foodlink_msgs.msg
sys.modules['foodlink_msgs.srv'] = foodlink_msgs.srv

deligo_msgs = MagicMock()
deligo_msgs.msg = MagicMock()
sys.modules['deligo_msgs'] = deligo_msgs
sys.modules['deligo_msgs.msg'] = deligo_msgs.msg

# Import after mocks
from scripts.multimedia_controller_node import MultimediaController, ControllerState


class TestTimerTracking(unittest.TestCase):
    """Bug #1: Timer references not tracked - cannot be cancelled"""

    def setUp(self):
        self.ctrl = MultimediaController.__new__(MultimediaController)
        self.ctrl._active_timers = []
        self.ctrl.lock = threading.Lock()

    def test_schedule_timer_tracks_timer(self):
        """_schedule_timer should add timer to _active_timers list"""
        callback = MagicMock()
        self.ctrl._schedule_timer(5.0, callback)
        self.assertEqual(len(self.ctrl._active_timers), 1)
        # Clean up
        self.ctrl._cancel_active_timers()

    def test_schedule_timer_zero_delay_calls_immediately(self):
        """_schedule_timer with delay <= 0 should call callback immediately"""
        callback = MagicMock()
        self.ctrl._schedule_timer(0, callback)
        callback.assert_called_once()
        self.assertEqual(len(self.ctrl._active_timers), 0)

    def test_schedule_timer_negative_delay_calls_immediately(self):
        """_schedule_timer with negative delay should call callback immediately"""
        callback = MagicMock()
        self.ctrl._schedule_timer(-1.0, callback)
        callback.assert_called_once()
        self.assertEqual(len(self.ctrl._active_timers), 0)

    def test_cancel_active_timers_cancels_pending(self):
        """_cancel_active_timers should cancel timers that haven't fired yet"""
        callback = MagicMock()
        # Schedule a long timer
        self.ctrl._schedule_timer(60.0, callback)
        self.assertEqual(len(self.ctrl._active_timers), 1)
        
        # Cancel it
        self.ctrl._cancel_active_timers()
        self.assertEqual(len(self.ctrl._active_timers), 0)
        
        # Wait a bit - callback should NOT have been called
        time.sleep(0.1)
        callback.assert_not_called()

    def test_cancel_active_timers_clears_list(self):
        """_cancel_active_timers should clear the timers list"""
        for _ in range(5):
            self.ctrl._schedule_timer(60.0, MagicMock())
        self.assertEqual(len(self.ctrl._active_timers), 5)
        
        self.ctrl._cancel_active_timers()
        self.assertEqual(len(self.ctrl._active_timers), 0)

    def test_multiple_timers_all_cancelled(self):
        """Multiple timers should all be cancelled"""
        callbacks = [MagicMock() for _ in range(3)]
        for cb in callbacks:
            self.ctrl._schedule_timer(60.0, cb)
        
        self.ctrl._cancel_active_timers()
        
        # None should fire
        time.sleep(0.1)
        for cb in callbacks:
            cb.assert_not_called()

    def test_timer_is_daemon(self):
        """Scheduled timers should be daemon threads"""
        self.ctrl._schedule_timer(60.0, MagicMock())
        timer = self.ctrl._active_timers[0]
        self.assertTrue(timer.daemon)
        self.ctrl._cancel_active_timers()


class TestCommandQueueProcessing(unittest.TestCase):
    """Bug #3: Command queue never processed after stop"""

    def setUp(self):
        self.ctrl = MultimediaController.__new__(MultimediaController)
        self.ctrl.lock = threading.Lock()
        self.ctrl._active_timers = []
        self.ctrl.state = ControllerState.PLAYING
        self.ctrl.current_command = None
        self.ctrl.current_preset = None
        self.ctrl.command_id = 0
        self.ctrl.command_queue = __import__('collections').deque(maxlen=5)
        self.ctrl.preset_directory = '/tmp/test_presets'
        self.ctrl.presets = {}
        
        # Mock publishers
        self.ctrl.audio_cmd_pub = MagicMock()
        self.ctrl.animation_cmd_pub = MagicMock()
        self.ctrl.display_cmd_pub = MagicMock()
        self.ctrl.status_pub = MagicMock()
        
        # Set up message mocks
        foodlink_msgs.msg.AudioCommand.STOP = 1
        foodlink_msgs.msg.AudioCommand.PAUSE = 2
        foodlink_msgs.msg.AudioCommand.RESUME = 3
        foodlink_msgs.msg.AnimationCommand.STOP = 1
        foodlink_msgs.msg.AnimationCommand.PAUSE = 2
        foodlink_msgs.msg.AnimationCommand.RESUME = 3
        foodlink_msgs.msg.DisplayCommand.STOP = 1
        foodlink_msgs.msg.DisplayCommand.PAUSE = 2

    def test_stop_all_processes_queued_command(self):
        """stop_all should process the next queued command if available"""
        mock_cmd = MagicMock()
        self.ctrl.command_queue.append(mock_cmd)
        
        with patch.object(self.ctrl, 'process_command') as mock_process:
            self.ctrl.stop_all()
            mock_process.assert_called_once_with(mock_cmd)

    def test_stop_all_no_queue_no_process(self):
        """stop_all should not call process_command if queue is empty"""
        with patch.object(self.ctrl, 'process_command') as mock_process:
            self.ctrl.stop_all()
            mock_process.assert_not_called()

    def test_stop_all_dequeues_correctly(self):
        """stop_all should dequeue in FIFO order"""
        cmd1 = MagicMock(name='cmd1')
        cmd2 = MagicMock(name='cmd2')
        self.ctrl.command_queue.append(cmd1)
        self.ctrl.command_queue.append(cmd2)
        
        with patch.object(self.ctrl, 'process_command') as mock_process:
            self.ctrl.stop_all()
            # Should process only the first one
            mock_process.assert_called_once_with(cmd1)
            # Second should still be in queue
            self.assertEqual(len(self.ctrl.command_queue), 1)

    def test_stop_all_cancels_timers(self):
        """stop_all should cancel pending timers before sending stop commands"""
        self.ctrl._schedule_timer(60.0, MagicMock())
        self.assertEqual(len(self.ctrl._active_timers), 1)
        
        with patch.object(self.ctrl, 'process_command'):
            self.ctrl.stop_all()
        
        self.assertEqual(len(self.ctrl._active_timers), 0)

    def test_pause_all_cancels_timers(self):
        """pause_all should cancel pending timers"""
        self.ctrl._schedule_timer(60.0, MagicMock())
        self.assertEqual(len(self.ctrl._active_timers), 1)
        
        self.ctrl.pause_all()
        self.assertEqual(len(self.ctrl._active_timers), 0)

    def test_stop_all_sets_state_to_stopped(self):
        """stop_all should set state to STOPPED (when no queued commands)"""
        self.ctrl.stop_all()
        self.assertEqual(self.ctrl.state, ControllerState.STOPPED)

    def test_pause_all_sets_state_to_paused(self):
        """pause_all should set state to PAUSED"""
        self.ctrl.pause_all()
        self.assertEqual(self.ctrl.state, ControllerState.PAUSED)


if __name__ == '__main__':
    unittest.main()
