"""Helper for the selection scripts that show the project window (e.g. to check docking or layout).

With the offscreen Qt platform there is no usable OpenGL context: VTK reports shader errors and,
when its windows are really rendered (shown widgets), it can hang or abort the process at random.
Scripts that show windows but do not check pixels switch VTK rendering off with this helper,
before the first view is shown."""


def disable_vtk_rendering():
    """Make PyVista/VTK views skip rendering: render() calls and Qt paint events do nothing."""
    from pyvistaqt import QtInteractor
    from pyvistaqt.rwi import QVTKRenderWindowInteractor

    QtInteractor._render = lambda self, *args, **kwargs: None
    QVTKRenderWindowInteractor.paintEvent = lambda self, event: None
