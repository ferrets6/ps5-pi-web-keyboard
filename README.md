# ps5-pi-web-keyboard

A Raspberry Pi with a CSR8510 Bluetooth dongle (`0a12:0001`) next to a PS5 that:

- **acts as a Bluetooth keyboard** (arrows, OK = Enter, Back = Esc, text), driven from a web page on your LAN;
- **turns the PS5 / PS4 on from fully off**, by briefly impersonating its paired controller.

Tested on a Raspberry Pi 2 with a PS5. The keyboard is a standard Bluetooth Classic HID keyboard, so it should also pair with other hosts (PC, phone, TV), one at a time.

## Files

| File | |
|---|---|
| `pi/server.py` | web page + API (Python stdlib), port 80, systemd unit `ps5-pi-web-keyboard.service` |
| `pi/index.html` | the page |
| `pi/ps5kbd.c` | the keyboard: BTstack `example/hid_keyboard_demo.c` (commit `24af56a`) with keys/modifiers sent by the server, own name, longer queue |
| `pi/ps5kbd.mk` | builds `ps5kbd.c` inside BTstack's libusb port |
| `pi/pswake.py` | `read` (controller + console MAC from a USB-connected controller) / `wake CONTROLLER CONSOLE` |
| `pi/config.example.json` | copy to `pi/config.json` |
| `ps5-payloads/klogsrv.c` | debug only: PS5 payload streaming `/dev/klog` on TCP 3232 (needs a jailbroken PS5) |

## Why BTstack and not BlueZ

The PS5 rejects every keyboard exposed through BlueZ (`SCE_MBUS_EVENT_BT_UNKNOWN_DEVICE`, `0x80ec0207` in its kernel log). BlueZ always publishes GATT/GAP/DIS services over ATT in SDP, so the PS5 treats the device as a BLE keyboard, which it does not support. BTstack publishes only HID and Device ID and is accepted.

Only one stack can own the dongle at a time:
- `server.py` hands it to BTstack (libusb) on the first key;
- after 2 minutes without keys, or on "Accendi", it gives it back to the kernel (`btusb` → `hci0`), which `pswake.py` uses.

## Install

```sh
git clone https://github.com/ferrets6/ps5-pi-web-keyboard.git ~/ps5-pi-web-keyboard
cd ~/ps5-pi-web-keyboard/pi
sudo apt install libusb-1.0-0-dev bluez   # bluez: hciconfig/hcitool for wake
git clone https://github.com/bluekitchen/btstack.git
make -C btstack/port/libusb -f "$PWD/ps5kbd.mk" ps5kbd
cp config.example.json config.json        # fill in, see below
sudo systemctl link "$PWD/ps5-pi-web-keyboard.service"   # edit the path inside if not /home/pi
sudo systemctl enable --now ps5-pi-web-keyboard
```

The page is at `http://<pi-ip>/`. There is no authentication: keep it on the LAN.

## Pairing the keyboard

1. On the PS5: Settings › Accessories › General › Bluetooth Accessories. If an old "PS5 Web Keyboard" (or "HID Keyboard Demo") is listed, delete it first.
2. On the page: **Associa**. The Pi forgets its previous pairing and becomes visible for 5 minutes.
3. On the PS5, in the same menu, pick **PS5 Web Keyboard**.

From then on the keyboard reconnects by itself whenever you press a key on the page.

## Wake from off: controller MACs

The PS5 wakes only when one of its paired controllers calls it. `pswake.py` changes the dongle's address to the controller's and calls the console, so it needs two MACs:

1. Make sure the controller (DualSense or DualShock 4) is paired with the console: it is if it works with it.
2. Connect it to the Pi **with a USB cable** and run `sudo ./pswake.py read`, which prints `controller XX:...  console YY:...`.
3. Put them in `config.json` as `controller` and `console_bt`, and the console's LAN IP as `console_ip` (used for the on/rest/off status).

Keep using the controller normally: the console keeps both. If you re-pair the controller with another console, read again.

## Limits

- Text uses the **Italian** layout (set the same layout on the console); characters with no key on it (`~`, backtick) are skipped.
- Waking fails if something else wakes the console while the keyboard holds the dongle (up to 2 minutes after the last key); the page's own button always works.

## License

`pi/ps5kbd.c` is derived from BTstack and keeps its license: free for **non-commercial** use only (see the header). The rest is MIT (`LICENSE`).
