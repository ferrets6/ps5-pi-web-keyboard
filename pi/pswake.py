#!/usr/bin/env python3
"""Wake a PS4/PS5 over Bluetooth by impersonating a paired controller.
  pswake.py read                         -> controller + paired console MAC (controller via USB)
  pswake.py wake CTRL_MAC CONSOLE_MAC    -> spoof CTRL_MAC on CSR8510 dongle, page the console
"""
import fcntl, glob, os, subprocess, sys, time

HCI = os.environ.get("HCI", "hci0")  # must be the CSR8510 (BCCMD vendor cmds)

def hidiocgfeature(n): return (3 << 30) | (n << 16) | (ord("H") << 8) | 0x07

def read():
    for dev in glob.glob("/sys/class/hidraw/hidraw*"):
        uevent = open(f"{dev}/device/uevent").read()
        if "054C" not in uevent.upper(): continue
        path = "/dev/" + os.path.basename(dev)
        for rid in (0x12, 0x09):  # DS4, DualSense pairing info
            buf = bytearray(64); buf[0] = rid
            try:
                fd = os.open(path, os.O_RDWR)
                fcntl.ioctl(fd, hidiocgfeature(len(buf)), buf, True)
            except OSError: continue
            finally: os.close(fd)
            mac = lambda b: ":".join(f"{x:02X}" for x in reversed(b))
            print(f"{path} report 0x{rid:02x}: controller {mac(buf[1:7])}  console {mac(buf[10:16])}")
            return
    sys.exit("no Sony controller on USB")

def csr_bdaddr_cmd(addr):
    b = bytes.fromhex(addr.replace(":", ""))[::-1]  # little endian b[0..5]
    ps = [b[2], 0, b[0], b[1], b[3], 0, b[4], b[5]]
    return [0xc2, 2, 0, 0x0c, 0, 0x11, 0x47, 3, 0x70, 0, 0, 1, 0, 4, 0, 8, 0] + ps

def hcitool(*a): return subprocess.run(["hcitool", "-i", HCI, *a], capture_output=True, text=True)

def set_bdaddr(addr):
    hcitool("cmd", "0x3f", "0x0000", *[f"{x:02x}" for x in csr_bdaddr_cmd(addr)])
    warm_reset = [0xc2, 2, 0, 9, 0, 0, 0, 2, 0x40] + [0] * 10
    hcitool("cmd", "0x3f", "0x0000", *[f"{x:02x}" for x in warm_reset])  # dongle re-enumerates
    for _ in range(20):
        time.sleep(0.5)
        if addr.upper() in subprocess.run(["hciconfig", HCI], capture_output=True, text=True).stdout: return
    sys.exit(f"{HCI} did not come back with {addr}")

def wake(ctrl, console):
    subprocess.run(["hciconfig", HCI, "up"])
    orig = subprocess.run(["hciconfig", HCI], capture_output=True, text=True).stdout.split("BD Address: ")[1][:17]
    set_bdaddr(ctrl)
    subprocess.run(["hciconfig", HCI, "up", "class", "0x002508"])  # gamepad
    r = hcitool("cc", console)
    print("cc:", r.returncode, r.stdout, r.stderr)
    time.sleep(2)
    set_bdaddr(orig)  # restore: la tastiera è associata col MAC originale

if __name__ == "__main__":
    assert csr_bdaddr_cmd("00:1A:7D:DA:71:14")[-8:] == [0xDA, 0, 0x14, 0x71, 0x7D, 0, 0x1A, 0]
    {"read": read, "wake": wake}[sys.argv[1]](*sys.argv[2:])
