#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Lia Müller
import argparse
import errno
import os
import signal
import subprocess
import sys
import time

LED = os.environ.get(
    "THINKPAD_LED_PATH",
    "/sys/class/leds/tpacpi::lid_logo_dot/brightness",
)

PID_FILE = os.path.join(
    os.environ.get("XDG_RUNTIME_DIR", "/tmp"),
    f"thinkpad-lid-led-{os.getuid()}.pid",
)

ON = 255
OFF = 0

PWM_FREQUENCY = 200
PWM_PERIOD = 1.0 / PWM_FREQUENCY

FADE_DURATION = 0.5
HOLD_DURATION = 0.5

SPIN_THRESHOLD = 0.0004

running = True
_led_fd = None

def _fd():
    global _led_fd

    if _led_fd is None:
        _led_fd = os.open(LED, os.O_WRONLY)

    return _led_fd


_use_pwrite = True

def set_led(value):
    global _use_pwrite

    data = b"%d" % value

    if _use_pwrite:
        try:
            os.pwrite(_fd(), data, 0)
            return
        except OSError as e:
            if e.errno not in (errno.ESPIPE, errno.EINVAL):
                raise

            _use_pwrite = False

    os.write(_fd(), data)

def get_led():
    with open(LED, "r") as f:
        return int(f.read().strip())

def level(percent):
    return ON if percent >= 100 else OFF

def cleanup(*_):
    global running
    running = False

def wait_until(deadline):
    while True:
        remaining = deadline - time.perf_counter()

        if remaining <= 0:
            return

        if remaining > SPIN_THRESHOLD:
            time.sleep(remaining - SPIN_THRESHOLD)

def interruptible_sleep(duration):
    end = time.perf_counter() + duration

    while running:
        remaining = end - time.perf_counter()

        if remaining <= 0:
            break

        time.sleep(min(remaining, 0.05))

def pwm_cycle(duty):
    start = time.perf_counter()

    if duty <= 0:
        set_led(OFF)

    elif duty >= 100:
        set_led(ON)

    else:
        set_led(ON)
        wait_until(start + PWM_PERIOD * duty / 100)
        set_led(OFF)

    wait_until(start + PWM_PERIOD)

def fade(start, end, speed=1.0):
    duration = FADE_DURATION * speed
    fade_start = time.perf_counter()

    while running:
        progress = (time.perf_counter() - fade_start) / duration

        if progress >= 1.0:
            break

        pwm_cycle(start + (end - start) * progress)

def blink(rest_on, speed=1.0, trailing_hold=True):
    rest, peak = (100, 0) if rest_on else (0, 100)

    fade(rest, peak, speed)

    if running:
        set_led(level(peak))
        interruptible_sleep(HOLD_DURATION * speed)

    fade(peak, rest, speed)

    if running:
        set_led(level(rest))

        if trailing_hold:
            interruptible_sleep(HOLD_DURATION * speed)

def animate(times, speed, invert, preserve):
    original_on = get_led() > 0
    rest_on = original_on if invert else False
    final_on = original_on if (invert or preserve) else False

    try:
        count = 0

        while running and (times is None or count < times):
            last = times is not None and count == times - 1
            blink(rest_on, speed, trailing_hold=not last)
            count += 1

        if running and final_on != rest_on:
            fade(100 if rest_on else 0, 100 if final_on else 0, speed)

    finally:
        set_led(ON if final_on else OFF)

def fade_to(on, speed):
    current_on = get_led() > 0

    try:
        if current_on != on:
            fade(100 if current_on else 0, 100 if on else 0, speed)
    finally:
        set_led(ON if on else OFF)


def read_pid_file():
    try:
        with open(PID_FILE) as f:
            parts = f.read().split()

        pid = int(parts[0])
        original = int(parts[1]) if len(parts) > 1 else None

        return pid, original

    except (FileNotFoundError, ValueError, IndexError):
        return None, None

def remove_pid_file():
    try:
        os.unlink(PID_FILE)
    except FileNotFoundError:
        pass

def is_our_daemon(pid):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            parts = f.read().split(b"\0")
    except OSError:
        return False

    return b"--_daemon" in parts

def daemon(speed, invert, preserve):
    signal.signal(signal.SIGTERM, cleanup)
    signal.signal(signal.SIGINT, cleanup)

    try:
        animate(None, speed, invert, preserve)
    finally:
        pid, _ = read_pid_file()

        if pid == os.getpid():
            remove_pid_file()

def start_blinking(speed, invert, preserve):
    pid, original = read_pid_file()

    if pid is not None:
        if is_our_daemon(pid):
            print("Blinking is already running.")
            return

        remove_pid_file()

        if original is not None:
            set_led(ON if original > 0 else OFF)

    original = get_led()

    command = [
        sys.executable, os.path.abspath(__file__),
        "--_daemon", "--speed", str(speed),
    ]

    if not invert:
        command.append("--no-invert")

    if preserve:
        command.append("--preserve-state")

    process = subprocess.Popen(
        command,
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    with open(PID_FILE, "w") as f:
        f.write(f"{process.pid} {original}\n")

    print(f"Blinking started (PID {process.pid}).")

def stop_blinking():
    pid, original = read_pid_file()

    if pid is None:
        print("Blinking is not running.")
        return

    if not is_our_daemon(pid):
        remove_pid_file()

        if original is not None:
            set_led(ON if original > 0 else OFF)

        print("Blinking is not running (removed stale PID file).")
        return

    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass

    deadline = time.monotonic() + 5

    while time.monotonic() < deadline and is_our_daemon(pid):
        time.sleep(0.02)

    if is_our_daemon(pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

        time.sleep(0.05)

        if original is not None:
            set_led(ON if original > 0 else OFF)

        print("Blinking did not stop in time and was killed.")

    else:
        print("Blinking stopped.")

    remove_pid_file()

def build_parser():
    parser = argparse.ArgumentParser(
        description="Control the ThinkPad lid LED with smooth fades.\n"
                    "Exactly one action is required.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  %(prog)s -l on                 fade the LED on\n"
            "  %(prog)s -l off -s 3           fade the LED off, 3x slower\n"
            "  %(prog)s -o                    one fade cycle\n"
            "  %(prog)s -n 5 -s 0.5           five fade cycles, twice as fast\n"
            "  %(prog)s -b on                 blink in the background\n"
            "  %(prog)s -b off                stop background blinking\n"
            "  %(prog)s -o -N -p              classic blink, restore state\n"
        ),
    )

    group = parser.add_mutually_exclusive_group(required=True)

    group.add_argument(
        "-o", "--blink-once",
        action="store_true",
        help="perform one fade cycle",
    )

    group.add_argument(
        "-n", "--blink-times",
        type=int,
        metavar="N",
        help="perform N fade cycles",
    )

    group.add_argument(
        "-b", "--blinking",
        choices=["on", "off"],
        metavar="{on,off}",
        help="start or stop continuous background blinking",
    )

    group.add_argument(
        "-l", "--led",
        choices=["on", "off"],
        metavar="{on,off}",
        help="fade the lid LED fully on or off",
    )

    group.add_argument(
        "--_daemon",
        action="store_true",
        help=argparse.SUPPRESS,
    )

    parser.add_argument(
        "-s", "--speed",
        type=float,
        default=1.0,
        metavar="X",
        help="duration multiplier for fades and pauses: lower is faster, higher is slower (defaults to 1 if no number is specified)",
    )

    parser.add_argument(
        "-N", "--no-invert",
        action="store_true",
        help="always blink on, off, on instead of inverting "
             "the LED's current state",
    )

    parser.add_argument(
        "-p", "--preserve-state",
        action="store_true",
        help="restore the original LED state afterwards (only needed with "
             "--no-invert; inverted blinking always restores it)",
    )

    return parser

def run(args, parser):
    invert = not args.no_invert

    if args._daemon:
        daemon(args.speed, invert, args.preserve_state)

    elif args.led is not None:
        signal.signal(signal.SIGINT, cleanup)
        signal.signal(signal.SIGTERM, cleanup)

        fade_to(args.led == "on", args.speed)

    elif args.blinking == "on":
        start_blinking(args.speed, invert, args.preserve_state)

    elif args.blinking == "off":
        stop_blinking()

    else:
        times = args.blink_times if args.blink_times is not None else 1

        signal.signal(signal.SIGINT, cleanup)
        signal.signal(signal.SIGTERM, cleanup)

        animate(times, args.speed, invert, args.preserve_state)

def main():
    parser = build_parser()
    args = parser.parse_args()

    if args.speed <= 0:
        parser.error("--speed must be greater than 0.")

    if args.blink_times is not None and args.blink_times < 1:
        parser.error("TIMES must be at least 1.")

    if args.preserve_state and args.led is not None:
        parser.error("--preserve-state cannot be used with --led.")

    if args.no_invert and args.led is not None:
        parser.error("--no-invert cannot be used with --led.")

    try:
        run(args, parser)

    except PermissionError as e:
        if e.filename != LED:
            raise

        sys.exit(
            f"Permission denied writing {LED}. "
            "Run as root or add a udev rule that makes it writable."
        )

    except FileNotFoundError as e:
        if e.filename != LED:
            raise

        sys.exit(
            f"{LED} not found. Is the thinkpad_acpi module loaded, "
            "and does this model have a lid logo LED?"
        )

if __name__ == "__main__":
    main()
