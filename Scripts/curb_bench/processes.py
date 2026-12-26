"""Many jobs on many cores, a process a core, their results in order: for the planners that run in Python."""

import os
import signal
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from multiprocessing import get_context

MOST = 61 if os.name == "nt" else 4096            # Windows waits on no more than this many at once


def _begin(begin, given):
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # stopping by hand is for the one that started them
    begin(*given)


def each(job, jobs, cores, begin, given=()):
    """job(j) for every j of jobs, in order, as they are done. begin(*given) comes first in each process."""
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):    # a process a core is all of them
        os.environ.setdefault(name, "1")
    pool = ProcessPoolExecutor(max(1, min(cores, len(jobs), MOST)), mp_context=get_context("spawn"), initializer=_begin, initargs=(begin, given))
    done = 0
    try:
        for result in pool.map(job, jobs):
            done += 1
            yield result
    except BrokenProcessPool:
        raise SystemExit("one of the processes ended, with %d of %d crossings told: it said why above, or else it ran out of memory (try fewer "
                         "--jobs) or crashed in one of the next %d" % (done, len(jobs), min(cores, len(jobs) - done))) from None
    finally:
        pool.shutdown(cancel_futures=True)
