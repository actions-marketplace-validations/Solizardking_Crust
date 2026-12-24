"""usage.py PID FILE: watches the processes below PID until FILE exists, then prints
the processor time of the children that PID has waited for, and the peak of their memory.

Memory is read every second. It is the anonymous memory of all the processes, and the mapped files of the
one that has most, since the processes of a build map the same files.
"""
import os, pathlib, re, sys, time

PROC = pathlib.Path("/proc")


def stat(pid):
    return (PROC / pid / "stat").read_text().rpartition(")")[2].split()


def waited(pid):
    return sum(map(int, stat(pid)[13:15])) / os.sysconf("SC_CLK_TCK")


def memory(root):
    parent = {}
    for path in PROC.glob("[0-9]*"):
        try:
            parent[path.name] = stat(path.name)[1]
        except OSError:
            pass
    below, anonymous, files = {root}, 0, 0
    while more := {p for p, q in parent.items() if q in below} - below:
        below |= more
    for pid in below:
        try:
            command = (PROC / pid / "cmdline").read_bytes()
            found = dict(re.findall(r"^Rss(\w+):\s+(\d+)", (PROC / pid / "status").read_text(), re.M))
        except OSError:
            continue
        if found and b"usage.py" not in command:
            anonymous += int(found["Anon"]) + int(found["Shmem"])
            files = max(files, int(found["File"]))
    return (anonymous + files) * 1024 / 1e9


pid, done = sys.argv[1:]
used, peak, read = waited(pid), 0, 0
while not os.path.exists(done) and (PROC / pid).exists():
    if time.time() - read >= 1:
        peak, read = max(peak, memory(pid)), time.time()
    time.sleep(0.05)
print(f"{waited(pid) - used:.0f} processor-s, {peak:.1f} GB")
