# WLA Site Skeleton

This folder is a standalone Quarto website skeleton.

## Source Of Truth

- Edit source files only (`*.qmd`, `_quarto.yml`, `styles.css`).
- Treat `docs/` as generated output only.
- Do not hand-edit files under `docs/`; regenerate with `quarto render`.

## Local development

```bash
cd /path/to/site
quarto preview --no-browser --port 4210
```

Use `quarto preview` while editing content. It renders pages on demand, so the local preview can be slow on first navigation and may show Quarto's `Render` / `Rendering` status UI at the top of the page.

## Check real static-page performance locally

```bash
cd /path/to/site
quarto render
./scripts/serve_docs.sh 4211
```

This serves the already-rendered `docs/` output directly, which avoids Quarto's preview render overlay and gives a more realistic read on page-to-page navigation speed.

## Build static output

```bash
cd /path/to/site
quarto render
```

Rendered files are written to `docs/`.

Before each render, `scripts/prepare_site_videos.py` rewrites any source `assets/**/*.mp4`
files into fast-start layout if needed so web scrubbing works better on static hosting.

## Adding a video

Use the shared native-player block instead of Quarto's `{{< video >}}` shortcode:

```html
<div class="site-video">
  <video class="site-video-player" controls preload="metadata" playsinline tabindex="0">
    <source src="assets/videos/example.mp4" type="video/mp4">
    Your browser does not support HTML5 video. You can <a href="assets/videos/example.mp4">download the video</a>.
  </video>
</div>
```

## Publish later to GitHub Pages

1. Create a new public repository.
2. Copy or push this folder contents to that repo.
3. In GitHub: Settings -> Pages -> Deploy from a branch.
4. Choose branch `main`, folder `/docs`.
5. Save and wait for deployment.
