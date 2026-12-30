# File OCD

Gives your films and TV shows proper names and folders, on your own computer.

- **Not sure means not touched.** A file is renamed only when separate clues agree on what it is.
- **Nothing is deleted.** Spare copies move to a `_Duplicates` folder in the same library.
- **Everything can be undone**, any number of steps back, even after a power cut.

```
before   world at war/The World at War (1973) - S01E05 - Barbarossa.mkv
after    The World at War (1973)/Season 1/The World at War - S01E05 - Barbarossa [480p - XviD - MP3 2.0].mkv
```

![The page where you check the suggested names](docs/screen.png)

> [!WARNING]
> **Make backups first. More than one.** File OCD can undo its own changes, but it is not a backup, and disks fail.
> It comes with no promises. What happens to your files is up to you. Try it on a copy of a few files before you let it near the lot.

## Start

You need Python 3.9 or newer and `ffmpeg`. `tesseract` is optional: with it, File OCD can also read titles and credits off the picture. There are no Python packages you must install, and no account.

| | |
|---|---|
| Debian, Ubuntu | `sudo apt install ffmpeg tesseract-ocr` |
| Mac, with Homebrew | `brew install ffmpeg tesseract` |

```bash
git clone https://github.com/omasque/file-ocd.git
cd file-ocd
python3 -m fileocd
```

It prints an address. Open it in your browser.

1. **Choose and look.** Add the folder that holds your shows or films, then press *Quick look*. Looking changes nothing.
2. **Check and rename.** Every suggestion shows the old name, the new name and the reason. Untick what looks wrong, then press the green button.
3. **Changed your mind?** *Undo* goes back to before any change you made.

*Left alone* lists the files it did not touch, each with the reason. A *Careful look* can settle more of them, at about a minute a file. You can stop it at any time and it carries on where it was.

It runs on Linux and Mac. Windows is not supported.

## How it decides

| Clue | What it is |
|---|---|
| name | the file and folder name |
| inside | the title stored inside the file by whoever made it |
| length | the running time against the catalogue |
| pictures | frames compared with the catalogue's own stills (needs a TMDB key and `numpy`) |
| screen | words read off the opening titles and end credits |

It looks titles up at TVmaze and Wikidata, and at TMDB if you give it a key. Only the title is sent, never a file, a list or a folder name. One clue that disagrees is enough to stop a rename.

Two copies count as the same only if they are identical to the byte, or the same length with matching pictures or sound. It keeps the one that opens, then the highest resolution, then the better codec, sound and subtitles. Different editions are never treated as copies.

If at least two thirds of a show's folder is known, the known episodes move to the properly named folder and the rest stay where they are. With less than that, the whole folder waits.

Names follow [this pattern](docs/FILENAME_FORMAT.md), which Jellyfin and Plex both read.

## Without the web page

```bash
python3 -m fileocd plan                 # look, and write a plan
python3 -m fileocd apply PLAN.json --yes
python3 -m fileocd history
python3 -m fileocd undo 3               # three steps back
```

Settings live in `~/.fileocd/config.json`:

```json
{
 "data": "/home/you/.fileocd",
 "separator": " - ",
 "keys": "/home/you/.fileocd/keys.json",
 "libraries": [{"path": "/media/TV", "kind": "tv"}, {"path": "/media/Films", "kind": "movie"}]
}
```

`keys` is optional. The file holds `{"tmdb": "your read access token"}` and must be readable by you alone (`chmod 600`). A TMDB token is free and lets it compare pictures.

The page answers on this computer only. To reach it from another one: `python3 -m fileocd web --host 0.0.0.0`. Do that on a home network you trust, never on the open internet.

It can only touch the folders you list. It refuses system and home folders, never follows links, and never moves a file to another disk.

## Tests

`python3 -m unittest discover -s tests -t .`

## Licence

[0BSD](LICENSE): do what you like with it. No warranty, no support, and no requests or contributions please. New versions appear here when there are some.
