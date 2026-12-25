# Phone remote (beta)

The phone can serve as a remote control while you scan: a page with a few big buttons and a line that says how the scan is going. Your hands stay on the book, the phone lies next to it.

## How it works

The remote is a small second web page that jbs serves **only while it is switched on**, on the port next to the main one (8766), reachable from the local network. The phone opens that address, types the six-digit code, and gets a session (a random key kept in the phone's browser for twelve hours). From then on the page asks the computer once a second how the scan goes and sends the button presses back. Nothing is stored on the phone, nothing leaves your network, and only the few actions of the table below can be done.

## The window in the menu

**Menu (top right) > Phone remote …** opens one window for everything:

- **Setting up:** *Switch on*, then the window shows the QR code, the address and the code, in three steps (same Wi-Fi, point the camera at the code or type the address, type the code).
- **Connected phones:** one line for each phone that is logged in (iPhone/Android and browser, address, since when, last seen), with a **Disconnect** button each. A disconnected phone sees the code page at its next look.
- **New code:** makes a new code; every phone is logged out and has to type the new one.
- **Switch off and disconnect everything:** stops the remote and logs everybody out.

The window updates itself every few seconds. The old switch under Settings does the same as *Switch on* and *Switch off*.

## Switching on

- In the web page: Settings > **Phone remote (beta)**, switch on. It shows the address to open on the phone as text and as a QR code (point the phone's camera at it) and a six-digit code.
- Or when starting: `jbs start --remote` prints the address and the code.

The phone has to be in the same network (Wi-Fi) as the computer. Open the address, type the code, done. The page asks for the code again after twelve hours, and whenever the computer was restarted.

## What the phone can do

| Button | Does |
|---|---|
| **Next page** (the big one) | takes a picture now |
| **Undo** | takes the last capture back |
| **Retake** | retakes the last page |
| **Pause / Go on** | pauses and resumes the automatic mode |
| **Auto / By hand** | switches the mode |
| **New document** | the next page starts a new document |
| **Turn the page** | appears when the scan waits for a page turn and skips the wait |

The top shows the number of pages, the state of the scan and the light hints; the border is green, yellow (hints, pause) or red (error). The phone buzzes when a page has been saved and keeps the screen awake while the page is open. It follows the language of the phone (English, German, Spanish, Irish).

The phone cannot start a scan, change settings or reach books, files or pictures. Start the scan on the computer; the phone takes over from there.

## If the page does not load on the phone

- The phone has to be in the **same Wi-Fi** as the computer: not on mobile data, not in a guest network that is cut off from the other devices.
- jbs offers the address of the network card (Wi-Fi or cable). A **VPN** adds an address of its own that no phone can reach; jbs leaves those out (tunnels, loopback, virtual machines and containers), but a VPN that sends all traffic through itself can still block the way: switch it off for the time of scanning, or allow the local network in it.
- The firewall of the computer has to let the program in: when the system asks, allow incoming connections.
- You can test it from the computer: open the address in its browser, it shows the remote page too.

## Safety

- Off until you switch it on; never on by itself, and it stops when jbs closes or when nobody has used it for two hours and no scan is running.
- Only the remote page is reachable from the network. The normal page of jbs still listens on this computer only.
- The code is made anew at every start. After five wrong tries an address waits a minute.
- The connection is plain http: anybody in the same network who sees the traffic can read it. Use it at home, not in a public Wi-Fi.

## Interface

`GET /api/remote` (is it on, the addresses, the code, the QR code and the connected phones: `devices` with `id`, `ip`, `agent`, `since`, `seen`) and `POST /api/remote` on the main page: `{on: true|false}` (off also logs every phone out), `{action: "disconnect", device?}` (one phone by its `id`, or all), `{action: "new_code"}`. The remote itself listens on the next port (8766): `GET /`, `GET /state`, `POST /login {pin}`, `POST /do {action}`; the action names are `trigger`, `undo`, `retake`, `pause`, `resume`, `mode_auto`, `mode_manual`, `newdoc`, `skip_shift`.
