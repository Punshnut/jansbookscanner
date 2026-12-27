# Several separate scans of one book

A book can be scanned more than once: with a second pass of the camera, with a webcam and a scanner, or from photos or a PDF somebody already
has. Each scan is a project of its own (its own raw pictures, pages, text and files, its own exports), so nothing in scanning, processing or
export knows about the others. What ties them together is a group: the web interface shows them as one book.

Switch it on for a book in *Settings > Capture > Several separate scans of this book* (or just add a second scan, which switches it on).

- **Add a scan:** *+ Add another scan* on the book's card in the project list, *+* in the scan switch, or right click on a book. The new scan
  has the same details (title, author, year ...) and the same setup (light, layout, languages, output) but no pictures. Choose *with the
  camera* (goes to the scan view) or *from photos or a PDF* (goes to the import).
- **One book, one tab, one library entry:** in the project list the scans of a book stand in one card, one row each (pages, last scan, size,
  buttons Scan, Pages, Export, bin). The library shows one cover with a chip per scan. A tab is one book: the scan switch in the second row of
  the navigation (*Scan 1 | Scan 2 | +*) changes the scan inside the tab and keeps the view you are in; a name like *Book · Scan 2* shows
  which one is open, in the tabs, the path and the queue.
- **Shared details:** title, author, year, publisher, ISBN, language, keywords, rights, series and reading status are the book's: changing
  them in one scan changes them in the others. The name of a scan (*Scan 2*, *Webcam July*) is its own: *Rename this scan ...* in the menu of *+*.
- **Separate files:** every scan has its own folder, its own PDFs and its own export; nothing is mixed. *Make this scan a book of its own*
  (menu of *+*, or `jbs scans <project> --detach`) takes a scan out of the group again.
- **Command line:** `jbs scans <project>` lists the scans of the book, `jbs scans <project> --add --label "Webcam July"` starts another.

- **Reading across scans:** at every export a page is matched with the same page of the other scans of the book (by the rare words
  both readings share; printed page numbers are not needed). A word that this scan read unsurely (confidence below 85) is replaced by the
  other scan's reading when that one is clearly surer. Your own corrections always stay. The export says how many words came from another scan.
- **Scans side by side:** in the page dialog (Pages, click a page) the button *Scans side by side* shows the page and its counterpart in
  each other scan next to each other, once an export has matched them.

What is not built yet (on the roadmap): filling parts that are hidden in one scan from another, choosing the best picture per page, one
combined export from two or three scans, and merging an imported photo series or PDF with a scan taken with the camera.
