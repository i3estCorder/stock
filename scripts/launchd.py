"""Manage LaunchAgents in the current user domain."""
import os
import subprocess
import time


def launchctl(*args):
    return subprocess.run(['launchctl', *args], text=True, capture_output=True)


def domain():
    return f'gui/{os.getuid()}'


def registered(label):
    return launchctl('print', f'{domain()}/{label}').returncode == 0


def unload(label):
    """Stop the current registration and wait until launchd has really let go of it."""
    if not registered(label):
        return
    launchctl('bootout', f'{domain()}/{label}')
    for _ in range(50):
        if not registered(label):
            return
        time.sleep(.1)


def bootstrap(path):
    return launchctl('bootstrap', domain(), str(path))
