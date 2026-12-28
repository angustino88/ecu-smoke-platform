"""What can go wrong in a run. The type decides the verdict, see engine/runner.py."""


class SmokeError(Exception):
    """Base of all errors of this package. The message is shown to the tester."""


class SpecError(SmokeError):
    """A test, project or bench file is wrong. Found before anything runs."""


class NotSetUp(SmokeError):
    """Project data or a device is missing, so the test cannot run. Never counts as passed."""


class CheckFailed(SmokeError):
    """The ECU behaved differently than expected: verdict "failed"."""


class BenchError(SmokeError):
    """The bench, a tool or a cable failed: verdict "error". Nothing is known about the ECU."""


class Canceled(SmokeError):
    """A person stopped the run."""
