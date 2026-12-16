"""Regression checks for engine-to-GUI stage routing."""
from pathlib import Path
import tempfile
import unittest

from engine.core import Context
from engine.tasks import TASKS, run_task, workflow_steps


class WorkflowTests(unittest.TestCase):
    def test_data_configuration_routes_only_selected_generators(self):
        from itertools import combinations
        from unittest.mock import patch
        task = next(key for key, value in TASKS.items() if value == 'data')
        for count in (1, 2, 3):
            for selected in combinations(('catalog', 'questions', 'boards'), count):
                with self.subTest(selected=selected), tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    if 'boards' in selected:
                        (root / '_Prepare').mkdir()
                    stages = []
                    ctx = Context(root, lambda _: None, lambda _: '',
                                  stage=lambda title, errors: stages.append(title))
                    with patch('engine.tasks.board_data') as boards, patch('engine.tasks.article_data') as articles:
                        run_task(ctx, task, selected)
                        self.assertEqual(boards.call_count, int('boards' in selected))
                        if 'catalog' in selected or 'questions' in selected:
                            mode = 'both' if 'catalog' in selected and 'questions' in selected else ('catalog' if 'catalog' in selected else 'questions')
                            articles.assert_called_once_with(ctx, 'CTF', mode)
                        else:
                            articles.assert_not_called()
                    self.assertEqual(stages, workflow_steps(task, 'CTF', selected))

    def test_selected_processing_only_changes_selected_content(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '_Prepare').mkdir()
            file = root / '_Prepare' / 'sample.md'
            file.write_text('<details><p>Hello</p></details>\n<font>keep</font>', encoding='utf-8')
            stages = []
            ctx = Context(root, lambda _: None,
                          lambda _: self.fail('Disabled metadata and move must not ask for input'),
                          stage=lambda title, errors: stages.append(title))
            task = next(key for key, value in TASKS.items() if value == 'process')
            run_task(ctx, task, ('details',))
            self.assertNotIn('<details>', file.read_text(encoding='utf-8'))
            self.assertIn('<font>keep</font>', file.read_text(encoding='utf-8'))
            self.assertEqual(stages, workflow_steps(task, 'CTF', ('details',)))
            self.assertEqual(len(stages), 3)
            with self.assertRaises(ValueError):
                workflow_steps(task, 'CTF', ())
            with self.assertRaises(ValueError):
                workflow_steps(task, 'DF', ('downloads',))

    def test_every_task_emits_the_planned_stages(self):
        for collection in ('CTF', 'DF'):
            for task in TASKS:
                with self.subTest(collection=collection, task=task), tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    (root / '_Prepare').mkdir()
                    (root / 'src' / 'content' / collection).mkdir(parents=True)
                    events = []
                    ctx = Context(root, lambda text: events.append(('text', text)), lambda _: '',
                                  collection=collection,
                                  stage=lambda title, errors: events.append(('stage', title)))
                    run_task(ctx, task)
                    self.assertEqual([value for kind, value in events if kind == 'stage'],
                                     workflow_steps(task, collection))
                    self.assertEqual(events[0], ('stage', '准备'))


if __name__ == '__main__':
    unittest.main()
