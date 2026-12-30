# jbs Companion (beta)

The jbs Companion is the page of jbs for your phone. There is nothing to install, it opens in the phone's browser. It does two things, side by side in two tabs at the bottom of its page:

- **Remote:** the picture of the last capture, a line that says how the scan is going, and the buttons under your thumb. Your hands stay on the book, the phone lies next to it.
- **Library:** all your books, to read on the sofa. You choose a book on the phone itself; the computer only has to be on and jbs running.

## How it works

The Companion is a small second web page that jbs serves **only while it is switched on**, on the port next to the main one (8766), reachable from the local network. The phone opens that address, types the six-digit code, and gets a session (a random key kept in the phone's browser for twelve hours). From then on the page asks the computer once a second how the scan goes and sends the button presses back. Nothing of your books is stored on the phone, nothing leaves your network. The remote can do the few actions of the table below; the library reads, and keeps your bookmarks and marks.

## The window in the menu

**Menu (top right) > Companion and pedal …** opens one window for everything that controls jbs from outside. It has two tabs, **Phone** and **Pedal and keys** (teaching a foot pedal or a presenter remote). The Phone tab:

- **Setting up:** *Switch on*, then the window shows the QR code, the address and the code, in three steps (same Wi-Fi, point the camera at the code or type the address, type the code).
- **Connected phones:** one line for each phone that is logged in (iPhone/Android and browser, address, since when, last seen), with a **Disconnect** button each. A disconnected phone sees the code page at its next look.
- **New code:** makes a new code; every phone is logged out and has to type the new one.
- **Switch off and disconnect everything:** stops the Companion and logs everybody out.

The window updates itself every few seconds.

## Switching on

- In the web page: menu (top right) > **Companion and pedal …** > *Switch on*. It shows the address to open on the phone as text and as a QR code (point the phone's camera at it) and a six-digit code.
- Or when starting: `jbs start --companion` prints the address and the code.

The phone has to be in the same network (Wi-Fi) as the computer. Open the address, type the code, done. The page asks for the code again after twelve hours, and whenever the computer was restarted.

## Reading on the phone

Tap **Library** at the bottom. On top is what you read last (*Go on reading*) and the book that is open on the computer, with its page; below are all books. The search field filters by title and author, and *Search all books* looks for the words in the text of every exported book.

| Gesture | Does |
|---|---|
| **Swipe** left or right | turns the page, it follows the finger |
| **Tap** at the left or right side | turns too |
| **Tap** in the middle | shows or hides the bars |
| **Double tap** or **two fingers** | a closer look, move the page with one finger |
| **Phone sideways** | the page is as wide as the screen, move it up and down |

The bar at the top: find words in the book (the hits are marked on the page, arrows go from hit to hit), the contents and your marks, **Aa**, and the ribbon. **Aa** opens a row with the recognised words instead of the picture, a dark page, and the size of the letters. At the bottom, a slider with a small preview; tap the page number above it to type a page. The back button or gesture of the phone leads from the book to the library.

### Bookmarks and marks

- **Bookmark:** tap the ribbon at the top right; tap it again to take it away.
- **Mark words:** rest a finger on a word until it is coloured, move on to take more words, let go. A small bar offers four colours, a note and the bin. This works on the picture of the page and in the text.
- **Find them again:** the list button has a tab *Marks* with everything you marked, in the order of the book; a tap leads there. Small ticks above the slider show where they are.

They are kept with the book on the computer (`reading.json` in the folder of the book), and the reader on the computer shows and changes the same ones ([Reading](web-ui.md#bookmarks-and-marks)). A mark holds on to its words: when a page is straightened or read again, the colour moves with them. They are yours alone: the PDF and the other finished files do not contain them.

The pages come from the computer one by one, while you read. A page that is not finished yet is shown as it is so far, and a book that is being scanned grows while you read it. A page on which something is blacked out is shown only when it has been made anew. The phone keeps no pictures and no texts; where you stopped and how you like to read is kept on the computer (`phone_reading.json` in the Scans folder), so it is the same on every phone. While you read, a running scan goes on; its page count is on the *Remote* tab.

## The phone follows the computer

This is about the *Remote* tab. The phone page is not fixed to scanning. It shows what you do on the computer, and switches by itself:

| On the computer | The phone shows |
|---|---|
| **A scan runs** | the scan remote (table below), with the calm of the book as a gauge |
| **Scan view, no scan** | the same scan remote, greyed out, with the calm gauge of the live picture, so that you can see how the book lies before you start |
| **Reading a book** (view Read) | a reading remote: **previous** and **next page** (big), **10 back / 10 on**, **first / last page**, **magnifier**, **one page / two pages** |
| **The page overview** (view Pages) | a scroll remote: **up** and **down** (big), **top / end**, **raw image / page**, **size** |
| **Any other view** (Export, Check, Queue ...) | the scan remote, greyed out, and the name of the view; if a job runs, its progress as a bar |

If several jbs pages are open (tabs, the reading window), the phone follows the one that is visible and in use, and only that page gets its requests. When jbs is closed, the phone says so ("jbs was closed") and connects again by itself when jbs is back. The buttons keep their places: in the scan remote nothing moves, buttons that make no sense at the moment are greyed out (undo and retake before the first capture, *Turn the page* when no page turn is awaited). The language of the phone follows the language you chose on the computer, at once. The few things the phone can ask in the reading and page views (turning, zooming, scrolling) change nothing in your books; any other request is refused by the program, and so is a request for a view that is not open.

## The remote while a scan runs

Nothing scrolls: the status and the buttons have fixed places, and the last capture takes the room that is left. Held sideways, the picture stands beside the buttons.

**The last capture.** You see the photo. **Hold a finger on it** and the straightened pages appear, both sides of the capture next to each other; let go and the photo is back. The small switch *Photo / Pages* chooses which of the two is shown by itself; holding then shows the other one. Pages that are not straightened yet follow after a few seconds.

| Button | Does |
|---|---|
| **Next page** (the big one) | takes a picture now |
| **Undo** | takes the last capture back |
| **Retake** | retakes the last page |
| **Pause / Go on** | pauses and resumes the automatic mode |
| **Auto / By hand** | switches the mode |
| **New document** | the next page starts a new document |
| **Turn the page** | appears when the scan waits for a page turn and skips the wait |

**Large buttons.** The symbol at the top right switches to a look with few, very large buttons, for big hands, for a tablet, or when the phone lies further away. On a phone the second set of buttons (*By hand*, *New document*) is behind **More**, so that everything stays on one screen; on a tablet all of them are there at once. The choice is remembered for phones and for tablets separately.

The line at the top shows the state of the scan with the light hints and the number of pages; its edge is green, yellow (hints, pause) or red (error). The phone buzzes when a page has been saved and keeps the screen awake while the page is open. It follows the language you chose on the computer.

The phone cannot start a scan, change settings or change anything in a book except bookmarks and marks. Start the scan on the computer; the phone takes over from there.

## If the page does not load on the phone

- The phone has to be in the **same Wi-Fi** as the computer: not on mobile data, not in a guest network that is cut off from the other devices.
- jbs offers the address of the network card (Wi-Fi or cable). A **VPN** adds an address of its own that no phone can reach; jbs leaves those out (tunnels, loopback, virtual machines and containers), but a VPN that sends all traffic through itself can still block the way: switch it off for the time of scanning, or allow the local network in it.
- The firewall of the computer has to let the program in: when the system asks, allow incoming connections.
- You can test it from the computer: open the address in its browser, it shows the Companion too.

## Safety

- Off until you switch it on; never on by itself, and it stops when jbs closes or when nobody has used it for two hours and no scan is running.
- Whoever has the code can read your books on the phone, look for words in them, and set or remove bookmarks and marks; nothing else in a book can be changed. *Disconnect* or *New code* ends that at once.
- Only the phone page is reachable from the network. The normal page of jbs still listens on this computer only.
- The code is made anew at every start. After five wrong tries an address waits a minute.
- The connection is plain http: anybody in the same network who sees the traffic can read it. Use it at home, not in a public Wi-Fi.

## Interface

The page of the computer reports what it shows with `POST /api/remote {action: "sync", context, after}` (view, language, the page being read, the calm gauge, the running job) and takes the requests of the phone in the answer. The phone page itself uses `GET /state` and `POST /do` on the remote port.

`GET /api/remote` (is it on, the addresses, the code, the QR code and the connected phones: `devices` with `id`, `ip`, `agent`, `since`, `seen`) and `POST /api/remote` on the main page: `{on: true|false}` (off also logs every phone out), `{action: "disconnect", device?}` (one phone by its `id`, or all), `{action: "new_code"}`. The remote itself listens on the next port (8766): `GET /`, `GET /state`, `POST /login {pin}`, `POST /do {action}`; the action names are `trigger`, `undo`, `retake`, `pause`, `resume`, `mode_auto`, `mode_manual`, `newdoc`, `skip_shift`. The library uses `GET /lib/books`, `/lib/book?b=`, `/lib/page.jpg?b=&k=&w=`, `/lib/text?b=&k=`, `/lib/contents?b=`, `/lib/find?b=&q=`, `/lib/boxes?b=&k=&q=`, `/lib/search?q=`, `/lib/words?b=&k=`, `/lib/marks?b=`, `/lib/look`, `POST /lib/place` (where you stopped, how you like to read) and `POST /lib/mark {book, action, ...}` (the same as [`reading`](api.md) on the main page); every answer says `no-store`.
