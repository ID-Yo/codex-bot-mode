"""Shared fixtures that run the same memory test cases against both bot_mode.py helper variants (#464)."""
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).parents[1]
CATALOG_HELPER = ROOT / 'catalog/base/scripts/bot_mode.py'
ROOT_HELPER = ROOT / 'scripts/bot_mode.py'


def write_profile(directory):
    (directory / 'memory').mkdir(parents=True)
    (directory / 'SOUL.md').write_text('Soul.\n', encoding='utf-8')
    (directory / 'PROFILE.md').write_text('# Profile\n\n- Bot ID: `project-manager`\n', encoding='utf-8')
    (directory / 'memory/README.md').write_text('Memory contract.\n', encoding='utf-8')


def load_helper(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CatalogVariant:
    """The helper installed in every agent workspace: profile in agent/, memory in agent/memory."""

    def install(self, project):
        write_profile(project / 'agent')
        (project / 'scripts').mkdir()
        shutil.copyfile(CATALOG_HELPER, project / 'scripts/bot_mode.py')
        self.helper = project / 'scripts/bot_mode.py'
        self.bot = load_helper(self.helper, 'catalog_bot_mode')
        self.state = project / 'agent/memory'


class RootVariant:
    """The Manager's helper: profile in agents/ beside its own scripts/ folder, memory in .bot-mode/agents."""

    def install(self, project):
        write_profile(project / 'agents/project-manager')
        (project / 'scripts').mkdir()
        shutil.copyfile(ROOT_HELPER, project / 'scripts/bot_mode.py')
        self.helper = project / 'scripts/bot_mode.py'
        self.bot = load_helper(self.helper, 'root_bot_mode')
        self.state = project / '.bot-mode/agents/project-manager'


class MemoryCases:
    """Set-up for one helper variant. The variant mixin provides install()."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / 'project'
        self.install(self.project)
        self.source_text = 'Release requires a passing smoke test.'
        (self.project / 'evidence.md').write_text(self.source_text, encoding='utf-8')

    def result(self, answer='Checked the release rule.', text='Run a smoke test before release.', quote=None, key='release-check'):
        return {'answer': answer, 'lessons': [{'key': key, 'text': text,
                                                'source': 'evidence.md', 'quote': quote or self.source_text}]}

    def episodes(self):
        return sorted((self.state / 'episodes').glob('*.json')) if (self.state / 'episodes').exists() else []

    def run_helper(self, *args):
        return subprocess.run([sys.executable, '-B', str(self.helper), '--project', str(self.project),
                               '--bot', 'project-manager', *args], capture_output=True, text=True, encoding='utf-8')
