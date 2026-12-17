"""Allow Django's default discovery from the repository root as well."""

from pathlib import Path


def load_tests(loader, tests, pattern):
    project = str(Path(__file__).resolve().parents[1] / "lagerbestand_site")
    tests.addTests(
        loader.discover(project, pattern or "test*.py", top_level_dir=project)
    )
    tests.addTests(loader.loadTestsFromName("tests.test_upgrade"))
    return tests
