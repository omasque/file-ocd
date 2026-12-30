"""What another media server already decided about these files. Plex is very good at obscure films, so its answer is worth hearing,
but it also guesses, so it is a witness and never the judge. Reads one of Plex's own dated backups, read-only; only names and ids."""
import glob, os, sqlite3


def plex(folder, paths):
    """{file: TMDB film id} from the newest backup in Plex's Databases folder. paths = how Plex saw the disks: {"/media/": "/mnt/"}."""
    found = sorted(glob.glob(os.path.join(folder, "com.plexapp.plugins.library.db-[0-9]*[0-9]")))
    if not found:
        return {}
    c = sqlite3.connect(f"file:{found[-1]}?immutable=1", uri=True)
    out, swap = {}, sorted(paths.items(), key=lambda x: -len(x[0]))
    for f, tag in c.execute("""SELECT p.file, t.tag FROM media_parts p JOIN media_items i ON i.id = p.media_item_id JOIN metadata_items m ON m.id = i.metadata_item_id
            JOIN taggings g ON g.metadata_item_id = m.id JOIN tags t ON t.id = g.tag_id WHERE m.metadata_type = 1 AND m.guid LIKE 'plex://%' AND t.tag_type = 314 AND t.tag LIKE 'tmdb://%'"""):
        for a, b in swap:
            if f.startswith(a):
                f = b + f[len(a):]
                break
        out[f] = tag[7:]
    c.close()
    return out
