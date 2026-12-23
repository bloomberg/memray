Supported environments
======================

Supported Python interpreters
-----------------------------

Only CPython is supported.

Supported Python versions
-------------------------

Every Python version that hasn't reached end of life is supported, and older
versions may remain supported for a while.

Currently that's Python 3.9 through 3.15.

Supported operating systems
---------------------------

You will have the best Memray experience on Linux.

We also support macOS 10.14 or newer on Intel Macs, and macOS 11 or newer on
Apple Silicon Macs. We cannot support older macOS versions, as they don't
provide a C++17 compatible runtime. Although all
features work on macOS, the way that macOS applications and Python libraries
are typically distributed often results in subpar native stacks on Mac. See
:ref:`the native mode documentation <mac symbolification>` for details on these
shortcomings.

We are unlikely to ever support Windows. While the basic technique that Memray
uses to detect memory allocations is possible on Windows, much of the library
would need to be rewritten to support non-POSIX platforms, and none of the
current maintainers have the expertise to do so. We do test in WSL, however.

Supported CPU architectures
---------------------------

For Linux, we test on ``i686``, ``x86-64``, and ``aarch64``. Pre-built wheels
are available on PyPI.

For macOS, we test on ``x86-64`` and ``arm64`` - so, both Intel and Apple
Silicon Macs. Pre-built wheels are available for both architectures.

Supported runtime environments
------------------------------

We require a C++17 runtime. As noted above, macOS 10.14 or higher is required
for a C++17 runtime on Mac.

On Linux we support glibc and musl libc. Other libc's have not been tested, and
issues are likely. We support platforms compatible with the ``manylinux2014``
specification.

Known issues and limitations
----------------------------

* Native stack traces on macOS are often difficult to read, and may be missing
  function calls. See :ref:`the native mode documentation <mac
  symbolification>`.
* We support :ref:`tracking across forks <tracking across forks>`, but can't
  track across an ``exec``, so if the tracked child process calls `an os.exec
  function`_, even to start a new Python interpreter, we will not be able to
  report the allocations performed in the new process. Notably, the default
  `multiprocessing start method`_ on macOS is "spawn", which leverages
  ``exec``.
* Cython_ functions will not be included in the Python stacks we report, even
  if the Cython module is built with profiling_ support. You'll need to use
  :ref:`native tracking` to see what's happening inside Cython modules.
* We have experimental support for the ``greenlet`` library. Allocations made
  by each greenlet are reported as coming from a separate thread, except in
  threads that weren't started with `threading.Thread` and that start after
  Memray enables Greenlet support (when tracking starts, or when Greenlet is
  imported while tracking is active). Greenlets in those threads are reported
  as coming from the thread itself. Enabling Greenlet support also removes the
  profile function (see `sys.setprofile`) of every thread other than the one
  that started tracking or imported Greenlet.

.. _an os.exec function: https://docs.python.org/3/library/os.html#os.execl
.. _multiprocessing start method: https://docs.python.org/3/library/multiprocessing.html#contexts-and-start-methods
.. _Cython: http://docs.cython.org/en/latest/
.. _profiling: http://docs.cython.org/en/latest/src/tutorial/profiling_tutorial.html
