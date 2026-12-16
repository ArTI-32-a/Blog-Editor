"""Preview lifecycle tests. No browser, UI, filesystem project or network required."""
import io
import json
from pathlib import Path
import queue
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import blog_preview as preview


class ViewerLifecycle(unittest.TestCase):
    def setUp(self):
        log = patch.object(preview, '_trace')
        log.start()
        self.addCleanup(log.stop)
        self.view = preview.Preview.__new__(preview.Preview)
        self.view.viewer = preview.ViewerSession()
        self.view.browser = Mock()
        self.view.browser.poll.return_value = 0
        self.view.start_browser = Mock()
        self.view.browsers = iter([Path('second.exe')])

    def test_browser_handoff_does_not_end_session(self):
        self.view.viewer.activity(0, 'displayed')
        self.assertFalse(self.view.check_browser(1))
        for now in range(2, 25):
            self.view.viewer.activity(now)
            self.assertFalse(self.view.check_browser(now))
        self.view.start_browser.assert_not_called()
        self.assertTrue(self.view.check_browser(30))

    def test_user_closes_during_startup(self):
        self.view.viewer.activity(.1)
        self.view.viewer.activity(.2, 'leaving')
        self.assertFalse(self.view.check_browser(.3))
        self.assertTrue(self.view.check_browser(5.4))
        self.view.start_browser.assert_not_called()

    def test_clean_exit_before_first_frame_without_page_leave_retries(self):
        self.view.viewer.activity(1, 'opened')
        self.assertFalse(self.view.check_browser(2))
        self.assertFalse(self.view.check_browser(7))
        self.view.start_browser.assert_called_once_with(Path('second.exe'))

    def test_no_connection_tries_alternate_once(self):
        self.assertFalse(self.view.check_browser(0))
        self.assertFalse(self.view.check_browser(4.9))
        self.view.start_browser.assert_not_called()
        self.assertFalse(self.view.check_browser(5))
        self.view.start_browser.assert_called_once_with(Path('second.exe'))
        with self.assertRaisesRegex(ValueError, 'Chrome'):
            self.view.check_browser(11)

    def test_abnormal_browser_exit_is_reported(self):
        self.view.browser.poll.return_value = 123
        self.view.viewer.activity(1, 'displayed')
        self.assertFalse(self.view.check_browser(2))
        with self.assertRaisesRegex(ValueError, '123'):
            self.view.check_browser(7)
        self.view.start_browser.assert_not_called()

    def test_early_crash_with_no_page_leave_tries_alternate(self):
        self.view.browser.poll.return_value = 123
        self.view.viewer.activity(1, 'opened')
        self.assertFalse(self.view.check_browser(2))
        self.assertFalse(self.view.check_browser(7))
        self.view.start_browser.assert_called_once_with(Path('second.exe'))

    def test_only_explicit_stop_asks_window_to_close(self):
        class Pipe(io.StringIO):
            def close(self):
                self.messages = [json.loads(line) for line in self.getvalue().splitlines()]
                super().close()
        for dismiss in (False, True):
            stream = Pipe()
            self.view.dismiss = dismiss
            self.view.node = SimpleNamespace(stdin=stream)
            self.view.stopped = Mock()
            self.view.stopped.is_set.return_value = False
            self.view.outbox = queue.SimpleQueue()
            self.view.outbox.put({'body': 'test'})
            self.view.outbox.put(None)
            self.view.write()
            expected = [{'body': 'test'}]
            if dismiss:
                expected.append({'close': True})
            self.assertEqual(stream.messages, expected)


class BrowserPaths(unittest.TestCase):
    def test_prefer_chrome_even_if_edge_in_x86_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            edge = Path(tmp) / 'Microsoft/Edge/Application/msedge.exe'
            chrome = Path(tmp) / 'Google/Chrome/Application/chrome.exe'
            for exe in (edge, chrome):
                exe.parent.mkdir(parents=True)
                exe.touch()
            with patch.dict(preview.os.environ, {'PROGRAMFILES':tmp, 'PROGRAMFILES(X86)':tmp}, clear=True):
                self.assertEqual(list(preview._browsers()), [chrome, edge])

    def test_pyinstaller_search_path_restored_on_failure(self):
        kernel = Mock()
        def directory(size, output):
            output.value = 'private'
            return len(output.value)
        kernel.GetDllDirectoryW.side_effect = directory
        with patch.object(preview.sys, 'frozen', True, create=True), \
             patch.object(preview.sys, 'platform', 'win32'), \
             patch.object(preview.ctypes, 'windll', SimpleNamespace(kernel32=kernel), create=True), \
             patch.object(preview.subprocess, 'Popen', side_effect=OSError):
            with self.assertRaises(OSError):
                preview._spawn(['browser'])
        self.assertEqual([call.args for call in kernel.SetDllDirectoryW.call_args_list],
                         [(None,), ('private',)])


if __name__ == '__main__':
    unittest.main()
