class StateConflict(ValueError):
    """A request is well formed but conflicts with committed training state."""


class StaleBase(StateConflict):
    """The window was built on a model revision that is no longer current."""


class WindowSettled(StateConflict):
    """The window already delivered its single optimizer update."""
