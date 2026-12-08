"""Change an iPod firmware partition from image FROM to image TO by writing only the sectors in
which they differ (512 bytes; 2048 on the iPod Video 5.5G, whose disk can only be written in whole
2048-byte sectors). Used by write_fd.py (apply(), on the handle Clickwheel opened with authopen).

Safety:
- every differing sector must lie below LIMIT (the end of the osos image, or of the aupd image for
  the iPod photo's boot logo), so the rest of the partition (the hibernation image etc.) is never written;
- before writing, the device's region [0, LIMIT) must equal FROM, except that differing sectors may
  already hold TO (e.g. after an interrupted run). Anything else aborts without writing;
- afterwards the whole region [0, LIMIT) is read back and must equal TO.

A layout change (the iPod Video's extension switched on or off, see extension.py) moves the images
after osos: write_fd.py then checks the two images itself and passes a limit past the moved data,
no sector cap, and the image directory's sector to write last.
"""
import errno, fcntl, os, sys

SEC = 512
CHUNK = 1 << 20

# ioctl DKIOCSYNCHRONIZECACHE = _IO('d', 22): a disk's own write cache to the medium (sys/disk.h)
DKIOCSYNCHRONIZECACHE = 0x20006416
UNSUPPORTED = {errno.ENOTTY, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EINVAL, errno.ENODEV}


def flush(fd):
    """Everything written so far onto the medium itself, not only out of macOS's buffers: fsync, then
    F_FULLFSYNC (the drive empties its own write cache), else the disk ioctl that asks the same, so the
    read-back after it reads the disk rather than the drive's cache. Returns the way that worked; an I/O
    error (OSError) means the data may not be on the iPod and is raised."""
    os.fsync(fd)
    ways = [('DKIOCSYNCHRONIZECACHE', lambda: fcntl.ioctl(fd, DKIOCSYNCHRONIZECACHE))]
    if hasattr(fcntl, 'F_FULLFSYNC'):       # (macOS only; the tests also run on Linux)
        ways.insert(0, ('F_FULLFSYNC', lambda: fcntl.fcntl(fd, fcntl.F_FULLFSYNC)))
    for name, call in ways:
        try:
            call()
            return name
        except OSError as e:
            if e.errno not in UNSUPPORTED:
                raise
    return 'fsync'


def read_region(fd, limit, after_write=False):
    """The device's bytes [0, limit). A failed or short read before writing aborts (nothing written);
    after writing it is a READBACK FAILED, which the app treats as a partial write (keeps the target)."""
    out = bytearray()
    pos = 0
    while pos < limit:
        n = min(CHUNK, limit - pos)
        try:
            b = os.pread(fd, n, pos)
        except OSError as e:
            b, why = b'', e.strerror or str(e)
        else:
            why = 'short read'
        if len(b) != n:
            if after_write:
                sys.exit(f'READBACK FAILED at 0x{pos:x} ({why}) - do not unplug; press Apply again')
            sys.exit(f'ABORT: {why} at 0x{pos:x}; nothing written')
        out += b
        pos += n
    return bytes(out)

def apply(fd, a, b, limit, src_name, dst_name, sec=512, cap=160, last=()):
    """Change the device behind the open descriptor fd from image bytes a to image bytes b
    (see the module docstring for the checks). Exits with an ABORT/MISMATCH message on failure.
    cap: the most sectors that may differ (None: no cap, for a checked layout change); last: sectors
    written after all others (the image directory, so it never points at data not yet written)."""
    SEC = sec
    if SEC not in (512, 2048) or len(a) != len(b) or limit % SEC or limit > len(a):
        sys.exit('ABORT: images differ in size or bad limit')
    diff = [s for s in range(0, len(a), SEC) if a[s:s + SEC] != b[s:s + SEC]]
    if not diff:
        sys.exit('ABORT: the two images are identical; nothing to write')
    if any(s >= limit for s in diff):
        sys.exit(f'ABORT: images differ beyond 0x{limit:x}; refusing')
    if cap is not None and len(diff) > cap:   # menu patches: a few; boot logo: 20-31; a custom picture: 40
        sys.exit(f'ABORT: {len(diff)} sectors differ; expected at most {cap}')

    cur = read_region(fd, limit)
    dset = set(diff)
    for s in range(0, limit, SEC):
        c = cur[s:s + SEC]
        if s in dset:
            if c != a[s:s + SEC] and c != b[s:s + SEC]:
                sys.exit(f'ABORT: device sector 0x{s:x} matches neither image; nothing written')
        elif c != a[s:s + SEC]:
            sys.exit(f'ABORT: device differs from {src_name} at 0x{s:x}; nothing written')
    todo = [s for s in diff if cur[s:s + SEC] != b[s:s + SEC]]
    late = [s for s in todo if s in set(last)]
    todo = [s for s in todo if s not in set(last)] + late
    print(f'{len(diff)} sector(s) differ between the images; {len(todo)} to write:', flush=True)
    if len(diff) <= 200:
        for s in diff:
            print(f'  0x{s:07x}' + ('' if s in todo else '  (already done)'), flush=True)
    else:
        print(f'  from 0x{diff[0]:07x} to 0x{diff[-1] + SEC - 1:07x}', flush=True)
    # Adjacent sectors go in one write of up to CHUNK bytes; the 'last' sectors after an fsync.
    runs = []
    for group in (todo[:len(todo) - len(late)], late):
        for s in group:
            if runs and runs[-1][1] == s and runs[-1][1] - runs[-1][0] < CHUNK and group is not late:
                runs[-1][1] = s + SEC
            else:
                runs.append([s, s + SEC])
    first_late = late[0] if late else None
    done, step = 0, max(SEC, len(todo) * SEC // 100)
    lo = runs[0][0] if runs else 0
    try:
        for lo, hi in runs:
            if lo == first_late:
                flush(fd)               # everything else is on the disk before the directory changes
            if os.pwrite(fd, b[lo:hi], lo) != hi - lo:
                sys.exit(f'WRITE FAILED at 0x{lo:x} (short write) - do not unplug; press Apply again')
            if len(todo) > 200 and (done + hi - lo) // step != done // step:
                print(f'writing: {(done + hi - lo) // SEC}/{len(todo)}', flush=True)
            done += hi - lo
        how = flush(fd)
    except OSError as e:                # (an I/O error: part of the new image may be on the iPod)
        sys.exit(f'WRITE FAILED at 0x{lo:x} ({e.strerror or e}) - do not unplug; press Apply again')
    print(f'flushed to the iPod ({how})', flush=True)
    back = read_region(fd, limit, after_write=True)
    if back != b[:limit]:
        bad = [s for s in range(0, limit, SEC) if back[s:s + SEC] != b[s:s + SEC]]
        sys.exit(f'READBACK MISMATCH at {len(bad)} sector(s), first 0x{bad[0]:x} - do not unplug; press Apply again')
    print(f'readback of 0x0-0x{limit:x} matches {dst_name}', flush=True)
