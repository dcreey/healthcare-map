<!-- rtk-instructions v2 -->
# Command output

Command output here is condensed to save tokens, keeping every signal and
dropping costly noise. Treat it as the complete result: run commands
normally, and batch related commands into one call to avoid extra turns.
Truncated results state their recovery path in their own output. Re-run a
command as `rtk proxy <cmd>` only when its result is unusable: empty when
output was clearly expected, contradicting its exit code, or garbled.
<!-- /rtk-instructions -->

# Rules

- No file published to the site bucket may be over 128 MiB (`MAX_FILE` in `pipeline/storage.py`; `push` refuses). CDNs only cache files up to a size. Split bigger outputs into content-named pieces, as `pipeline/basemap.py` does.
- Caching: content-named files (`pack/`, `basemap/tiles/`) are cached forever; everything else is `public, max-age=300, s-maxage=31536000` and cleared by purging the CDN after each push. Keep `pipeline/storage.py` and `web/_config/nginx.conf` in step (docs/cdn.md).
