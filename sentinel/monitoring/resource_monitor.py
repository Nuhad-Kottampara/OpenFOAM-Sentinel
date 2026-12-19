
import os
import time
from pathlib import Path


CLK_TCK = os.sysconf(os.sysconf_names["SC_CLK_TCK"])
PAGE_SIZE = os.sysconf("SC_PAGE_SIZE")


def read_process_statistics(pid):
    """
    Read CPU, memory, uptime, and thread statistics
    from Linux /proc for a specific process.
    """

    process_directory = Path("/proc") / str(pid)

    stat_content = (
        process_directory / "stat"
    ).read_text()

    closing_parenthesis = stat_content.rfind(")")

    if closing_parenthesis == -1:
        raise ValueError("Invalid process stat format.")

    fields = stat_content[closing_parenthesis + 2:].split()

    # Fields are indexed relative to the original stat field 3.
    user_ticks = int(fields[11])
    system_ticks = int(fields[12])
    start_ticks = int(fields[19])
    thread_count = int(fields[17])

    total_cpu_ticks = user_ticks + system_ticks

    statm_fields = (
        process_directory / "statm"
    ).read_text().split()

    virtual_memory_bytes = int(statm_fields[0]) * PAGE_SIZE
    resident_memory_bytes = int(statm_fields[1]) * PAGE_SIZE

    uptime_seconds = float(
        Path("/proc/uptime").read_text().split()[0]
    )

    process_start_seconds = start_ticks / CLK_TCK

    process_uptime_seconds = (
        uptime_seconds - process_start_seconds
    )

    return {
        "pid": pid,
        "process_start_ticks": start_ticks,
        "cpu_ticks": total_cpu_ticks,
        "memory_rss_mb": resident_memory_bytes / (1024 ** 2),
        "memory_vms_mb": virtual_memory_bytes / (1024 ** 2),
        "process_uptime_seconds": process_uptime_seconds,
        "thread_count": thread_count,
        "timestamp": time.time(),
    }


class ResourceMonitor:
    """
    Monitor CPU and memory usage for Linux processes.

    CPU utilisation is calculated between consecutive
    measurements of the same process.
    """

    def __init__(self):
        self.previous_samples = {}

    def sample(self, pid):

        current = read_process_statistics(pid)

        previous = self.previous_samples.get(pid)

        cpu_percent = None

        if (
            previous is not None
            and previous["process_start_ticks"]
            == current["process_start_ticks"]
        ):

            elapsed_time = (
                current["timestamp"] - previous["timestamp"]
            )

            cpu_tick_difference = (
                current["cpu_ticks"] - previous["cpu_ticks"]
            )

            if elapsed_time > 0 and cpu_tick_difference >= 0:

                cpu_percent = (
                    cpu_tick_difference
                    / CLK_TCK
                    / elapsed_time
                    * 100
                )

        self.previous_samples[pid] = current

        return {
            "pid": pid,
            "process_start_ticks": current["process_start_ticks"],
            "cpu_percent": cpu_percent,
            "memory_rss_mb": current["memory_rss_mb"],
            "memory_vms_mb": current["memory_vms_mb"],
            "process_uptime_seconds": current[
                "process_uptime_seconds"
            ],
            "thread_count": current["thread_count"],
        }

    def remove_process(self, pid):
        """
        Remove stored CPU sampling history for a process.
        """

        self.previous_samples.pop(pid, None)
