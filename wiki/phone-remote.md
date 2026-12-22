# Phone remote (beta)

The phone can serve as a remote control while you scan: a page with a few big buttons and a line that says how the scan is going. Your hands stay on the book, the phone lies next to it.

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

## Safety

- Off until you switch it on; never on by itself, and it stops when jbs closes or when nobody has used it for two hours and no scan is running.
- Only the remote page is reachable from the network. The normal page of jbs still listens on this computer only.
- The code is made anew at every start. After five wrong tries an address waits a minute.
- The connection is plain http: anybody in the same network who sees the traffic can read it. Use it at home, not in a public Wi-Fi.

## Interface

`GET /api/remote` (is it on, the addresses, the code) and `POST /api/remote {on: true|false}` on the main page. The remote itself listens on the next port (8766): `GET /`, `GET /state`, `POST /login {pin}`, `POST /do {action}`; the action names are `trigger`, `undo`, `retake`, `pause`, `resume`, `mode_auto`, `mode_manual`, `newdoc`, `skip_shift`.
