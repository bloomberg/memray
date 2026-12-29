.. note
    You should *NOT* add new change log entries to this file, this
    file is managed by towncrier. You *may* edit previous change logs to
    fix problems like typo corrections or such.

Changelog
=========

.. towncrier release notes start

memray 1.21.1 (2026-12-29)
--------------------------

Features
~~~~~~~~

- Improve the startup time of live mode TUIs. (#1127)


Bug Fixes
~~~~~~~~~

- Fix incorrect ``--native`` mode stacks for captures from Python interpreters that use the optional tail-calling interpreter. (#1148)
- Fixed ``Invalid record type`` error when reading uncompressed capture files from killed processes with trailing zero padding. (#1151)
- Fix allocation counts being too low when reading ``--aggregate`` capture files, for example when allocations from several threads are merged. (#1153)
- Expand ``~`` in the ``--output`` path before checking whether the file exists, so a report no longer overwrites an existing file without ``--force``. (#1156)
- Fix a race that could make ``memray run --live-remote`` ignore a Ctrl-C pressed just as it started waiting for ``memray live`` to connect. (#1138)
- Start the ``memray live`` view duration when the viewer connects, instead of counting from when the TUI module was imported. (#1157)
- Write ``memray flamegraph`` and ``memray table`` output files as UTF-8 even in non-UTF-8 locales. (#1155)
- Fix programs hanging under Memray when a thread name contains a lone surrogate. Such characters are now shown escaped in reports. (#1152)
- Escape undecodable ``sys.argv`` text instead of failing when tracking starts, so ``memray run`` works when an argument is not valid UTF-8. (#1154)


memray 1.21.0 (2026-11-26)
--------------------------

Features
~~~~~~~~

- Memray now only imports ``rich``, ``textual``, and ``jinja2`` when generating a report that needs them. This reduces the startup time of commands that don't generate reports, like ``memray run`` and ``memray attach``. (#994)
- Speed up flame graph generation for large captures by computing the source line, escaped location and the "interesting" flag of each frame only once per report. (#1100)
- Improve allocation tracking performance under multithreaded contention on glibc Linux by using an adaptive mutex for the Tracker lock. (#1035)
- Reduce the time and memory needed to generate temporary-allocation reports from large capture files. (#1009)
- Shrink a capture file down to fit the written data when tracking ends gracefully, dropping any overallocation. Additionally, bound the maximum overallocation to 4 MiB. (#1012)
- Speed up reading uncompressed capture files for sessions where tracking did not end gracefully. (#1008)
- Track individual allocations made by Apache Arrow 25.0 and newer when it uses mimalloc on Linux. (#943)


Bug Fixes
~~~~~~~~~

- Thread names were not being properly escaped when generating the HTML output, which could lead to issues if a thread name contained HTML special characters. (#1068)
- Ensure function names, file names, and thread names are never interpreted as markup in Textual TUIs. (#1068)
- Ensure Memray never writes over a file that already exists while compressing, instead writing to a temp file and atomically renaming it to the target file name once compression is complete. This prevents data loss in case of interruptions during the compression process, and ensures we don't overwrite arbitrary files if the target file is a symlink. (#1104)
- Our Linux wheels now bundle curl 8.23.0 and OpenSSL 3.5, instead of curl 8.7.1 and the end-of-life OpenSSL 1.0.2 or 1.1.1 from the manylinux images, which have known vulnerabilities. (#1062)
- ``memray transform csv`` now keeps allocations separated by thread instead of merging them across threads, so the ``tid`` and ``thread_name`` columns always identify the thread that performed each allocation. This was always the documented behavior, but the implementation didn't match the documentation. Other ``memray transform`` formats continue to merge allocations across threads. (#996)
- HTTPS ``DEBUGINFOD_URLS`` now work correctly on Debian, Ubuntu, and other non-RHEL distros, and ``SSL_CERT_FILE`` and ``SSL_CERT_DIR`` environment variables are now honored as well. (#1109)
- Fix ``memray attach`` when Memray is built from source for the latest release candidates of Python 3.15. (#1014)
- Fix ``realloc(ptr, 0)`` not being recorded as freeing ``ptr`` when the allocator returns ``NULL`` after freeing the object, like glibc does, rather than a new distinct pointer, like most other malloc implementations do. (#1097)
- Fix a ``WorkerFailed`` error that could occur in the ``tree`` reporter if the tree was still being updated when the app began shutting down. (#1107)
- Fix a race that could corrupt the capture file when a thread that was already running when tracking started resumes executing Python code while other threads are allocating memory. (#1032)
- Fix a deadlock in Greenlet support in free-threaded Python builds. (#1033)
- Fix the live mode TUI showing only the first thread's allocations until merging was toggled, even though it starts in merged mode. (#1050)
- Fix the live mode TUI sometimes never showing that the tracked process disconnected, or showing an outdated final snapshot, when the process exited while a snapshot was being fetched. (#1075)
- Fix ``memray run --live`` freezing the tracked program once it has written more than 64 KiB to stderr. (#1098)
- Fix ``memray stats`` crashing on captures with no allocations or with only 0- or 1-byte allocations, and its allocation size histogram counting some sizes in a bin whose reported range excluded them. The last bin's upper bound is now exactly the largest allocation size. (#1076)
- Treat every directory on ``sys.path`` whose name is ``site-packages`` as a site-packages directory for the purposes of deciding whether code came from an installed package. (#1081)
- Show a clear error instead of a traceback, and stop leaving empty output files behind, when a report that needs every allocation is requested for an aggregated capture file. (#1084)
- Fix a crash that could occur when tracking with ``--trace-python-allocators`` started or stopped while other threads were allocating memory, most often in free-threaded Python builds. (#1095)
- Use the public ``PyEval_SetProfileAllThreads`` API on Python 3.12, rather than walking the interpreter's thread list ourselves and calling a private CPython function for each thread state. (#1000)
- Avoid unnecessary native stack unwinding for object destruction events when tracking object lifetimes. (#1020)
- Prevent unbounded memory allocation when reading native segments from a malformed capture file. (#1005)
- Handle other types of capture file corruption more gracefully. (#1010)


Improved Documentation
~~~~~~~~~~~~~~~~~~~~~~

- Document the fields in the JSON output of ``memray stats``, including how the ``total_allocations`` and ``total_frames`` metadata fields differ from ``total_num_allocations``. (#807)


memray 1.20.0 (2026-08-07)
--------------------------

Features
~~~~~~~~

- Add a light/dark theme toggle to the flame graph and table HTML reports, which respects the system color scheme and remembers the user's choice. (#650)
- Recognize deallocations performed with the ``free_sized`` and ``free_aligned_sized`` functions introduced in C23. (#725)
- Improve error reporting after a failure to record a memory capture by logging the reported error string and including it in the exception message. (#747)
- Add a ``--buffered-file-io`` option to ``memray run`` (and a ``buffered=True`` argument to ``memray.FileDestination``) that writes the capture file using buffered ``write`` calls instead of the default memory-mapped file IO. This is useful on filesystems that don't support shared writable ``mmap``, though it's slower and less robust to crashes. (#748)
- Add per-module allocation statistics to ``memray stats``, showing the top allocating non-stdlib modules by size and by number of allocations. (#765)
- When ``memray attach -o`` is used with ``--duration``, print a message clarifying that tracking continues in the target process after the command exits, and how to stop it early with ``memray detach``. (#831)
- Add a ``speedscope`` output format for ``memray transform``. (#899)
- Python 3.15 is now supported. (#920)
- Added a ``--confidential-files`` option to ``memray flamegraph`` to control whether source code lines are embedded in the generated report. By default, Memray uses heuristics to guess whether each file is likely to contain secrets, and omits source lines from files that might. You can use ``--confidential-files=all`` to omit all source lines, or ``--confidential-files=none`` to include source lines from every file. See the docs on :ref:`confidential source lines` for more information. (#983)


Deprecations and Removals
~~~~~~~~~~~~~~~~~~~~~~~~~

- Memray no longer provides an entry point named ``memray3.N`` (where "3.N" is the Python version that Memray was installed for). You can use ``python3.N -m memray`` instead. (#673)
- Drop integration with 0.x versions of the ``greenlet`` module (which are from 2020 or earlier). (#908)
- Drop support for Python 3.7, which reached end-of-life in June 2023. (#946)
- Drop support for Python 3.8, which reached end-of-life in October 2024. (#946)


Bug Fixes
~~~~~~~~~

- Fix an ``AttributeError`` crash on shutdown when tracking a script that calls ``gevent.monkey.patch_all()`` (or otherwise replaces ``threading.Thread`` while tracking). The ``Tracker`` now records the ``threading.Thread`` subclass it patched on entry and removes its instrumentation from that same class on exit, instead of looking up ``threading.Thread`` again. (#856)
- Deduplicate rows in the table reporter that had identical displayed fields but
  different underlying call stacks. Also add a ``--split-threads`` option to the
  table reporter, matching the flamegraph reporter's existing option, and change
  the table reporter to no longer split allocations by thread by default. (#857)
- Fix the ``%%memray_flamegraph`` :ref:`Jupyter magic <Jupyter integration>` to correctly embed a flame graph for Python 3.12 and higher. Previously it was giving a 404 error due to ``tempfile.mkdtemp`` changing to return absolute paths. (#896)
- Fix integration with the ``greenlet`` package when greenlet 3.4.0 is installed
  and when tracing is started before the greenlet module is imported. (#908)
- Fix a bug that crashed target processes when ``memray attach`` failed to ``dlopen`` our library. The underlying permissions issue is now accounted for and a troubleshooting message prints when it arises. (#940)
- Fix a potential deadlock in the gdb backend for ``memray attach``. (#966)
- Fix the ``%%memray_flamegraph`` :ref:`Jupyter magic <Jupyter integration>` to correctly embed a flame graph when used with IPython 9.16.0 (a regression in that version broke our integration; it was fixed in IPython 9.16.1). (#981)


Miscellaneous
~~~~~~~~~~~~~

- Memray is now built using ``scikit-build-core`` and CMake instead of ``setuptools``. This should have little to no impact on end users, but redistributors like distro package maintainers will need to ensure that these tools are available when building Memray. (#673)
- Memray now provides manylinux_2_28 wheels for x86-64 as well as manylinux2014 ones (#967).


memray 1.19.3 (2026-04-07)
--------------------------

Bug Fixes
~~~~~~~~~

- Include Linux HugeTLB memory in memray's RSS snapshots by adding ``HugetlbPages`` from ``/proc/<pid>/status`` to ``VmRSS``. This makes resident-memory graphs and memory snapshot records account for huge pages that the kernel reports separately from normal RSS.
- Fix a broken link in the tutorial documentation. (#891)
- Fix a bug that would result in a crash if DNS resolution failed while setting up live mode tracking. (#894)
- Fix a bug that could result in a list getting leaked if we ran out of memory while reporting allocations. (#895)

Miscellaneous
~~~~~~~~~~~~~

- Add a KEYS file to the repo documenting the PGP public keys of the maintainers who will tag new Memray releases and upload them to PyPI.
- Enable PyPI Trusted Publishing for Memray releases, rather than using long-lived secrets.


memray 1.19.2 (2026-03-12)
--------------------------

Bug Fixes
~~~~~~~~~

- Add support for Python 3.14's tail call interpreter. Memray now correctly identifies Python frame boundaries in native stack traces when Python 3.14 is built with the tail call interpreter enabled (``--with-tail-call-interp``), recognizing LLVM-generated tail call functions alongside traditional ``_PyEval_EvalFrameDefault`` functions. (#836)
- Prevent an ``AssertionError`` when the tracked process exits after the live TUI was closed. (#849)
- Ensure the command line is properly HTML escaped when writing it into flamegraph and table reports. (#885)
- Fix the ``--no-web`` option for ``memray flamegraph``, which was generating broken flame graphs. (#876)


memray 1.19.1 (2025-09-29)
--------------------------

- Fix a bug that caused Memray to refuse to produce stack traces for ``pymalloc`` allocations when ``--trace-python-allocators`` was used. (#832)


memray 1.19.0 (2025-09-26)
--------------------------

Features
~~~~~~~~

- Add a mode that can be used in Python 3.13.3 and newer where Memray will track Python object creation and destruction events, which can be used to find leaked objects (ones that were created during a tracking session and not destroyed before the end of that tracking session). (#752)
- Added ``--no-web`` flag to ``flamegraph`` and ``table`` commands for offline HTML report generation. When this flag is specified, memray bundles all external dependencies (Bootstrap, jQuery, D3, DataTables, Plotly.js) directly into the generated HTML files instead of loading them from CDNs. This enables memray to generate fully functional HTML reports on airgapped systems without internet connectivity. (#790)
- Reduced memory profiling overhead and capture file size by changing how
  Python code locations are recorded. This makes allocation tracking
  faster, produces smaller capture files, and improves the accuracy of
  reports that group allocations by source location. (#801)


Bug Fixes
~~~~~~~~~

- Fix a crash that could occur if tracking was started in one thread while another thread was inside of a trace function installed with ``sys.settrace``. This crash wasn't possible to hit with ``memray run``, but could happen when using ``pytest-memray`` and ``pytest-cov`` together. (#823)
- Fix timestamps on the heap usage line chart when Memray is run on a 32-bit platform. (#826)


memray 1.18.0 (2025-08-07)
--------------------------

Features
~~~~~~~~

- Add a button to the flame graph and table reports for downloading a CSV of the source data of the graph showing RSS and heap memory usage over time. (#769)
- Peak memory usage is now included in the stats reporter. (#771)
- Python 3.14 is now supported. (#804)
- ``memray attach`` now supports attaching to a process using the new built-in ``sys.remote_exec`` when running in Python 3.14, rather than needing to use a debugger to inject itself. Since this is faster and safer, it is the new default, but you can still use the old methods by passing ``--method=gdb`` or ``--method=lldb`` to ``memray attach``. (#805)
- Free-threaded builds of Python 3.14 are now supported. (#808)


Deprecations and Removals
~~~~~~~~~~~~~~~~~~~~~~~~~

- We no longer provide musllinux_1_1 wheels. Previously they were provided for Python 3.7 through 3.13, now we provide musllinux_1_2 wheels for those Python versions instead. The manylinux project dropped support for musllinux_1_1 on November 1st, 2024. (#742)
- We no longer provide manylinux2010 wheels. Previously they were provided for Python 3.7 through 3.12, now we provide manylinux2014 wheels for those Python versions instead. The manylinux project dropped support for manylinux2010 on August 1st, 2022. (#742)


Bug Fixes
~~~~~~~~~

- Update all Memray reporters to consistently use kilobytes rather than kibibytes and ensure that the proper SI unit labels are used. (#774)
- Fix a bug that could have resulted in a use-after-free in a program where Memray's profile hooks were uninstalled by a call to ``PyEval_SetProfileAllThreads``. (#803)
- Fix a potential use-after-free bug in ``memray attach``. (#808)


memray 1.17.2 (2025-05-08)
--------------------------

Bug Fixes
~~~~~~~~~

- Fix a bug causing ``memray flamegraph --temporal`` to fail to detect the
  correct high water mark for the selected time span. (#759)


memray 1.17.1 (2025-04-04)
--------------------------

Bug Fixes
~~~~~~~~~

- Fix a bug that could result in an infinite loop on ARM Linux systems when a process that Memray is attached to abruptly dies. (#737)


memray 1.17.0 (2025-04-03)
--------------------------

Bug Fixes
~~~~~~~~~

- Fix a bug with macOS version 15.4 that was causing memray to crash when the internal TLS variables were being created or destroyed. (#732)
- A backwards incompatible change in Textual prevented the ``memray tree`` and ``memray attach`` commands from working properly. Work around this to support the latest Textual versions. (#734)


memray 1.16.0 (2025-03-06)
--------------------------

Bug Fixes
~~~~~~~~~

- Fix the tree reporter's rendering of emojis to work for Textual 2, which no longer supports directly assigning label text using emoji shortcodes. (#714)


memray 1.15.0 (2024-12-03)
--------------------------

Bug Fixes
~~~~~~~~~

- Fix some crashes caused by interposing symbols in memray itself (#685)
- Fixed a bug that was causing tracking of runtime libraries that are part of the linker cache not work in macOS 15. (#693)
- Fix a crash when a greenlet switch happens after Memray's profile function has been deactivated or replaced. (#700)


memray 1.14.0 (2024-09-09)
--------------------------

Features
~~~~~~~~

- Wheels are now published for Python 3.13, though we don't yet support free-threaded (no GIL) builds. (#658)


Bug Fixes
~~~~~~~~~

- Fix a lock ordering deadlock in libc between a Memray lock and a lock internal to dlopen. (#549)
- Ensure flame graphs stay in flame mode when the user has selected it.
  Previously clicking the "Hide Irrelevant Frames" or "Hide Import System Frames"
  checkboxes would switch the flame graph back to icicle mode. (#656)
- Fix a race condition that was able to cause strange exception messages if two different threads tried to initialize Memray tracking at once. (#667)


memray 1.13.4 (2024-07-18)
--------------------------

Bug Fixes
~~~~~~~~~

- A backwards-incompatible change released in Textual 0.73 caused the ``memray tree`` reporter to start with no nodes expanded. This release adds a workaround to restore the old behavior of expanding the first child of each node. (#648)


memray 1.13.3 (2024-07-02)
--------------------------

Bug Fixes
~~~~~~~~~

- Fix a bug that could result in truncated reports for applications that fork without calling :c:func:`PyOS_BeforeFork`, including by using `multiprocessing` with the "spawn" start method (the default on macOS). (#644)


memray 1.13.2 (2024-06-27)
--------------------------

Bug Fixes
~~~~~~~~~

- Fix a bug that could in rare circumstances result in a stack overflow while processing native mode stacks. (#639)


Miscellaneous
~~~~~~~~~~~~~

- Upgrade our vendored copy of ``libbacktrace``, used for reporting native stacks, to the latest version. (#639)


memray 1.13.1 (2024-06-23)
--------------------------

Bug Fixes
~~~~~~~~~

- Fix a deadlock that could occur on some Linux systems when resolving debug information using debuginfod. (#634)


memray 1.13.0 (2024-06-18)
--------------------------

Features
~~~~~~~~

- Add :doc:`a tutorial <tutorials/index>` to the Memray documentation. (#590)
- Include the thread name in the live TUI. (#562)
- Capture the name attribute of Python `threading.Thread` objects. (#562)
- Allow using Ctrl+Z to suspend ``memray tree`` and the live mode TUI. (#581)
- Add a button in the live-mode TUI to show allocations from all threads at once. (#589)
- Vendor ``libdebuginfod`` into our Linux wheels, so that debuginfod integration can be used without any dependency on system-installed libraries. (#592)


Bug Fixes
~~~~~~~~~

- Fix dynamic toggling between descriptions like "Pause" vs "Unpause" or "Show" vs "Hide" in the footer of the live-mode TUI and tree reporter. This was broken by changes introduced in Textual 0.61 (and again by Textual 0.63). (#597)
- Correctly localize the start and end time in the "Stats" modal when an HTML report was generated on a different machine than the one it is being displayed on. (#611)
- Fix a crash in old macOS versions (<11.0) due to the inavailability of some linker cache APIs. (#615)
- Fix reporting of "Own Memory" in the ``live`` and ``summary`` reporters. A bug in our summation caused us to undercount functions' direct allocations. (#617)


Miscellaneous
~~~~~~~~~~~~~

- Builds from source now work for Python 3.13. Wheels are not yet published for 3.13 because it is not yet ABI stable. (#622)
- Link our Linux wheels against the latest version of ``elfutils``. (#592)


memray 1.12.0 (2024-03-07)
--------------------------

Features
~~~~~~~~

- Allow ``--temporal`` and ``--max-memory-records`` to be used with our :ref:`Jupyter magic <Jupyter integration>`. (#538)
- Automatically use aggregated capture files for the :ref:`Jupyter magic <Jupyter integration>` whenever possible, reducing the amount of disk space needed for temporary files. (#538)
- Expose the main thread id in the FileReader's metadata attribute. (#560)


Bug Fixes
~~~~~~~~~

- Fix a bug that was causing ``dlopen`` to not load shared libraries that have an RPATH/RUNPATH set. (#525)
- Fix a bug where the tree reporter would fail to populate the code pane with relevant lines if the line where the allocation occurred was too near the start of the file. (#544)
- Fix a bug causing the first entry of ``sys.path`` to be erroneously overwritten by ``memray run`` when the Python interpreter was launched with the ``-I`` or ``-P`` flag, or when the ``PYTHONSAFEPATH`` environment variable was set. (#552)


memray 1.11.0 (2023-12-04)
--------------------------

Features
~~~~~~~~

- Migrate the  :doc:`live TUI <live>` to Textual. This provides a greatly improved user experience, including the ability to scroll to view rows that don't fit on the screen. (#274)
- Add a new documentation page to serve as :ref:`an overview of memory concepts <memory overview>`, to help users better interpret the memory profiles provided by Memray. (#496)
- Where possible, leverage ``pkg-config`` when building the extension from source, picking up appropriate compiler and linker flags automatically. (#498)
- Port the tree reporter to be an interactive Textual App. (#499)


Bug Fixes
~~~~~~~~~

- Fixed a bug that caused ``memray attach`` to fail with newer LLDB versions, including on macOS Sonoma. (#490)
- Limit the number of memory records displayed in reporters by default. This will help displaying flamegraphs for long capture sessions. (#491)
- When generating a ``--leaks`` flamegraph, don't show a warning that the ``pymalloc`` allocator is in use if ``--trace-python-allocators`` was used when generating the capture file. (#492)
- Ensure that we update our terminal progress bars to 100% when processing finishes. (#494)


memray 1.10.0 (2023-10-05)
--------------------------

Features
~~~~~~~~

- Add support for :ref:`inverted flame graphs`. In an inverted flame graph, the
  roots are the functions that allocated memory, and the children of any given
  node represent the percentage of that node's allocations that can be attributed
  to a particular caller. The inverted flame graph is very helpful in analyzing
  where memory is being spent in aggregate. You can generate one by passing the
  ``--inverted`` flag to ``memray flamegraph``. (#439)
- ``memray attach`` now supports ``--aggregate`` to produce :ref:`aggregated capture files <aggregated capture files>`. (#455)
- ``memray attach`` has been enhanced to allow tracking for only a set period of
  time. (#458)
- A new ``memray detach`` command allows you to manually deactivate tracking that
  was started by a previous call to ``memray attach``. (#458)
- Python 3.12 is now supported. (#474)


Bug Fixes
~~~~~~~~~

- Update ``memray attach`` on Linux to prefer GDB over LLDB for injecting itself into the process being attached to. We've had several reports of problems with the Linux LLDB, and hope this change will help give Linux users a better experience by default. You can still explicitly use LLDB on Linux even when GDB is detected by running ``memray attach --method=lldb``. (#449)
- Fix a memory leak in Memray itself when many different capture files are opened by a single Memray process and native stacks are being reported. This issue primarily affected ``pytest-memray``. (#473)
- Fix a crash in MacOS Sonoma when using system Framework libraries, like when using the ``pyobjc`` library. (#477)


memray 1.9.1 (2023-08-01)
-------------------------

Bug Fixes
~~~~~~~~~

- Fix an issue that stopped Memray's experimental support for ``greenlet`` from working with versions of the ``greenlet`` module older than 1.0. (#432)
- Fix a bug leading to a deadlock when Memray is used to profile an application that uses the jemalloc implementation of ``malloc``. (#433)
- Fix a bug causing the ``summary`` reporter to generate empty reports. (#435)


memray 1.9.0 (2023-07-28)
-------------------------

Features
~~~~~~~~

- Allow to report the current version of Memray via a ``--version/-V`` command line parameter (#420)
- Add pause/unpause keybindings to the live reporter that allows the user to pause the live reporter to analyse the current results without pausing the running program (#418)


Bug Fixes
~~~~~~~~~

- Support building with Cython 3 (#425)


memray 1.8.1 (2023-06-20)
-------------------------

Features
~~~~~~~~

- When the high water mark being shown by a temporal flame graph is before the first memory snapshot or after the last one, tell the user so by highlighting a region beyond the end of the memory usage plot. (#399)


Bug Fixes
~~~~~~~~~

- Prevent a totally empty memory plot from being shown on flame graphs when the tracked process completes before any periodic memory snapshots are captured. (#399)
- Fix a bug that prevented the temporal high water mark flame graph from showing the flame graph of a high water mark that occurred after the final periodic memory snapshot was captured. (#399)
- Fix a bug that prevented Memray from intercepting functions in shared objects that are part of the dyld shared cache in macOS Ventura. (#401)


memray 1.8.0 (2023-06-09)
-------------------------

Features
~~~~~~~~

- Allow ``memray stats`` to output a JSON report via ``--json`` flag. (#377)
- We now publish x86-64 musllinux_1_1 wheels, compatible with Alpine Linux. (#379)
- We now support :ref:`temporal flame graphs`, which provide an exciting new way of analyzing your process's memory usage over time. (#391)


Bug Fixes
~~~~~~~~~

- Fix a bug where a non-import call on the same line as an ``import`` statement would be hidden by the "Hide Import System Frames" checkbox of a flame graph. (#329)
- Fixed a bug that was hitting an assert when constructing hybrid stack frames in Python 3.11 when no eval symbols are available. (#334)
- Change the font color used by the ``%%memray_flamegraph`` Jupyter magic's progress updates for better contrast on the JupyterLab dark theme. (#344)
- Fix a bug that could result in a deadlock when tracking a process linked against an old version of musl libc. (#379)


memray 1.7.0 (2023-02-21)
-------------------------

Features
~~~~~~~~

- ``memray run`` now supports ``--aggregate`` to produce :ref:`aggregated capture files <aggregated capture files>`, which can be much smaller but aren't able to be used for generating every type of report. (#277)
- Add integration with debuginfod to automatically download debug information for binaries if it is available. (#308)
- Flame graphs produced by ``memray flamegraph`` are now around 85% smaller. (#314)


Bug Fixes
~~~~~~~~~

- ``memray run --live`` and ``memray run --live-remote`` silently dropped the ``--trace-python-allocators`` flag. This has been fixed, and the flag is now properly propagated from the CLI to the tracker. (#283)
- Fix a bug that was causing Memray to crash when the Tracker is being destroyed and some other thread is still registering allocations or deallocations (#289)
- Work around `a bug in GDB versions before 10.1 <https://sourceware.org/git/?p=binutils-gdb.git;a=commit;h=da1df1db9ae43050c8de62e4842428ddda7eb509>`_ that could cause ``memray attach`` to fail. (#310)
- Work around `a bug in LLDB on Linux <https://github.com/llvm/llvm-project/issues/60408>`_ that could cause ``memray attach`` to hang. (#311)


memray 1.6.0 (2023-01-17)
-------------------------

Features
~~~~~~~~

- Speed up native allocation tracking by up to 45% (#294)


Bug Fixes
~~~~~~~~~

- ``memray run --live`` and ``memray run --live-remote`` silently dropped the ``--trace-python-allocators`` flag. This has been fixed, and the flag is now properly propagated from the CLI to the tracker. (#283)
- Fix a bug that was causing Memray to crash when the Tracker is being destroyed and some other thread is still registering allocations or deallocations (#289)


Memray 1.5.0 (2022-12-09)
-------------------------

Features
~~~~~~~~

- Memray is now fully supported on macOS, and the warnings that macOS support is experimental have been dropped. (#194)
- Add a checkbox to flamegraphs that allows hiding frames from the import system (#261)
- ``memray attach`` can be used to :doc:`attach to a running process <attach>` (#266)
- Consider frames from the import system as "irrelevant" in the generated flamegraphs. (#268)


memray 1.4.1 (2022-11-11)
-------------------------

Bug Fixes
~~~~~~~~~

- Fix a crash that can happen when two different threads try to register frames at the same time without the GIL held. (#251)


memray 1.4.0 (2022-10-31)
-------------------------

Features
~~~~~~~~

- Add a new ``transform`` subcomand that allows transforming Memray capture files into output files compatible with other tools. We're starting by supporting conversions to the *gprof2dot* format, which allows producing graph-like reports when combined with *graphviz*. (#200)
- Added a new ``--temporary-allocations`` option to the ``flamegraph``, ``table``, ``tree``, and ``summary`` reporters for showing the :doc:`temporary allocations </temporary_allocations>` instead of the high water mark ones. (#201)
- When the ``greenlet`` module is in use, also assign a distinct thread ID to each greenlet. Greenlets aren't threads, but they are distinct threads of execution within a single process, with distinct stacks, so assigning different thread IDs to each makes it easier to interpret reports where ``greenlet`` was used. (#209)
- Use a monotonic counter to generate thread IDs, rather than using the pthread ID. Those pthread IDs can be reused, making it difficult to tell what thread performed an allocation. (#209)
- Print a warning when we detect that the Python interpreter was built without debug information or without symbols, letting the user know in advance that these conditions may result in incorrect stack traces or missing filenames and line numbers. (#211)
- A new ``%%memray_flamegraph`` Jupyter cell magic is provided by ``%load_ext memray``, and can be used to memory profile code directly in a Jupyter notebook. (#237)
- Add ``csv`` as a possible target format for ``memray transform``, producing a report of all of the allocations that made up the process's high water mark of allocated memory. This CSV file can then be loaded and analyzed using libraries like ``pandas``. (#241)


Deprecations and Removals
~~~~~~~~~~~~~~~~~~~~~~~~~

- Up until now, if the program being profiled included a Cython module built with profiling support enabled, those Cython functions would show up in our Python call stacks. This was rarely useful in practice, as most Cython libraries aren't distributed with profiling support enabled, and supporting this had a surprisingly high maintenance cost. We've removed this integration, so you'll need to use ``--native`` mode to see inside of Cython modules. We are not considering this a backwards-incompatible change, since it does not affect any of our public interfaces (though it could affect the contents of reports generated by Memray). (#206)


Bug Fixes
~~~~~~~~~

- Fix a bug that caused incorrect ``--native`` mode stacks on Python 3.11 for allocations performed directly by the interpreter's eval loop. (#209)
- Fix a crash when an extension module terminates the program using non-Python APIs under tracking. (#228)


memray 1.3.1 (2022-08-30)
-------------------------

Bug Fixes
~~~~~~~~~

- Prevent a crash that could occur when forked processes that have been under tracking without ``follow_fork=True`` remove the profiling function with pending frames needed to be flushed to the results file. (#196)


memray 1.3.0 (2022-08-18)
-------------------------

Features
~~~~~~~~

- We now capture Python stacks for allocations made by threads that existed before the Memray tracker was started. (#130)
- Add support for Python 3.11 (#138)
- Add support for MacOS. (#174)
- Add experimental support for Greenlet. (#185)


Bug Fixes
~~~~~~~~~

- Prevent a crash that could occur if the Memray API was used to stop and later restart tracking while another thread was running Python code. (#152)
- Prevent a use-after-free bug that could result in a crash if ``sys.setprofile()`` was called while Memray was tracking. Now if ``sys.setprofile()`` is called, all future allocations on that thread will report unknown Python stacks, instead of potentially incorrect stacks. (#176)


Memray 1.2.0 (2022-07-11)
-------------------------

Features
~~~~~~~~

- Add a progress bar indicator to the record processing phases in the different reporters so users can have an approximate idea of how much time processing the result files will take. (#111)
- The ``memray stats`` reporter is now up to 50% faster, and its output is easier to interpret because it now processes all allocations by default. (#136)
- Add a line showing the heap size over time to the memory plot in the html-based reporters (which already showed the resident size over time). (#142)


Deprecations and Removals
~~~~~~~~~~~~~~~~~~~~~~~~~

- Remove the ``--include-all-allocations`` / ``-a`` argument to the ``memray stats`` reporter. Previously this was too slow to be used by default, but now that it has been sped up, it doesn't make sense to use anything else. The old default behavior of only processing allocations that made up the high water mark of the application's memory usage was confusing and misleading. (#136)


Bug Fixes
~~~~~~~~~

- Fix a crash with SIGBUS when the file system fills up while ``memray run`` is writing a capture file. (#117)
- Recognize when a capture file has been truncated (most likely because the tracked process was killed unexpectedly) and ignore any incomplete record at the end of the file. (#129)
- Fix the histogram used by the ``memray stats`` reporter to choose sane bin sizes when all captured allocations are the same size. (#133)
- Fix the aggregation by location at the bottom of the ``memray stats`` report when the ``--include-all-allocations`` option is used. (#134)
- Fix a bug causing deallocations with ``free`` and ``munmap`` to be included in the reported "Total allocations" count of ``memray stats --include-all-allocations``. (#136)
- Fix the two "largest allocating locations" sections in the ``memray stats`` report to actually aggregate by location. Previously they were aggregating by distinct stacks, so if two different paths hit the same line of code, it would be counted separately instead of together. (#136)
- Fix a bug causing memory freed by ``munmap`` to be incorrectly added into the reported "Total memory allocated" of ``memray stats --include-all-allocations``. (#136)
- Exclude ``PYMALLOC_FREE`` from the allocator type distribution (other deallocators were already being ignored, but this recently added one was missed). (#136)
- Fix the ``memray stats`` histogram to be based on the actual sizes of all allocations. Previously it only saw the sizes after a rollup by stack had already been performed, so it was binning allocation sizes that had already been summed. (#136)
- Fixed a bug where aggregating native call stacks could give misleading results on aarch64 under some circumstances. (#141)
- Fix a bug that made ``memray run --live -c`` fail if the command to run contained double quotes. (#147)
- Ensure our TUI isn't displaying stale data by periodically flushing the latest available data from the tracker (rather than only flushing when a buffer fills up). (#147)
- Fix the handling of the thread switch commands in the live mode TUI before the first allocation has been seen. (#147)


memray 1.1.0 (2022-05-16)
-------------------------

Features
~~~~~~~~

- Finalize and document the Memray :doc:`tracking API <api>`. (#42)
- Ensure that wheels built by ``make dist`` are reproducible (so that running the build twice produces identical artifacts). (#47)
- Reduce the size of the ``memray run`` capture file by around 20% by using a more efficient encoding for which allocator was used to perform a given allocation and whether we :ref:`captured a native stack <native tracking>` for that allocation. (#52)
- Support ``memray run -c "..."`` to profile an in-line script provided on the command line. (#61)
- The capture files produced by ``memray run`` are now around 90% smaller thanks to a more efficient encoding scheme for the binary files. (#67)
- Add support for Alpine Linux and musl libc. (#75)
- Capture allocations made through the C99 ``aligned_alloc`` function. (#79)
- By default the capture file will now be compressed using LZ4 after tracking completes. This temporarily requires extra disk space while the compression runs, but results in roughly 75% less disk space required in the end. Compression can be disabled with ``--no-compress``. (#82)
- Speed up tracking by around 5% by building with link-time optimization (LTO). (#91)
- Add a new ``--trace-python-allocators`` option to ``memray run`` that allows tracking all allocations made using the Python allocators. This will result in bigger output files and slower profiling but it allows getting insights about all of the interpreter's memory allocations. (#92)


Bug Fixes
~~~~~~~~~

- Previously we attempted to read all allocation records into memory when processing a capture file in our reporters. This could fail on large files, so now we process the file in a streaming fashion instead. (#62)
- Make ``memray run`` perform the same modifications to `sys.path` as the interpreter itself would when running a script. (#86)
- Fixed a bug in the :doc:`stats reporter <stats>` that could result in the largest allocations being omitted from the histogram. (#95)
- Fixed a bug that caused Memray reporters to display incorrect stacks when :ref:`native tracking` was enabled and native allocations from different locations occurred underneath the same Python stack. (#96)


Miscellaneous
~~~~~~~~~~~~~

- Support the latest versions of Rich (previously we pinned to an old version due to some formatting changes in more recent versions). (#98)


memray 1.0.3 (2022-04-21)
-------------------------

Features
~~~~~~~~

- Add ``memray`` as a command line entry point. (#20)

memray 1.0.2 (2022-04-12)
-------------------------

Features
~~~~~~~~

- Add publishing of ManyLinux2010 wheels for 64 and 32 bit systems. (#2)

Bug Fixes
~~~~~~~~~

- Fix 32 bit builds. (#2)


memray 1.0.0 (2022-04-09)
-------------------------

-  Initial release.
