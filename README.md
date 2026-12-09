# tpPWM
Script to blink and turn on/off the lid LED on Lenovo Thinkpads.

## Requirements
- Thinkpad with the lid LED
- Linux (tested on Arch)
- Python 3

## Setup
By default this only work with root permissions, you can optionally add a udev rule to allow execution without sudo.

### Creating udev rule
1. create the rule`sudo tee /etc/udev/rules.d/99-thinkpad-led.rules >/dev/null <<'EOF' ACTION=="add|change", SUBSYSTEM=="leds", KERNEL=="tpacpi::lid_logo_dot", RUN+="/usr/bin/chmod 0666 /sys%p/brightness" EOF`
2. apply with `sudo udevadm control --reload-rules` then `sudo udevadm trigger --subsystem-match=leds --action=add`
3. verify if `ls -l /sys/class/leds/tpacpi::lid_logo_dot/brightness` shows `-rw-rw-rw-`
4. make the script executable `chmod +x tpPWM.py`

Note: this rule will apply to every local user.

## Usage
| Action | Short | Description |
| --- | --- | --- |
| `--led on\|off` | `-l` | Fade the LED fully on or off (does nothing if state wouldn't change). |
| `--blink-once` | `-o` | One fade cycle. |
| `--blink-times N` | `-n` | N fade cycles. |
| `--blinking on\|off` | `-b` | Start or stop continuous blinking in the background. |
 
| Modifier | Short | Description |
| --- | --- | --- |
| `--speed X` | `-s` | Duration multiplier for fades and pauses.lower is faster, higher is slower (defaults to 1 if no number is specified). Works with every action. |
| `--no-invert` | `-N` | Always blink on, off, on instead of inverting the current state. Does not work with `--led`. |
| `--preserve-state` | `-p` | Restore the original LED state afterwards. Only needed with `--no-invert`; inverted blinking always restores it. Does not work with `--led`. |

### Examples:
 
```bash
./tpPWM.py -l on                # fade the LED on
./tpPWM.py -l off -s 3          # fade the LED off, 3x slower
./tpPWM.py -n 5 -s 0.5          # five fade cycles, twice as fast
./tpPWM.py -b on -s 2 -N        # slow blinking in the background
```
