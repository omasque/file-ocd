# How File OCD names things

A part it does not know is left out.

## TV

```
Show (Year)/Season 1/Show - S01E01 - Episode title [resolution - video - sound] (rating).ext
Show (Year)/Specials/Show - S00E01 - Special title [...].ext

Breaking Bad (2008)/Season 5/Breaking Bad - S05E14 - Ozymandias [1080p - x265 - DTS 5.1] (TV-MA).mkv
```

The year is when the show first aired. A file that holds two episodes is `S01E01-E02`.

## Films

```
Film (Year)/Film (genre - year - director - rating - score - length) [resolution - video - sound - channels].ext

Inception (2010)/Inception (Sci-Fi - 2010 - Christopher Nolan - PG-13 - 87 - 2h 28m) [1080p - x265 - DTS - 5.1].mkv
```

Another cut gets its own folder: `Blade Runner (1982) {edition-Final Cut}`.

## The rest

- The separator is a dash with a space each side. Change it with `separator` in the settings. `|` and `:` are not allowed in names on Windows disks and shares.
- Subtitles, pictures and info files travel with their video and take its name.
- Spare copies go to `_Duplicates` at the top of the library, in the same folders they came from.
- If a season folder keeps a file, new episodes join it, so you never get `Season 01` beside `Season 1`.
