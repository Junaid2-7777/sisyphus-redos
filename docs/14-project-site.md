# Public project site

The static pages in [site/](../site/) serve [sisyphus-redos.vercel.app](https://sisyphus-redos.vercel.app/). The local Python playground has separate assets in `sisyphus/web/`. Nothing in the public site is installed by the Python package.

## Preview

From the repository root, run `python -m http.server --bind 127.0.0.1 --directory site 8000` and visit [the overview](http://127.0.0.1:8000/). Each route has its own index file. The shared styling and scripts live in `site/assets/`. Keep the header, footer, canonical links and sitemap in sync when changing routes.

| Route | Contents |
|---|---|
| `/` | Overview, scripted terminal demo, myth, benchmarks and installation |
| `/how-it-works/` | Method and verdicts |
| `/benchmarks/` | Recorded results, filters and original incident sources |
| `/docs/` | Installation, first check, exit codes and FAQ |

## Publication

The existing Vercel project uses a separate static deployment folder. Updating Git alone does not update the site. Copy the contents of `site/` into the linked folder, preserving the existing `benchmarks.json` and the local Vercel project link. Only the public files belong in the deployment.

The [original benchmark archive](https://sisyphus-redos.vercel.app/benchmarks.json) belongs to the published 0.1.0 snapshot. It stays in the deployment folder. Links use its public URL so a cloned preview can reach the same archive. If rebuilding the deployment folder, retain a copy of that file before publishing. Its original SHA-256 is `93cf993074eb8836f96001d2f5685cd83bbe5a5dab6b6abf3f7d967d9461656d`. The incident table, aggregate numbers and test expectations refer to that snapshot.

## Visuals and checks

- The three WebP assets are original generated artwork. Cinzel and Inter are served locally with their SIL Open Font Licenses alongside them.
- The temple uses one procedural WebGL mesh. Only its viewing angle changes during a drag. A static SVG takes its place if WebGL is unavailable. The coin has two SVG faces and a CSS rim.
- The homepage crest and wordmark appear on a fresh visit or reload at the top of the page. The artwork and fonts get a short head start before the fade. A CSS timeout clears the entrance even if the module fails. Deep links into the page, internal navigation, history traversal and reduced motion skip it. Sound requires a user gesture.
- The four pages share a sticky header and an illustrated footer. Request the footer SVG at low priority on initial load so a jump to the bottom can show the landscape immediately. The gold dividers repeat the owner's Greek key pattern as a small SVG tile. Check the thin version in the documentation as well as the full-width bands on the overview.
- `navigation.js` loads a route on demand or when the visitor points at or focuses a link. It keeps one main element per route, updates the title, metadata and active link, and remembers scroll positions by history entry. The browser can still follow ordinary links when JavaScript is disabled or a fetch fails. Check Back and Forward, the FAQ link, and rapid changes of destination on a slow connection.
- Keep the [transition opt-in](https://developer.chrome.com/docs/web-platform/view-transitions/cross-document) in each HTML head. A 470 ms delay on the external stylesheet reproduced a missed transition in Chrome when the opt-in lived only in that file.
- Run `python -m unittest tests.test_project_site` for the static checks. In a browser, check the first load and reload, keyboard navigation, demo replay, copying, filtering, model controls, short landscape screens and the reduced-motion setting. Confirm the original archive, sitemap, robots file and text summary are still accessible after publication.
